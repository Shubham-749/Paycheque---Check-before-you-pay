"""The safety conversation for a flagged payment.

    conv = SafetyConversation(request, customer, llm=SarvamClient())  # or ClaudeClient(), or llm=None for offline
    question = conv.start()                 # fixed opening question, no AI call
    while question is not None:
        question = conv.answer(customer_reply)
    result = conv.result()                  # cues with evidence -> policy.decide()

How it works:
- The first question is fixed text, so the customer never waits for it.
- In AI mode, after each reply the AI reports warning signs (with the customer's
  exact words) and suggests the next question. Code then checks its work:
  a cue with a quote that isn't in the customer's replies is dropped, and a
  question that asks for an OTP, PIN or password is replaced with a fixed one.
- Between MIN_QUESTIONS and MAX_QUESTIONS questions, whatever the AI says.
- If an AI call fails, the conversation switches to offline mode for the rest:
  fixed questions plus keyword matching (keywords.py).
- Long numbers the customer types (account, phone, Aadhaar) are masked before
  they are stored or sent anywhere.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher
from typing import Callable, Protocol

from . import prompt, texts
from .cues import CUES
from .keywords import find_cues
from .llm import LLMError, LLMReply
from .models import Customer, PaymentRequest

MIN_QUESTIONS = 2
MAX_QUESTIONS = 3
MAX_QUESTION_CHARS = 300

# The AI must never ask for these. Checked in code, not just asked for in the prompt.
_FORBIDDEN_IN_QUESTION = re.compile(
    r"\b(otp|pin|password|passcode|cvv|card number|account number|aadhaar)\b|ओटीपी|पिन|पासवर्ड", re.IGNORECASE
)
_LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){8,}")  # 9+ digits: account, phone, Aadhaar numbers

# A question this close to an earlier one (0 = nothing alike, 1 = identical) counts
# as a repeat. Set from the first Sarvam evaluation: repeats scored 0.55-0.82,
# different questions 0.47 or less. Only one run, so keep an eye on it.
REPEAT_SIMILARITY = 0.55

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_LETTER = re.compile(r"[^\W\d_]")
# Common Hindi words in Roman script. Two or more in an "English" question means it isn't English.
_HINDI_WORDS = frozenset(
    "aap aapne aapko aapka aapki kya kaise kisne kisi kaun hai hain ji ko se ne ka ki ke mein nahi "
    "unhe unse unka unki yeh ye woh kab koi abhi bhi kar raha rahe rahi diya kaha baat mile jaante".split()
)


class LLM(Protocol):
    def respond(self, system: str, user: str, schema: dict) -> LLMReply: ...


def now_local() -> datetime:
    return datetime.now().astimezone()


_TITLES = {"dr.", "col.", "(retd.)", "mr.", "mrs.", "ms.", "shri", "smt."}


def question_problem(question: str, language: str, earlier_questions: list[str]) -> str | None:
    """Why the AI's question can't be shown to the customer, or None if it can.

    The prompt asks for all of this; code checks it, so a slip by the AI never
    reaches the customer. A question with a problem is swapped for a fixed one.
    """
    if len(question) > MAX_QUESTION_CHARS:
        return "too long"
    if _FORBIDDEN_IN_QUESTION.search(question):
        return "asks for a secret"
    letters = _LETTER.findall(question)
    devanagari = sum(1 for ch in letters if _DEVANAGARI.match(ch))
    if language == "hi" and devanagari < len(letters) / 2:
        return "not in Hindi script"
    if language in ("en", "hinglish") and devanagari:
        return "in Devanagari instead of Roman letters"
    if language == "en" and len(set(normalise(question).split()) & _HINDI_WORDS) >= 2:
        return "not in English"
    for earlier in earlier_questions:
        if SequenceMatcher(None, normalise(question), normalise(earlier)).ratio() >= REPEAT_SIMILARITY:
            return "repeats an earlier question"
    return None


def first_name(full_name: str) -> str:
    """'Col. (Retd.) Harbhajan Gill' -> 'Harbhajan'."""
    return next((w for w in full_name.split() if w.lower() not in _TITLES), full_name)


def mask_numbers(text: str) -> str:
    """'my account 123456789012' -> 'my account ••••9012'."""
    return _LONG_NUMBER.sub(lambda m: "••••" + re.sub(r"\D", "", m.group())[-4:], text)


def normalise(text: str) -> str:
    """Lower case, no punctuation, single spaces, no Hindi nukta: for comparing quotes."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u093c", "")
    text = "".join(" " if unicodedata.category(ch)[0] in "PSZC" else ch for ch in text)
    return " ".join(text.split())


