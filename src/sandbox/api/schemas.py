"""What the API sends the viewer: a run summary, the index series, agent and stimulus rows,
and movement frames; and the live API's request and response bodies (below the fixture
models), Stage 3's decisions, run stats and model list among them. The TypeScript types in
`frontend/src/generated/types.ts` are generated from these models by `scripts/gen_types.py`;
regenerate them after any change here.

The rows mirror `core.step.TickOutput` and the tables in `runner/schema.sql`. A movement
frame is one day tick's `positions[step][agent]` (the `runner.frames` blob, decoded) with
each agent's heading, in agent-id order.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["pending", "running", "complete", "failed", "stopped"]
DisruptionKind = Literal["roadblock", "road_closure", "construction"]
IndexScope = Literal["all", "inner", "established", "outer"]
PlaceKind = Literal["home", "work", "shop", "civic", "park"]
StimulusKind = Literal["onset", "change", "ended"]
DistanceBand = Literal["street", "nearby", "area"]
# Stage 3. These mirror the enums in sandbox.domain (tests/test_api.py checks they match).
Decider = Literal["none", "rule", "scripted", "live", "replay"]
RequestDecider = Literal["none", "rule", "scripted", "live"]
Activation = Literal["gated", "full"]
CallKind = Literal["decide", "reflect"]
TriggerKind = Literal["onset", "change", "ended", "news", "conversation", "delay", "routine"]
ActionKind = Literal["do_nothing", "talk_to", "share_news", "move_to", "avoid"]
FailureReason = Literal[
    "parse_error",
    "schema_violation",
    "invalid_target",
    "out_of_range",
    "empty_rationale",
    "garbled_content",
    "inconsistent_fields",
    "provider_error",
    "timeout",
]
DecisionOutcome = Literal["applied", "requeued", "lost"]
# E, S, W, N: the index in core.routing.HEADINGS.
Heading = Annotated[int, Field(ge=0, le=3)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DisruptionSummary(_Model):
    """One disruption of a run, as in the `disruptions` table."""

    disruption_id: int = Field(ge=0)
    kind: DisruptionKind
    severity: float = Field(ge=0, le=1)
    start_tick: int = Field(ge=0)
    duration: int = Field(ge=1)
    tiles: list[int] = Field(
        description="Road tiles (tile = y * width + x); empty for construction."
    )
    place_id: int | None = Field(description="The building of a construction site, else null.")


class RunSummary(_Model):
    """A run's identity, status and setup: the `runs` row plus the counts the viewer needs."""

    run_id: str
    status: RunStatus
    failure_reason: str | None
    seed: int
    map_seed: int
    map_fingerprint: str
    map_width: int = Field(ge=1)
    map_height: int = Field(ge=1)
    code_version: str
    config_hash: str
    n_agents: int = Field(ge=0)
    n_ticks: int = Field(ge=0)
    last_tick: int | None = Field(description="The last tick written, or null before tick 0.")
    final_fingerprint: str | None
    created_at: str | None
    disruptions: list[DisruptionSummary]


class IndexPoint(_Model):
    """One `index_series` row: 100 x mean burden, overall or for one zone. Higher is worse."""

    tick: int = Field(ge=0)
    scope: IndexScope
    value: float = Field(ge=0, le=100)


class AgentTickRow(_Model):
    """One `agent_ticks` row (core.step.AgentTick at a tick)."""

    tick: int = Field(ge=0)
    agent_id: int = Field(ge=0)
    place_id: int = Field(ge=0, description="The place the agent ends the tick in.")
    burden: float = Field(ge=0, le=1)
    d_distance: float = Field(ge=0, description="Increase from the distance rule, before clamp.")
    d_traffic: float = Field(ge=0, description="Increase from lost steps, before clamp.")
    lost: int = Field(ge=0)
    waits: int = Field(ge=0)
    blocked: int = Field(ge=0)
    detour: int = Field(ge=0)
    slow_steps: int = Field(ge=0)
    late: bool
    travelled: bool = Field(description="The agent made a trip this tick.")


