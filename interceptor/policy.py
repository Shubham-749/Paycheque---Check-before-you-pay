"""Decision policy: what happens to a flagged payment.

Work in progress: decide() below is a placeholder so the app runs end to end.

Inputs:
- risk: the RiskResult from risk.py (score, which rules fired and why)
- cues: the warning-sign codes the safety conversation found (see cues.py), for
  example "THREAT_OR_ARREST" or "SECRECY"; an empty list if it found none; None
  if the customer skipped the check.

Output: one Decision. ALLOW pays now, HOLD pauses the payment for a cooling-off
period, and ESCALATE also brings in the trusted contact or the fraud desk.

The design rule: the AI never decides. This function does, so it must be
deterministic: the same inputs always give the same decision, and every
decision lists its reasons.
"""

from __future__ import annotations

from .models import Action, Decision, RiskResult


def decide(risk: RiskResult, cues: list[str] | None) -> Decision:
    # Placeholder so the app runs end to end; the real policy replaces it.
    if cues is None:
        return Decision(Action.HOLD, ["Flagged by risk rules; the customer skipped the safety check"])
    if cues:
        return Decision(Action.ESCALATE, ["Safety conversation found: " + ", ".join(cues)])
    return Decision(Action.ALLOW, ["Safety conversation found no warning signs"])
