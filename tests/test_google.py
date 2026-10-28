"""The judge's Google client, against httpx.MockTransport only: no test opens a network
connection or reads a key."""

import json

import httpx
import pytest

from sandbox.domain.decision import Message
from sandbox.providers.errors import (
    AuthError,
    CreditError,
    ModelNotFoundError,
    ProviderConfigError,
    ProviderError,
)
from sandbox.providers.google import GOOGLE_URL, GoogleJudge, JudgeReply

KEY = "AIza-TESTONLY-0123456789abcdefghijklmnop"  # gitleaks:allow (fake test key)
MESSAGES = (
    Message("system", "You grade a simulated resident's reply."),
    Message("user", 'Reply: {"action": "avoid"}. Is it in character?'),
)
VERDICT_SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}, "reason": {"type": "string"}},
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}
SUCCESS = {
    "id": "chatcmpl-judge-1",
    "object": "chat.completion",
    "created": 1761609600,
    "model": "gemini-3.1-flash-lite",
    "choices": [
        {
            "index": 0,
            "message": {
                "role": "assistant",
                "content": '{"verdict": "pass", "reason": "Plain English, in character."}',
            },
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 420, "completion_tokens": 18, "total_tokens": 438},
}


def google_error(code, message, status, reason=None):
    """An error body as Google's OpenAI-compatible endpoint sends it: a one-element list."""
    err = {"code": code, "message": message, "status": status}
    if reason:
        err["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}]
    return [{"error": err}]


class Script:
    """A MockTransport handler answering with `steps` in order (the last repeats) and
    recording each request."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        return step(request)


def respond(body, status=200):
    return lambda request: httpx.Response(status, json=body)


def make_judge(script, sleeps=None, **kwargs):
    sleep = sleeps.append if sleeps is not None else (lambda seconds: None)
    return GoogleJudge(KEY, transport=httpx.MockTransport(script), sleep=sleep, **kwargs)


def test_judge_success_sends_bare_model_temperature_zero_and_schema():
    """A judged reply: the request goes to Google's OpenAI-compatible URL with the Bearer
    key, the model id without "google/", temperature 0 and a strict json_schema; the reply
    gives the text, both token counts and the latency from the injected clock (750 ms)."""
    script = Script(respond(SUCCESS))
    with make_judge(script, clock=iter([3.0, 3.75]).__next__) as judge:
        reply = judge.judge(MESSAGES, schema=VERDICT_SCHEMA)

    assert reply == JudgeReply(
        text=SUCCESS["choices"][0]["message"]["content"],
        tokens_in=420,
        tokens_out=18,
        latency_ms=750,
    )
    sent = script.requests[0]
    assert str(sent.url) == GOOGLE_URL
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(sent.content)
    assert body["model"] == "gemini-3.1-flash-lite"
    assert body["temperature"] == 0
    assert body["messages"] == [{"role": m.role, "content": m.content} for m in MESSAGES]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"] == VERDICT_SCHEMA


def test_judge_without_schema_sends_no_response_format():
    """Without a schema the body has no response_format."""
    script = Script(respond(SUCCESS))
    with make_judge(script) as judge:
        judge.judge(MESSAGES)

    assert "response_format" not in json.loads(script.requests[0].content)


def test_model_without_prefix_is_sent_as_given():
    """A model id with no "google/" prefix is sent unchanged; `model` keeps the given id."""
    script = Script(respond(SUCCESS))
    with make_judge(script, model="gemini-3.1-flash-lite") as judge:
        judge.judge(MESSAGES)
        assert judge.model == "gemini-3.1-flash-lite"

    assert json.loads(script.requests[0].content)["model"] == "gemini-3.1-flash-lite"


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, google_error(401, "Request had invalid credentials.", "UNAUTHENTICATED"), AuthError),
        (403, google_error(403, "Permission denied.", "PERMISSION_DENIED"), AuthError),
        (402, google_error(402, "Billing required.", "FAILED_PRECONDITION"), CreditError),
        (404, google_error(404, "models/x is not found.", "NOT_FOUND"), ModelNotFoundError),
        (400, google_error(400, "Unknown name 'foo'.", "INVALID_ARGUMENT"), ProviderConfigError),
        (
            400,
            google_error(
                400,
                "API key not valid. Please pass a valid API key.",
                "INVALID_ARGUMENT",
                reason="API_KEY_INVALID",
            ),
            AuthError,
        ),
    ],
    ids=["401", "403", "402", "404", "400-param", "400-bad-key"],
)
@pytest.mark.expected("error")
def test_fatal_errors_are_typed(status, body, error):
    """401/403 raise AuthError, 402 CreditError, 404 ModelNotFoundError, a parameter 400
    ProviderConfigError, and Google's 400 for an invalid key AuthError; one call each."""
    script = Script(respond(body, status=status))
    with make_judge(script, []) as judge:
        with pytest.raises(error):
            judge.judge(MESSAGES)

    assert len(script.requests) == 1


def test_transient_error_is_retried_once_then_raised():
    """500 twice: one retry after 2.0 s, then a plain ProviderError."""
    sleeps = []
    script = Script(respond(google_error(500, "Internal error.", "INTERNAL"), status=500))
    with make_judge(script, sleeps) as judge:
        with pytest.raises(ProviderError) as raised:
            judge.judge(MESSAGES)

    assert type(raised.value) is ProviderError
    assert len(script.requests) == 2
    assert sleeps == [2.0]
    assert "HTTP 500" in str(raised.value)


def test_transient_error_then_success_returns_the_reply():
    """A 503 followed by a 200 gives the judged reply after one 2.0 s wait."""
    sleeps = []
    script = Script(
        respond(google_error(503, "Overloaded.", "UNAVAILABLE"), status=503), respond(SUCCESS)
    )
    with make_judge(script, sleeps) as judge:
        reply = judge.judge(MESSAGES)

    assert reply.text.startswith('{"verdict"')
    assert sleeps == [2.0]


def test_timeouts_are_retried_once_then_raised():
    """Two read timeouts raise ProviderError after one retry."""

    def timeout(request):
        raise httpx.ReadTimeout("simulated", request=request)

    script = Script(timeout)
    with make_judge(script, []) as judge:
        with pytest.raises(ProviderError) as raised:
            judge.judge(MESSAGES)

    assert len(script.requests) == 2
    assert "ReadTimeout" in str(raised.value)


def test_empty_reply_is_retried_then_raised():
    """A 200 with empty content twice raises ProviderError after one retry."""
    empty = json.loads(json.dumps(SUCCESS))
    empty["choices"][0]["message"]["content"] = ""
    script = Script(respond(empty))
    with make_judge(script, []) as judge:
        with pytest.raises(ProviderError):
            judge.judge(MESSAGES)

    assert len(script.requests) == 2


def test_key_never_appears_in_errors_or_repr():
    """An error body echoing the key raises an error whose message and repr carry no key,
    and the judge's repr shows none either."""
    body = google_error(401, f"Bad credentials {KEY}", "UNAUTHENTICATED")
    with make_judge(Script(respond(body, status=401))) as judge:
        with pytest.raises(AuthError) as raised:
            judge.judge(MESSAGES)
        assert KEY not in repr(judge)
        assert KEY not in repr(vars(judge))

    assert KEY not in str(raised.value)
    assert KEY not in repr(raised.value)


def test_missing_key_and_closing_twice():
    """No key, or a key with a line break, raises AuthError without quoting it; close()
    can be called twice, and judging after close raises RuntimeError."""
    with pytest.raises(AuthError):
        GoogleJudge("", transport=httpx.MockTransport(Script()))
    with pytest.raises(AuthError) as raised:
        GoogleJudge(KEY + "\r\n", transport=httpx.MockTransport(Script()))
    assert KEY not in str(raised.value)
    judge = make_judge(Script(respond(SUCCESS)))
    judge.close()
    judge.close()

    with pytest.raises(RuntimeError):
        judge.judge(MESSAGES)