class StimulusRow(_Model):
    """One `stimuli` row (core.effects.StimulusRecord at a tick)."""

    tick: int = Field(ge=0)
    agent_id: int = Field(ge=0)
    disruption_id: int = Field(ge=0)
    kind: StimulusKind
    distance: int = Field(ge=0)
    band: DistanceBand
    delta_raw: float = Field(ge=0)
    delta_applied: float = Field(ge=0)


class RoadPosition(_Model):
    """An agent on a road tile (tile = y * width + x)."""

    road: int = Field(ge=0)


class PlacePosition(_Model):
    """An agent inside a place."""

    place: int = Field(ge=0)


class FrameStep(_Model):
    """Every agent at one movement step, in the frame's agent order. A heading is the index
    in E, S, W, N order of the move that brought the agent onto its tile; null inside."""

    step: int = Field(ge=0)
    positions: list[RoadPosition | PlacePosition]
    headings: list[Heading | None]


class MovementFrame(_Model):
    """One day tick's movement: every step, every agent."""

    tick: int = Field(ge=0)
    agent_ids: list[int]
    steps: list[FrameStep]


class RunFixture(_Model):
    """A recorded run for the viewer's offline development and tests."""

    summary: RunSummary
    index_series: list[IndexPoint]
    frames: list[MovementFrame]


# The live API -----------------------------------------------------------------------------


class MapPlace(_Model):
    """A building that is a place, as in `domain.citymap.Place`."""

    place_id: int = Field(ge=0)
    kind: PlaceKind
    building: int = Field(ge=0, description="The building's tile.")
    entrances: list[int] = Field(description="Road tiles next to the building, first is main.")
    zone: int = Field(ge=0, le=2, description="0 inner, 1 established, 2 outer.")


class MapView(_Model):
    """`GET /api/map`: the map for a seed at the default size. Tile = y * width + x."""

    width: int = Field(ge=1)
    height: int = Field(ge=1)
    tiles: list[int] = Field(description="Per tile: 0 empty, 1 road, 2 building.")
    zones: list[int] = Field(description="Per tile: 0 inner, 1 established, 2 outer.")
    places: list[MapPlace]


class DisruptionRequest(_Model):
    """One disruption to place. A roadblock names one road tile, a road closure a straight
    run of two or more; construction names a place and no tiles."""

    kind: DisruptionKind
    tiles: list[Annotated[int, Field(ge=0)]] = Field(default_factory=list)
    place_id: int | None = Field(default=None, ge=0)
    severity: float = Field(ge=0, le=1)
    start_tick: int = Field(ge=0)
    duration: int = Field(ge=1)


class RunRequest(_Model):
    """`POST /api/runs`. The agent count's lower bound is the population gate's: too few
    agents for the seed is a 400, not a 422. So is a live run without an OpenRouter key or
    with a malformed model id, a model for another decider, and activation or memory changed
    on a run without a decider."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="A name for the run list; never part of the run's configuration.",
    )
    seed: int = Field(default=1, ge=0)
    map_seed: int = Field(default=1, ge=0)
    map_width: int = Field(default=41, ge=11, le=101)
    map_height: int = Field(default=31, ge=11, le=101)
    agents: int = Field(default=40, ge=1, le=200)
    ticks: int = Field(default=120, ge=1, le=480)
    distance_rule: bool = True
    disruptions: list[DisruptionRequest] = Field(default_factory=list)
    decider: RequestDecider = Field(
        default="none",
        description="Who decides: none (the distance rule, no decisions), rule (the rule-based"
        " pipeline), scripted (offline test replies) or live (an AI model on OpenRouter).",
    )
    model: str | None = Field(
        default=None,
        max_length=120,
        description="A live run's OpenRouter model id (provider/name); null for the configured"
        " default. Null for every other decider.",
    )
    activation: Activation = Field(
        default="gated",
        description="gated: only triggered agents decide; full: every agent, every tick.",
    )
    memory: bool = Field(
        default=True, description="False: prompts show no memories and nobody reflects."
    )
    spend_cap: float | None = Field(
        default=None,
        gt=0,
        description="US dollars per run; null for the configured cap (live runs only).",
    )


class RunAccepted(_Model):
    """`POST /api/runs` (202): the run is queued."""

    run_id: str
    status: RunStatus


class RunInfo(_Model):
    """`GET /api/runs` and `GET /api/runs/{run_id}`: a run's progress and stored config."""

    run_id: str
    name: str | None = Field(description="The name a person gave the run, if any.")
    status: RunStatus
    ticks_done: int = Field(ge=0)
    n_ticks: int = Field(ge=0)
    failure_reason: str | None
    created_at: str | None = Field(description="UTC ISO time; null while still queued.")
    config: dict[str, Any] = Field(description="The run's canonical configuration record.")
    decider: Decider = Field(description="Who decided; none for a run without decisions.")
    model: str | None = Field(description="The model a live (or replayed) run names, else null.")
    invalid: bool = Field(
        description="The finished run lost more than 2% of its decisions (D7) and is left out"
        " of comparisons. False until a run with decisions completes."
    )


