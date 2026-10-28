"""Contracts for Stage 3 decisions (decisions D7, D8, D12, D13; vault note `stage-3-plan`).

A tick's decisions flow through these types. The engine turns stimuli, deliveries and
traffic delay into Triggers; gating serves at most one per agent; the prompt builder turns
a served trigger's PromptContext into Messages; a provider answers each CallRequest with a
RawReply; validation turns the reply into a Validation; the runner's D7 loop collects the
attempts into a CallOutcome, which the engine applies.

Nothing here carries burden: a PromptContext has no burden field, so the model never sees
it (council verdict 2026-10-28: burden and clamped values never enter a prompt).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from sandbox.domain.actions import Action

# --- Calls and triggers -----------------------------------------------------------------


class CallKind(StrEnum):
    DECIDE = "decide"
    REFLECT = "reflect"


class TriggerKind(StrEnum):
    """Why an agent is asked to decide. The first three are the stimulus kinds (D3)."""

    ONSET = "onset"
    CHANGE = "change"
    ENDED = "ended"
    NEWS = "news"
    CONVERSATION = "conversation"
    DELAY = "delay"
    ROUTINE = "routine"  # full-activation mode only (D18)


# Gating serves the first of an agent's triggers in this order.
TRIGGER_PRIORITY: tuple[TriggerKind, ...] = (
    TriggerKind.ONSET,
    TriggerKind.CHANGE,
    TriggerKind.ENDED,
    TriggerKind.NEWS,
    TriggerKind.CONVERSATION,
    TriggerKind.DELAY,
    TriggerKind.ROUTINE,
)
EVENT_TRIGGERS = frozenset({TriggerKind.ONSET, TriggerKind.CHANGE, TriggerKind.ENDED})
SOCIAL_TRIGGERS = frozenset({TriggerKind.NEWS, TriggerKind.CONVERSATION})
# Triggers counted against the per-tick cap; events, re-queues and routine are not.
CAPPED_TRIGGERS = frozenset({TriggerKind.NEWS, TriggerKind.CONVERSATION, TriggerKind.DELAY})
# Only these open the burden channel (U1: word of mouth does not raise upset).
BURDEN_TRIGGERS = frozenset({TriggerKind.ONSET, TriggerKind.CHANGE})

# D7 attempt numbers: the first call, the same-tick repair, the next-tick re-queue.
FIRST_ATTEMPT = 1
REPAIR_ATTEMPT = 2
REQUEUE_ATTEMPT = 3


@dataclass(frozen=True)
class Trigger:
    """One reason for an agent to decide.

    `origin_tick` is the tick the trigger arose (a D7 re-queue keeps it and has attempt 3).
    `disruption_id` names the disruption for event triggers and for news about one;
    `source_agent` the speaker for news and conversation. `detail` is engine-written text
    shown in the prompt: the utterance heard, the news line, the steps lost in traffic.
    """

    agent_id: int
    kind: TriggerKind
    origin_tick: int
    attempt: int = FIRST_ATTEMPT
    disruption_id: int | None = None
    source_agent: int | None = None
    detail: str = ""

    @property
    def opens_burden_channel(self) -> bool:
        return self.kind in BURDEN_TRIGGERS


# --- Target references ------------------------------------------------------------------

AGENT_PREFIX = "A"
PLACE_PREFIX = "P"


def agent_ref(agent_id: int) -> str:
    """How the prompt and the reply name an agent: "A12"."""
    return f"{AGENT_PREFIX}{agent_id}"


def place_ref(place_id: int) -> str:
    """How the prompt and the reply name a place: "P301"."""
    return f"{PLACE_PREFIX}{place_id}"


def parse_ref(text: str) -> tuple[Literal["agent", "place"], int] | None:
    """("agent", 12) for "A12", ("place", 301) for "P301"; None for anything else.

    Strict: exactly one prefix letter (either case) and digits. Validation normalises the
    looser forms models produce before calling this.
    """
    t = text.strip()
    if len(t) < 2 or not (t[1:].isascii() and t[1:].isdigit()):
        return None
    head = t[0].upper()
    if head == AGENT_PREFIX:
        return "agent", int(t[1:])
    if head == PLACE_PREFIX:
        return "place", int(t[1:])
    return None


@dataclass(frozen=True)
class ValidTargets:
    """The targets a decision may name, listed in the prompt (D8: every call lists them).

    Agent ids for talk_to and share_news; place ids for move_to and avoid. Sorted tuples.
    """

    talk_to: tuple[int, ...] = ()
    share_news: tuple[int, ...] = ()
    move_to: tuple[int, ...] = ()
    avoid: tuple[int, ...] = ()

    def for_action(self, action: Action) -> tuple[int, ...]:
        return {
            Action.DO_NOTHING: (),
            Action.TALK_TO: self.talk_to,
            Action.SHARE_NEWS: self.share_news,
            Action.MOVE_TO: self.move_to,
            Action.AVOID: self.avoid,
        }[action]


NO_TARGETS = ValidTargets()

# --- What the prompt is built from ------------------------------------------------------


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class PlaceOption:
    """A place the agent may name: its role for this agent ("home", "work", "shop",
    "park", "civic"), its zone digit and its road distance from where the agent is
    (-1 if it cannot be reached now)."""

    place_id: int
    role: str
    zone: int
    distance: int


@dataclass(frozen=True)
class Neighbour:
    """Another agent the prompt lists: tiles from this agent, and this agent's trust in
    them (None when they have never met)."""

    agent_id: int
    tiles: int
    trust: float | None = None


@dataclass(frozen=True)
class DisruptionView:
    """The leading disruption as the agent sees it. `band` indexes the survey's distance
    bands (0 street, 1 nearby, 2 area); `tiles` is the Manhattan distance from the nearer
    of home or work; `ticks_left` counts this tick."""

    disruption_id: int
    kind: str
    band: int
    tiles: int
    severity: float
    ticks_left: int
    site_role: str | None = None  # construction: the role of the closed building for this agent


@dataclass(frozen=True)
class SituationView:
    """Where the agent is and what is happening. `phase` is "morning", "midday",
    "evening" or "night"; `routine_place_id` is where this tick's routine trip heads (None
    at night or when the agent is already there)."""

    tick: int
    day: int
    phase: str
    place_id: int
    place_role: str
    zone: int
    routine_place_id: int | None
    routine_role: str | None
    disruption: DisruptionView | None
    lost_steps_last_tick: int = 0


@dataclass(frozen=True)
class MemoryView:
    memory_id: int
    tick: int
    kind: str
    content: str


@dataclass(frozen=True)
class PromptContext:
    """Everything a decision prompt may show. Memories are already ranked, best first."""

    agent_id: int
    persona_code: str
    situation: SituationView
    trigger: Trigger
    recent: tuple[MemoryView, ...]
    memories: tuple[MemoryView, ...]
    neighbours: tuple[Neighbour, ...]
    contacts: tuple[Neighbour, ...]
    places: tuple[PlaceOption, ...]
    targets: ValidTargets


@dataclass(frozen=True)
class ReflectionContext:
    """What a reflection prompt shows: the memories since the agent last reflected."""

    agent_id: int
    persona_code: str
    tick: int
    day: int
    memories: tuple[MemoryView, ...]


# --- Requests and replies ---------------------------------------------------------------


class FailureReason(StrEnum):
    """D13's failure reasons. out_of_range is a flag on a decision that stands."""

    PARSE_ERROR = "parse_error"
    SCHEMA_VIOLATION = "schema_violation"
    INVALID_TARGET = "invalid_target"
    OUT_OF_RANGE = "out_of_range"
    EMPTY_RATIONALE = "empty_rationale"
    GARBLED_CONTENT = "garbled_content"
    INCONSISTENT_FIELDS = "inconsistent_fields"
    PROVIDER_ERROR = "provider_error"
    TIMEOUT = "timeout"


