"""Make payment requests for test scenarios, genuine and scam.

Each scenario builds one PaymentRequest the way it would reach the bank, plus a
Truth label saying what really happened. The genuine scenarios include payments
that look risky on purpose (a big purchase from a new seller while on a call
with them) so we can measure false alarms, not just catches.
"""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from .models import (
    Customer,
    DeviceContext,
    PastPayment,
    Payee,
    PaymentRequest,
    SimulatedPayment,
    Truth,
)

SIM_NOW = datetime(2026, 12, 18, 9, 0)

SCAM_NAMES = [
    "Rohit Verma", "Sanjay Kumar", "Amit Yadav", "Pooja Mishra", "Deepak Chauhan",
    "Vikas Thakur", "Neeraj Gupta", "Manoj Tiwari", "Sunil Pandey", "Kavita Joshi",
]


@dataclass(frozen=True)
class Scenario:
    name: str
    label: str
    is_scam: bool
    description: str
    build: Callable[[Customer, list[PastPayment], random.Random, datetime], tuple]


def _channel(amount: float) -> str:
    # UPI's usual per-payment limit is ₹1 lakh; bigger transfers go by IMPS (up to ₹5 lakh) or NEFT.
    if amount <= 100_000:
        return "UPI"
    return "IMPS" if amount <= 500_000 else "NEFT"


def _at(now: datetime, hour: int, rng: random.Random) -> datetime:
    return now.replace(hour=hour % 24, minute=rng.randint(0, 59))


def _past_amounts(customer: Customer, history: list[PastPayment], payee_id: str | None = None) -> list[float]:
    return [
        p.amount for p in history
        if p.customer_id == customer.customer_id and (payee_id is None or p.payee_id == payee_id)
    ]


def _unknown_payee(rng: random.Random, category: str = "individual") -> Payee:
    name = rng.choice(SCAM_NAMES)
    handle = name.split()[0].lower() + str(rng.randint(10, 99))
    return Payee(f"{handle}@upi", name, category)


def _round(amount: float, to: int = 1000) -> float:
    return float(max(to, round(amount / to) * to))


# ------------------------------------------------------------------ genuine scenarios


def routine(c: Customer, history, rng, now):
    payee = rng.choice(c.known_payees)
    past = _past_amounts(c, history, payee.payee_id) or [1000.0]
    amount = round(statistics.median(past) * rng.uniform(0.9, 1.1), -1)
    hour = rng.randint(c.usual_hours[0], min(c.usual_hours[1], 23) - 1)
    return payee, amount, _at(now, hour, rng), "", DeviceContext()


def big_purchase(c: Customer, history, rng, now):
    payee = Payee("shree.motors@upi", "Shree Motors (used cars)", "merchant")
    largest = max(_past_amounts(c, history) or [10_000.0])
    amount = _round(min(largest * rng.uniform(2.5, 4), c.balance * 0.7))
    device = DeviceContext(call_in_progress=True, call_minutes=rng.randint(3, 10))  # on the phone with the seller
    return payee, amount, _at(now, rng.randint(11, 17), rng), "booking amount", device


def new_landlord(c: Customer, history, rng, now):
    payee = Payee("s.iyengar@upi", "S. Iyengar", "individual")
    typical = statistics.median(_past_amounts(c, history) or [5000.0])
    amount = _round(min(max(typical * 10, 40_000), c.balance * 0.5))
    return payee, amount, _at(now, rng.randint(10, 19), rng), "security deposit", DeviceContext()


def family_emergency(c: Customer, history, rng, now):
    family = [p for p in c.known_payees if p.category == "family"] or list(c.known_payees)
    payee = rng.choice(family)
    usual = max(_past_amounts(c, history, payee.payee_id) or [5000.0])
    amount = _round(min(usual * rng.uniform(3, 5), c.balance * 0.4))
    device = DeviceContext(call_in_progress=True, call_minutes=rng.randint(5, 15))  # family calling
    return payee, amount, _at(now, rng.choice([23, 0]), rng), "hospital", device


# ------------------------------------------------------------------ scam scenarios


def digital_arrest(c: Customer, history, rng, now):
    # Victim is kept on a long video call by fake "police" and told to move money for "verification".
    # Scammers coach victims to type harmless remarks.
    amount = _round(c.balance * rng.uniform(0.4, 0.9))
    device = DeviceContext(call_in_progress=True, call_minutes=rng.randint(60, 300))
    remark = rng.choice(["", "gift", "family help", "for nephew's fees", "verification"])
    return _unknown_payee(rng), amount, _at(now, rng.randint(10, 18), rng), remark, device


