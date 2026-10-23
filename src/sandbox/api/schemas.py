"""What the API sends the viewer: a run summary, the index series, agent and stimulus rows,
and movement frames; and the live API's request and response bodies (below the fixture
models). The TypeScript types in `frontend/src/generated/types.ts` are generated
from these models by `scripts/gen_types.py`; regenerate them after any change here.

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
    agents for the seed is a 400, not a 422."""

    seed: int = Field(default=1, ge=0)
    map_seed: int = Field(default=1, ge=0)
    agents: int = Field(default=40, ge=1, le=200)
    ticks: int = Field(default=120, ge=1, le=480)
    distance_rule: bool = True
    disruptions: list[DisruptionRequest] = Field(default_factory=list)


class RunAccepted(_Model):
    """`POST /api/runs` (202): the run is queued."""

    run_id: str
    status: RunStatus


class RunInfo(_Model):
    """`GET /api/runs` and `GET /api/runs/{run_id}`: a run's progress and stored config."""

    run_id: str
    status: RunStatus
    ticks_done: int = Field(ge=0)
    n_ticks: int = Field(ge=0)
    failure_reason: str | None
    created_at: str | None = Field(description="UTC ISO time; null while still queued.")
    config: dict[str, Any] = Field(description="The run's canonical configuration record.")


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
)