# Failures a same-tick repair is tried for (D7); transient ones go straight to the re-queue.
REPAIRABLE = frozenset(
    {
        FailureReason.PARSE_ERROR,
        FailureReason.SCHEMA_VIOLATION,
        FailureReason.INVALID_TARGET,
        FailureReason.EMPTY_RATIONALE,
        FailureReason.GARBLED_CONTENT,
        FailureReason.INCONSISTENT_FIELDS,
    }
)
TRANSIENT = frozenset({FailureReason.PROVIDER_ERROR, FailureReason.TIMEOUT})


# (tick, agent_id, call_kind, attempt): the replay key (D12).
CallKey = tuple[int, int, str, int]


@dataclass(frozen=True)
class CallRequest:
    """One model call. `tick` is the tick the call is made at.

    `rule_level` and `raw_increase` are the distance rule's clamped and raw values for the
    trigger's disruption: facts for the offline providers and the decision row only, never
    part of the messages or the prompt hash. `repair_of` names the failure a repair answers.
    `injected` marks a deliberately injected fault (smoke test of the repair path).
    """

    agent_id: int
    tick: int
    call_kind: CallKind
    attempt: int
    messages: tuple[Message, ...]
    prompt_hash: str
    prompt_version: str
    trigger: Trigger | None
    targets: ValidTargets = NO_TARGETS
    temperature: float = 1.0
    top_p: float = 0.9
    max_tokens: int = 400
    seed: int = 0
    memory_ids: tuple[int, ...] = ()
    rule_level: float | None = None
    raw_increase: float | None = None
    repair_of: FailureReason | None = None
    injected: bool = False

    @property
    def key(self) -> CallKey:
        return (self.tick, self.agent_id, self.call_kind.value, self.attempt)


