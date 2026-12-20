"""Warning signs ("cues") the safety conversation listens for.

A cue is something the customer *says*, never something the bank infers from
the amount, the payee or the phone. Every cue must come with the customer's
exact words as evidence; the conversation code throws away any cue whose quote
it can't find in what the customer typed.

These codes are what your policy (policy.py) receives. Change the list if you
like, but keep each description concrete enough that two people would agree
on whether a sentence shows it.
"""

from __future__ import annotations

CUES: dict[str, str] = {
    "AUTHORITY_CALLER": (
        "Someone claiming to be police, CBI, ED, NCB, customs, a court, the RBI, TRAI, "
        "a telecom company or bank staff asked for this payment or is guiding it"
    ),
    "THREAT_OR_ARREST": (
        "The customer was threatened with arrest, a police case, a warrant, jail, "
        "their account being blocked or frozen, or another penalty"
    ),
    "SECRECY": "The customer was told to keep this payment or the situation secret from family, friends or the bank",
    "STAY_ON_CALL": "The customer was told to stay on a call or video call, keep the camera on, or not hang up",
    "SAFE_ACCOUNT": (
        "The money is supposedly for 'verification', will be kept safe, or will be returned "
        "later (a 'safe', 'secure' or 'RBI' account)"
    ),
    "TOLD_WHAT_TO_SAY": "Someone told the customer what to say or how to answer if the bank asks questions",
    "REMOTE_HELPER": (
        "Someone asked the customer to install an app, share their screen or an OTP, "
        "or is operating the phone for them"
    ),
    "FEE_TO_RELEASE": (
        "The payment is a fee, tax, duty or charge to release a parcel, prize, refund, "
        "loan, job or blocked account"
    ),
    "PROMISED_RETURNS": (
        "The payment is an investment or 'task' with guaranteed or unusually high returns, "
        "or is needed before the customer can withdraw earnings"
    ),
    "UNMET_PAYEE": (
        "The customer has never met or independently checked the person or business being "
        "paid, and knows them only from a call, message or online"
    ),
    "URGENCY": "Someone else is pressing the customer to pay immediately or before a deadline",
}


def describe(code: str) -> str:
    return CUES.get(code, code)
