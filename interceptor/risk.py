"""Risk rules: decide which payments get a safety check.

Work in progress: the rule below is a starting example, not the final set.

Each rule is a small function that reads the Features of one payment and either
returns a Hit (rule id, score, readable reason) or None. The scores add up; a
payment whose total reaches FLAG_THRESHOLD gets a safety check before it goes.

Guidelines:
- Every rule needs a reason a fraud analyst or an ombudsman could read.
- Look at the genuine scenarios too (big purchase, new landlord, family emergency):
  each flag costs a real customer time, so watch how often they get flagged.
- Don't rely on the remark alone: scammers tell victims what to type.
- Only use Features (see features.py). Never the simulator's Truth.
"""

from __future__ import annotations

from typing import Callable

from .features import Features
from .models import Hit, RiskResult

FLAG_THRESHOLD = 50  # placeholder until the final rules are in


def example_call_and_new_payee(f: Features) -> Hit | None:
    """EXAMPLE to show the pattern: keep it, change it or delete it."""
    if f.call_in_progress and f.payee_is_new:
        return Hit("CALL_NEW_PAYEE", 30, "Paying someone new while a phone call is in progress")
    return None


# Your rules go here, then add each one to RULES below.


RULES: list[Callable[[Features], Hit | None]] = [
    example_call_and_new_payee,
]


def assess(f: Features) -> RiskResult:
    hits = [hit for rule in RULES if (hit := rule(f)) is not None]
    score = sum(h.score for h in hits)
    return RiskResult(score=score, flagged=score >= FLAG_THRESHOLD, hits=hits)
