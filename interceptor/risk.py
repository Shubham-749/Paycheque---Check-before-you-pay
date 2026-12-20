"""Risk rules: decide which payments get a safety check.

Each rule is a small function that reads the Features of one payment and either
returns a Hit (rule id, score, readable reason) or None. The scores add up; a
payment whose total reaches FLAG_THRESHOLD gets a safety check before it goes.

How the weights are set:
- FLAG_THRESHOLD is 50, so a payment needs at least two separate signals, or one
  very strong one (someone controlling the screen). No single ordinary signal,
  such as a new payee or a phone call, is enough on its own.
- Rules about money only count from LARGE_AMOUNT (₹10,000) up. RBI's analysis of
  reported cyber fraud found that transfers above ₹10,000 are about 45% of cases
  but 98.5% of the money lost, so small payments stay friction-free.
- Nothing here reads the remark the customer typed: scammers tell victims what
  to type, so it proves nothing either way.
- HIGH_RISK is for policy.py: a score that high holds the payment for a while
  even when the conversation finds nothing, because a fully coached victim can
  answer every question "correctly".

Guidelines kept while writing them:
- Every rule needs a reason a fraud analyst or an ombudsman could read.
- Each flag costs a real customer time, so the genuine scenarios (big purchase,
  new landlord, family emergency) are measured too: scripts/eval_rules.py.
- Only use Features (see features.py). Never the simulator's Truth.
"""

from __future__ import annotations

from typing import Callable

from .features import Features
from .models import Hit, RiskResult

FLAG_THRESHOLD = 50
HIGH_RISK = 80
LARGE_AMOUNT = 10_000
LONG_CALL_MINUTES = 20


def screen_control(f: Features) -> Hit | None:
    """The strongest single signal: someone else may be seeing or driving the phone.

    Genuine customers almost never pay while sharing their screen. Fake "bank
    staff" and "KYC" callers ask for exactly this.
    """
    if f.screen_sharing or f.remote_access_app:
        return Hit("SCREEN_CONTROL", 50, "Screen sharing or a screen-control app is active, so someone else may be watching or operating the phone")
    return None


def new_payee_large(f: Features) -> Hit | None:
    """Scam money almost always goes to someone the victim has never paid before."""
    if f.payee_is_new and f.amount >= LARGE_AMOUNT:
        return Hit("NEW_PAYEE_LARGE", 20, "First payment to this payee, and ₹10,000 or more")
    return None


def on_a_call(f: Features) -> Hit | None:
    """Coached victims pay while the scammer is still on the line. Genuine people do too
    (a seller, a relative), so on its own this is a weak signal."""
    if f.call_in_progress:
        return Hit("ON_A_CALL", 15, f"A phone call is in progress ({f.call_minutes} min so far)")
    return None


def long_call(f: Features) -> Hit | None:
    """Digital-arrest scammers keep victims on video calls for hours so they can't
    check with anyone. Adds to ON_A_CALL, so a long call counts 40 in all."""
    if f.call_in_progress and f.call_minutes >= LONG_CALL_MINUTES:
        return Hit("LONG_CALL", 25, f"The same call has lasted {f.call_minutes} minutes")
    return None


def unusual_amount(f: Features) -> Hit | None:
    """Much bigger than anything this customer has paid in the last 90 days."""
    if f.amount >= LARGE_AMOUNT and f.amount_vs_largest >= 1.5:
        return Hit("UNUSUAL_AMOUNT", 20, f"{f.amount_vs_largest:.1f} times the customer's largest payment in 90 days")
    return None


def drains_balance(f: Features) -> Hit | None:
    """Scammers push victims to move most of their savings, often for 'verification'."""
    if f.amount >= LARGE_AMOUNT and f.share_of_balance >= 0.4:
        return Hit("DRAINS_BALANCE", 20, f"Moves {f.share_of_balance:.0%} of the account balance")
    return None


def odd_hours(f: Features) -> Hit | None:
    if f.outside_usual_hours:
        return Hit("ODD_HOURS", 10, f"Made at {f.hour}:00, outside this customer's usual hours")
    return None


def repeat_transfer(f: Features) -> Hit | None:
    """Scammers come back for a second and third transfer soon after the first."""
    if f.amount >= LARGE_AMOUNT and f.payments_last_hour >= 1:
        return Hit("REPEAT_TRANSFER", 15, "Another large payment within an hour of the previous one")
    return None


def new_device(f: Features) -> Hit | None:
    """A first payment from a new phone can mean someone else has the account."""
    if f.new_device:
        return Hit("NEW_DEVICE", 15, "First payment from this phone")
    return None


RULES: list[Callable[[Features], Hit | None]] = [
    screen_control,
    new_payee_large,
    on_a_call,
    long_call,
    unusual_amount,
    drains_balance,
    odd_hours,
    repeat_transfer,
    new_device,
]


def assess(f: Features) -> RiskResult:
    hits = [hit for rule in RULES if (hit := rule(f)) is not None]
    score = sum(h.score for h in hits)
    return RiskResult(score=score, flagged=score >= FLAG_THRESHOLD, hits=hits)
