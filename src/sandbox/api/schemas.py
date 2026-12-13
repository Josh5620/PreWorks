"""The live API's request and response bodies, Stage 3's decisions, run stats and model list
among them. The TypeScript types in `frontend/src/generated/types.ts` are generated from
these models by `scripts/gen_types.py`; regenerate them after any change here.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["pending", "running", "complete", "failed", "stopped"]
DisruptionKind = Literal["roadblock", "road_closure", "construction"]
PlaceKind = Literal["home", "work", "shop", "civic", "park"]
Layout = Literal[
    "grid",
    "town2",
    "roundabout",
    "highstreet",
    "innerloop",
    "staggered",
    "highstreet_sq",
    "innerloop_sq",
    "staggered_sq",
    "zoned",
]  # tests/test_api.py checks it matches citymap.LAYOUTS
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


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# The live API -----------------------------------------------------------------------------


class MapPlace(_Model):
    """A building that is a place, as in `domain.citymap.Place`."""

    place_id: int = Field(ge=0)
    kind: PlaceKind
    building: int = Field(ge=0, description="The building's tile.")
    entrances: list[int] = Field(description="Road tiles next to the building, first is main.")
    name: str | None = Field(
        default=None, description="Display only, town2; never part of a run or a prompt."
    )


class MapStreet(_Model):
    """A named street of the town2 map and its road tiles, ascending."""

    name: str
    tiles: list[int]


class MapView(_Model):
    """`GET /api/map`: the map for a seed, size and road spacing. Tile = y * width + x."""

    width: int = Field(ge=1)
    height: int = Field(ge=1)
    block: int | None = Field(
        default=None, ge=3, description="Grid towns only: a road runs every `block` tiles."
    )
    tiles: list[int] = Field(description="Per tile: 0 empty, 1 road, 2 building.")
    places: list[MapPlace]
    streets: list[MapStreet] | None = Field(
        default=None, description="Display only, town2; never part of a run or a prompt."
    )


class DisruptionRequest(_Model):
    """One disruption to place. A roadblock names one road tile, a road closure a straight
    run of two or more; construction names a place and no tiles."""

    kind: DisruptionKind
    tiles: list[Annotated[int, Field(ge=0)]] = Field(default_factory=list)
    place_id: int | None = Field(default=None, ge=0)
    severity: float = Field(ge=0, le=1)
    start_tick: int = Field(ge=0)
    duration: int = Field(ge=1)


MapEditKind = Literal["road", "empty", "home", "work", "shop", "civic", "park"]


class MapEdit(_Model):
    """One hand edit to the map: a tile becomes a road, empty ground or a building of a kind."""

    tile: int = Field(ge=0)
    kind: MapEditKind


class MapPreviewRequest(_Model):
    """`POST /api/map/preview`: the map for a layout and seed with edits applied."""

    layout: Layout = "town2"
    seed: int = Field(default=1, ge=1)
    edits: list[MapEdit] = Field(default_factory=list, max_length=200)


_FIXED_TOWN = "Leave out: new runs use the fixed town (only 41 and 31 are accepted)"


class RunRequest(_Model):
    """`POST /api/runs`. A live run without an OpenRouter key or with a malformed model id,
    a model for another decider, and activation or memory changed on a run without a decider
    are a 400, not a 422."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="A name for the run list; never part of the run's configuration.",
    )
    seed: int = Field(default=1, ge=0)
    map_layout: Layout = Field(
        default="town2", description="The street plan (grid is old runs only)"
    )
    map_seed: int | None = Field(
        default=None, ge=1, description="Shuffles the buildings on the street plan (default 1)"
    )
    map_width: int | None = Field(default=None, ge=11, le=101, description=_FIXED_TOWN)
    map_height: int | None = Field(default=None, ge=11, le=101, description=_FIXED_TOWN)
    map_edits: list[MapEdit] = Field(
        default_factory=list,
        max_length=200,
        description="Hand edits to the street plan, applied in order; stored with the run.",
    )
    agents: int = Field(default=40, ge=1, le=100)
    traffic: int = Field(
        default=30,
        ge=0,
        le=100,
        description="Traffic-only residents: they fill the roads but have no AI, mood or"
        " decisions, and are left out of the disruption index.",
    )
    ticks: int = Field(default=80, ge=1, le=480)  # 20 days (decided 2026-12-09; 21 from 2026-12-04)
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
    """`GET /api/runs/{run_id}/index`: [tick, value] pairs for the whole town, in tick order."""

    all: list[tuple[int, float]]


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
    lost: int = Field(ge=0)
    travelled: bool


class DecisionEntry(_Model):
    """`GET /api/runs/{run_id}/decisions/{tick}`: one agent's call of one kind at a tick, as
    its last attempt at that tick (the `decisions` rows; D7 makes up to three attempts). A
    reflection has no trigger or action; its text is in `rationale`."""

    agent_id: int = Field(ge=0)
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
    burden_channel: bool = Field(
        description="An onset, change or delay call whose level went to burden (U1)."
    )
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
    """A summary for the whole town."""

    all: ScopeSummary


class CompareRun(_Model):
    """One compared run: its identity, full index series and summaries, and the headline
    index as its report counts it."""

    run: RunInfo
    index: IndexSeries
    summary: IndexSummaries
    hit_index: float = Field(description="The headline index as the run's report counts it, 0-100.")


