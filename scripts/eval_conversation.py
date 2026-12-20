"""Score the safety conversation's cue-finding on the scripted customers.

    .venv/bin/python scripts/eval_conversation.py            # keywords only (free, offline)
    .venv/bin/python scripts/eval_conversation.py --ai       # also the AI: Sarvam if its key is set, else Claude
    .venv/bin/python scripts/eval_conversation.py --ai claude   # or name one: sarvam / claude

For each script in interceptor/customer_scripts.py it runs a conversation and
compares the cues found with the hand-marked ones. It prints precision (how
many cues found were right) and recall (how many real cues were found), and
writes every conversation to eval_results.json.

Caveat to state honestly: the same person wrote the scripts and the keyword
list, which flatters the keywords. Live role-play with real people is the
fairer test.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interceptor.conversation import SafetyConversation  # noqa: E402
from interceptor.customer_scripts import SCRIPTS  # noqa: E402
from interceptor.data import load_customers, load_history  # noqa: E402
from interceptor.llm import available_provider, describe, load_secrets_file, make_client  # noqa: E402
from interceptor.simulator import simulate  # noqa: E402

# A customer whose preferred language matches each script.
CUSTOMER_FOR_LANGUAGE = {"hi": "C01", "en": "C02", "hinglish": "C07"}


def run(script, llm):
    customers, history = load_customers(), load_history()
    customer = customers[CUSTOMER_FOR_LANGUAGE[script.language]]
    sim = simulate(script.scenario, customer, history, random.Random(7))
    conv = SafetyConversation(sim.request, customer, llm=llm)
    question = conv.start()
    replies = iter(script.replies)
    while question is not None:
        question = conv.answer(next(replies, "No, nothing else."))
    return conv.result()


def score(rows):
    tp = sum(len(r["found"] & r["expected"]) for r in rows)
    fp = sum(len(r["found"] - r["expected"]) for r in rows)
    fn = sum(len(r["expected"] - r["found"]) for r in rows)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return precision, recall, tp, fp, fn


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ai", nargs="?", const="auto", choices=["auto", "sarvam", "claude"],
        help="also run the AI (calls the API; costs a little)",
    )
    args = parser.parse_args()

    engines = {"keywords": None}
    if args.ai:
        load_secrets_file(Path(__file__).resolve().parents[1] / ".streamlit" / "secrets.toml")
        if args.ai != "auto":
            os.environ["INTERCEPTOR_PROVIDER"] = args.ai
        provider = available_provider()
        if provider is None:
            sys.exit("No AI set up: set SARVAM_API_KEY, or for Claude run `ant auth login` or set ANTHROPIC_API_KEY.")
        engines[f"AI ({describe(provider)})"] = make_client(provider)

    out = []
    for name, llm in engines.items():
        rows = []
        for script in SCRIPTS:
            result = run(script, llm)
            found = set(result.cue_codes)
            rows.append({"script": script.script_id, "found": found, "expected": set(script.expected_cues)})
            out.append({
                "engine": name,
                "script": script.script_id,
                "label": script.label,
                "expected": sorted(script.expected_cues),
                "found": sorted(found),
                "ended_mode": result.mode,
                "fallback_reason": result.fallback_reason,
                "transcript": [(t.speaker, t.text) for t in result.turns],
                "cues": [(c.code, c.evidence) for c in result.cues],
                "rejected": [(x.code, x.evidence, x.reason) for x in result.rejected],
                "notes": result.notes,
                "latency_ms": [c.latency_ms for c in result.ai_calls if not c.error],
                "tokens": [
                    sum(c.input_tokens for c in result.ai_calls),
                    sum(c.output_tokens for c in result.ai_calls),
                ],
            })
        precision, recall, tp, fp, fn = score(rows)
        print(f"\n{name}: precision {precision:.2f}, recall {recall:.2f} (right {tp}, wrong {fp}, missed {fn})")
        for r in rows:
            if r["found"] != r["expected"]:
                extra, missed = sorted(r["found"] - r["expected"]), sorted(r["expected"] - r["found"])
                print(f"  {r['script']:18} wrong={extra} missed={missed}")
        if llm is not None:
            latencies = [ms for row in out if row["engine"] == name for ms in row["latency_ms"]]
            if latencies:
                print(f"  AI calls: {len(latencies)}, average {sum(latencies) / len(latencies) / 1000:.1f}s")
            tokens_in = sum(row["tokens"][0] for row in out if row["engine"] == name)
            tokens_out = sum(row["tokens"][1] for row in out if row["engine"] == name)
            print(f"  Tokens: {tokens_in:,} in, {tokens_out:,} out")
            replaced = [
                note.split("(", 1)[1].split(")", 1)[0]
                for row in out if row["engine"] == name
                for note in row["notes"] if note.startswith("AI question replaced")
            ]
            if replaced:
                reasons = ", ".join(f"{r} x{replaced.count(r)}" for r in sorted(set(replaced)))
                print(f"  AI questions replaced by a fixed one: {len(replaced)} ({reasons})")
            fallbacks = [row["script"] for row in out if row["engine"] == name and row["ended_mode"] != "ai"]
            if fallbacks:
                print(f"  Fell back to offline in: {', '.join(fallbacks)} (see eval_results.json for why)")

    path = Path(__file__).resolve().parents[1] / "eval_results.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"\nAll conversations written to {path.name}")


if __name__ == "__main__":
    main()