@dataclass(frozen=True)
class RawReply:
    """A provider's answer to one request. `text` is None when the call failed before a
    reply; `error` is then PROVIDER_ERROR or TIMEOUT (fatal errors raise instead).
    `action_top5` is [(action, probability), ...] at the action token, when available."""

    key: CallKey
    text: str | None
    error: FailureReason | None = None
    error_detail: str = ""
    model: str = ""
    provider_served: str = ""
    output_mode: str = ""
    tokens_in: int | None = None
    tokens_out: int | None = None
    latency_ms: int | None = None
    cost: float | None = None
    action_top5: tuple[tuple[str, float], ...] | None = None


# --- Validated results ------------------------------------------------------------------


@dataclass(frozen=True)
class ValidatedDecision:
    """A decision that passed every check. `target` is an agent id (talk_to, share_news),
    a place id (move_to, avoid) or None (do_nothing). `upset` is the model's number after
    clamping to [0, 1]; `out_of_range` records that it was outside."""

    action: Action
    target: int | None
    utterance: str | None
    upset: float
    rationale: str
    raw_upset: float
    out_of_range: bool = False


@dataclass(frozen=True)
class ValidatedReflection:
    text: str


@dataclass(frozen=True)
class Validation:
    """The result of checking one reply: a result, or the D13 failure reason. parsed_json
    is the canonical JSON of the parsed object with unknown fields stripped (None when it
    did not parse); warnings list coercions, stripped fields and suspicious values."""

    result: ValidatedDecision | ValidatedReflection | None
    failure: FailureReason | None
    parsed_json: str | None = None
    warnings: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.result is not None


@dataclass(frozen=True)
class Attempt:
    request: CallRequest
    reply: RawReply
    validation: Validation


@dataclass(frozen=True)
class CallOutcome:
    """One logical call after D7: its attempts this tick, the result (None if it failed),
    the trigger to re-queue next tick (attempt 3) if any, and whether it is lost."""

    agent_id: int
    call_kind: CallKind
    trigger: Trigger | None
    attempts: tuple[Attempt, ...]
    result: ValidatedDecision | ValidatedReflection | None
    requeue: Trigger | None = None
    lost: bool = False


# --- The reply schemas (D13, strict json_schema) ----------------------------------------

UPSET_FIELD = "upset"

# Field order matters: `action` first so the action token comes early (token
# probabilities are read there, not conditioned on the rationale).
DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": [a.value for a in Action]},
        "target": {"type": ["string", "null"]},
        "utterance": {"type": ["string", "null"]},
        UPSET_FIELD: {"type": "number"},
        "rationale": {"type": "string"},
    },
    "required": ["action", "target", "utterance", UPSET_FIELD, "rationale"],
    "additionalProperties": False,
}

REFLECTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"reflection": {"type": "string"}},
    "required": ["reflection"],
    "additionalProperties": False,
}

SCHEMAS: dict[CallKind, tuple[str, dict[str, Any]]] = {
    CallKind.DECIDE: ("agent_decision", DECISION_SCHEMA),
    CallKind.REFLECT: ("agent_reflection", REFLECTION_SCHEMA),
}
