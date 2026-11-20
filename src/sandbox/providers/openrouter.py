"""The live provider: the only code that talks to OpenRouter (Stage 3 plan section 4
"Client"; risks 3 and 4).

One OpenRouterProvider answers a tick's batch of calls concurrently, through a thread pool
over one shared httpx client (at most `concurrency` calls in flight), and returns one
RawReply per request in request order. It only answers calls: validation, the D7 repair
and re-queue, the spend cap, the circuit breaker and the per-call log line are the
runner's.

Each request asks for strict structured output (`json_schema`, built from the domain's
SCHEMAS), thinking off (`reasoning: {effort: "none"}`), the pinned providers with fallbacks
off, the cost in the reply (`usage: {include: true}`) and the top 5 token probabilities,
each only where the model's flags (`models.py`) allow it. The schema is not pasted into the
prompt: the prompt builder describes the fields and the provider enforces them.

Failures are classified by HTTP status and the parsed error body, never by matching
exception text (the legacy client treated "400" anywhere in a message as "unsupported
parameter"):

- 401/403 auth, 402 credit, 404 model, any other 400 (or other 4xx): raised as typed
  ProviderErrors, and the run ends with that status.
- A 400 whose error names response_format, json_schema or structured outputs, sent in
  json_schema mode: the client switches to plain `json_object` for the rest of its life and
  resends that request at once (not a retry). Validation still checks every field.
- 408, 429, 5xx, timeouts and network errors: retried `retries` times after the `backoff`
  delays (a numeric Retry-After takes the delay's place, capped), then returned as a
  TIMEOUT or PROVIDER_ERROR reply for D7 to re-queue. httpx retries nothing on its own, so
  no retry is hidden.

The key goes only into the Authorization header. It never appears in an error message, an
error_detail or a repr: provider text is redacted before it is quoted.
"""

import copy
import json
import logging
import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, Final, Self

import httpx
from pydantic import SecretStr

from sandbox.domain.decision import SCHEMAS, CallKind, CallRequest, FailureReason, RawReply
from sandbox.providers.errors import (
    AuthError,
    CreditError,
    ModelNotFoundError,
    ProviderConfigError,
    ProviderError,
)
from sandbox.providers.logprobs import extract_action_top5
from sandbox.providers.models import ModelCapabilities, capabilities_for
from sandbox.settings import Settings

log = logging.getLogger(__name__)

OPENROUTER_URL: Final = "https://openrouter.ai/api/v1/chat/completions"

JSON_SCHEMA: Final = "json_schema"
JSON_OBJECT: Final = "json_object"
TOP_LOGPROBS: Final = 5
DETAIL_LIMIT: Final = 300
REDACTED: Final = "[redacted]"

# Words in a 400's error that mean the provider rejects structured output itself.
STRUCTURED_OUTPUT_MARKERS: Final = (
    "response_format",
    "response format",
    "json_schema",
    "json schema",
    "structured output",
    "structured_output",
    "structured-output",
)

FATAL_BY_STATUS: Final[Mapping[int, type[ProviderError]]] = {
    401: AuthError,
    403: AuthError,
    402: CreditError,
    404: ModelNotFoundError,
}


@dataclass(frozen=True)
class ClientConfig:
    """Operational settings for the client; not part of a run's config hash.

    `retries` is the number of resends after a transient failure; `backoff[i]` is the delay
    before resend i+1 (the last delay repeats if there are more retries than delays). A
    numeric Retry-After replaces the delay, capped at `max_retry_after`. `title` is sent as
    X-Title, the app name OpenRouter shows in its activity log.
    """

    concurrency: int = 8
    connect_timeout: float = 10.0
    read_timeout: float = 30.0
    retries: int = 2
    backoff: tuple[float, ...] = (2.0, 8.0)
    max_retry_after: float = 30.0
    title: str = "FYP sandbox"

    def __post_init__(self) -> None:
        if self.concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        if self.retries < 0:
            raise ValueError("retries must not be negative")
        if self.connect_timeout <= 0 or self.read_timeout <= 0:
            raise ValueError("timeouts must be positive")

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """The configured concurrency and timeouts; the rest at their defaults."""
        return cls(
            concurrency=settings.openrouter_concurrency,
            connect_timeout=settings.connect_timeout_s,
            read_timeout=settings.read_timeout_s,
        )


DEFAULT_CONFIG: Final = ClientConfig()

# --- Keys and replies (shared with google.py) -------------------------------------------


def check_key(api_key: str, variable: str) -> None:
    """Raise AuthError unless the key can go into a header as it is. A key with a space,
    a line break or a non-ASCII character would otherwise fail inside httpx with an error
    that quotes the header, key included, or be retried as a network error."""
    if not api_key:
        raise AuthError(f"no API key is set ({variable})")
    if not (api_key.isascii() and api_key.isprintable()) or any(c.isspace() for c in api_key):
        raise AuthError(f"the API key in {variable} has spaces or characters a header cannot hold")


