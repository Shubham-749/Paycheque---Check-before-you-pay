"""Load the fake customers and payment history from data/."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .models import Customer, Payee, PastPayment

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_customers(data_dir: Path = DATA_DIR) -> dict[str, Customer]:
    raw = json.loads((data_dir / "customers.json").read_text())
    customers = {}
    for c in raw:
        customers[c["customer_id"]] = Customer(
            customer_id=c["customer_id"],
            name=c["name"],
            age=c["age"],
            city=c["city"],
            language=c["language"],
            occupation=c["occupation"],
            balance=c["balance"],
            account_age_years=c["account_age_years"],
            usual_hours=tuple(c["usual_hours"]),
            trusted_contact=c["trusted_contact"],
            known_payees=tuple(Payee(**p) for p in c["known_payees"]),
        )
    return customers


def load_history(data_dir: Path = DATA_DIR) -> list[PastPayment]:
    raw = json.loads((data_dir / "history.json").read_text())
    return [
        PastPayment(
            customer_id=p["customer_id"],
            payee_id=p["payee_id"],
            amount=p["amount"],
            timestamp=datetime.fromisoformat(p["timestamp"]),
        )
        for p in raw
    ]
