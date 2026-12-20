"""Tests for the safety conversation, the keyword baseline, the policy hand-off and the record.

None of these call the real API: a FakeLLM plays the AI. The tests don't depend
on your risk rules or policy either; where a flagged payment is needed they
stand in a fixed risk result or decision.
"""

from __future__ import annotations

import json
import random

import pytest

from interceptor import pipeline, prompt, texts
from interceptor.conversation import (
    MAX_QUESTIONS,
    SafetyConversation,
    evidence_found,
    mask_numbers,
    question_problem,
)
from interceptor.cues import CUES
from interceptor.customer_scripts import SCRIPTS, SCRIPTS_BY_ID, responder
from interceptor.data import load_customers, load_history
from interceptor.keywords import find_cues
from interceptor.llm import LLMError, LLMReply
from interceptor.models import Action, Decision, Hit, RiskResult
from interceptor.record import build_record, mask_payee_id
from interceptor.simulator import SCENARIOS, simulate

CUSTOMERS = load_customers()
HISTORY = load_history()


def payment(scenario="digital_arrest", customer_id="C01", seed=1):
    return simulate(scenario, CUSTOMERS[customer_id], HISTORY, random.Random(seed))


class FakeLLM:
    """Returns the replies it was given, in order. An Exception in the list is raised instead."""

    model = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def respond(self, system, user, schema):
        self.prompts.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMReply(data=reply, model=self.model, latency_ms=5, input_tokens=100, output_tokens=20)


def ai(cues=(), question="", done=False):
    return {"cues": [{"code": c, "evidence": e} for c, e in cues], "next_question": question, "done": done}


@pytest.fixture
def flagged(monkeypatch):
    """Every payment is flagged, and the policy always holds, whatever risk.py and policy.py say."""
    monkeypatch.setattr(pipeline, "assess", lambda f: RiskResult(80, True, [Hit("TEST", 80, "test rule")]))
    monkeypatch.setattr(pipeline, "decide", lambda risk, cues: Decision(Action.HOLD, ["test policy"]))


# ------------------------------------------------------------------ the quote check


def test_quote_check_accepts_exact_words_ignoring_case_and_punctuation():
    replies = ["Woh CBI se hain, unhone kaha: kisi ko MAT batana!"]
    assert evidence_found("kisi ko mat batana", replies)
    assert evidence_found("CBI se hain unhone", replies)


def test_quote_check_ignores_the_hindi_nukta():
    assert evidence_found("गिरफ्तार कर लेंगे", ["नहीं तो गिरफ़्तार कर लेंगे"])


def test_quote_check_rejects_paraphrase_translation_and_tiny_quotes():
    replies = ["Woh CBI se hain, unhone kaha kisi ko mat batana"]
    assert not evidence_found("told me not to tell anyone", replies)  # translation
    assert not evidence_found("kisi ko na batana", replies)  # paraphrase
    assert not evidence_found("se", replies)  # too short to mean anything


def test_quote_must_come_from_a_single_reply():
    assert not evidence_found("first second", ["the first", "second one"])


def test_long_numbers_are_masked_but_amounts_are_not():
    masked = mask_numbers("account 1234 5678 9012, phone 98765-43210, paying 744000")
    assert "1234 5678" not in masked and "9012" in masked
    assert "98765" not in masked and "3210" in masked
    assert "744000" in masked


# ------------------------------------------------------------------ offline mode and keywords


def test_offline_check_asks_the_three_fixed_questions_in_the_customers_language():
    sim = payment()
    conv = SafetyConversation(sim.request, CUSTOMERS["C01"])  # Hindi speaker, no AI
    questions = [conv.start()]
    for reply in SCRIPTS_BY_ID["da_hi"].replies:
        questions.append(conv.answer(reply))
    assert questions[:-1] == [texts.pick(q, "hi") for q in texts.SCRIPTED_QUESTIONS]
    assert questions[-1] is None and conv.done
    assert set(conv.result().cue_codes) == {"AUTHORITY_CALLER", "SAFE_ACCOUNT", "THREAT_OR_ARREST", "SECRECY"}
    assert all(c.source == "keywords" for c in conv.result().cues)


