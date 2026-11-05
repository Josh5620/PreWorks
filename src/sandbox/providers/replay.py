"""Replay a logged run's model replies (decision D12).

Each logged call is keyed by (tick, agent_id, call_kind, attempt) and stores the prompt
hash it was made with, the reply text and, for a failed call, the error kind. Replaying
returns the logged reply for each request, and fails loudly when the replayed run makes a
call the log lacks (ReplayMissingError) or builds a different prompt for it
(ReplayMismatchError), so a replay is exact or it stops.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sandbox.domain.decision import CallKey, CallRequest, FailureReason, RawReply
from sandbox.providers.errors import ReplayError, ReplayMismatchError, ReplayMissingError

REPLAY_OUTPUT_MODE = "replay"
_ERROR_KINDS = frozenset(reason.value for reason in FailureReason)

# A replay entry from a decisions row (replay_log before schema version 6):
# (tick, agent_id, call_kind, attempt, prompt_hash, reply, error_kind).
ReplayRow = tuple[int, int, str, int, str, str | None, str | None]


@dataclass(frozen=True)
class ReplayEntry:
    """One logged call: its prompt hash, its reply text (None if the call failed before a
    reply) and the failure reason value when it failed (provider_error, timeout)."""

    prompt_hash: str
    reply: str | None
    error_kind: str | None = None


class ReplayProvider:
    """Answers each request with the reply logged for its key. `name` "replay"; `model`
    is the model the logged run used."""

    name = "replay"

    def __init__(self, entries: Mapping[CallKey, ReplayEntry], model: str = "replay") -> None:
        self.model = model
        self._entries = dict(entries)
        for key, entry in self._entries.items():
            if entry.error_kind is not None and entry.error_kind not in _ERROR_KINDS:
                raise ReplayError(f"replay entry {key} has unknown error kind {entry.error_kind!r}")

    @classmethod
    def from_rows(cls, rows: Iterable[ReplayRow], model: str = "replay") -> "ReplayProvider":
        """Build from replay_log rows (tick, agent_id, call_kind, attempt, prompt_hash,
        reply, error_kind). A key logged twice is a corrupt log: ReplayError."""
        entries: dict[CallKey, ReplayEntry] = {}
        for tick, agent_id, call_kind, attempt, prompt_hash, reply, error_kind in rows:
            key = (tick, agent_id, call_kind, attempt)
            if key in entries:
                raise ReplayError(f"replay log has call {key} twice")
            entries[key] = ReplayEntry(prompt_hash, reply, error_kind)
        return cls(entries, model)

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        return [self._replay(request) for request in requests]

    def _replay(self, request: CallRequest) -> RawReply:
        entry = self._entries.get(request.key)
        if entry is None:
            raise ReplayMissingError(f"no logged reply for call {request.key}")
        if entry.prompt_hash != request.prompt_hash:
            raise ReplayMismatchError(
                f"call {request.key}: prompt hash {request.prompt_hash} differs from the "
                f"logged {entry.prompt_hash}"
            )
        common = {
            "key": request.key,
            "model": self.model,
            "provider_served": self.name,
            "output_mode": REPLAY_OUTPUT_MODE,
        }
        if entry.error_kind is not None:
            return RawReply(text=None, error=FailureReason(entry.error_kind), **common)
        return RawReply(text=entry.reply, **common)

    def close(self) -> None:
        return None