def parse_body(response: httpx.Response) -> Any:
    """The response's JSON, or None when the body is not JSON."""
    try:
        return response.json()
    except ValueError:
        return None


def error_object(payload: Any) -> Mapping[str, Any] | None:
    """The `error` object of a parsed body, or None. Google's OpenAI-compatible endpoint
    wraps the body in a one-element list."""
    if isinstance(payload, list) and payload:
        payload = payload[0]
    if not isinstance(payload, Mapping):
        return None
    err = payload.get("error")
    if isinstance(err, Mapping):
        return err
    if isinstance(err, str) and err:
        return {"message": err}
    return None


def error_status(err: Mapping[str, Any] | None) -> int | None:
    """An error object's numeric code (429 or "429"); None when it has none."""
    code = None if err is None else err.get("code")
    if isinstance(code, bool):
        return None
    if isinstance(code, int):
        return code
    if isinstance(code, str) and code.strip().isdigit():
        return int(code)
    return None


def retry_after_seconds(headers: httpx.Headers) -> float | None:
    """A numeric Retry-After header in seconds; None when it is absent or a date."""
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def scrub(text: str, secret: str) -> str:
    """`text` on one line, with the key replaced and at most DETAIL_LIMIT characters."""
    if secret:
        text = text.replace(secret, REDACTED)
    text = " ".join(text.split())
    return text if len(text) <= DETAIL_LIMIT else text[: DETAIL_LIMIT - 3] + "..."


def describe_error(status: int | None, err: Mapping[str, Any] | None, secret: str) -> str:
    """A short, key-free description: "HTTP 400 from DeepInfra: message (raw detail)"."""
    head = f"HTTP {status}" if status is not None else "error"
    text = ""
    if err is not None:
        message = err.get("message")
        text = str(message) if message else ""
        metadata = err.get("metadata")
        if isinstance(metadata, Mapping):
            provider = metadata.get("provider_name")
            if provider:
                head += f" from {provider}"
            raw = metadata.get("raw")
            if raw:
                raw_text = raw if isinstance(raw, str) else json.dumps(raw, default=str)
                text = f"{text} ({raw_text})" if text else raw_text
    return scrub(f"{head}: {text}" if text else head, secret)


def fatal_for(status: int | None) -> type[ProviderError] | None:
    """The error a status ends the run with; None for a transient one (408, 429, 5xx, or no
    status at all), which is retried."""
    if status is None:
        return None
    if status in FATAL_BY_STATUS:
        return FATAL_BY_STATUS[status]
    if 400 <= status < 500 and status not in (408, 429):
        return ProviderConfigError
    return None


def concerns_structured_output(err: Mapping[str, Any] | None) -> bool:
    """Whether a 400's parsed error is about the structured-output request: its `param` is
    response_format, or its message or metadata (OpenRouter puts the upstream provider's
    own error in metadata.raw) names it."""
    if err is None:
        return False
    if err.get("param") == "response_format":
        return True
    parts = [str(err.get("message") or "")]
    metadata = err.get("metadata")
    if metadata is not None:
        parts.append(json.dumps(metadata, default=str))
    text = " ".join(parts).lower()
    return any(marker in text for marker in STRUCTURED_OUTPUT_MARKERS)


def response_format(call_kind: CallKind, mode: str) -> dict[str, Any]:
    """The `response_format` for a call: the kind's strict schema, or plain JSON."""
    if mode == JSON_OBJECT:
        return {"type": JSON_OBJECT}
    name, schema = SCHEMAS[call_kind]
    return {
        "type": JSON_SCHEMA,
        "json_schema": {"name": name, "strict": True, "schema": copy.deepcopy(schema)},
    }


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


@dataclass(frozen=True)
class _Transient:
    """A failure worth retrying: why, a short detail, and the server's Retry-After."""

    reason: FailureReason
    detail: str
    retry_after: float | None = None


class _FallBack:
    """A 400 rejecting structured output: switch to json_object and resend."""


_FALL_BACK: Final = _FallBack()

_Outcome = dict[str, Any] | _Transient | _FallBack

# --- The provider -----------------------------------------------------------------------


