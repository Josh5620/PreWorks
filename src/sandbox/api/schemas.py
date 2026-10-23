"""What the API sends the viewer: a run summary, the index series, agent and stimulus rows,
and movement frames. The TypeScript types in `frontend/src/generated/types.ts` are generated
from these models by `scripts/gen_types.py`; regenerate them after any change here.

The rows mirror `core.step.TickOutput` and the tables in `runner/schema.sql`. A movement
frame is one day tick's `positions[step][agent]` (the `runner.frames` blob, decoded) with
each agent's heading, in agent-id order.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["pending", "running", "complete", "failed", "stopped"]
DisruptionKind = Literal["roadblock", "road_closure", "construction"]
IndexScope = Literal["all", "inner", "established", "outer"]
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
)
