"""Decision policy: what happens to a flagged payment.

Inputs:
- risk: the RiskResult from risk.py (score, which rules fired and why)
- cues: the warning-sign codes the safety conversation found (see cues.py), for
  example "THREAT_OR_ARREST" or "SECRECY"; an empty list if it found none; None
  if the customer skipped the check.

Output: one Decision. ALLOW pays now, HOLD pauses the payment for a cooling-off
period, and ESCALATE also brings in the trusted contact or the fraud desk.

The design rule: the AI never decides. This function does, so it is
deterministic: the same inputs always give the same decision, and every
decision lists its reasons.

The policy, in order (the first that applies wins):
1. Customer skipped the check: HOLD, or ESCALATE if the risk score is high.
   Skipping must never be a way round the check.
2. Any sign that someone is directing the customer (STRONG_SIGNS): ESCALATE.
   Real police, courts and banks never ask for a transfer, a secret or a screen.
3. Two or more other signs (OTHER_SIGNS): ESCALATE. One: HOLD.
4. No signs, but screen control is on: HOLD. Whoever controls the screen can
   read the questions and type the answers.
5. No signs, but a high risk score: HOLD. A fully coached victim answers every
   question the way the scammer told them to; a cooling-off period still helps.
6. Otherwise: ALLOW. A genuine customer loses under a minute.

Urgency on its own never stops a payment: genuine emergencies are urgent too.
"""

from __future__ import annotations

from .models import Action, Decision, RiskResult
from .risk import HIGH_RISK

# Signs that someone else is directing the customer.
STRONG_SIGNS = frozenset({
    "AUTHORITY_CALLER",
    "THREAT_OR_ARREST",
    "SECRECY",
    "STAY_ON_CALL",
    "SAFE_ACCOUNT",
    "TOLD_WHAT_TO_SAY",
    "REMOTE_HELPER",
})
# Signs of a scam that genuine payments also show now and then.
OTHER_SIGNS = frozenset({"FEE_TO_RELEASE", "PROMISED_RETURNS", "UNMET_PAYEE"})
# Noted in the reasons, but never enough to stop a payment.
WEAK_SIGNS = frozenset({"URGENCY"})


def decide(risk: RiskResult, cues: list[str] | None) -> Decision:
    score = f"risk score {risk.score}"

    if cues is None:
        if risk.score >= HIGH_RISK:
            return Decision(Action.ESCALATE, [f"Customer skipped the safety check on a high-risk payment ({score})"])
        return Decision(Action.HOLD, [f"Customer skipped the safety check ({score}); held for a cooling-off period"])

    strong = [c for c in cues if c in STRONG_SIGNS]
    other = [c for c in cues if c in OTHER_SIGNS]
    weak = [c for c in cues if c in WEAK_SIGNS]
    noted = [f"Also noted, not enough on its own: {', '.join(weak)}"] if weak else []

    if strong:
        return Decision(
            Action.ESCALATE,
            [f"Signs that someone is directing the customer: {', '.join(strong + other)}"] + noted,
        )
    if len(other) >= 2:
        return Decision(Action.ESCALATE, [f"Several warning signs: {', '.join(other)}"] + noted)
    if other:
        return Decision(Action.HOLD, [f"One warning sign: {other[0]}; held for a cooling-off period"] + noted)

    if any(h.rule_id == "SCREEN_CONTROL" for h in risk.hits):
        return Decision(
            Action.HOLD,
            ["No warning signs in the conversation, but screen control was on, so the answers may not be the customer's own"]
            + noted,
        )
    if risk.score >= HIGH_RISK:
        return Decision(
            Action.HOLD,
            [f"No warning signs in the conversation, but {score} is high: held for a cooling-off period"] + noted,
        )
    return Decision(Action.ALLOW, [f"No warning signs in the conversation ({score})"] + noted)
