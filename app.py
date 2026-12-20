"""Prototype interface.

    .venv/bin/streamlit run app.py

Sidebar: pick a customer and a scenario, then send the payment.
Tabs: what the customer sees (including the safety check), what the bank's
fraud team sees, and the customer's profile.
"""

from __future__ import annotations

import json
import os
import random

import pandas as pd
import streamlit as st

from interceptor import texts
from interceptor.conversation import SafetyConversation, now_local
from interceptor.customer_scripts import scripts_for
from interceptor.cues import describe
from interceptor.data import load_customers, load_history
from interceptor.llm import available_provider, make_client
from interceptor.llm import describe as describe_ai
from interceptor.models import Action, PastPayment
from interceptor.pipeline import assess_payment, finish
from interceptor.record import build_record
from interceptor.risk import FLAG_THRESHOLD
from interceptor.simulator import SCENARIOS, follow_up, simulate

st.set_page_config(page_title="Pay-Cheque", layout="wide")

# On Streamlit Cloud the API keys come from the app's secrets.
# Locally they can also go in .streamlit/secrets.toml (git-ignored).
for _name in ("SARVAM_API_KEY", "ANTHROPIC_API_KEY"):
    try:
        _value = str(st.secrets.get(_name, "")).strip()
    except Exception:  # no secrets file: fine, keys can come from the environment
        break
    if _value and not os.environ.get(_name):
        os.environ[_name] = _value

PROVIDER = available_provider()  # "sarvam", "claude" or None (see interceptor/llm.py)
PROVIDER_LABEL = {"sarvam": "Sarvam", "claude": "Claude"}
AI_MODE = "AI"
OFFLINE_MODE = "Offline (fixed questions + keywords)"
PLEASE_READ = {"en": "Please read", "hinglish": "Zaroor padhiye", "hi": "कृपया पढ़ें"}


def inr(amount: float) -> str:
    """₹ with Indian digit grouping: 1234567 -> ₹12,34,567."""
    digits = str(int(round(amount)))
    if len(digits) <= 3:
        return "₹" + digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups) + "," + tail


@st.cache_data
def base_data():
    return load_customers(), load_history()


@st.cache_resource
def ai_client(provider: str):
    return make_client(provider)


customers, base_history = base_data()

if "history" not in st.session_state:
    st.session_state.history = list(base_history)  # grows with payments allowed in this session
    st.session_state.log = []  # (SimulatedPayment, Outcome), newest last
    st.session_state.rng = random.Random()
    st.session_state.pending = None  # a safety check in progress: {"sim", "assessment", "conv"}


def complete(sim, outcome) -> None:
    st.session_state.log.append((sim, outcome))
    if outcome.decision.action == Action.ALLOW:
        r = sim.request
        st.session_state.history.append(PastPayment(r.customer_id, r.payee.payee_id, r.amount, r.timestamp))


def run(sim, mode: str) -> None:
    customer = customers[sim.request.customer_id]
    assessment = assess_payment(sim.request, customer, st.session_state.history)
    if not assessment.risk.flagged:
        complete(sim, finish(assessment, None))
        return
    use_ai = mode == AI_MODE and PROVIDER is not None
    conv = SafetyConversation(
        sim.request, customer, llm=ai_client(PROVIDER) if use_ai else None, amount_text=inr(sim.request.amount)
    )
    if mode == AI_MODE and not use_ai:
        conv.notes.append("AI mode was chosen but no AI key or sign-in was found, so the check ran offline")
    conv.start()
    st.session_state.pending = {"sim": sim, "assessment": assessment, "conv": conv}


def close_check() -> None:
    p = st.session_state.pending
    complete(p["sim"], finish(p["assessment"], p["conv"].result()))
    st.session_state.pending = None


def send_reply(reply: str) -> None:
    conv = st.session_state.pending["conv"]
    if conv.mode == "ai":
        with st.spinner("Checking…"):
            conv.answer(reply)
    else:
        conv.answer(reply)
    if conv.done:
        close_check()
    st.rerun()


# ------------------------------------------------------------------ sidebar

pending = st.session_state.pending