def test_keywords_skip_a_plain_denial():
    assert find_cues(["No, nobody asked me to keep anything secret"]) == []
    assert find_cues(["Nahi, kisi ne nahi kaha. Bas officer sahab ne bola tha"]) == [("AUTHORITY_CALLER", "officer")]
    assert find_cues(["नहीं, किसी ने नहीं कहा। उन्होंने कहा किसी को मत बताना"]) == [("SECRECY", "किसी को मत बताना")]
    assert find_cues(["He told me not to tell anyone"]) == [("SECRECY", "not to tell")]  # the warning itself


def test_keywords_cannot_read_meaning():
    """A known weakness of the baseline, and one reason the AI exists."""
    assert find_cues(["There was nothing secret about it"]) == [("SECRECY", "secret")]


def test_keywords_miss_a_coached_cover_story():
    assert find_cues(list(SCRIPTS_BY_ID["da_coached"].replies)) == []


# ------------------------------------------------------------------ AI mode (fake model)


def test_ai_cues_are_kept_only_when_the_quote_is_real():
    sim = payment()
    llm = FakeLLM([
        ai([("AUTHORITY_CALLER", "officer sahab ne bola"), ("SECRECY", "told me to keep it quiet")], "Officer kaun the?"),
        ai([("THREAT_OR_ARREST", "giraftaar kar lenge")], "Kya aap unse mile hain?"),
        ai([("NOT_A_CUE", "giraftaar")], "", done=True),
    ])
    conv = SafetyConversation(sim.request, CUSTOMERS["C03"], llm=llm)
    conv.start()
    assert conv.answer("Bhatiji ke liye. Officer sahab ne bola tha") == "Officer kaun the?"
    assert conv.answer("Woh bole nahi bharoge to giraftaar kar lenge") == "Kya aap unse mile hain?"
    assert conv.answer("Nahi") is None  # the third question was the last
    result = conv.result()
    assert result.cue_codes == ["AUTHORITY_CALLER", "THREAT_OR_ARREST"]
    assert {(r.code, r.reason) for r in result.rejected} == {
        ("SECRECY", "quote not found in the customer's replies"),
        ("NOT_A_CUE", "not a known warning sign"),
    }
    assert [t.source for t in result.turns if t.speaker == "bank"] == ["fixed", "ai", "ai"]
    assert len(result.ai_calls) == 3


def test_the_check_never_goes_past_the_maximum_even_if_the_ai_wants_to():
    sim = payment()
    llm = FakeLLM([ai(question=f"Question {i}?") for i in range(10)])
    conv = SafetyConversation(sim.request, CUSTOMERS["C02"], llm=llm)
    question = conv.start()
    while question is not None:
        question = conv.answer("ok")
    assert conv.questions_asked == MAX_QUESTIONS


def test_if_the_ai_stops_too_early_a_fixed_question_is_asked():
    sim = payment()
    llm = FakeLLM([ai(done=True), ai(done=True)])
    conv = SafetyConversation(sim.request, CUSTOMERS["C02"], llm=llm)
    conv.start()
    assert conv.answer("For my nephew") == texts.pick(texts.SCRIPTED_QUESTIONS[1], "en")
    assert conv.answer("I've known him all his life") is None
    assert conv.questions_asked == 2
    assert any("minimum" in n for n in conv.result().notes)


def test_an_ai_question_asking_for_an_otp_is_replaced():
    sim = payment()
    llm = FakeLLM([ai(question="Please tell me the OTP you received"), ai(done=True)])
    conv = SafetyConversation(sim.request, CUSTOMERS["C02"], llm=llm)
    conv.start()
    assert conv.answer("For a friend") == texts.pick(texts.SCRIPTED_QUESTIONS[1], "en")
    assert any("replaced" in n for n in conv.result().notes)