class OpenRouterProvider:
    """Answers CallRequests through OpenRouter's chat completions endpoint.

    `capabilities` default to the model's entry in `models.py`. `transport` replaces the
    network (tests pass an httpx.MockTransport); `sleep` and `clock` replace the retry wait
    and the latency clock. Call `close()` when done (or use it as a context manager).
    """

    name = "live"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        capabilities: ModelCapabilities | None = None,
        config: ClientConfig = DEFAULT_CONFIG,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        check_key(api_key, "OPENROUTER_API_KEY")
        if not model:
            raise ProviderConfigError("no model id is set (SIM_MODEL)")
        self.model = model
        self.capabilities = capabilities if capabilities is not None else capabilities_for(model)
        self.config = config
        self._secret = SecretStr(api_key)
        self._sleep = sleep
        self._clock = clock
        self._mode = JSON_SCHEMA if self.capabilities.strict_schema else JSON_OBJECT
        self._fell_back = False
        self._mode_lock = threading.Lock()
        self._closed = False
        self._client = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(config.read_timeout, connect=config.connect_timeout),
            headers={"Authorization": f"Bearer {api_key}", "X-Title": config.title},
        )
        self._pool = ThreadPoolExecutor(
            max_workers=config.concurrency, thread_name_prefix="openrouter"
        )

    def __repr__(self) -> str:
        return f"OpenRouterProvider(model={self.model!r}, output_mode={self._mode!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @property
    def output_mode(self) -> str:
        """The structured-output mode: json_schema, or json_object once the model has
        rejected strict output (or when its flags say it lacks it)."""
        return self._mode

    @property
    def fell_back(self) -> bool:
        """Whether this provider switched from json_schema to json_object."""
        return self._fell_back

    def body(self, request: CallRequest) -> dict[str, Any]:
        """The JSON body this provider sends for `request` in its current mode."""
        return self._body(request, self._mode)

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        """One reply per request, in request order. Raises the first (in request order)
        fatal ProviderError any request hit, once the other calls have finished or been
        cancelled; calls still retrying stop at their next resend."""
        if self._closed:
            raise RuntimeError("the OpenRouter provider is closed")
        if not requests:
            return []
        stop = threading.Event()
        futures = [self._pool.submit(self._call_one, request, stop) for request in requests]
        done, _ = wait(futures, return_when=FIRST_EXCEPTION)
        if any(future.exception() is not None for future in done):
            stop.set()
            for future in futures:
                future.cancel()
            wait(futures)
            finished = [f for f in futures if not f.cancelled()]
            for future in finished:
                if (error := future.exception()) is not None:
                    error.replies = tuple(f.result() for f in finished if f.exception() is None)
                    raise error
        return [future.result() for future in futures]

    def close(self) -> None:
        """Shut the thread pool and the HTTP client. Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._client.close()

    def complete_json(
        self,
        messages: Sequence[Mapping[str, str]],
        name: str,
        schema: Mapping[str, Any],
        *,
        max_tokens: int,
        temperature: float,
    ) -> tuple[str, float | None]:
        """One call outside a run (the run report): the reply text, under `schema` where the
        model takes strict output, and its cost. Sent with this model's own flags (provider
        pinning, thinking off). Any failure raises a ProviderError; nothing is retried, so
        a failed report costs at most one call."""
        caps = self.capabilities
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(m) for m in messages],
            "max_tokens": max_tokens,
            "response_format": (
                {
                    "type": JSON_SCHEMA,
                    "json_schema": {"name": name, "strict": True, "schema": dict(schema)},
                }
                if caps.strict_schema
                else {"type": JSON_OBJECT}
            ),
            "usage": {"include": True},
        }
        if caps.temperature:
            body["temperature"] = temperature
        if caps.provider_order:
            body["provider"] = {
                "order": list(caps.provider_order),
                "allow_fallbacks": caps.allow_fallbacks,
            }
        if caps.reasoning_off:
            body["reasoning"] = {"effort": "none"}
        secret = self._secret.get_secret_value()
        try:
            response = self._client.post(OPENROUTER_URL, json=body)
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenRouter could not be reached ({type(exc).__name__})") from exc
        payload = parse_body(response)
        err = error_object(payload)
        if not response.is_success or err is not None:
            status = response.status_code if not response.is_success else error_status(err)
            raise (fatal_for(status) or ProviderError)(
                f"OpenRouter {describe_error(status, err, secret)} (model {self.model})"
            )
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            content = None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(f"OpenRouter returned an empty reply (model {self.model})")
        usage = payload.get("usage")
        return content, _float(usage.get("cost")) if isinstance(usage, Mapping) else None

    # --- One call ---------------------------------------------------------------------

    def _body(self, request: CallRequest, mode: str) -> dict[str, Any]:
        caps = self.capabilities
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "max_tokens": request.max_tokens,
        }
        if caps.temperature:
            body["temperature"] = request.temperature
            body["top_p"] = request.top_p
        if caps.seed:
            body["seed"] = request.seed
        body["response_format"] = response_format(request.call_kind, mode)
        if caps.logprobs:
            body["logprobs"] = True
            body["top_logprobs"] = TOP_LOGPROBS
        if caps.provider_order:
            body["provider"] = {
                "order": list(caps.provider_order),
                "allow_fallbacks": caps.allow_fallbacks,
            }
        if caps.reasoning_off:
            body["reasoning"] = {"effort": "none"}
        body["usage"] = {"include": True}
        return body

    def _call_one(self, request: CallRequest, stop: threading.Event) -> RawReply:
        start = self._clock()
        retries = 0
        while True:
            mode = self._mode
            try:
                outcome = self._send(request, mode)
            except ProviderError:
                stop.set()
                raise
            if isinstance(outcome, _FallBack):
                self._fall_back()
                continue
            if isinstance(outcome, _Transient):
                if retries >= self.config.retries:
                    detail = f"{outcome.detail} (after {retries} retries)"
                    return self._reply(request, start, error=outcome.reason, error_detail=detail)
                self._sleep(self._delay(retries, outcome.retry_after))
                retries += 1
                if stop.is_set():
                    detail = f"{outcome.detail} (not resent: another call in the batch failed)"
                    return self._reply(request, start, error=outcome.reason, error_detail=detail)
                continue
            return self._reply(request, start, **outcome)

    def _send(self, request: CallRequest, mode: str) -> _Outcome:
        try:
            response = self._client.post(OPENROUTER_URL, json=self._body(request, mode))
        except httpx.TimeoutException as exc:
            return _Transient(FailureReason.TIMEOUT, f"timed out ({type(exc).__name__})")
        except httpx.RequestError as exc:
            return _Transient(FailureReason.PROVIDER_ERROR, f"network error ({type(exc).__name__})")
        status: int | None = response.status_code
        payload = parse_body(response)
        err = error_object(payload)
        if response.is_success:
            if err is None:
                if not isinstance(payload, Mapping):
                    detail = f"HTTP {status}: the reply was not a JSON object"
                    return _Transient(FailureReason.PROVIDER_ERROR, detail)
                return self._parse(payload, request, mode)
            status = error_status(err)  # a 200 carrying an error: classify by its code
        return self._failure(status, err, mode, retry_after_seconds(response.headers))

    def _failure(
        self,
        status: int | None,
        err: Mapping[str, Any] | None,
        mode: str,
        retry_after: float | None,
    ) -> _Transient | _FallBack:
        """Classify a failed response by status and parsed error; raise if it is fatal."""
        detail = describe_error(status, err, self._secret.get_secret_value())
        if status == 400 and mode == JSON_SCHEMA and concerns_structured_output(err):
            return _FALL_BACK
        fatal = fatal_for(status)
        if fatal is not None:
            raise fatal(f"OpenRouter {detail} (model {self.model})")
        reason = FailureReason.TIMEOUT if status == 408 else FailureReason.PROVIDER_ERROR
        return _Transient(reason, detail, retry_after)

    def _parse(self, payload: Mapping[str, Any], request: CallRequest, mode: str) -> dict:
        """RawReply fields from a successful body; an empty reply is a PROVIDER_ERROR
        reply, not retried (it may have been billed), with its usage kept."""
        usage = payload.get("usage")
        usage = usage if isinstance(usage, Mapping) else {}
        fields: dict[str, Any] = {
            "model": str(payload.get("model") or self.model),
            "provider_served": str(payload.get("provider") or ""),
            "output_mode": mode,
            "tokens_in": _int(usage.get("prompt_tokens")),
            "tokens_out": _int(usage.get("completion_tokens")),
            "cost": _float(usage.get("cost")),
        }
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
            return {**fields, "error": FailureReason.PROVIDER_ERROR, "error_detail": "no choices"}
        choice = choices[0]
        message = choice.get("message")
        content = message.get("content") if isinstance(message, Mapping) else None
        if not isinstance(content, str) or not content.strip():
            finish = scrub(str(choice.get("finish_reason")), self._secret.get_secret_value())
            detail = f"empty content (finish_reason {finish})"
            return {**fields, "error": FailureReason.PROVIDER_ERROR, "error_detail": detail}
        top5 = None
        if request.call_kind is CallKind.DECIDE:
            top5 = extract_action_top5(choice.get("logprobs"))
        return {**fields, "text": content, "action_top5": top5}

    def _reply(self, request: CallRequest, start: float, **fields: Any) -> RawReply:
        fields.setdefault("text", None)
        fields.setdefault("model", self.model)
        fields.setdefault("output_mode", self._mode)
        latency_ms = max(0, round((self._clock() - start) * 1000))
        return RawReply(key=request.key, latency_ms=latency_ms, **fields)

    def _delay(self, retries: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, self.config.max_retry_after)
        backoff = self.config.backoff
        return backoff[min(retries, len(backoff) - 1)] if backoff else 0.0

    def _fall_back(self) -> None:
        with self._mode_lock:
            if self._mode == JSON_SCHEMA:
                self._mode = JSON_OBJECT
                self._fell_back = True
                log.warning(
                    "%s rejected strict json_schema output; using json_object from now on",
                    self.model,
                )
