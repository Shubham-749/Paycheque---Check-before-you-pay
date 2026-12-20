"""Measure the risk rules and the decision policy on simulated payments.

    .venv/bin/python scripts/eval_rules.py            # 300 payments per scenario
    .venv/bin/python scripts/eval_rules.py -n 1000    # more payments, steadier numbers

For each scenario it simulates payments for random customers and reports:
- how often the rules flag it (each flag costs a genuine customer under a minute);
- what finally happens once the flagged ones go through the safety conversation.
  The customer replies come from the scripted customers for that scenario, and
  the conversation runs offline (fixed questions + keywords), so this is free and
  repeatable. With the AI the conversation part would differ.

What counts as good: scams end in HOLD or ESCALATE, genuine payments end in ALLOW.
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interceptor.customer_scripts import responder, scripts_for  # noqa: E402
from interceptor.data import load_customers, load_history  # noqa: E402
from interceptor.models import Action  # noqa: E402
from interceptor.pipeline import process  # noqa: E402
from interceptor.risk import FLAG_THRESHOLD, HIGH_RISK  # noqa: E402
from interceptor.simulator import SCENARIOS, simulate  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=300, help="payments per scenario")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    customers, history = load_customers(), load_history()
    rng = random.Random(args.seed)
    print(f"Flag threshold {FLAG_THRESHOLD}, high risk {HIGH_RISK}, {args.n} payments per scenario\n")
    print(f"{'':6}{'scenario':19}{'flagged':>8}{'score':>7}   {'ALLOW':>6}{'HOLD':>6}{'ESCAL.':>7}   top rules")

    totals = {True: Counter(), False: Counter()}
    for name, scenario in SCENARIOS.items():
        scripts = scripts_for(name)
        outcomes, scores, rules = Counter(), [], Counter()
        flagged = 0
        for _ in range(args.n):
            customer = rng.choice(list(customers.values()))
            sim = simulate(name, customer, history, rng)
            script = rng.choice(scripts)
            outcome = process(sim.request, customer, history, respond=responder(script))
            flagged += outcome.risk.flagged
            scores.append(outcome.risk.score)
            rules.update(h.rule_id for h in outcome.risk.hits)
            outcomes[outcome.decision.action] += 1
        totals[scenario.is_scam].update(outcomes)
        share = {a: outcomes[a] / args.n for a in Action}
        top = ", ".join(r for r, _ in rules.most_common(3))
        print(
            f"{'SCAM' if scenario.is_scam else 'real':6}{name:19}{flagged / args.n:8.0%}"
            f"{statistics.median(scores):7.0f}   {share[Action.ALLOW]:6.0%}{share[Action.HOLD]:6.0%}"
            f"{share[Action.ESCALATE]:7.0%}   {top}"
        )

    scams, genuine = totals[True], totals[False]
    stopped = (scams[Action.HOLD] + scams[Action.ESCALATE]) / sum(scams.values())
    allowed = genuine[Action.ALLOW] / sum(genuine.values())
    print(f"\nScam payments stopped (HOLD or ESCALATE): {stopped:.0%}")
    print(f"Genuine payments that went through:       {allowed:.0%}")
    print("\nScore is the median risk score. Customer replies are scripted, so treat the")
    print("outcome columns as a check of the policy's logic, not a forecast.")


if __name__ == "__main__":
    main()
