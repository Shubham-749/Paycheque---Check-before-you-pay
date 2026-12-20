"""The only file that talks to an AI service: Sarvam or Claude.

Which one is used (see available_provider):
- INTERCEPTOR_PROVIDER = "sarvam" or "claude" picks one;
- otherwise Sarvam if SARVAM_API_KEY is set, else Claude if Anthropic
  credentials are found, else none, and the check runs offline.

Sarvam settings (environment variables):
- SARVAM_API_KEY: the key
- SARVAM_MODEL: defaults to sarvam-105b-conversations, which has no thinking
  step and is made for live chat, so the customer waits less
- SARVAM_REASONING: how hard sarvam-105b thinks; defaults to "low". Ignored by
  the -conversations model, which never thinks.

Claude settings:
- ANTHROPIC_API_KEY, or a sign-in from the `ant` CLI: the credentials
- INTERCEPTOR_MODEL: defaults to claude-opus-5-5
- INTERCEPTOR_EFFORT: how hard the model thinks; defaults to "low" because the
  customer is waiting. Raise it only if a test shows it catches more.

Both clients take the same three things (system prompt, user message, reply
schema) and return an LLMReply, so conversation.py does not know or care which
one is behind it. If anything goes wrong (no key, network, timeout, out of
credits, the model declines, a reply in the wrong shape), they raise LLMError
and the conversation carries on in offline mode with fixed questions. A payment
is never released because the AI failed.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

TIMEOUT_SECONDS = 20
MAX_TOKENS = 4000  # includes any thinking; the JSON reply itself is short

MODEL = os.environ.get("INTERCEPTOR_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("INTERCEPTOR_EFFORT", "low")

SARVAM_MODEL = os.environ.get("SARVAM_MODEL", "sarvam-105b-conversations")
SARVAM_REASONING = os.environ.get("SARVAM_REASONING", "low")
# Can point at a local stand-in server for testing; normally Sarvam's own API.
SARVAM_BASE_URL = os.environ.get("SARVAM_BASE_URL", "https://api.sarvam.ai")
SARVAM_TEMPERATURE = 0.3  # below Sarvam's default of 0.6, for steadier replies
RETRY_DELAY_SECONDS = 1.0


class LLMError(Exception):
    pass


@dataclass
class LLMReply:
    data: dict
    model: str  # the model that answered (for Claude, a fallback model if the first one declined)
    latency_ms: int
    input_tokens: int
    output_tokens: int


# ------------------------------------------------------------------ which AI to use


def claude_credentials_found() -> bool:
    """A cheap check before trying: an API key, a token, or an `ant auth login` profile."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").is_dir()


def load_secrets_file(path: Path) -> None:
    """Copies the keys in a Streamlit secrets file into the environment.

    For scripts run outside the app (the app itself reads the file through
    st.secrets). A key already set in the environment wins; empty ones are skipped.
    """
    if not path.is_file():
        return
    import tomllib

    with path.open("rb") as f:
        data = tomllib.load(f)
    for name in ("SARVAM_API_KEY", "ANTHROPIC_API_KEY"):
        value = data.get(name)
        if isinstance(value, str) and value.strip() and not os.environ.get(name):
            os.environ[name] = value.strip()


def available_provider() -> str | None:
    """'sarvam', 'claude', or None when neither is set up."""
    chosen = os.environ.get("INTERCEPTOR_PROVIDER", "").strip().lower()
    sarvam_ready = bool(os.environ.get("SARVAM_API_KEY"))
    if chosen == "sarvam":
        return "sarvam" if sarvam_ready else None
    if chosen == "claude":
        return "claude" if claude_credentials_found() else None
    if sarvam_ready:
        return "sarvam"
    if claude_credentials_found():
        return "claude"
    return None


def make_client(provider: str):
    if provider == "sarvam":
        return SarvamClient()
    if provider == "claude":
        return ClaudeClient()
    raise ValueError(f"unknown AI provider: {provider!r}")


def describe(provider: str | None) -> str:
    if provider == "sarvam":
        thinking = "" if SARVAM_MODEL.endswith("-conversations") else f", reasoning {SARVAM_REASONING}"
        return f"Sarvam {SARVAM_MODEL}{thinking}"
    if provider == "claude":
        return f"Claude {MODEL}, effort {EFFORT}"
    return "none set up"


# ------------------------------------------------------------------ reply checks

_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool}


def matches_schema(value, schema: dict) -> bool:
    """Checks the reply's shape: types and required fields, all the way down.

    Allowed values (the list of warning-sign codes) are not checked here: an
    unknown code is rejected, and logged, by conversation.py instead.
    """
    expected = _TYPES.get(schema.get("type", ""))
    if expected is not None and not isinstance(value, expected):
        return False
    if isinstance(value, dict):
        if any(key not in value for key in schema.get("required", [])):
            return False
        properties = schema.get("properties", {})
        return all(matches_schema(value[k], s) for k, s in properties.items() if k in value)
    if isinstance(value, list):
        return all(matches_schema(item, schema.get("items", {})) for item in value)
    return True


