"""The due-diligence record: one JSON document per payment the rules flagged.

It answers the questions a bank would face in a dispute or an Ombudsman case:
what the bank saw, what it asked, what the customer said, which warning it
showed and when, how the customer responded, and which rule made the decision.
RBI's directions effective 1 Jan 2027 put the burden of proof on the bank
(para 76K) and ask banks to record when an alert was delivered and the
customer's response (para 76H).

Privacy: the record holds no call audio, contacts or messages, only whether a
call, screen sharing or a remote-access app was active. Payee IDs and long
numbers the customer typed are masked.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime

from .conversation import now_local
from .cues import describe
from .prompt import PROMPT_VERSION

RECORD_VERSION = 1


@dataclass
class WarningDelivery:
    warning_ids: list[str]
    language: str
    text: str  # exactly what the customer was shown
    shown_at: datetime
    response: str | None = None  # "cancelled" or "read"
    responded_at: datetime | None = None


def mask_payee_id(payee_id: str) -> str:
    """'kavita.joshi42@okaxis' -> 'ka••••••••42@okaxis'; '001234567890' -> '••••7890'."""
    if "@" in payee_id:
        local, handle = payee_id.split("@", 1)
        if len(local) <= 4:
            return local[:1] + "•••@" + handle
        return local[:2] + "•" * (len(local) - 4) + local[-2:] + "@" + handle
    digits = re.sub(r"\D", "", payee_id)
    return "••••" + digits[-4:] if len(digits) > 4 else payee_id


def _iso(t: datetime | None) -> str | None:
    return t.isoformat(timespec="seconds") if t else None


def build_record(outcome, customer, *, threshold: int) -> dict:
    """outcome is a pipeline.Outcome. Never reads the simulator's ground truth."""
    r = outcome.request
    conv = outcome.conversation
    warning = outcome.warning

    safety_check = None
    if conv is not None:
        duration = (conv.ended_at - conv.started_at).total_seconds() if conv.turns else 0
        safety_check = {
            "started_mode": conv.started_mode,
            "ended_mode": conv.mode,
            "fallback_reason": conv.fallback_reason,
            "declined_by_customer": conv.declined,
            "models": sorted({c.model for c in conv.ai_calls if not c.error}),
            "prompt_version": PROMPT_VERSION,
            "started_at": _iso(conv.started_at),
            "ended_at": _iso(conv.ended_at),
            "duration_seconds": round(duration, 1),
            "questions_asked": conv.questions_asked,
            "transcript": [
                {"speaker": t.speaker, "text": t.text, "at": _iso(t.at), **({"source": t.source} if t.source else {})}
                for t in conv.turns
            ],
            "cues": [
                {"code": c.code, "meaning": describe(c.code), "evidence": c.evidence, "found_by": c.source}
                for c in conv.cues
            ],
            "rejected_cues": [asdict(x) for x in conv.rejected],
            "ai_calls": [{**asdict(c), "at": _iso(c.at)} for c in conv.ai_calls],
            "notes": conv.notes,
        }

    return {
        "record_version": RECORD_VERSION,
        "created_at": _iso(now_local()),
        "simulated_payment": True,
        "request_id": r.request_id,
        "payment": {
            "time": _iso(r.timestamp),
            "channel": r.channel,
            "amount_inr": r.amount,
            "payee_name": r.payee.name,
            "payee_id_masked": mask_payee_id(r.payee.payee_id),
            "payee_previously_paid": not outcome.features.payee_is_new,
            "remark": r.remark,
        },
        "customer": {
            "customer_id": customer.customer_id,
            "age": customer.age,
            "language": customer.language,
            "trusted_contact_registered": customer.trusted_contact is not None,
        },
        "device_signals": asdict(r.device),
        "risk": {
            "score": outcome.risk.score,
            "threshold": threshold,
            "flagged": outcome.risk.flagged,
            "rules_fired": [asdict(h) for h in outcome.risk.hits],
        },
        "safety_check": safety_check,
        "decision": {
            "action": outcome.decision.action.value,
            "reasons": outcome.decision.reasons,
            "decided_by": "policy.decide: fixed rules, not the AI",
        },
        "warning": None
        if warning is None
        else {
            "warning_ids": warning.warning_ids,
            "language": warning.language,
            "text_shown": warning.text,
            "shown_at": _iso(warning.shown_at),
            "customer_response": warning.response,
            "responded_at": _iso(warning.responded_at),
        },
        "privacy": (
            "No call audio, contacts or messages were read: only whether a call, screen sharing "
            "or a remote-access app was active. Payee ID and long numbers typed by the customer are masked."
        ),
    }
