"""Typed provider failures (Stage 3 rule: a bad key, a rejected parameter or a dead provider
ends the run with a typed status).

Transient failures (timeouts, 429, 5xx, network errors that survive the retries) are not
raised: they come back as a RawReply with `error` set, and D7 re-queues the decision.
Everything here is fatal for the run. `code` becomes the run's failure-reason prefix.
"""


class ProviderError(RuntimeError):
    """A provider failure the run cannot continue past. `replies` holds the batch's calls
    that did finish (and were paid for) before it was raised."""

    code = "provider_error"
    replies: tuple = ()


class AuthError(ProviderError):
    """401 or 403: the key is missing, wrong or revoked."""

    code = "auth"


class CreditError(ProviderError):
    """402: the account has no credit."""

    code = "credit"


class ModelNotFoundError(ProviderError):
    """404: the model id does not exist on the route."""

    code = "model_not_found"


class ProviderConfigError(ProviderError):
    """Any other 400: a parameter the provider rejects (not the structured-output fallback,
    which the client handles itself)."""

    code = "provider_config"


class ProviderDownError(ProviderError):
    """The circuit breaker opened: too many of a tick's calls failed after retries.
    Resumable once the provider is back."""

    code = "provider_down"


class SpendCapError(ProviderError):
    """The run reached its spend cap or its call cap. Resumable with a higher cap."""

    code = "spend_cap"


class ReplayError(ProviderError):
    """Replaying a run could not reproduce it."""

    code = "replay"


class ReplayMissingError(ReplayError):
    """The replay log has no entry for a call the replayed run makes."""

    code = "replay_missing"


class ReplayMismatchError(ReplayError):
    """The replayed run built a different prompt than the one logged for this call."""

    code = "replay_mismatch"
