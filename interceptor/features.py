"""Turn one payment request plus the customer's history into plain facts.

This is the only place that looks at history. The risk rules read these
Features and nothing else, so every rule is easy to test and explain.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import timedelta

from .models import Customer, PastPayment, PaymentRequest


@dataclass(frozen=True)
class Features:
    amount: float
    typical_amount: float  # median of the customer's payments in the last 90 days
    largest_amount: float  # largest payment in the last 90 days
    amount_vs_typical: float  # amount / typical_amount
    amount_vs_largest: float  # amount / largest_amount
    share_of_balance: float  # amount / current balance
    payee_is_new: bool  # never paid this payee before
    payee_category: str
    hour: int
    outside_usual_hours: bool
    payments_last_hour: int  # this customer's payments in the hour before this one
    amount_last_24h: float  # what this customer paid in the 24 hours before this one
    call_in_progress: bool
    call_minutes: int
    screen_sharing: bool
    remote_access_app: bool
    new_device: bool
    customer_age: int
    account_age_years: float
    remark: str
    channel: str


def compute_features(request: PaymentRequest, customer: Customer, history: list[PastPayment]) -> Features:
    past = [p for p in history if p.customer_id == customer.customer_id and p.timestamp < request.timestamp]
    amounts = [p.amount for p in past]
    typical = statistics.median(amounts) if amounts else 0.0
    largest = max(amounts) if amounts else 0.0

    hour = request.timestamp.hour
    first, last = customer.usual_hours
    one_hour_ago = request.timestamp - timedelta(hours=1)
    one_day_ago = request.timestamp - timedelta(hours=24)

    return Features(
        amount=request.amount,
        typical_amount=typical,
        largest_amount=largest,
        amount_vs_typical=request.amount / max(typical, 1.0),
        amount_vs_largest=request.amount / max(largest, 1.0),
        share_of_balance=request.amount / max(customer.balance, 1.0),
        payee_is_new=request.payee.payee_id not in {p.payee_id for p in past},
        payee_category=request.payee.category,
        hour=hour,
        outside_usual_hours=hour < first or hour >= last,
        payments_last_hour=sum(1 for p in past if p.timestamp >= one_hour_ago),
        amount_last_24h=sum(p.amount for p in past if p.timestamp >= one_day_ago),
        call_in_progress=request.device.call_in_progress,
        call_minutes=request.device.call_minutes,
        screen_sharing=request.device.screen_sharing,
        remote_access_app=request.device.remote_access_app,
        new_device=request.device.new_device,
        customer_age=customer.age,
        account_age_years=customer.account_age_years,
        remark=request.remark,
        channel=request.channel,
    )