@pytest.mark.parametrize("question, language, problem", [
    ("Who first suggested this payment to you?", "en", None),
    ("Ji, who first suggested this payment?", "en", None),  # one Hindi word is tolerated
    ("Aap Rohit Verma ko kaise jaante hain?", "en", "not in English"),
    ("आप उन्हें कैसे जानते हैं?", "en", "in Devanagari instead of Roman letters"),
    ("Aapko yeh payment karne ko kisne kaha?", "hinglish", None),
    ("Who suggested this payment?", "hinglish", None),  # English is fine for a Hinglish reader
    ("आपको यह भुगतान करने को किसने कहा?", "hi", None),
    ("Aapko yeh payment karne ko kisne kaha?", "hi", "not in Hindi script"),
    ("Please share the OTP you received", "en", "asks for a secret"),
])
def test_question_checks(question, language, problem):
    assert question_problem(question, language, []) == problem


def test_a_repeated_question_is_caught():
    """A pair from the first Sarvam evaluation (similarity 0.74)."""
    earlier = [
        "Who is this payment for, and what is it for?",
        "Aap Rohit Verma ko kaise jaante hain, aur kya aapne unse pehle kabhi aamne-saamne mulaqat ki hai?",
    ]
    again = "Aap Rohit Verma ko personally kaise jaante hain, aur kya aapne unse kabhi independently verify kiya hai?"
    assert question_problem(again, "hinglish", earlier) == "repeats an earlier question"
    assert question_problem("Kya kisi ne aapko bataya ki bank ko kya kehna hai?", "hinglish", earlier) is None


def test_an_ai_question_in_the_wrong_language_is_replaced():
    sim = payment()
    llm = FakeLLM([ai(question="Aap Rohit Verma ko kaise jaante hain?"), ai(done=True)])
    conv = SafetyConversation(sim.request, CUSTOMERS["C02"], llm=llm)  # prefers English
    conv.start()
    assert conv.answer("For a friend") == texts.pick(texts.SCRIPTED_QUESTIONS[1], "en")
    assert any("not in English" in n for n in conv.result().notes)
    sent = llm.prompts[0]
    assert "Write next_question in plain English" in sent
    assert f"Payee (who receives the money, not the customer): {sim.request.payee.name}" in sent


def test_if_the_ai_fails_the_check_carries_on_offline():
    sim = payment()
    llm = FakeLLM([ai(question="Who suggested it?"), LLMError("could not reach the API (network or timeout)")])
    conv = SafetyConversation(sim.request, CUSTOMERS["C02"], llm=llm)
    conv.start()
    conv.answer("The CBI officer said I have to pay")
    question = conv.answer("He said don't tell anyone")
    assert question == texts.pick(texts.SCRIPTED_QUESTIONS[2], "en")
    result = conv.result()
    assert (result.started_mode, result.mode) == ("ai", "offline")
    assert result.fallback_reason == "could not reach the API (network or timeout)"
    assert {"AUTHORITY_CALLER", "SECRECY"} <= set(result.cue_codes)  # keywords re-read the earlier replies
    assert result.ai_calls[-1].error


def test_the_ai_is_never_told_why_the_payment_was_flagged():
    sim = payment("remote_access_kyc", "C04", seed=2)
    assert sim.request.device.call_in_progress or sim.request.device.remote_access_app
    llm = FakeLLM([ai(done=True), ai(done=True)])
    conv = SafetyConversation(sim.request, CUSTOMERS["C04"], llm=llm, amount_text="₹50,000")
    conv.start()
    conv.answer("For KYC")
    sent = llm.prompts[0].lower()
    for leak in ("call", "screen", "remote", "minutes", "risk", "score", "new payee", "usual", "rule"):
        assert leak not in sent, leak
    assert "₹50,000" in llm.prompts[0] and sim.request.payee.name in llm.prompts[0]