class IndexSeries(_Model):
    """`GET /api/runs/{run_id}/index`: [tick, value] pairs per scope, in tick order."""

    all: list[tuple[int, float]]
    inner: list[tuple[int, float]]
    established: list[tuple[int, float]]
    outer: list[tuple[int, float]]


class FramePositions(_Model):
    """`GET /api/runs/{run_id}/frames/{tick}`: steps[step][agent] in agent-id order. A
    position is a road tile (>= 0), or -1 - place_id when the agent is inside a place."""

    tick: int = Field(ge=0)
    steps: list[list[int]]


class AgentState(_Model):
    """`GET /api/runs/{run_id}/agents/{tick}`: one agent at the end of a tick."""

    agent_id: int = Field(ge=0)
    place_id: int = Field(ge=0)
    burden: float = Field(ge=0, le=1)
    zone: int = Field(ge=0, le=2)
    lost: int = Field(ge=0)
    travelled: bool


class DecisionEntry(_Model):
    """`GET /api/runs/{run_id}/decisions/{tick}`: one agent's call of one kind at a tick, as
    its last attempt at that tick (the `decisions` rows; D7 makes up to three attempts). A
    reflection has no trigger or action; its text is in `rationale`."""

    agent_id: int = Field(ge=0)
    zone: int = Field(ge=0, le=2, description="The agent's home zone.")
    call_kind: CallKind
    trigger_kind: TriggerKind | None = Field(description="Why the agent decided; null to reflect.")
    origin_tick: int | None = Field(description="The tick that triggered it; null to reflect.")
    action: ActionKind | None = Field(description="Null for a reflection or a failed call.")
    target: str | None = Field(description='An agent ("A12") or a place ("P301"), or null.')
    utterance: str | None = Field(description="What the agent said, for talk_to and share_news.")
    rationale: str | None = Field(description="Why it chose the action; a reflection's text.")
    upset_raw: float | None = Field(description="The model's own upset, 0-1, as answered.")
    upset_applied: float | None = Field(
        description="The level after the D16 clamp; null unless the call charged burden."
    )
    charged: float | None = Field(
        ge=0, description="Burden actually added; null unless the call charged burden."
    )
    burden_channel: bool = Field(description="An onset or change call that charged burden (U1).")
    attempt: int = Field(
        ge=1, le=3, description="The last attempt's number: 2 a repair, 3 a re-queue."
    )
    attempts: int = Field(ge=1, le=3, description="Attempts so far, earlier ticks' included.")
    outcome: DecisionOutcome = Field(
        description="applied (also with out_of_range), requeued for the next tick, or lost."
    )
    failure_reason: FailureReason | None = Field(description="The last attempt's failure.")
    earlier_failures: list[FailureReason] = Field(
        description="The failures of the earlier attempts, in order."
    )
    injected: bool = Field(description="An attempt was a deliberately garbled test reply.")