def parse_reply(text: str, schema: dict) -> dict:
    text = text.strip()
    if text.startswith("```"):  # in case the model wraps its JSON in a code block
        text = text.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise LLMError("the reply was not valid JSON") from None
    if not matches_schema(data, schema):
        raise LLMError("the reply was not in the expected shape")
    return data


# ------------------------------------------------------------------ Sarvam


class SarvamClient:
    """Sarvam's chat completions API (https://docs.sarvam.ai), called directly over HTTP."""

    PATH = "/v1/chat/completions"

    def __init__(self, model: str = SARVAM_MODEL, api_key: str | None = None, session=None) -> None:
        import requests

        self._requests = requests
        self._session = session or requests.Session()
        self._key = api_key or os.environ.get("SARVAM_API_KEY", "")
        if not self._key:
            raise LLMError("no Sarvam API key: set SARVAM_API_KEY")
        self.model = model

    def respond(self, system: str, user: str, schema: dict) -> LLMReply:
        body: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": SARVAM_TEMPERATURE,
            "max_tokens": MAX_TOKENS,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "safety_check_turn", "strict": True, "schema": schema},
            },
        }
        if not self.model.endswith("-conversations"):
            body["reasoning_effort"] = SARVAM_REASONING

        start = time.perf_counter()
        response = self._post(body)
        latency_ms = int((time.perf_counter() - start) * 1000)

        try:
            payload = response.json()
            choice = payload["choices"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMError("Sarvam sent a reply that could not be read") from None
        finish = choice.get("finish_reason")
        if finish == "content_filter":
            raise LLMError("Sarvam's content filter blocked the reply")
        if finish == "length":
            raise LLMError("the reply was cut off")
        text = (choice.get("message") or {}).get("content")
        if not text:
            raise LLMError("the reply had no text")

        usage = payload.get("usage") or {}
        return LLMReply(
            data=parse_reply(text, schema),
            model=payload.get("model") or self.model,
            latency_ms=latency_ms,
            input_tokens=usage.get("prompt_tokens") or 0,
            output_tokens=usage.get("completion_tokens") or 0,
        )

    def _post(self, body: dict):
        """One try, and one retry if Sarvam is busy or unreachable."""
        requests = self._requests
        # Sarvam's docs name both headers, and disagree on which is required.
        headers = {"api-subscription-key": self._key, "Authorization": f"Bearer {self._key}"}
        url = SARVAM_BASE_URL.rstrip("/") + self.PATH
        for attempt in (1, 2):
            try:
                response = self._session.post(url, headers=headers, json=body, timeout=TIMEOUT_SECONDS)
            except requests.Timeout:
                raise LLMError("Sarvam took too long to reply") from None  # no time left to retry
            except requests.RequestException:
                if attempt == 1:
                    time.sleep(RETRY_DELAY_SECONDS)
                    continue
                raise LLMError("could not reach Sarvam (network)") from None

            status = response.status_code
            if status == 200:
                return response
            if (status == 429 or status >= 500) and attempt == 1:
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            raise LLMError(_sarvam_error(status, response))
        raise AssertionError("unreachable")


def _sarvam_error(status: int, response) -> str:
    if status in (401, 403):
        return "Sarvam rejected the API key"
    if status == 402:
        return "the Sarvam account is out of credits"
    if status == 429:
        return "rate limited by Sarvam"
    if status >= 500:
        return f"Sarvam server error {status}"
    try:
        message = response.json().get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        message = ""
    return f"Sarvam refused the request ({status}): {message[:200]}".rstrip(": ")


# ------------------------------------------------------------------ Claude


class ClaudeClient:
    def __init__(self, model: str = MODEL, effort: str = EFFORT) -> None:
        import anthropic

        self._anthropic = anthropic
        self._client = anthropic.Anthropic(timeout=TIMEOUT_SECONDS, max_retries=1)
        self.model = model
        self.effort = effort

    def respond(self, system: str, user: str, schema: dict) -> LLMReply:
        anthropic = self._anthropic
        extra: dict = {}
        if not self.model.startswith("claude-haiku"):
            # If a safety classifier declines the request, the API retries it on
            # another model instead of failing. (Haiku has no server-side fallback.)
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

        start = time.perf_counter()
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
                **extra,
            )
        except anthropic.AuthenticationError:
            raise LLMError("the API rejected the credentials") from None
        except anthropic.RateLimitError:
            raise LLMError("rate limited by the API") from None
        except anthropic.APIStatusError as e:
            raise LLMError(f"API error {e.status_code}: {e.message}") from None
        except anthropic.APIConnectionError:
            raise LLMError("could not reach the API (network or timeout)") from None
        except anthropic.AnthropicError as e:
            raise LLMError(f"client error: {e}") from None
        latency_ms = int((time.perf_counter() - start) * 1000)

        if response.stop_reason == "refusal":
            raise LLMError("the model declined to answer")
        if response.stop_reason == "max_tokens":
            raise LLMError("the reply was cut off")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise LLMError("the reply had no text")

        return LLMReply(
            data=parse_reply(text, schema),
            model=response.model,
            latency_ms=latency_ms,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