with st.sidebar:
    st.header("Send a test payment")
    customer_id = st.selectbox(
        "Customer",
        list(customers),
        format_func=lambda cid: f"{customers[cid].name}, {customers[cid].age}, {customers[cid].city}",
    )
    scenario = st.selectbox(
        "Scenario",
        list(SCENARIOS),
        format_func=lambda s: f"{'Scam' if SCENARIOS[s].is_scam else 'Genuine'}: {SCENARIOS[s].label}",
    )
    st.caption(SCENARIOS[scenario].description)

    mode = st.radio(
        "Safety check",
        [AI_MODE, OFFLINE_MODE],
        index=0 if PROVIDER else 1,
        format_func=lambda m: f"AI ({PROVIDER_LABEL[PROVIDER]})" if m == AI_MODE and PROVIDER else m,
    )
    if mode == AI_MODE and not PROVIDER:
        st.caption("No Sarvam key (SARVAM_API_KEY) or Claude sign-in found, so the check will run offline.")

    if st.button("Send payment", type="primary", width="stretch", disabled=pending is not None):
        run(simulate(scenario, customers[customer_id], st.session_state.history, st.session_state.rng), mode)
        st.rerun()

    last = st.session_state.log[-1][0] if st.session_state.log else None
    if last and st.button("Send the same payment again, 10 min later", width="stretch", disabled=pending is not None):
        run(follow_up(last, 10, st.session_state.rng), mode)
        st.rerun()
    if pending is not None:
        st.caption("Finish or skip the safety check on the customer's phone first.")

    st.divider()
    if st.button("Reset session", width="stretch"):
        for key in ("history", "log", "rng", "pending"):
            del st.session_state[key]
        st.rerun()
    st.caption(f"Flag threshold: {FLAG_THRESHOLD} (set in interceptor/risk.py)")
    st.caption(f"AI: {describe_ai(PROVIDER)}")

st.title("Pay-Cheque")
st.caption("A check before you pay. Prototype: all customers, payees and payments are made up.")

phone_tab, fraud_tab, profile_tab = st.tabs(["Customer's phone", "Fraud team", "Customer profile"])


def payment_card(r) -> None:
    with st.container(border=True):
        st.caption(f"{customers[r.customer_id].name} · {r.channel} · {r.timestamp:%d %b, %H:%M}")
        st.subheader(f"Pay {inr(r.amount)}")
        st.write(f"To **{r.payee.name}**  \n`{r.payee.payee_id}`")
        if r.remark:
            st.write(f"Note: _{r.remark}_")
        signals = []
        if r.device.call_in_progress:
            signals.append(f"📞 On a call ({r.device.call_minutes} min)")
        if r.device.screen_sharing:
            signals.append("🖥️ Screen sharing on")
        if r.device.remote_access_app:
            signals.append("🕹️ Remote-access app installed")
        if r.device.new_device:
            signals.append("📱 New phone")
        st.caption("Phone signals (bank-side only, never shown to the customer): " + (" · ".join(signals) or "none"))


def show_turns(turns) -> None:
    for t in turns:
        bank = t.speaker == "bank"
        with st.chat_message("assistant" if bank else "user", avatar="🏦" if bank else "🙂"):
            st.write(t.text)


# ------------------------------------------------------------------ customer's phone

