"""The live OpenRouter client, against httpx.MockTransport only: no test opens a network
connection or reads a key."""

import json
import threading
import time
from pathlib import Path

import httpx
import pytest

from sandbox.domain.decision import SCHEMAS, CallKind, CallRequest, FailureReason, Message
from sandbox.providers.errors import (
    AuthError,
    CreditError,
    ModelNotFoundError,
    ProviderConfigError,
    ProviderError,
)
from sandbox.providers.models import (
    CAPABILITIES,
    DEFAULT_CAPABILITIES,
    ModelCapabilities,
    capabilities_for,
)
from sandbox.providers.openrouter import (
    JSON_OBJECT,
    JSON_SCHEMA,
    OPENROUTER_URL,
    ClientConfig,
    OpenRouterProvider,
)
from sandbox.settings import ENV_FILE, Settings

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "openrouter"
REPO_ROOT = Path(__file__).resolve().parents[1]
KEY = "sk-or-v1-TESTONLY-0123456789abcdef0123456789abcdef"  # gitleaks:allow (fake test key)
MODEL = "deepseek/deepseek-v4.1-flash"
CLIENT_ENV = (
    "OPENROUTER_CONCURRENCY",
    "SPEND_CAP_USD",
    "CONNECT_TIMEOUT_S",
    "READ_TIMEOUT_S",
    "CALL_LOG_DIR",
)


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_request(agent_id=1, kind=CallKind.DECIDE, tick=5, attempt=1, seed=7):
    return CallRequest(
        agent_id=agent_id,
        tick=tick,
        call_kind=kind,
        attempt=attempt,
        messages=(
            Message("system", "You are a resident of a Kuala Lumpur neighbourhood."),
            Message("user", f"Agent A{agent_id}: a road near your home is closed. Reply in JSON."),
        ),
        prompt_hash=f"hash-{agent_id}",
        prompt_version="test",
        trigger=None,
        seed=seed,
        max_tokens=400 if kind is CallKind.DECIDE else 250,
    )


def respond(body, status=200, headers=None):
    """A handler step answering with a fresh response (a Response is sent only once).
    `body` is a fixture name or a JSON-able object."""
    data = load(body) if isinstance(body, str) else body
    return lambda request: httpx.Response(status, json=data, headers=headers)


def fail(exc_type):
    """A handler step raising an httpx transport error."""

    def step(request):
        raise exc_type("simulated", request=request)

    return step


class Script:
    """A MockTransport handler that answers with `steps` in order (the last one repeats)
    and records each request's URL, headers and JSON body."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []
        self.lock = threading.Lock()

    def __call__(self, request):
        with self.lock:
            self.requests.append(request)
            step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        return step(request)

    @property
    def bodies(self):
        return [json.loads(r.content) for r in self.requests]


def make_provider(handler, sleeps=None, clock=time.perf_counter, **kwargs):
    sleep = sleeps.append if sleeps is not None else (lambda seconds: None)
    return OpenRouterProvider(
        KEY,
        kwargs.pop("model", MODEL),
        transport=httpx.MockTransport(handler),
        sleep=sleep,
        clock=clock,
        **kwargs,
    )


def ticking(*values):
    """A clock returning `values` in order."""
    return iter(values).__next__


# --- Request body -----------------------------------------------------------------------


def test_body_has_thinking_off_pinned_providers_usage_and_seed():
    """The pinned model's body: messages as role/content, max_tokens, temperature 1.0 and
    top_p 0.9, the seed, strict json_schema, providers DeepInfra then CoreWeave with
    fallbacks off, reasoning effort none, and usage included; no logprobs (the probe found
    neither provider returns them for this model)."""
    request = make_request()
    with make_provider(Script(respond("decide_ok.json"))) as provider:
        body = provider.body(request)

    assert body["model"] == MODEL
    assert body["messages"] == [{"role": m.role, "content": m.content} for m in request.messages]
    assert body["max_tokens"] == 400
    assert body["temperature"] == 1.0
    assert body["top_p"] == 0.9
    assert body["seed"] == 7
    assert "logprobs" not in body and "top_logprobs" not in body
    assert body["provider"] == {"order": ["DeepInfra", "CoreWeave"], "allow_fallbacks": False}
    assert body["reasoning"] == {"effort": "none"}
    assert body["usage"] == {"include": True}


@pytest.mark.parametrize("kind", list(CallKind))
def test_response_format_is_the_strict_schema_for_the_call_kind(kind):
    """Both call kinds send response_format json_schema, strict, with the name and schema
    the domain's SCHEMAS give for that kind."""
    name, schema = SCHEMAS[kind]
    with make_provider(Script(respond("decide_ok.json"))) as provider:
        body = provider.body(make_request(kind=kind))

    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": name, "strict": True, "schema": schema},
    }