def evidence_found(evidence: str, replies: list[str]) -> bool:
    """True if the quote appears in one of the customer's replies (ignoring case and punctuation)."""
    quote = normalise(evidence)
    return len(quote) >= 3 and any(quote in normalise(reply) for reply in replies)


@dataclass
class Turn:
    speaker: str  # "bank" or "customer"
    text: str
    at: datetime
    source: str = ""  # for bank turns: "fixed", "ai" or "scripted"


@dataclass
class Cue:
    code: str
    evidence: str
    source: str  # "ai" or "keywords"


@dataclass
class RejectedCue:
    code: str
    evidence: str
    reason: str


@dataclass
class AICall:
    at: datetime
    model: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


@dataclass
class ConversationResult:
    started_mode: str  # "ai" or "offline"
    mode: str  # the mode it ended in
    fallback_reason: str | None
    declined: bool  # the customer chose to skip the check
    turns: list[Turn]
    cues: list[Cue]
    rejected: list[RejectedCue]
    ai_calls: list[AICall]
    notes: list[str]

    @property
    def questions_asked(self) -> int:
        return sum(t.speaker == "bank" for t in self.turns)

    @property
    def cue_codes(self) -> list[str]:
        return [c.code for c in self.cues]

    @property
    def started_at(self) -> datetime | None:
        return self.turns[0].at if self.turns else None

    @property
    def ended_at(self) -> datetime | None:
        return self.turns[-1].at if self.turns else None