class CompareResult(_Model):
    """`GET /api/compare`: the requested runs, in the order asked for."""

    runs: list[CompareRun]


class ModelList(_Model):
    """`GET /api/models`: the models a new live run can name."""

    default_model: str = Field(description="SIM_MODEL from the settings, else the D1 default.")
    models: list[str] = Field(description="The model ids a new run may name, in display order.")
    model_labels: list[str] = Field(
        description="A display name for each id in `models`, same order."
    )
    live_key_set: bool = Field(description="An OpenRouter key is set; live runs need one.")
    spend_cap_usd: float = Field(description="The configured spend cap per live run.")
    default_traffic: int = Field(description="The traffic-only agent count a request defaults to.")


class ReportDisruption(_Model):
    """One disruption with who it reached and how many of them were upset while it was up."""

    disruption_id: int
    kind: DisruptionKind
    severity: float
    where: str | None = Field(description="The street or named place; null off the town2 map.")
    start_tick: int
    end_tick: int = Field(description="The last tick it is up.")
    reached: int = Field(ge=0)
    upset_nearby: int = Field(ge=0)


class ReportQuote(_Model):
    """What one of the most upset residents said aloud, at their most upset reply."""

    agent_id: int
    street: str | None
    tick: int
    text: str


class ReportStreet(_Model):
    """A named street and how upset the residents living on it got (their highest upset
    over the run); a home belongs to the nearest named street."""

    name: str
    residents: int = Field(ge=1)
    upset: int = Field(ge=0, description="Residents on it whose upset reached 0.5.")
    quote: ReportQuote | None = Field(
        default=None, description="Its most upset speaker's words; null if nobody on it spoke."
    )


class ReportRating(_Model):
    disruption_id: int
    rating: int = Field(ge=1, le=5, description="5 = go ahead as planned, 1 = rethink it.")
    reason: str


class ReportAnalysis(_Model):
    """The AI's written part of the report, made once and kept."""

    headline: str
    summary: str
    suggestions: list[str]
    feasibility: list[ReportRating]
    model: str
    created_at: str


ReportState = Literal["ready", "can_write", "writing", "no_ai", "no_key", "failed"]


class RunReport(_Model):
    """`GET /api/runs/{run_id}/report`: facts counted from a finished run, and its written
    analysis once made (`POST .../report/analysis`). `analysis_state`: ready (kept),
    can_write (one AI call away), no_ai (decided without AI), no_key (no OpenRouter key),
    failed (the call just failed; `note` says why). Time lost is in steps per resident per
    day."""

    run_id: str
    residents: int
    mean_index: float
    hit_index: float = Field(
        description="The headline, 0-100: how upset the residents a disruption reached were while"
        " it was up, counted in full once it reached a fifth of the town; below that the rest"
        " of the fifth counts at the everyday level, which a run that reached nobody reads."
    )
    hit_residents: int = Field(ge=0, description="Residents any disruption reached.")
    everyday_index: float = Field(
        description="Everyday traffic, 0-100: the unreached residents' mean upset over the run."
    )
    peak_index: float
    peak_tick: int
    upset_at_peak: int
    lost_disrupted: float | None
    lost_undisrupted: float | None
    disrupted_days: int
    undisrupted_days: int
    streets: list[ReportStreet]
    upset_further: int = Field(
        ge=0, description="Upset residents living beyond every disruption's reach (not ranked)."
    )
    disruptions: list[ReportDisruption]
    quotes: list[ReportQuote]
    analysis: ReportAnalysis | None
    analysis_state: ReportState
    note: str | None


class CompareRating(_Model):
    run_id: str
    rating: int = Field(ge=1, le=5, description="5 = residents would accept it, 1 = would not.")
    reason: str


class CompareAnalysis(_Model):
    """The AI's written comparison, made once per set of runs and kept."""

    headline: str
    what_differed: str
    suggestions: list[str]
    ratings: list[CompareRating]
    model: str
    created_at: str


class ComparedRun(_Model):
    """One compared run: its identity and index (as in `CompareRun`), its report facts, and
    how many residents were upset at some point."""

    run: RunInfo
    index: IndexSeries
    summary: IndexSummaries
    report: RunReport
    upset_ever: int = Field(ge=0, description="Residents whose upset reached 0.5 at any tick.")


class CompareReport(_Model):
    """`GET /api/compare/report?runs=a,b`: 2 to 4 finished runs' facts side by side, plain
    counted differences, and the written comparison once made (`POST .../analysis`), with
    the same `analysis_state` values as `RunReport`."""

    runs: list[ComparedRun]
    reasons: list[str] = Field(description="Differences counted from the facts, no AI.")
    analysis: CompareAnalysis | None
    analysis_state: ReportState
    note: str | None


# The models the TypeScript types are generated from, in output order.
EXPORTED_MODELS: tuple[type[BaseModel], ...] = (
    MapPlace,
    MapStreet,
    MapView,
    DisruptionRequest,
    MapEdit,
    MapPreviewRequest,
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
    ReportStreet,
    ReportDisruption,
    ReportQuote,
    ReportRating,
    ReportAnalysis,
    RunReport,
    CompareRating,
    CompareAnalysis,
    ComparedRun,
    CompareReport,
)