def test_schema_is_not_pasted_into_the_messages():
    """The messages sent are exactly the request's: no schema text is added to the prompt."""
    request = make_request()
    with make_provider(Script(respond("decide_ok.json"))) as provider:
        body = provider.body(request)

    assert len(body["messages"]) == len(request.messages)
    assert all("additionalProperties" not in m["content"] for m in body["messages"])


def test_capabilities_without_logprobs_seed_temperature_or_reasoning_omit_those_keys():
    """A model flagged without logprobs, seed, temperature and the reasoning switch, and
    with no pinned providers, gets none of those keys (nor top_p)."""
    caps = ModelCapabilities(logprobs=False, seed=False, temperature=False, reasoning_off=False)
    with make_provider(Script(respond("decide_ok.json")), capabilities=caps) as provider:
        body = provider.body(make_request())

    for key in ("logprobs", "top_logprobs", "seed", "temperature", "top_p", "reasoning"):
        assert key not in body
    assert "provider" not in body
    assert body["usage"] == {"include": True}
    assert body["response_format"]["type"] == "json_schema"


def test_unknown_model_gets_default_capabilities_without_pinning():
    """An unknown model gets every feature on except token probabilities (many routes reject
    them, which would end a swapped-in model's run) and no provider pinning."""
    assert capabilities_for("someone/unknown-model") == DEFAULT_CAPABILITIES
    assert DEFAULT_CAPABILITIES.provider_order == ()
    assert CAPABILITIES[MODEL].provider_order == ("DeepInfra", "CoreWeave")
    with make_provider(Script(respond("decide_ok.json")), model="someone/unknown-model") as p:
        body = p.body(make_request())

    assert "provider" not in body
    assert "logprobs" not in body


def test_model_without_strict_schema_starts_in_json_object_mode():
    """A model flagged without strict schema sends response_format json_object from the
    start, and that is not a fallback."""
    caps = ModelCapabilities(strict_schema=False)
    with make_provider(Script(respond("decide_ok.json")), capabilities=caps) as provider:
        assert provider.body(make_request())["response_format"] == {"type": "json_object"}
        assert provider.output_mode == JSON_OBJECT
        assert provider.fell_back is False


def test_request_goes_to_openrouter_with_bearer_key_and_title():
    """The call is a POST to the chat completions URL with the key as a Bearer token, the
    X-Title header, and the body that body() builds."""
    script = Script(respond("decide_ok.json"))
    request = make_request()
    with make_provider(script) as provider:
        provider.decide_batch([request])
        expected_body = provider.body(request)

    sent = script.requests[0]
    assert sent.method == "POST"
    assert str(sent.url) == OPENROUTER_URL
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert sent.headers["x-title"] == "FYP sandbox"
    assert script.bodies[0] == expected_body


# --- Successful replies -----------------------------------------------------------------


def test_success_reply_carries_content_provider_tokens_cost_latency_and_top5():
    """A 200 reply gives the content as text, the serving provider, prompt and completion
    tokens, the cost, the latency from the injected clock (1.25 s -> 1250 ms), the output
    mode and the top-5 action probabilities, with move_to first."""
    sleeps = []
    request = make_request()
    script = Script(respond("decide_ok.json"))
    with make_provider(script, sleeps, clock=ticking(100.0, 101.25)) as provider:
        [reply] = provider.decide_batch([request])

    data = load("decide_ok.json")
    assert reply.key == request.key
    assert reply.text == data["choices"][0]["message"]["content"]
    assert reply.error is None
    assert reply.model == MODEL
    assert reply.provider_served == "DeepInfra"
    assert reply.output_mode == JSON_SCHEMA
    assert (reply.tokens_in, reply.tokens_out) == (812, 47)
    assert reply.cost == pytest.approx(0.00027)
    assert reply.latency_ms == 1250
    assert [name for name, _ in reply.action_top5] == [
        "move_to",
        "avoid",
        "do_nothing",
        "talk_to",
        "share_news",
    ]
    assert sum(p for _, p in reply.action_top5) == pytest.approx(1.0)
    assert sleeps == []


