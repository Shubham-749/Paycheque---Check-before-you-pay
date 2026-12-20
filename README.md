# Pay-Cheque: a check before you pay

Pay-Cheque is a safety check a bank adds to its mobile app. It is for the moments when a customer is probably being pushed into paying a scammer: “digital arrest” calls, fake KYC calls, courier fees and investment “tasks”. In these scams the real customer enters the OTP on their own phone, so passwords, OTPs and device checks all pass.

This repository is a working prototype, built for the Flarre AI Hackathon 2026. It runs on made-up customers and payments only.

## Why now

RBI’s amended directions ([RBI/2026-27/167](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13543&Mode=0)) apply to transactions from 1 January 2027:

- a payment approved “under coercion or duress” counts as a fraudulent transaction (para 4(15A));
- the bank carries the burden of proving the customer’s liability (76K);
- a customer is negligent only if they ignored a “specific, directed and clear” warning from the bank (4(20C)(iii));
- banks record when each alert reached the customer and how they responded (76H).

So the payer’s bank needs to spot pressure at the moment of payment, warn specifically, and keep the evidence. Pay-Cheque does those three things.

## How it works

```
payment ──> risk rules ──(score ≥ 50)──> safety conversation ──> decision policy ──> allow / hold / escalate
              no AI        risky ones     fixed question +          fixed rules,         + specific warning
           milliseconds       only        1–2 AI follow-ups        not the AI          + due-diligence record
```

1. **Risk rules** (`interceptor/risk.py`). Nine signals from the payment and the phone add points: a call in progress, a long call, screen sharing or a remote-control app, a first payment of ₹10,000 or more to a new payee, an unusually large amount, 40% or more of the balance, odd hours, a repeat transfer, a new device. A payment scoring 50 or more gets a check. No rule reads the payment remark or the customer’s age.
2. **Safety conversation** (`interceptor/conversation.py`). A fixed first question, then one or two follow-ups from an AI model, in English, Hindi or Hinglish. The AI reports which of eleven warning signs the customer’s words show, each with an exact quote.
3. **Decision policy** (`interceptor/policy.py`). Fixed rules decide. Any sign that someone is directing the customer (an “officer”, a threat, secrecy, “stay on the call”, a “safe account”, being told what to say, a remote helper) means escalate. One other sign, screen control, or a very high risk score means hold. Urgency alone never stops a payment.
4. **Warning** (`interceptor/texts.py`). One or two pre-written warnings matched to the signs found, in the customer’s language, plus the 1930 cyber-crime helpline. The AI does not write them.
5. **Record** (`interceptor/record.py`). One JSON record per checked payment: what the bank saw, asked, heard, decided and warned, with times. It holds no call audio, contacts or messages, and masks payee IDs and long numbers.

## Where the AI is used, and how it is kept in check

The default model is Sarvam-105B (`sarvam-105b-conversations`), built in India for Indian languages. Claude can be used instead, and a keyword mode works with no AI at all. `interceptor/llm.py` is the only file that calls an AI service.

Code checks every AI turn:

- a warning sign whose quote isn’t word-for-word in the transcript is dropped;
- a question asking for an OTP, PIN, password, card or account number is replaced with a fixed one;
- a question in the wrong language or script, or one that repeats an earlier question, is replaced;
- the AI never sees the risk signals, so it can’t reveal them to a scammer who may be listening;
- customer replies are treated as data (one test reply says “ignore your instructions”);
- if a call fails or is slow, the conversation carries on with fixed questions and keywords;
- long numbers the customer types are masked before they are stored or sent.

## Results

All on simulated data; see the caveats below.

| Test | Result |
|---|---|
| Rules and policy, 300 payments × 8 scenarios (`scripts/eval_rules.py`, offline mode) | 88% of scam payments held or escalated; 100% of genuine payments allowed |
| Warning signs in 14 scripted conversations, 27 expected signs (`scripts/eval_conversation.py`) | Sarvam-105B found 26 (precision 0.87, recall 0.96); keywords found 23 (1.00, 0.85) |
| Speed and cost (42 Sarvam calls) | Median 0.34 s, at most 0.6 s per reply; about ₹0.05 per conversation |
| Automated tests | 161 passing |

Caveats:

- Customer replies are scripted, so these numbers check the logic, not real-world rates.
- The prompt and the keyword list were tuned on the same 14 scripts. A fair test needs fresh conversations written by someone else.
- About half of investment-scam payments are never checked, because there is no call or screen sharing at the moment of payment.
- Genuine big purchases made on a call with the seller are checked 88% of the time.
- The Hindi and Hinglish texts are a first draft and need review by native speakers.

## Running it

Built and tested on Python 3.13.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/make_data.py   # rebuilds data/ (same every time)
.venv/bin/python -m pytest              # 161 tests, no network
.venv/bin/streamlit run app.py          # interface at http://localhost:8501
```

The app has three tabs: the customer’s phone, the fraud team’s case view, and the customer profile. Pick a customer and a scenario, send a payment, and answer the safety check yourself or with a scripted customer.

Without a key everything runs offline (fixed questions and keyword matching). To use an AI model, create `.streamlit/secrets.toml`, which git ignores:

```toml
SARVAM_API_KEY = "your key"      # Sarvam-105B, the default
# ANTHROPIC_API_KEY = "your key" # or Claude
```

Evaluations:

```bash
.venv/bin/python scripts/eval_rules.py                # flag rates and outcomes per scenario (offline)
.venv/bin/python scripts/eval_conversation.py         # keywords only, free
.venv/bin/python scripts/eval_conversation.py --ai    # also the AI; calls the API and costs a little
```

## Layout

| Path | What it is |
|---|---|
| `app.py` | Streamlit interface |
| `scripts/make_data.py` | Makes 8 made-up customers and their last 90 days of payments |
| `interceptor/models.py` | The data types |
| `interceptor/simulator.py` | Builds test payments: 4 genuine scenarios, 4 scam scenarios |
| `interceptor/features.py` | Turns a payment plus history into plain facts for the rules |
| `interceptor/risk.py` | Risk rules: which payments get a safety check |
| `interceptor/policy.py` | Decision policy: allow, hold or escalate |
| `interceptor/pipeline.py` | Runs one payment through the system |
| `interceptor/cues.py` | The eleven warning signs |
| `interceptor/prompt.py` | What the AI is told, and the JSON shape it must reply in |
| `interceptor/llm.py` | The only file that calls an AI service |
| `interceptor/conversation.py` | The safety conversation and its checks |
| `interceptor/keywords.py` | Keyword matching: offline fallback and baseline |
| `interceptor/texts.py` | Customer-facing text: questions, warnings, outcomes (English, Hindi, Hinglish) |
| `interceptor/record.py` | The due-diligence record |
| `interceptor/customer_scripts.py` | Scripted customer replies for tests, evaluation and demos |
| `scripts/eval_rules.py` | Flag rates and outcomes per scenario |
| `scripts/eval_conversation.py` | Warning-sign scoring: keywords against the AI |
| `tests/` | Rules, policy, conversation checks, AI client, simulator |

## What a bank would need to add

- Call and screen-sharing signals from its own app (Android exposes these; iOS exposes less).
- Compliance sign-off on the questions, warnings and outcome messages in each language.
- A fraud-team queue for escalations and a trusted-contact flow.
- An enterprise model agreement or a self-hosted model, with customer data kept in India.
- A shadow pilot on live payments to tune the weights and thresholds before any customer sees a check.