with phone_tab:
    left, right = st.columns([2, 3])

    if pending is not None:
        sim, conv = pending["sim"], pending["conv"]
        lang = conv.language
        with left:
            payment_card(sim.request)
            st.info("This payment is paused until the safety check is done.")
        with right:
            st.caption(f"Safety check · {'AI' if conv.mode == 'ai' else 'offline'} mode")
            show_turns(conv.turns)
            reply = st.chat_input("Type the customer's reply")
            if reply:
                send_reply(reply)
            if st.button(texts.pick(texts.SKIP_CHECK, lang)):
                conv.decline()
                close_check()
                st.rerun()

            scripts = scripts_for(sim.truth.scenario)
            if scripts:
                with st.container(border=True):
                    st.caption("Demo helper: send a scripted customer reply instead of typing one")
                    script = st.selectbox(
                        "Script", scripts, format_func=lambda s: s.label, label_visibility="collapsed"
                    )
                    answered = sum(t.speaker == "customer" for t in conv.turns)
                    if answered < len(script.replies):
                        st.caption(f"Next reply: “{script.replies[answered]}”")
                        if st.button("Send this reply"):
                            send_reply(script.replies[answered])
                    else:
                        st.caption("This script has no more replies. Type one instead.")

    elif st.session_state.log:
        index = len(st.session_state.log) - 1
        sim, outcome = st.session_state.log[-1]
        customer = customers[sim.request.customer_id]
        lang = customer.language
        with left:
            payment_card(sim.request)
        with right:
            if outcome.conversation is not None:
                with st.expander("Safety check", expanded=False):
                    show_turns(outcome.conversation.turns)
                    if outcome.conversation.declined:
                        st.caption("The customer skipped the check.")

            # The customer never sees why the rules flagged the payment: a scammer on the call
            # could coach around it. They see the outcome and, if it's held, a fixed warning.
            action = outcome.decision.action
            warning = outcome.warning
            if warning is not None and warning.response == "cancelled":
                st.info(texts.pick(texts.CANCELLED, lang))
            elif action == Action.ALLOW:
                st.success(texts.pick(texts.OUTCOME["ALLOW"], lang))
            else:
                message = texts.pick(texts.OUTCOME[action.value], lang)
                if action == Action.ESCALATE and customer.trusted_contact:
                    message += " " + texts.pick(texts.TRUSTED_CONTACT_NOTE, lang).format(
                        contact=customer.trusted_contact
                    )
                st.warning(message)

            if warning is not None:
                with st.container(border=True):
                    st.markdown(f"**⚠️ {texts.pick(PLEASE_READ, lang)}**")
                    st.write(warning.text)
                    if warning.response is None:
                        c1, c2 = st.columns(2)
                        if c1.button(texts.pick(texts.RESPONSE_CANCEL, lang), key=f"cancel-{index}", width="stretch"):
                            warning.response, warning.responded_at = "cancelled", now_local()
                            st.rerun()
                        if c2.button(texts.pick(texts.RESPONSE_READ, lang), key=f"read-{index}", width="stretch"):
                            warning.response, warning.responded_at = "read", now_local()
                            st.rerun()
                    else:
                        st.caption(f"Response recorded at {warning.responded_at:%H:%M:%S}: {warning.response}")
    else:
        st.info("Pick a customer and a scenario in the sidebar, then send a payment.")

# ------------------------------------------------------------------ fraud team


def check_summary(o) -> str:
    c = o.conversation
    if c is None:
        return "—"
    if c.declined:
        return "skipped by customer"
    if c.started_mode == "ai":
        mode = "AI" if c.mode == "ai" else "AI → offline"
    else:
        mode = "offline"
    return f"{mode} · {c.questions_asked} Qs · {len(c.cues)} cues"


