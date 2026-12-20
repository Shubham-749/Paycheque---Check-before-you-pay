import random

import pytest

from interceptor.data import load_customers, load_history
from interceptor.features import compute_features
from interceptor.pipeline import process
from interceptor.simulator import SCENARIOS, follow_up, simulate

CUSTOMERS = load_customers()
HISTORY = load_history()


@pytest.mark.parametrize("scenario", list(SCENARIOS))
@pytest.mark.parametrize("customer_id", list(CUSTOMERS))
def test_every_scenario_works_for_every_customer(scenario, customer_id):
    customer = CUSTOMERS[customer_id]
    sim = simulate(scenario, customer, HISTORY, random.Random(1))
    r = sim.request
    assert r.customer_id == customer_id
    assert 0 < r.amount <= customer.balance
    assert r.channel in {"UPI", "IMPS", "NEFT"}
    assert sim.truth.is_scam == SCENARIOS[scenario].is_scam
    process(r, customer, HISTORY)  # runs end to end without error


def test_same_seed_same_payment():
    customer = CUSTOMERS["C01"]
    a = simulate("digital_arrest", customer, HISTORY, random.Random(7))
    b = simulate("digital_arrest", customer, HISTORY, random.Random(7))
    assert a == b


def test_routine_payment_goes_to_a_known_payee():
    customer = CUSTOMERS["C02"]
    sim = simulate("routine", customer, HISTORY, random.Random(3))
    f = compute_features(sim.request, customer, HISTORY)
    assert not f.payee_is_new
    assert not f.call_in_progress


def test_scam_payee_is_new_and_typical_amount_comes_from_history():
    customer = CUSTOMERS["C07"]
    sim = simulate("digital_arrest", customer, HISTORY, random.Random(3))
    f = compute_features(sim.request, customer, HISTORY)
    assert f.payee_is_new
    assert f.call_in_progress and f.call_minutes >= 60
    assert f.typical_amount > 0
    assert f.amount_vs_typical > 10


def test_follow_up_counts_as_a_recent_payment():
    from interceptor.models import PastPayment

    customer = CUSTOMERS["C04"]
    rng = random.Random(5)
    first = simulate("courier_customs", customer, HISTORY, rng)
    r = first.request
    history = HISTORY + [PastPayment(r.customer_id, r.payee.payee_id, r.amount, r.timestamp)]
    second = follow_up(first, 10, rng)
    f = compute_features(second.request, customer, history)
    assert f.payments_last_hour == 1
    assert not f.payee_is_new
    assert f.call_minutes == r.device.call_minutes + 10