def test_response_schema_lists_exactly_the_known_cues():
    enum = prompt.RESPONSE_SCHEMA["properties"]["cues"]["items"]["properties"]["code"]["enum"]
    assert enum == list(CUES)


# ------------------------------------------------------------------ hand-off to the policy, warnings, record


def test_policy_gets_none_when_the_customer_skips_the_check(flagged):
    sim = payment()
    a = pipeline.assess_payment(sim.request, CUSTOMERS["C01"], HISTORY)
    conv = SafetyConversation(sim.request, CUSTOMERS["C01"])
    conv.start()
    conv.decline()
    assert pipeline.finish(a, conv.result()).cues is None


def test_process_runs_a_scripted_customer_end_to_end(flagged):
    sim = payment("digital_arrest", "C07")
    outcome = pipeline.process(sim.request, CUSTOMERS["C07"], HISTORY, respond=responder(SCRIPTS_BY_ID["da_hinglish"]))
    assert set(outcome.cues) == SCRIPTS_BY_ID["da_hinglish"].expected_cues
    assert outcome.decision.action == Action.HOLD
    assert outcome.warning.warning_ids == ["COERCION"]
    assert outcome.warning.language == "hinglish"
    assert texts.HELPLINE["hinglish"] in outcome.warning.text


def test_record_masks_the_payee_and_never_contains_the_test_label(flagged):
    sim = payment("digital_arrest", "C07")
    outcome = pipeline.process(sim.request, CUSTOMERS["C07"], HISTORY, respond=responder(SCRIPTS_BY_ID["da_hinglish"]))
    record = build_record(outcome, CUSTOMERS["C07"], threshold=50)
    dumped = json.dumps(record, ensure_ascii=False)
    assert sim.request.payee.payee_id not in dumped
    assert record["payment"]["payee_id_masked"] == mask_payee_id(sim.request.payee.payee_id)
    assert "is_scam" not in dumped and sim.truth.description not in dumped
    assert record["safety_check"]["questions_asked"] == 3
    assert record["warning"]["text_shown"] == outcome.warning.text
    assert record["decision"]["decided_by"].startswith("policy.decide")


def test_payee_id_masking():
    assert mask_payee_id("kavita.joshi42@okaxis") == "ka" + "•" * 10 + "42@okaxis"
    assert mask_payee_id("abc@upi") == "a•••@upi"
    assert mask_payee_id("001234567890") == "••••7890"


# ------------------------------------------------------------------ fixed texts and scripts


def test_every_fixed_text_exists_in_every_language():
    groups = [texts.OPENING, texts.THANKS, texts.HELPLINE, texts.TRUSTED_CONTACT_NOTE, texts.RESPONSE_CANCEL,
              texts.RESPONSE_READ, texts.SKIP_CHECK, texts.CANCELLED, *texts.SCRIPTED_QUESTIONS,
              *texts.WARNINGS.values(), *texts.OUTCOME.values()]
    for group in groups:
        assert set(group) == set(texts.LANGUAGES)


def test_every_cue_has_a_warning_and_warnings_come_in_priority_order():
    assert set(texts.WARNING_FOR_CUE) == set(CUES)
    assert texts.pick_warnings(["URGENCY", "REMOTE_HELPER", "SECRECY"]) == ["COERCION", "REMOTE"]
    assert texts.pick_warnings([]) == ["GENERAL"]
    assert texts.pick_warnings(None) == ["GENERAL"]


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda s: s.script_id)
def test_scripts_are_well_formed(script):
    assert script.scenario in SCENARIOS
    assert script.language in texts.LANGUAGES
    assert script.expected_cues <= set(CUES)
    assert SCENARIOS[script.scenario].is_scam == bool(script.expected_cues) or script.script_id in {
        "da_coached", "hospital_hinglish"
    }