def test_success_without_logprobs_has_no_top5():
    """A reply without logprobs parses normally with action_top5 None."""
    with make_provider(Script(respond("decide_no_logprobs.json"))) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert reply.text is not None
    assert reply.error is None
    assert reply.provider_served == "CoreWeave"
    assert reply.action_top5 is None


def test_reflection_reply_has_no_top5():
    """A reflection call returns its text, tokens and cost, and never action
    probabilities."""
    request = make_request(kind=CallKind.REFLECT)
    with make_provider(Script(respond("reflect_ok.json"))) as provider:
        [reply] = provider.decide_batch([request])

    assert reply.key == (5, 1, "reflect", 1)
    assert json.loads(reply.text)["reflection"].startswith("Two days")
    assert (reply.tokens_in, reply.tokens_out, reply.cost) == (640, 24, pytest.approx(0.00019))
    assert reply.action_top5 is None


def test_reply_without_model_or_usage_falls_back_to_the_configured_model():
    """A reply that names no model, no provider and no usage gives the configured model,
    an empty provider and no tokens or cost."""
    data = load("decide_ok.json")
    for key in ("model", "provider", "usage"):
        del data[key]
    with make_provider(Script(respond(data))) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert reply.model == MODEL
    assert reply.provider_served == ""
    assert (reply.tokens_in, reply.tokens_out, reply.cost) == (None, None, None)
    assert reply.text is not None


def test_empty_batch_gives_no_replies():
    """An empty batch sends nothing and returns an empty list."""
    script = Script(respond("decide_ok.json"))
    with make_provider(script) as provider:
        assert provider.decide_batch([]) == []
    assert script.requests == []


# --- The structured-output fallback -----------------------------------------------------


def test_response_format_400_switches_to_json_object_for_good():
    """A 400 naming response_format in json_schema mode switches the provider to
    json_object, resends that request at once (no sleep, not a retry) and stays switched:
    the next batch goes straight out as json_object, and fell_back is True."""
    sleeps = []

    def handler(request):
        if json.loads(request.content)["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json=load("error_response_format.json"))
        return httpx.Response(200, json=load("decide_ok.json"))

    script = Script(handler)
    with make_provider(script, sleeps) as provider:
        [first] = provider.decide_batch([make_request(agent_id=1)])
        [second] = provider.decide_batch([make_request(agent_id=2)])
        assert provider.fell_back is True
        assert provider.output_mode == JSON_OBJECT

    types = [body["response_format"]["type"] for body in script.bodies]
    assert types == ["json_schema", "json_object", "json_object"]
    assert first.error is None and first.output_mode == JSON_OBJECT
    assert second.error is None and second.output_mode == JSON_OBJECT
    assert sleeps == []


def test_response_format_400_in_json_object_mode_is_a_config_error():
    """Once in json_object mode there is nothing to fall back to: the same 400 raises
    ProviderConfigError after one call."""
    script = Script(respond("error_response_format.json", status=400))
    caps = ModelCapabilities(strict_schema=False)
    with make_provider(script, capabilities=caps) as provider:
        with pytest.raises(ProviderConfigError):
            provider.decide_batch([make_request()])

    assert len(script.requests) == 1


# --- Fatal errors -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fixture", "status", "error", "code"),
    [
        ("error_auth.json", 401, AuthError, "auth"),
        ("error_forbidden.json", 403, AuthError, "auth"),
        ("error_credit.json", 402, CreditError, "credit"),
        ("error_model.json", 404, ModelNotFoundError, "model_not_found"),
        ("error_bad_param.json", 400, ProviderConfigError, "provider_config"),
    ],
)
@pytest.mark.expected("error", "code")
def test_fatal_statuses_raise_typed_errors_without_retrying(fixture, status, error, code):
    """401 and 403 raise AuthError, 402 CreditError, 404 ModelNotFoundError and a 400 not
    about structured output ProviderConfigError, each after a single call with no sleep."""
    sleeps = []
    script = Script(respond(fixture, status=status))
    with make_provider(script, sleeps) as provider:
        with pytest.raises(error) as raised:
            provider.decide_batch([make_request()])

    assert raised.value.code == code
    assert f"HTTP {status}" in str(raised.value)
    assert len(script.requests) == 1
    assert sleeps == []