class RunStats(_Model):
    """`GET /api/runs/{run_id}/stats`: the run's D7 accounting, counted from its stored
    decisions (so it grows while the run is written). A decision is one agent's call for
    one triggering tick; it is lost when none of its attempts was applied."""

    run_id: str
    decider: Decider
    model: str | None
    decisions: int = Field(ge=0)
    lost: int = Field(ge=0)
    lost_rate: float = Field(ge=0, le=1)
    invalid: bool = Field(description="As in RunInfo: set when a run with decisions completes.")
    reflections: int = Field(ge=0)
    reflections_lost: int = Field(ge=0)
    calls: int = Field(ge=0, description="Every attempt, repairs and re-queues included.")
    cost: float = Field(ge=0, description="US dollars, as the provider reported.")
    output_fallback: bool = Field(
        description="The model refused strict structured output; plain JSON mode was used."
    )


class RunRename(_Model):
    """`PATCH /api/runs/{run_id}`: a new name, or null to clear it."""

    name: str | None = Field(min_length=1, max_length=80)


class ResidentTrait(_Model):
    """One trait of a resident, in words."""

    name: str
    value: str


class ResidentDecision(_Model):
    """One of a resident's calls and the tick it was made at."""

    tick: int = Field(ge=0)
    decision: DecisionEntry


class ResidentMemory(_Model):
    """One memory a resident formed, as stored."""

    memory_id: int = Field(ge=0)
    tick: int = Field(ge=0)
    kind: str
    content: str


class ResidentDetail(_Model):
    """`GET /api/runs/{run_id}/residents/{agent_id}`: one resident across a whole run."""

    agent_id: int = Field(ge=0)
    zone: int = Field(ge=0, le=2)
    traits: list[ResidentTrait]
    burden: list[tuple[int, float]] = Field(description="[tick, burden 0-1] in tick order.")
    decisions: list[ResidentDecision]
    memories: list[ResidentMemory]


class ScopeSummary(_Model):
    """One index series in four numbers. Higher is worse."""

    mean: float
    peak: float
    peak_tick: int = Field(ge=0)
    final: float


class IndexSummaries(_Model):
    """A summary for the whole town and each zone."""

    all: ScopeSummary
    inner: ScopeSummary
    established: ScopeSummary
    outer: ScopeSummary


class CompareRun(_Model):
    """One compared run: its identity, full index series and summaries."""

    run: RunInfo
    index: IndexSeries
    summary: IndexSummaries


class CompareResult(_Model):
    """`GET /api/compare`: the requested runs, in the order asked for."""

    runs: list[CompareRun]


class ModelList(_Model):
    """`GET /api/models`: the models a live run can name. Any other OpenRouter id is
    accepted too, with the default request flags."""

    default_model: str = Field(description="SIM_MODEL from the settings, else the D1 default.")
    models: list[str] = Field(description="Known model ids, the default first.")
    live_key_set: bool = Field(description="An OpenRouter key is set; live runs need one.")
    spend_cap_usd: float = Field(description="The configured spend cap per live run.")


# The models the TypeScript types are generated from, in output order.
EXPORTED_MODELS: tuple[type[BaseModel], ...] = (
    RunSummary,
    DisruptionSummary,
    IndexPoint,
    AgentTickRow,
    StimulusRow,
    RoadPosition,
    PlacePosition,
    FrameStep,
    MovementFrame,
    RunFixture,
    MapPlace,
    MapView,
    DisruptionRequest,
    RunRequest,
    RunAccepted,
    RunInfo,
    IndexSeries,
    FramePositions,
    AgentState,
    DecisionEntry,
    RunStats,
    RunRename,
    ResidentTrait,
    ResidentDecision,
    ResidentMemory,
    ResidentDetail,
    ScopeSummary,
    IndexSummaries,
    CompareRun,
    CompareResult,
    ModelList,
)
