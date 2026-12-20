"""The data the system passes around.

The bank only ever sees a PaymentRequest. The simulator also attaches a Truth
(was this really a scam?) so we can measure the system, but no bank-side code
is allowed to read it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


@dataclass(frozen=True)
class Payee:
    payee_id: str  # UPI ID or masked account number
    name: str
    category: str  # family, rent, utility, merchant, staff, supplier, individual


@dataclass(frozen=True)
class Customer:
    customer_id: str
    name: str
    age: int
    city: str
    language: str  # preferred language for the safety check: "en", "hi" or "hinglish"
    occupation: str
    balance: float
    account_age_years: float
    usual_hours: tuple[int, int]  # hours of day they normally pay in, e.g. (8, 21)
    trusted_contact: str | None  # registered in advance by the customer, or None
    known_payees: tuple[Payee, ...]


@dataclass(frozen=True)
class PastPayment:
    customer_id: str
    payee_id: str
    amount: float
    timestamp: datetime


@dataclass(frozen=True)
class DeviceContext:
    """Signals the bank's app could read from the phone at payment time.

    No call audio, contacts or messages: only whether these things are happening.
    """

    call_in_progress: bool = False
    call_minutes: int = 0  # how long the current call has been going
    screen_sharing: bool = False
    remote_access_app: bool = False  # e.g. a screen-control app installed recently
    new_device: bool = False  # first payment from this phone


@dataclass(frozen=True)
class PaymentRequest:
    request_id: str
    customer_id: str
    payee: Payee
    amount: float
    timestamp: datetime
    channel: str  # "UPI", "IMPS" or "NEFT"
    remark: str  # free text the customer typed
    device: DeviceContext


@dataclass(frozen=True)
class Truth:
    """Ground truth from the simulator. Used only to score the system."""

    scenario: str
    is_scam: bool
    description: str


@dataclass(frozen=True)
class SimulatedPayment:
    request: PaymentRequest
    truth: Truth


# ---------------------------------------------------------------- risk and decisions


@dataclass(frozen=True)
class Hit:
    """One risk rule that fired, with a reason a person can read."""

    rule_id: str
    score: int
    reason: str


@dataclass
class RiskResult:
    score: int
    flagged: bool
    hits: list[Hit] = field(default_factory=list)


class Action(str, Enum):
    ALLOW = "ALLOW"  # pay now
    HOLD = "HOLD"  # pause the payment for a cooling-off period
    ESCALATE = "ESCALATE"  # hold, and bring in the trusted contact or the bank's fraud desk


@dataclass
class Decision:
    action: Action
    reasons: list[str]
