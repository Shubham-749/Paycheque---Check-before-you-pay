"""Tests for the AI clients' plumbing.

None of these call a real API: a fake HTTP session plays Sarvam, so they check
what we send and how we read the replies, including the ways a call can fail.
"""

from __future__ import annotations

import json
import random

import pytest
import requests

from interceptor import llm, prompt
from interceptor.conversation import SafetyConversation
from interceptor.data import load_customers, load_history
from interceptor.llm import LLMError, SarvamClient, matches_schema, parse_reply
from interceptor.simulator import simulate

SCHEMA = prompt.RESPONSE_SCHEMA
GOOD = {"cues": [{"code": "SECRECY", "evidence": "told me not to tell"}], "next_question": "Who told you?", "done": False}


class FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON")
        return self._payload


class FakeSession:
    """Plays Sarvam: returns the queued replies in order and records each request."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def post(self, url, headers, json, timeout):
        self.requests.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def ok(content, finish="stop", model="sarvam-105b-conversations"):
    text = content if isinstance(content, str) else json.dumps(content)
    return FakeResponse(200, {
        "id": "x",
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 60, "total_tokens": 1260},
    })


def client(replies, model="sarvam-105b-conversations"):
    session = FakeSession(replies)
    return SarvamClient(model=model, api_key="test-key", session=session), session


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)


# ------------------------------------------------------------------ what we send


def test_request_shape():
    c, session = client([ok(GOOD)])
    reply = c.respond("SYSTEM", "USER", SCHEMA)
    sent = session.requests[0]
    assert sent["url"].endswith("/v1/chat/completions")
    assert sent["headers"]["api-subscription-key"] == "test-key"
    body = sent["json"]
    assert body["model"] == "sarvam-105b-conversations"
    assert body["messages"] == [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "USER"}]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert "reasoning_effort" not in body  # the -conversations model never thinks
    assert reply.data == GOOD and reply.input_tokens == 1200 and reply.output_tokens == 60
    assert reply.model == "sarvam-105b-conversations"


def test_thinking_model_gets_a_reasoning_level():
    c, session = client([ok(GOOD, model="sarvam-105b")], model="sarvam-105b")
    c.respond("S", "U", SCHEMA)
    assert session.requests[0]["json"]["reasoning_effort"] == llm.SARVAM_REASONING


def test_no_key_is_an_llm_error(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(LLMError, match="SARVAM_API_KEY"):
        SarvamClient(session=FakeSession([]))


# ------------------------------------------------------------------ how we read replies


def test_json_in_a_code_block_is_still_read():
    c, _ = client([ok("```json\n" + json.dumps(GOOD) + "\n```")])
    assert c.respond("S", "U", SCHEMA).data == GOOD


@pytest.mark.parametrize("finish, message", [("length", "cut off"), ("content_filter", "content filter")])
def test_unfinished_replies(finish, message):
    c, _ = client([ok(GOOD, finish=finish)])
    with pytest.raises(LLMError, match=message):
        c.respond("S", "U", SCHEMA)


@pytest.mark.parametrize("content", ["", "not json at all", "[1, 2]", '{"cues": [], "done": false}'])
def test_bad_replies(content):
    c, _ = client([ok(content)])
    with pytest.raises(LLMError):
        c.respond("S", "U", SCHEMA)


def test_shape_check():
    assert matches_schema(GOOD, SCHEMA)
    assert matches_schema({"cues": [], "next_question": "", "done": True}, SCHEMA)
    assert not matches_schema({"cues": "SECRECY", "next_question": "", "done": True}, SCHEMA)
    assert not matches_schema({"cues": [{"code": "SECRECY"}], "next_question": "", "done": True}, SCHEMA)
    assert not matches_schema({"cues": [], "next_question": 5, "done": True}, SCHEMA)
    assert not matches_schema({"cues": [], "next_question": "", "done": "no"}, SCHEMA)
    # An unknown code passes here: conversation.py rejects it and logs why.
    assert matches_schema({"cues": [{"code": "MADE_UP", "evidence": "x"}], "next_question": "", "done": True}, SCHEMA)
    assert parse_reply(json.dumps(GOOD), SCHEMA) == GOOD


# ------------------------------------------------------------------ failures and retries


@pytest.mark.parametrize("status, message", [
    (401, "rejected the API key"),
    (403, "rejected the API key"),
    (402, "out of credits"),
    (422, "refused the request"),
])
def test_errors_that_are_not_retried(status, message):
    c, session = client([FakeResponse(status, {"error": {"message": "details"}})])
    with pytest.raises(LLMError, match=message):
        c.respond("S", "U", SCHEMA)
    assert len(session.requests) == 1


def test_busy_then_fine_is_retried_once():
    c, session = client([FakeResponse(429, {}), ok(GOOD)])
    assert c.respond("S", "U", SCHEMA).data == GOOD
    assert len(session.requests) == 2


def test_server_error_twice_gives_up():
    c, session = client([FakeResponse(503, {}), FakeResponse(503, {})])
    with pytest.raises(LLMError, match="server error 503"):
        c.respond("S", "U", SCHEMA)
    assert len(session.requests) == 2


def test_timeout_is_not_retried():
    c, session = client([requests.Timeout()])
    with pytest.raises(LLMError, match="too long"):
        c.respond("S", "U", SCHEMA)
    assert len(session.requests) == 1


def test_network_error_retried_then_gives_up():
    c, session = client([requests.ConnectionError(), requests.ConnectionError()])
    with pytest.raises(LLMError, match="could not reach Sarvam"):
        c.respond("S", "U", SCHEMA)
    assert len(session.requests) == 2


# ------------------------------------------------------------------ choosing the AI


@pytest.fixture
def no_ai(monkeypatch):
    for name in ("SARVAM_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "INTERCEPTOR_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(llm, "claude_credentials_found", lambda: False)


def test_provider_choice(no_ai, monkeypatch):
    assert llm.available_provider() is None
    monkeypatch.setattr(llm, "claude_credentials_found", lambda: True)
    assert llm.available_provider() == "claude"
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    assert llm.available_provider() == "sarvam"  # Sarvam first when both are set up
    monkeypatch.setenv("INTERCEPTOR_PROVIDER", "claude")
    assert llm.available_provider() == "claude"


def test_named_provider_without_a_key_is_none(no_ai, monkeypatch):
    monkeypatch.setenv("INTERCEPTOR_PROVIDER", "sarvam")
    assert llm.available_provider() is None


def test_secrets_file(no_ai, tmp_path, monkeypatch):
    secrets = tmp_path / "secrets.toml"
    secrets.write_text('SARVAM_API_KEY = "  from-file  "\nANTHROPIC_API_KEY = ""\n')
    llm.load_secrets_file(secrets)
    assert llm.available_provider() == "sarvam"
    import os

    assert os.environ["SARVAM_API_KEY"] == "from-file"
    assert "ANTHROPIC_API_KEY" not in os.environ  # empty values are skipped
    monkeypatch.setenv("SARVAM_API_KEY", "from-env")
    llm.load_secrets_file(secrets)
    assert os.environ["SARVAM_API_KEY"] == "from-env"  # the environment wins
    llm.load_secrets_file(tmp_path / "missing.toml")  # no file: nothing happens


# ------------------------------------------------------------------ a whole conversation through Sarvam


def test_conversation_runs_through_sarvam():
    customers = load_customers()
    customer = customers["C07"]
    sim = simulate("digital_arrest", customer, load_history(), random.Random(7))
    c, session = client([
        ok({"cues": [], "next_question": "Aapko ye payment karne ko kisne kaha?", "done": False}),
        ok({"cues": [{"code": "AUTHORITY_CALLER", "evidence": "CBI officer"}], "next_question": "Kya unhone kisi ko na batane ko kaha?", "done": False}),
        ok({"cues": [{"code": "SECRECY", "evidence": "kisi ko mat batana"}], "next_question": "", "done": True}),
    ])
    conv = SafetyConversation(sim.request, customer, llm=c)
    conv.start()
    conv.answer("Ek payment hai, account verify karna hai")
    conv.answer("CBI officer ne bola hai")
    assert conv.answer("Haan, bola kisi ko mat batana") is None
    result = conv.result()
    assert result.mode == "ai"
    assert result.cue_codes == ["AUTHORITY_CALLER", "SECRECY"]
    assert len(session.requests) == 3
    assert all(call.model == "sarvam-105b-conversations" for call in result.ai_calls)