with fraud_tab:
    log = st.session_state.log
    if pending is not None:
        st.info("1 safety check in progress on the customer's phone.")
    if not log:
        st.info("No completed payments yet.")
    else:
        scams = [(s, o) for s, o in log if s.truth.is_scam]
        genuine = [(s, o) for s, o in log if not s.truth.is_scam]
        stopped = lambda o: o.decision.action != Action.ALLOW  # noqa: E731
        cols = st.columns(4)
        cols[0].metric("Payments", len(log))
        cols[1].metric("Flagged", sum(o.risk.flagged for _, o in log))
        cols[2].metric("Scams stopped", f"{sum(stopped(o) for _, o in scams)} / {len(scams)}")
        cols[3].metric("False alarms", f"{sum(stopped(o) for _, o in genuine)} / {len(genuine)}",
                       help="Genuine payments that were held or escalated")
        st.caption("Scam and genuine counts use the simulator's test labels, which a real bank wouldn't have.")

        rows = [
            {
                "Time": s.request.timestamp.strftime("%d %b %H:%M"),
                "Customer": customers[s.request.customer_id].name,
                "Payee": s.request.payee.name,
                "Amount": inr(s.request.amount),
                "Risk score": o.risk.score,
                "Safety check": check_summary(o),
                "Decision": o.decision.action.value,
                "Test label": ("Scam: " if s.truth.is_scam else "Genuine: ") + SCENARIOS[s.truth.scenario].label,
            }
            for s, o in reversed(log)
        ]
        st.dataframe(pd.DataFrame(rows), hide_index=True)

        st.subheader("Case details")
        for i, (s, o) in reversed(list(enumerate(log))):
            r = s.request
            customer = customers[r.customer_id]
            title = f"{r.request_id} · {customer.name} → {r.payee.name} · {inr(r.amount)} · {o.decision.action.value}"
            with st.expander(title):
                st.write("**Rules that fired**")
                if o.risk.hits:
                    for h in o.risk.hits:
                        st.write(f"- `{h.rule_id}` (+{h.score}): {h.reason}")
                else:
                    st.write("None")
                st.write(f"**Risk score:** {o.risk.score} (threshold {FLAG_THRESHOLD})")

                c = o.conversation
                if c is not None:
                    st.write(f"**Safety check:** {check_summary(o)}")
                    if c.fallback_reason:
                        st.write(f"Switched to offline mode: {c.fallback_reason}")
                    for t in c.turns:
                        who = ("Bank" + (f" ({t.source})" if t.source else "")) if t.speaker == "bank" else "Customer"
                        st.markdown(f"- {t.at:%H:%M:%S} **{who}:** {t.text}")
                    if c.cues:
                        st.write("**Warning signs found** (with the customer's own words)")
                        for cue in c.cues:
                            st.markdown(f"- `{cue.code}`: “{cue.evidence}” · {describe(cue.code)} · found by {cue.source}")
                    else:
                        st.write("**Warning signs found:** none")
                    if c.rejected:
                        st.write("**AI cues rejected by the quote check**")
                        for x in c.rejected:
                            st.markdown(f"- `{x.code}`: “{x.evidence}” ({x.reason})")
                    calls = [a for a in c.ai_calls if not a.error]
                    if calls:
                        average = sum(a.latency_ms for a in calls) / len(calls) / 1000
                        models = ", ".join(sorted({a.model for a in calls}))
                        st.caption(f"AI calls: {len(calls)}, average {average:.1f}s each, model {models}")
                    for note in c.notes:
                        st.caption(note)

                st.write(f"**Cues the policy received:** {o.cues if o.cues is not None else 'none (no conversation)'}")
                st.write("**Decision reasons:** " + "; ".join(o.decision.reasons))
                if o.warning is not None:
                    w = o.warning
                    st.write(
                        f"**Warning shown** at {w.shown_at:%H:%M:%S} ({', '.join(w.warning_ids)}). "
                        f"Customer response: {w.response or 'none yet'}"
                        + (f" at {w.responded_at:%H:%M:%S}" if w.responded_at else "")
                    )

                if o.risk.flagged:
                    record = build_record(o, customer, threshold=FLAG_THRESHOLD)
                    st.download_button(
                        "Download due-diligence record (JSON)",
                        data=json.dumps(record, ensure_ascii=False, indent=2),
                        file_name=f"{r.request_id}.json",
                        mime="application/json",
                        key=f"record-{i}",
                    )
                st.write("**Features the rules saw**")
                st.json(vars(o.features), expanded=False)

# ------------------------------------------------------------------ customer profile

with profile_tab:
    c = customers[customer_id]
    left, right = st.columns([1, 2])
    with left:
        st.subheader(c.name)
        st.write(
            f"{c.age} · {c.occupation} · {c.city}  \n"
            f"Balance: {inr(c.balance)}  \n"
            f"Account age: {c.account_age_years:g} years  \n"
            f"Usually pays between {c.usual_hours[0]}:00 and {c.usual_hours[1]}:00  \n"
            f"Language: {c.language}  \n"
            f"Trusted contact: {c.trusted_contact or 'none registered'}"
        )
        st.write("**Known payees**")
        for p in c.known_payees:
            st.write(f"- {p.name} ({p.category})")
    with right:
        past = [p for p in st.session_state.history if p.customer_id == c.customer_id]
        names = {p.payee_id: p.name for p in c.known_payees}
        df = pd.DataFrame(
            [{"Date": p.timestamp, "Payee": names.get(p.payee_id, p.payee_id), "Amount": p.amount} for p in past]
        )
        st.write(f"**Last 90 days:** {len(past)} payments")
        if not df.empty:
            st.bar_chart(df, x="Date", y="Amount", color="Payee", height=320)
            st.dataframe(
                df.sort_values("Date", ascending=False).assign(Amount=df["Amount"].map(inr)),
                hide_index=True,
            )
