"""Tests for the risk rules (risk.py) and the decision policy (policy.py)."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from interceptor import policy
from interceptor.cues import CUES
from interceptor.data import load_customers, load_history
from interceptor.features import Features, compute_features
from interceptor.models import Action, Hit, RiskResult
from interceptor.risk import FLAG_THRESHOLD, HIGH_RISK, LARGE_AMOUNT, assess
from interceptor.simulator import simulate

CUSTOMERS = load_customers()
HISTORY = load_history()

# A plain, safe payment; each test changes only what it is about.
BASE = Features(
    amount=2_000, typical_amount=2_000, largest_amount=10_000, amount_vs_typical=1.0, amount_vs_largest=0.2,
    share_of_balance=0.01, payee_is_new=False, payee_category="merchant", hour=12, outside_usual_hours=False,
    payments_last_hour=0, amount_last_24h=0, call_in_progress=False, call_minutes=0, screen_sharing=False,
    remote_access_app=False, new_device=False, customer_age=45, account_age_years=5.0, remark="", channel="UPI",
)


def rule_ids(f: Features) -> set[str]:
    return {h.rule_id for h in assess(f).hits}


# ------------------------------------------------------------------ risk rules


def test_a_plain_payment_scores_nothing():
    assert assess(BASE).score == 0 and not assess(BASE).flagged


def test_screen_control_alone_is_enough_to_flag():
    assert assess(replace(BASE, remote_access_app=True)).flagged
    assert assess(replace(BASE, screen_sharing=True)).flagged


def test_no_ordinary_signal_flags_on_its_own():
    singles = [
        replace(BASE, payee_is_new=True, amount=50_000),
        replace(BASE, call_in_progress=True, call_minutes=90),  # a long call alone is 40
        replace(BASE, amount=50_000, amount_vs_largest=5.0),
        replace(BASE, amount=50_000, share_of_balance=0.9),
        replace(BASE, outside_usual_hours=True, hour=2),
        replace(BASE, new_device=True),
    ]
    for f in singles:
        assert not assess(f).flagged, rule_ids(f)


def test_small_payments_skip_the_money_rules():
    small = replace(BASE, amount=LARGE_AMOUNT - 1, payee_is_new=True, amount_vs_largest=9.0,
                    share_of_balance=0.9, payments_last_hour=3)
    assert rule_ids(small) == set()


def test_long_call_adds_to_on_a_call():
    short = rule_ids(replace(BASE, call_in_progress=True, call_minutes=5))
    long = rule_ids(replace(BASE, call_in_progress=True, call_minutes=45))
    assert short == {"ON_A_CALL"} and long == {"ON_A_CALL", "LONG_CALL"}


def test_digital_arrest_pattern_is_high_risk():
    f = replace(BASE, amount=500_000, payee_is_new=True, call_in_progress=True, call_minutes=180,
                amount_vs_largest=20.0, share_of_balance=0.6)
    r = assess(f)
    assert r.flagged and r.score >= HIGH_RISK


def test_every_hit_has_a_readable_reason():
    f = replace(BASE, amount=500_000, payee_is_new=True, call_in_progress=True, call_minutes=180,
                amount_vs_largest=20.0, share_of_balance=0.6, outside_usual_hours=True, payments_last_hour=1,
                screen_sharing=True, new_device=True)
    hits = assess(f).hits
    assert len(hits) == 9
    assert all(h.reason and h.score > 0 for h in hits)


def test_routine_payments_are_never_flagged():
    rng = random.Random(3)
    for customer in CUSTOMERS.values():
        for _ in range(20):
            sim = simulate("routine", customer, HISTORY, rng)
            assert not assess(compute_features(sim.request, customer, HISTORY)).flagged


def test_threshold_is_between_one_signal_and_high_risk():
    assert 20 < FLAG_THRESHOLD < HIGH_RISK


# ------------------------------------------------------------------ policy


def risk(score: int, *rule_ids: str) -> RiskResult:
    return RiskResult(score, score >= FLAG_THRESHOLD, [Hit(r, 10, r) for r in rule_ids])


def test_every_warning_sign_has_a_place_in_the_policy():
    groups = [policy.STRONG_SIGNS, policy.OTHER_SIGNS, policy.WEAK_SIGNS]
    for code in CUES:
        assert sum(code in g for g in groups) == 1, code
    assert set().union(*groups) == set(CUES)


@pytest.mark.parametrize("score, action", [(60, Action.HOLD), (HIGH_RISK, Action.ESCALATE)])
def test_skipping_the_check_never_lets_the_payment_through(score, action):
    assert policy.decide(risk(score), None).action == action


@pytest.mark.parametrize("code", sorted(policy.STRONG_SIGNS))
def test_any_strong_sign_escalates(code):
    assert policy.decide(risk(55), [code]).action == Action.ESCALATE


def test_other_signs_hold_one_escalate_two():
    assert policy.decide(risk(55), ["UNMET_PAYEE"]).action == Action.HOLD
    assert policy.decide(risk(55), ["UNMET_PAYEE", "PROMISED_RETURNS"]).action == Action.ESCALATE


def test_urgency_alone_does_not_stop_a_payment():
    d = policy.decide(risk(55), ["URGENCY"])
    assert d.action == Action.ALLOW
    assert any("URGENCY" in r for r in d.reasons)


def test_clean_conversation_allows_unless_screen_control_or_high_risk():
    assert policy.decide(risk(55), []).action == Action.ALLOW
    assert policy.decide(risk(60, "SCREEN_CONTROL"), []).action == Action.HOLD
    assert policy.decide(risk(HIGH_RISK), []).action == Action.HOLD  # the coached victim


def test_every_decision_gives_reasons_and_is_repeatable():
    cases = [(risk(55), None), (risk(90), []), (risk(55), ["SECRECY", "URGENCY"]), (risk(55), [])]
    for r, cues in cases:
        first, second = policy.decide(r, cues), policy.decide(r, cues)
        assert first.reasons and first == second