def test_200_carrying_a_fatal_error_code_raises():
    """A 200 whose body is an error object with code 401 is classified by that code:
    AuthError."""
    body = {"error": {"code": 401, "message": "User not found."}}
    with make_provider(Script(respond(body))) as provider:
        with pytest.raises(AuthError):
            provider.decide_batch([make_request()])


def test_fatal_error_in_a_batch_raises_and_the_provider_stays_usable():
    """One request in a batch of four hitting 401 makes decide_batch raise AuthError, which
    carries the three replies that did finish (they were paid for); the provider's pool
    still answers the next batch."""

    def handler(request):
        if "Agent A2:" in request.content.decode():
            return httpx.Response(401, json=load("error_auth.json"))
        return httpx.Response(200, json=load("decide_ok.json"))

    with make_provider(Script(handler)) as provider:
        with pytest.raises(AuthError) as caught:
            provider.decide_batch([make_request(agent_id=i) for i in range(4)])
        replies = provider.decide_batch([make_request(agent_id=5)])

    assert sorted(r.key[1] for r in caught.value.replies) == [0, 1, 3]

    assert replies[0].error is None


# --- Transient errors and retries -------------------------------------------------------


def test_429_honours_retry_after_then_succeeds():
    """A 429 with Retry-After: 3 waits 3.0 s (not the 2.0 s backoff) and the resend's 200
    gives a normal reply."""
    sleeps = []
    script = Script(
        respond("error_rate_limited.json", status=429, headers={"Retry-After": "3"}),
        respond("decide_ok.json"),
    )
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert sleeps == [3.0]
    assert reply.error is None
    assert reply.text is not None
    assert len(script.requests) == 2


def test_retry_after_is_capped():
    """A Retry-After of 120 s waits only max_retry_after (30 s)."""
    sleeps = []
    script = Script(
        respond("error_rate_limited.json", status=429, headers={"Retry-After": "120"}),
        respond("decide_ok.json"),
    )
    with make_provider(script, sleeps) as provider:
        provider.decide_batch([make_request()])

    assert sleeps == [30.0]


def test_server_errors_give_provider_error_after_two_retries():
    """500 three times: exactly two retries, after 2.0 s and 8.0 s, then a PROVIDER_ERROR
    reply with no text and a short detail."""
    sleeps = []
    script = Script(respond("error_server.json", status=500))
    request = make_request()
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([request])

    assert len(script.requests) == 3
    assert sleeps == [2.0, 8.0]
    assert reply.key == request.key
    assert reply.text is None
    assert reply.error is FailureReason.PROVIDER_ERROR
    assert "HTTP 500" in reply.error_detail and "after 2 retries" in reply.error_detail
    assert len(reply.error_detail) <= 300


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (408, FailureReason.TIMEOUT),
        (429, FailureReason.PROVIDER_ERROR),
        (502, FailureReason.PROVIDER_ERROR),
        (503, FailureReason.PROVIDER_ERROR),
    ],
)
@pytest.mark.expected("reason")
def test_transient_statuses_are_retried_then_returned(status, reason):
    """408, 429, 502 and 503 are each retried twice, then returned as a reply: TIMEOUT for
    408, PROVIDER_ERROR otherwise."""
    sleeps = []
    script = Script(respond({"error": {"code": status, "message": "busy"}}, status=status))
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert len(script.requests) == 3
    assert reply.error is reason
    assert reply.text is None


