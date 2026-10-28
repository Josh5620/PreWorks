"""The decision interface every provider implements: scripted, rule-based, live model and
replay (build pipeline Stage 3).

A provider answers a batch of requests with one RawReply per request, in request order.
It never validates, repairs or re-queues: the runner's D7 loop does that, so every provider
is held to the same rules. Transient failures come back as replies with `error` set; fatal
ones raise a `sandbox.providers.errors.ProviderError`.

Providers may import the standard library, `sandbox.domain`, `sandbox.providers`,
`sandbox.settings`, pydantic and httpx; never `sandbox.core`, `sandbox.runner` or
`sandbox.api` (tests/test_provider_layers.py).
"""

from collections.abc import Sequence
from typing import Protocol

from sandbox.domain.decision import CallRequest, RawReply


class Provider(Protocol):
    """Answers model calls. `name` is the provider kind ("rule", "scripted", "live",
    "replay"); `model` is the model id it answers as ("" for offline providers)."""

    name: str
    model: str

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        """One reply per request, in request order."""
        ...

    def close(self) -> None:
        """Release connections or threads. Safe to call twice."""
        ...