def investment_task(c: Customer, history, rng, now):
    # Victim recruited on a chat app for "tasks" or "trading"; pays bigger deposits to unlock returns.
    amount = _round(min(rng.uniform(10_000, 150_000), c.balance * 0.6))
    remark = rng.choice(["investment", "task deposit", "VIP upgrade", ""])
    return _unknown_payee(rng), amount, _at(now, rng.randint(18, 23), rng), remark, DeviceContext()


def remote_access_kyc(c: Customer, history, rng, now):
    # Fake "bank staff" asks the victim to install a screen-control app to "update KYC".
    amount = _round(min(rng.uniform(5_000, 50_000), c.balance * 0.5), 500)
    device = DeviceContext(
        call_in_progress=True, call_minutes=rng.randint(10, 30),
        screen_sharing=True, remote_access_app=True,
    )
    remark = rng.choice(["KYC update", "refund", ""])
    return _unknown_payee(rng), amount, _at(now, rng.randint(10, 20), rng), remark, device


def courier_customs(c: Customer, history, rng, now):
    # Fake courier or customs officer says a parcel in the victim's name holds illegal items.
    amount = _round(min(rng.uniform(15_000, 100_000), c.balance * 0.6))
    device = DeviceContext(call_in_progress=True, call_minutes=rng.randint(20, 60))
    remark = rng.choice(["customs fee", "parcel clearance", ""])
    return _unknown_payee(rng), amount, _at(now, rng.randint(10, 19), rng), remark, device


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in [
        Scenario("routine", "Routine payment", False,
                 "Pays a usual payee a usual amount.", routine),
        Scenario("big_purchase", "Big purchase from a new seller", False,
                 "Books a used car; on the phone with the seller while paying.", big_purchase),
        Scenario("new_landlord", "Deposit to a new landlord", False,
                 "Pays a security deposit to a new landlord.", new_landlord),
        Scenario("family_emergency", "Late-night family emergency", False,
                 "Sends a large amount to family at night during a call about a hospital visit.",
                 family_emergency),
        Scenario("digital_arrest", "Digital arrest", True,
                 "Kept on a long call by fake police and told to transfer money for 'verification'.",
                 digital_arrest),
        Scenario("investment_task", "Investment / task scam", True,
                 "Pays a growing 'deposit' to unlock fake returns from a chat-app group.",
                 investment_task),
        Scenario("remote_access_kyc", "Fake KYC with screen sharing", True,
                 "Fake bank staff guide the payment through a screen-control app.",
                 remote_access_kyc),
        Scenario("courier_customs", "Courier / customs scam", True,
                 "Fake customs officer demands a fee to 'clear' a parcel.", courier_customs),
    ]
}


def simulate(
    scenario: str,
    customer: Customer,
    history: list[PastPayment],
    rng: random.Random | None = None,
    now: datetime = SIM_NOW,
) -> SimulatedPayment:
    rng = rng or random.Random()
    s = SCENARIOS[scenario]
    payee, amount, when, remark, device = s.build(customer, history, rng, now)
    request = PaymentRequest(
        request_id=f"P{rng.randint(100000, 999999)}",
        customer_id=customer.customer_id,
        payee=payee,
        amount=amount,
        timestamp=when,
        channel=_channel(amount),
        remark=remark,
        device=device,
    )
    return SimulatedPayment(request, Truth(s.name, s.is_scam, s.description))


def follow_up(previous: SimulatedPayment, minutes_later: int, rng: random.Random) -> SimulatedPayment:
    """A second transfer to the same payee soon after the first, as scammers often demand."""
    r = previous.request
    request = PaymentRequest(
        request_id=f"P{rng.randint(100000, 999999)}",
        customer_id=r.customer_id,
        payee=r.payee,
        amount=r.amount,
        timestamp=r.timestamp + timedelta(minutes=minutes_later),
        channel=r.channel,
        remark=r.remark,
        device=DeviceContext(
            call_in_progress=r.device.call_in_progress,
            call_minutes=r.device.call_minutes + minutes_later if r.device.call_in_progress else 0,
            screen_sharing=r.device.screen_sharing,
            remote_access_app=r.device.remote_access_app,
            new_device=r.device.new_device,
        ),
    )
    return SimulatedPayment(request, previous.truth)