def test_timeouts_give_a_timeout_reply():
    """A read timeout on every attempt: two retries after 2.0 s and 8.0 s, then a TIMEOUT
    reply."""
    sleeps = []
    script = Script(fail(httpx.ReadTimeout))
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert len(script.requests) == 3
    assert sleeps == [2.0, 8.0]
    assert reply.error is FailureReason.TIMEOUT
    assert reply.text is None
    assert "ReadTimeout" in reply.error_detail


def test_network_error_gives_a_provider_error_reply():
    """A connection error on every attempt ends as a PROVIDER_ERROR reply after the
    retries."""
    script = Script(fail(httpx.ConnectError))
    with make_provider(script, []) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert len(script.requests) == 3
    assert reply.error is FailureReason.PROVIDER_ERROR


def test_timeout_then_success_recovers():
    """A timeout followed by a 200 gives a normal reply after one 2.0 s wait."""
    sleeps = []
    script = Script(fail(httpx.ConnectTimeout), respond("decide_ok.json"))
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert sleeps == [2.0]
    assert reply.error is None


def test_200_carrying_an_error_object_is_classified_by_its_code():
    """A 200 whose body carries error code 502 (an upstream failure) is transient: retried
    twice, then a PROVIDER_ERROR reply naming the upstream error."""
    sleeps = []
    script = Script(respond("error_in_200.json"))
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert len(script.requests) == 3
    assert sleeps == [2.0, 8.0]
    assert reply.error is FailureReason.PROVIDER_ERROR
    assert "HTTP 502 from DeepInfra" in reply.error_detail


def test_empty_choices_is_a_provider_error_without_retry():
    """A 200 with no choices is a PROVIDER_ERROR reply at once (it may have been billed, so
    it is not resent), keeping its tokens and cost."""
    sleeps = []
    script = Script(respond("empty_choices.json"))
    with make_provider(script, sleeps) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert len(script.requests) == 1
    assert sleeps == []
    assert reply.text is None
    assert reply.error is FailureReason.PROVIDER_ERROR
    assert (reply.tokens_in, reply.cost) == (812, pytest.approx(0.0002))


def test_empty_content_is_a_provider_error():
    """A 200 whose message content is empty is a PROVIDER_ERROR reply, not resent."""
    data = load("decide_ok.json")
    data["choices"][0]["message"]["content"] = ""
    script = Script(respond(data))
    with make_provider(script, []) as provider:
        [reply] = provider.decide_batch([make_request()])

    assert len(script.requests) == 1
    assert reply.error is FailureReason.PROVIDER_ERROR
    assert "empty content" in reply.error_detail


# --- Concurrency ------------------------------------------------------------------------


def test_replies_keep_request_order_under_concurrency():
    """Eight requests with concurrency 8, answered slowest-first by the mock: the calls
    overlap, and the replies still come back in request order, each with its own key and
    content."""
    in_flight = 0
    peak = 0
    lock = threading.Lock()

    def handler(request):
        nonlocal in_flight, peak
        agent = int(request.content.decode().split("Agent A", 1)[1].split(":", 1)[0])
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.02 * (8 - agent))
        with lock:
            in_flight -= 1
        data = load("decide_ok.json")
        data["choices"][0]["message"]["content"] = json.dumps({"agent": agent})
        return httpx.Response(200, json=data)

    requests = [make_request(agent_id=i) for i in range(8)]
    with make_provider(Script(handler), config=ClientConfig(concurrency=8)) as provider:
        replies = provider.decide_batch(requests)

    assert [r.key for r in replies] == [r.key for r in requests]
    assert [json.loads(r.text)["agent"] for r in replies] == list(range(8))
    assert peak > 1


# --- The key never leaks ----------------------------------------------------------------


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404])
def test_key_never_appears_in_raised_errors(status):
    """Even when the error body echoes the key, the raised error's message and repr carry
    "[redacted]" instead of the key."""
    body = {"error": {"code": status, "message": f"Rejected key {KEY}", "metadata": {}}}
    with make_provider(Script(respond(body, status=status))) as provider:
        with pytest.raises(ProviderError) as raised:
            provider.decide_batch([make_request()])

    assert KEY not in str(raised.value)
    assert KEY not in repr(raised.value)
    assert "[redacted]" in str(raised.value)


