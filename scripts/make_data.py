"""Generate the fake customers and their last 90 days of payments.

Everything here is made up. Run it again to rebuild data/ (same seed, same data):

    .venv/bin/python scripts/make_data.py
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 2026
SIM_NOW = datetime(2026, 12, 18, 9, 0)  # the simulation's "today"; history is the 90 days before
DAYS = 90
OUT = Path(__file__).resolve().parent.parent / "data"

# How often each payee is paid:
#   ("monthly", day)       once a month on that day
#   ("weekly", weekday)    once a week (0 = Monday)
#   ("per_week", n)        about n times a week on random days
#   ("per_90_days", n)     about n times in the 90 days
CUSTOMERS = [
    {
        "customer_id": "C01", "name": "Kamla Devi Sharma", "age": 68, "city": "Jaipur",
        "language": "hi", "occupation": "Retired school teacher", "balance": 850000,
        "account_age_years": 31, "usual_hours": [8, 20], "trusted_contact": "Son (Vikram)",
        "payees": [
            ("vikram.s@upi", "Vikram Sharma", "family", ("per_90_days", 2), 2000, 10000),
            ("jvvnl.bill@upi", "Electricity Board", "utility", ("monthly", 10), 900, 1800),
            ("gupta.kirana@upi", "Gupta Kirana Store", "merchant", ("per_week", 2), 150, 1200),
            ("shree.pharmacy@upi", "Shree Pharmacy", "merchant", ("per_week", 1), 200, 900),
            ("mandir.trust@upi", "Temple Trust", "merchant", ("monthly", 1), 501, 1100),
        ],
    },
    {
        "customer_id": "C02", "name": "Arjun Menon", "age": 26, "city": "Bengaluru",
        "language": "en", "occupation": "Software engineer", "balance": 220000,
        "account_age_years": 4, "usual_hours": [9, 23], "trusted_contact": None,
        "payees": [
            ("landlord.reddy@upi", "K. Reddy", "rent", ("monthly", 3), 28000, 28000),
            ("rahul.flat@upi", "Rahul (flatmate)", "individual", ("per_week", 1), 300, 2500),
            ("foodapp.pay@upi", "Food delivery app", "merchant", ("per_week", 4), 180, 900),
            ("fitzone.gym@upi", "FitZone Gym", "merchant", ("monthly", 5), 2500, 2500),
            ("menon.amma@upi", "Lakshmi Menon", "family", ("monthly", 1), 10000, 15000),
        ],
    },
    {
        "customer_id": "C03", "name": "Rajesh Patel", "age": 45, "city": "Indore",
        "language": "hinglish", "occupation": "Shop owner (hardware)", "balance": 400000,
        "account_age_years": 18, "usual_hours": [7, 22], "trusted_contact": "Wife (Hetal)",
        "payees": [
            ("mahavir.traders@upi", "Mahavir Traders", "supplier", ("weekly", 1), 15000, 45000),
            ("om.steel@upi", "Om Steel Suppliers", "supplier", ("per_90_days", 5), 20000, 60000),
            ("mpez.bill@upi", "Electricity Board", "utility", ("monthly", 12), 3500, 6000),
            ("staff.ramu@upi", "Ramu (staff)", "staff", ("monthly", 1), 14000, 14000),
            ("dps.school@upi", "School fees", "merchant", ("per_90_days", 1), 32000, 32000),
        ],
    },
    {
        "customer_id": "C04", "name": "Sunita Rao", "age": 52, "city": "Hyderabad",
        "language": "en", "occupation": "Homemaker", "balance": 150000,
        "account_age_years": 22, "usual_hours": [9, 21], "trusted_contact": "Husband (Prakash)",
        "payees": [
            ("ratnadeep.store@upi", "Supermarket", "merchant", ("per_week", 2), 400, 3000),
            ("ananya.rao@upi", "Ananya Rao", "family", ("per_90_days", 3), 3000, 8000),
            ("lakshmi.help@upi", "Lakshmi (house help)", "staff", ("monthly", 2), 6000, 6000),
            ("fibernet.bill@upi", "Internet provider", "utility", ("monthly", 15), 799, 799),
        ],
    },
    {
        "customer_id": "C05", "name": "Priya Singh", "age": 20, "city": "Delhi",
        "language": "hinglish", "occupation": "College student", "balance": 18000,
        "account_age_years": 2, "usual_hours": [9, 24], "trusted_contact": "Father (Ajay)",
        "payees": [
            ("canteen.du@upi", "College canteen", "merchant", ("per_week", 4), 40, 250),
            ("neha.friend@upi", "Neha (friend)", "individual", ("per_week", 1), 100, 800),
            ("recharge.app@upi", "Mobile recharge", "merchant", ("monthly", 20), 299, 299),
            ("bookhub@upi", "Book Hub", "merchant", ("per_90_days", 2), 300, 1500),
        ],
    },
    {
        "customer_id": "C06", "name": "Dr. Farhan Qureshi", "age": 39, "city": "Lucknow",
        "language": "en", "occupation": "Doctor", "balance": 600000,
        "account_age_years": 12, "usual_hours": [7, 23], "trusted_contact": None,
        "payees": [
            ("clinic.rent@upi", "Clinic landlord", "rent", ("monthly", 5), 45000, 45000),
            ("nurse.salma@upi", "Salma (nurse)", "staff", ("monthly", 1), 22000, 22000),
            ("medsupply@upi", "MedSupply Distributors", "supplier", ("per_week", 1), 4000, 18000),
            ("abbu.ammi@upi", "Qureshi (parents)", "family", ("monthly", 7), 20000, 20000),
        ],
    },
    {
        "customer_id": "C07", "name": "Col. (Retd.) Harbhajan Gill", "age": 72, "city": "Chandigarh",
        "language": "hinglish", "occupation": "Retired army officer", "balance": 2200000,
        "account_age_years": 40, "usual_hours": [7, 20], "trusted_contact": "Daughter (Simran)",
        "payees": [
            ("gurpreet.gill@upi", "Gurpreet Gill (grandson)", "family", ("per_90_days", 2), 5000, 20000),
            ("officers.club@upi", "Officers' Club", "merchant", ("monthly", 3), 2500, 4000),
            ("cesc.bill@upi", "Electricity Board", "utility", ("monthly", 8), 1500, 3200),
            ("caretaker.raju@upi", "Raju (caretaker)", "staff", ("monthly", 1), 12000, 12000),
        ],
    },
    {
        "customer_id": "C08", "name": "Meera Iyer", "age": 34, "city": "Chennai",
        "language": "en", "occupation": "Marketing manager", "balance": 300000,
        "account_age_years": 9, "usual_hours": [8, 23], "trusted_contact": "Husband (Karthik)",
        "payees": [
            ("adyar.flats@upi", "Adyar Flats (rent)", "rent", ("monthly", 2), 32000, 32000),
            ("nanny.selvi@upi", "Selvi (nanny)", "staff", ("monthly", 1), 15000, 15000),
            ("shopkart@upi", "Online shopping", "merchant", ("per_week", 2), 300, 6000),
            ("tneb.bill@upi", "Electricity Board", "utility", ("monthly", 9), 1200, 2600),
        ],
    },
]


def payment_days(pattern: tuple, rng: random.Random) -> list[datetime]:
    """The days in the 90-day window on which a payee with this pattern gets paid."""
    start = SIM_NOW - timedelta(days=DAYS)
    days = [start + timedelta(days=i) for i in range(DAYS)]
    kind, value = pattern
    if kind == "monthly":
        return [d for d in days if d.day == value]
    if kind == "weekly":
        return [d for d in days if d.weekday() == value]
    if kind == "per_week":
        return [d for d in days if rng.random() < value / 7]
    if kind == "per_90_days":
        return sorted(rng.sample(days, value))
    raise ValueError(f"unknown pattern {pattern}")


def make_history(customer: dict, rng: random.Random) -> list[dict]:
    first, last = customer["usual_hours"]
    history = []
    for payee_id, _, _, pattern, low, high in customer["payees"]:
        for day in payment_days(pattern, rng):
            when = day.replace(hour=rng.randint(first, min(last, 23) - 1), minute=rng.randint(0, 59))
            amount = low if low == high else round(rng.uniform(low, high), -1)
            history.append({
                "customer_id": customer["customer_id"],
                "payee_id": payee_id,
                "amount": amount,
                "timestamp": when.isoformat(timespec="minutes"),
            })
    return sorted(history, key=lambda p: p["timestamp"])


def main() -> None:
    rng = random.Random(SEED)
    customers, history = [], []
    for c in CUSTOMERS:
        payees = [{"payee_id": p[0], "name": p[1], "category": p[2]} for p in c["payees"]]
        customers.append({k: v for k, v in c.items() if k != "payees"} | {"known_payees": payees})
        history.extend(make_history(c, rng))

    OUT.mkdir(exist_ok=True)
    (OUT / "customers.json").write_text(json.dumps(customers, indent=2, ensure_ascii=False) + "\n")
    (OUT / "history.json").write_text(json.dumps(history, indent=1) + "\n")
    print(f"{len(customers)} customers, {len(history)} past payments -> {OUT}")


if __name__ == "__main__":
    main()
