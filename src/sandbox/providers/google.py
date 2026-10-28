"""The judge's route: Google's own API, through its OpenAI-compatible endpoint (Stage 3 plan
section 1; the judge model is called on Google's API, every other model on OpenRouter).

Stage 3 builds the client path only; nothing in a run calls the judge yet. It sends one
call at a time at temperature 0, with a strict json_schema when the caller gives one, and
returns the reply text with its token counts and latency. Errors are typed as for
OpenRouter (`openrouter.py`), by status and parsed error body: 401/403 auth, 402 credit,
404 model, any other 400 provider config. Google answers a wrong key with a 400 whose error
names the key (reason API_KEY_INVALID), so that 400 is an auth error too. A transient
failure (408, 429, 5xx, timeout, network, empty reply) is retried once, then raised as a
ProviderError: the judge has no D7 loop to re-queue into.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Self

import httpx
from pydantic import SecretStr

from sandbox.domain.decision import Message
from sandbox.providers.errors import AuthError, ProviderError
from sandbox.providers.openrouter import (
    check_key,
    describe_error,
    error_object,
    error_status,
    fatal_for,
    parse_body,
    retry_after_seconds,
)

GOOGLE_URL: Final = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GOOGLE_PREFIX: Final = "google/"
DEFAULT_JUDGE_MODEL: Final = "google/gemini-3.1-flash-lite"
JUDGE_SCHEMA_NAME: Final = "judge_verdict"
JUDGE_RETRIES: Final = 1
JUDGE_RETRY_DELAY: Final = 2.0
MAX_RETRY_AFTER: Final = 30.0


@dataclass(frozen=True)
class JudgeReply:
    text: str
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int


def _is_key_error(err: Mapping[str, Any] | None) -> bool:
    """Whether a 400's parsed error says the key is invalid."""
    if err is None:
        return False
    details = err.get("details")
    if isinstance(details, list) and any(
        isinstance(d, Mapping) and d.get("reason") == "API_KEY_INVALID" for d in details
    ):
        return True
    message = err.get("message")
    return isinstance(message, str) and "api key" in message.lower()


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class GoogleJudge:
    """Calls the judge model on Google's API. `model` keeps the "google/" prefix used in
    settings and logs; the request sends the bare id. `transport`, `clock` and `sleep`
    replace the network, the latency clock and the retry wait in tests."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_JUDGE_MODEL,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
        clock: Callable[[], float] = time.perf_counter,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        check_key(api_key, "GEMINI_API_KEY")
        self.model = model
        self.api_model = model.removeprefix(GOOGLE_PREFIX)
        self._secret = SecretStr(api_key)
        self._clock = clock
        self._sleep = sleep
        self._closed = False
        self._client = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(timeout),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def __repr__(self) -> str:
        return f"GoogleJudge(model={self.model!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def body(
        self, messages: Sequence[Message], schema: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """The JSON body sent for these messages."""
        body: dict[str, Any] = {
            "model": self.api_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": 0,
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": JUDGE_SCHEMA_NAME, "strict": True, "schema": dict(schema)},
            }
        return body

    def judge(
        self, messages: Sequence[Message], *, schema: Mapping[str, Any] | None = None
    ) -> JudgeReply:
        """The judge's reply to `messages`. Raises a typed ProviderError on a fatal error,
        and a plain ProviderError when a transient one survives the retry."""
        if self._closed:
            raise RuntimeError("the Google judge is closed")
        body = self.body(messages, schema)
        start = self._clock()
        detail, retry_after = "", None
        for attempt in range(JUDGE_RETRIES + 1):
            if attempt:
                wait = JUDGE_RETRY_DELAY if retry_after is None else retry_after
                self._sleep(min(wait, MAX_RETRY_AFTER))
            outcome = self._send(body)
            if isinstance(outcome, JudgeReply):
                latency_ms = max(0, round((self._clock() - start) * 1000))
                return JudgeReply(outcome.text, outcome.tokens_in, outcome.tokens_out, latency_ms)
            detail, retry_after = outcome
        raise ProviderError(
            f"Google judge failed after {JUDGE_RETRIES} retry: {detail} (model {self.model})"
        )

    def close(self) -> None:
        """Close the HTTP client. Safe to call twice."""
        if not self._closed:
            self._closed = True
            self._client.close()

    def _send(self, body: dict[str, Any]) -> JudgeReply | tuple[str, float | None]:
        """The reply (latency still 0), or a transient failure's detail and Retry-After.
        Raises on a fatal failure."""
        secret = self._secret.get_secret_value()
        try:
            response = self._client.post(GOOGLE_URL, json=body)
        except httpx.TimeoutException as exc:
            return f"timed out ({type(exc).__name__})", None
        except httpx.RequestError as exc:
            return f"network error ({type(exc).__name__})", None
        status: int | None = response.status_code
        payload = parse_body(response)
        err = error_object(payload)
        if response.is_success:
            if err is None:
                return self._parse(payload)
            status = error_status(err)
        detail = describe_error(status, err, secret)
        if status == 400 and _is_key_error(err):
            raise AuthError(f"Google {detail}")
        fatal = fatal_for(status)
        if fatal is not None:
            raise fatal(f"Google {detail} (model {self.model})")
        return detail, retry_after_seconds(response.headers)

    def _parse(self, payload: Any) -> JudgeReply | tuple[str, float | None]:
        if not isinstance(payload, Mapping):
            return "the reply was not a JSON object", None
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
            return "no choices", None
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, Mapping) else None
        if not isinstance(content, str) or not content.strip():
            return "empty content", None
        usage = payload.get("usage")
        usage = usage if isinstance(usage, Mapping) else {}
        return JudgeReply(
            content, _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens")), 0
        )