def test_key_never_appears_in_reply_details_or_reprs():
    """A transient error echoing the key gives an error_detail without it, and the
    provider's repr, config and attributes never show it."""
    body = {"error": {"code": 500, "message": f"Upstream saw {KEY}"}}
    with make_provider(Script(respond(body, status=500)), []) as provider:
        [reply] = provider.decide_batch([make_request()])
        shown = [repr(provider), repr(provider.config), repr(vars(provider)), repr(reply)]

    assert KEY not in reply.error_detail
    assert all(KEY not in text for text in shown)


def test_missing_key_or_model_fails_loudly():
    """No key raises AuthError and no model raises ProviderConfigError, before any call."""
    with pytest.raises(AuthError):
        OpenRouterProvider("", MODEL, transport=httpx.MockTransport(Script()))
    with pytest.raises(ProviderConfigError):
        OpenRouterProvider(KEY, "", transport=httpx.MockTransport(Script()))


@pytest.mark.parametrize(
    "bad_key",
    [KEY + "\n", " " + KEY, KEY[:10] + chr(0x2019) + KEY[10:]],
    ids=["newline", "space", "curly-quote"],
)
def test_key_a_header_cannot_hold_is_an_auth_error_that_does_not_quote_it(bad_key):
    """A key with a line break, a space or a non-ASCII character raises AuthError before any
    call, and the message does not quote the key."""
    script = Script(respond("decide_ok.json"))
    with pytest.raises(AuthError) as raised:
        OpenRouterProvider(bad_key, MODEL, transport=httpx.MockTransport(script))

    assert KEY[10:] not in str(raised.value)
    assert script.requests == []


# --- Lifecycle --------------------------------------------------------------------------


def test_close_is_safe_twice_and_ends_the_provider():
    """close() can be called twice; a batch after close raises RuntimeError."""
    provider = make_provider(Script(respond("decide_ok.json")))
    provider.close()
    provider.close()

    with pytest.raises(RuntimeError):
        provider.decide_batch([make_request()])


@pytest.mark.parametrize(
    "kwargs",
    [{"concurrency": 0}, {"retries": -1}, {"read_timeout": 0}, {"connect_timeout": -1.0}],
)
def test_client_config_rejects_impossible_values(kwargs):
    """Concurrency below 1, negative retries and non-positive timeouts raise ValueError."""
    with pytest.raises(ValueError):
        ClientConfig(**kwargs)


# --- Settings ---------------------------------------------------------------------------


def test_client_settings_have_their_defaults(monkeypatch):
    """Without an env file or variables: concurrency 8, spend cap $2, timeouts 10 s and
    30 s, call logs in data/calls."""
    for name in CLIENT_ENV:
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)

    assert settings.openrouter_concurrency == 8
    assert settings.spend_cap_usd == 2.0
    assert settings.connect_timeout_s == 10.0
    assert settings.read_timeout_s == 30.0
    assert settings.call_log_dir == Path("data/calls")


def test_client_settings_read_the_environment(monkeypatch):
    """Environment variables set the client settings, and ClientConfig.from_settings
    carries concurrency and timeouts over with the retry defaults."""
    monkeypatch.setenv("OPENROUTER_CONCURRENCY", "4")
    monkeypatch.setenv("SPEND_CAP_USD", "1.5")
    monkeypatch.setenv("CONNECT_TIMEOUT_S", "5")
    monkeypatch.setenv("READ_TIMEOUT_S", "20")
    settings = Settings(_env_file=None)

    config = ClientConfig.from_settings(settings)

    assert settings.spend_cap_usd == 1.5
    assert (config.concurrency, config.connect_timeout, config.read_timeout) == (4, 5.0, 20.0)
    assert (config.retries, config.backoff) == (2, (2.0, 8.0))


def test_env_file_resolves_against_the_repository_root():
    """Settings look for .env at the repository root, not in the working directory."""
    assert ENV_FILE == REPO_ROOT / ".env"
    assert Settings.model_config["env_file"] == ENV_FILE
    assert ENV_FILE.is_absolute()