class SafetyConversation:
    def __init__(
        self,
        request: PaymentRequest,
        customer: Customer,
        llm: LLM | None = None,
        *,
        amount_text: str | None = None,
        clock: Callable[[], datetime] = now_local,
    ) -> None:
        self.request = request
        self.customer = customer
        self.language = customer.language
        self.llm = llm
        self.amount_text = amount_text or f"₹{request.amount:,.0f}"
        self.clock = clock
        self.started_mode = "ai" if llm is not None else "offline"
        self.mode = self.started_mode
        self.fallback_reason: str | None = None
        self.declined = False
        self.done = False
        self.turns: list[Turn] = []
        self.cues: list[Cue] = []
        self.rejected: list[RejectedCue] = []
        self.ai_calls: list[AICall] = []
        self.notes: list[str] = []

    # ------------------------------------------------------------ public

    def start(self) -> str:
        question = texts.pick(texts.OPENING, self.language)
        self._add("bank", question, "fixed")
        return question

    def answer(self, reply: str) -> str | None:
        """Record the customer's reply. Returns the next question, or None when the check is over."""
        if self.done:
            raise RuntimeError("The conversation is already over")
        self._add("customer", mask_numbers(reply.strip()))

        if self.mode == "ai":
            try:
                question, source = self._ai_step()
            except LLMError as e:
                self._go_offline(str(e))
                question, source = self._offline_step()
        else:
            question, source = self._offline_step()

        if question is None:
            self.done = True
        else:
            self._add("bank", question, source)
        return question

    def decline(self) -> None:
        """The customer chose not to answer. The policy then gets cues=None."""
        self.declined = True
        self.done = True

    def result(self) -> ConversationResult:
        return ConversationResult(
            started_mode=self.started_mode,
            mode=self.mode,
            fallback_reason=self.fallback_reason,
            declined=self.declined,
            turns=list(self.turns),
            cues=list(self.cues),
            rejected=list(self.rejected),
            ai_calls=list(self.ai_calls),
            notes=list(self.notes),
        )

    @property
    def questions_asked(self) -> int:
        return sum(t.speaker == "bank" for t in self.turns)

    # ------------------------------------------------------------ steps

    def _ai_step(self) -> tuple[str | None, str]:
        assert self.llm is not None
        user = prompt.user_message(
            customer_first_name=first_name(self.customer.name),
            customer_age=self.customer.age,
            preferred_language=self.language,
            amount_text=self.amount_text,
            payee_name=self.request.payee.name,
            transcript=[("BANK" if t.speaker == "bank" else "CUSTOMER", t.text) for t in self.turns],
            questions_asked=self.questions_asked,
            min_questions=MIN_QUESTIONS,
            max_questions=MAX_QUESTIONS,
        )
        at = self.clock()
        try:
            reply = self.llm.respond(prompt.SYSTEM_PROMPT, user, prompt.RESPONSE_SCHEMA)
        except LLMError as e:
            self.ai_calls.append(AICall(at=at, model=getattr(self.llm, "model", "?"), latency_ms=0, error=str(e)))
            raise
        self.ai_calls.append(AICall(at, reply.model, reply.latency_ms, reply.input_tokens, reply.output_tokens))

        self._take_ai_cues(reply.data.get("cues") or [])

        asked = self.questions_asked
        if asked >= MAX_QUESTIONS:
            return None, ""
        question = (reply.data.get("next_question") or "").strip()
        wants_to_stop = bool(reply.data.get("done")) or not question
        if wants_to_stop:
            if asked >= MIN_QUESTIONS:
                return None, ""
            self.notes.append(f"AI wanted to stop after {asked} question(s); asked a fixed question to reach the minimum")
            return self._scripted_question(asked), "scripted"
        earlier = [t.text for t in self.turns if t.speaker == "bank"]
        problem = question_problem(question, self.language, earlier)
        if problem:
            self.notes.append(f"AI question replaced with a fixed one ({problem}): {question!r}")
            return self._scripted_question(asked), "scripted"
        return question, "ai"

    def _offline_step(self) -> tuple[str | None, str]:
        replies = self._customer_replies()
        for code, words in find_cues(replies):
            self._keep_cue(code, words, "keywords")
        asked = self.questions_asked
        if asked >= len(texts.SCRIPTED_QUESTIONS):
            return None, ""
        return self._scripted_question(asked), "scripted"

    # ------------------------------------------------------------ helpers

    def _take_ai_cues(self, items: list[dict]) -> None:
        replies = self._customer_replies()
        for item in items:
            code, evidence = str(item.get("code", "")), str(item.get("evidence", ""))
            if code not in CUES:
                self._reject(code, evidence, "not a known warning sign")
            elif not evidence_found(evidence, replies):
                self._reject(code, evidence, "quote not found in the customer's replies")
            else:
                self._keep_cue(code, evidence, "ai")

    def _keep_cue(self, code: str, evidence: str, source: str) -> None:
        if code not in {c.code for c in self.cues}:
            self.cues.append(Cue(code, evidence, source))

    def _reject(self, code: str, evidence: str, reason: str) -> None:
        if not any(r.code == code and normalise(r.evidence) == normalise(evidence) for r in self.rejected):
            self.rejected.append(RejectedCue(code, evidence, reason))

    def _go_offline(self, reason: str) -> None:
        self.mode = "offline"
        self.fallback_reason = reason
        self.notes.append(f"Switched to offline mode: {reason}")

    def _scripted_question(self, index: int) -> str:
        index = min(index, len(texts.SCRIPTED_QUESTIONS) - 1)
        return texts.pick(texts.SCRIPTED_QUESTIONS[index], self.language)

    def _customer_replies(self) -> list[str]:
        return [t.text for t in self.turns if t.speaker == "customer"]

    def _add(self, speaker: str, text: str, source: str = "") -> None:
        self.turns.append(Turn(speaker, text, self.clock(), source))
