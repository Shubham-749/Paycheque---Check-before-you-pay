# Pay-Cheque: a check before you pay

> Work in progress: setup steps and file layout for now; the full write-up comes with the submission.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/make_data.py   # rebuilds data/ (same every time)
.venv/bin/python -m pytest              # tests
.venv/bin/streamlit run app.py          # interface at http://localhost:8501
```

## Layout

| Path | What it is |
|---|---|
| `scripts/make_data.py` | Makes 8 fake customers and their last 90 days of payments |
| `interceptor/models.py` | The data types |
| `interceptor/simulator.py` | Builds test payments: 4 genuine scenarios, 4 scam scenarios |
| `interceptor/features.py` | Turns a payment plus history into plain facts for the rules |
| `interceptor/risk.py` | Risk rules: which payments get a safety check |
| `interceptor/policy.py` | Decision policy: allow, hold or escalate (fixed rules, not the AI) |
| `interceptor/pipeline.py` | Runs one payment through the system |
| `interceptor/cues.py` | The warning signs the safety conversation listens for |
| `interceptor/prompt.py` | What the AI is told, and the JSON shape it must reply in |
| `interceptor/llm.py` | The only file that calls an AI service: Sarvam (default when its key is set) or Claude |
| `interceptor/conversation.py` | The safety conversation: questions, quote check, offline fallback |
| `interceptor/keywords.py` | Keyword matching: offline fallback and baseline |
| `interceptor/texts.py` | Fixed customer-facing text: questions, warnings, outcomes (en/hi/Hinglish) |
| `interceptor/record.py` | The due-diligence record for each flagged payment |
| `interceptor/customer_scripts.py` | Scripted customer replies for tests, evaluation and demos |
| `scripts/eval_conversation.py` | Scores cue-finding: keywords vs AI |
| `scripts/eval_rules.py` | Flag rates and final outcomes per scenario, genuine and scam |
| `app.py` | Streamlit interface |
