"""One payment through the whole system.

    features -> risk rules -> (if flagged) safety conversation -> policy -> decision (+ warning)

The interface runs the conversation one reply at a time, so it calls
assess_payment(), drives a SafetyConversation itself, then calls finish().
Tests and the evaluation use process(), which does all of it in one go with a
function that plays the customer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import texts
from .conversation import LLM, ConversationResult, SafetyConversation, now_local
from .features import Features, compute_features
from .models import Action, Customer, Decision, PastPayment, PaymentRequest, RiskResult
from .policy import decide
from .record import WarningDelivery
from .risk import assess


@dataclass
class Assessment:
    request: PaymentRequest
    customer: Customer
    features: Features
    risk: RiskResult


@dataclass
class Outcome:
    request: PaymentRequest
    features: Features
    risk: RiskResult
    cues: list[str] | None  # what the policy received; None when no conversation took place
    decision: Decision
    conversation: ConversationResult | None = None
    warning: WarningDelivery | None = None


def assess_payment(request: PaymentRequest, customer: Customer, history: list[PastPayment]) -> Assessment:
    features = compute_features(request, customer, history)
    return Assessment(request, customer, features, assess(features))


def finish(assessment: Assessment, conversation: ConversationResult | None) -> Outcome:
    a = assessment
    if not a.risk.flagged:
        decision = Decision(Action.ALLOW, [f"Risk score {a.risk.score} is below the threshold"])
        return Outcome(a.request, a.features, a.risk, None, decision, conversation)

    answered = conversation is not None and not conversation.declined and any(
        t.speaker == "customer" for t in conversation.turns
    )
    cues = conversation.cue_codes if answered else None
    decision = decide(a.risk, cues)

    warning = None
    if decision.action != Action.ALLOW:
        language = a.customer.language
        ids = texts.pick_warnings(cues)
        body = "\n\n".join(texts.pick(texts.WARNINGS[w], language) for w in ids)
        warning = WarningDelivery(
            warning_ids=ids,
            language=language,
            text=body + "\n\n" + texts.pick(texts.HELPLINE, language),
            shown_at=now_local(),
        )
    return Outcome(a.request, a.features, a.risk, cues, decision, conversation, warning)


def process(
    request: PaymentRequest,
    customer: Customer,
    history: list[PastPayment],
    respond: Callable[[str], str] | None = None,
    llm: LLM | None = None,
) -> Outcome:
    """Run everything. respond(question) -> reply plays the customer; without it, no conversation runs."""
    a = assess_payment(request, customer, history)
    if not a.risk.flagged or respond is None:
        return finish(a, None)

    conv = SafetyConversation(request, customer, llm=llm)
    question = conv.start()
    while question is not None:
        question = conv.answer(respond(question))
    return finish(a, conv.result())
