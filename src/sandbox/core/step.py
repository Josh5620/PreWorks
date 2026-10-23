"""The tick function: the only code that advances the world.

Each tick, in order: the world from the active disruptions; recovery; the distance rule;
on day ticks, movement along the routine; the traffic cost of lost steps (none for an
agent that stayed, stranded or with no open destination); burden added and clamped; the
index. Night ticks have no movement.
"""

from collections.abc import Callable
from dataclasses import dataclass

from sandbox.core.effects import Charge, StimulusRecord, distance_charge, world_at
from sandbox.core.index import IndexValue, tick_index
from sandbox.core.state import AgentState, WorldConfig, WorldState
from sandbox.core.traffic import (
    NO_HEADING,
    Movement,
    Roads,
    Trip,
    TripResult,
    inside,
    run_movement,
)
from sandbox.domain import burden
from sandbox.domain.routine import Phase, destination_for, phase_of


@dataclass(frozen=True)
class AgentTick:
    """One row of the `agent_ticks` table. d_distance and d_traffic are the increases the
    rules produced this tick, before the burden is clamped to 1. `travelled` is True when
    the agent made a trip this tick (its routine destination differed from its place),
    including a trip that could not leave."""

    agent_id: int
    place_id: int
    burden: float
    d_distance: float = 0.0
    d_traffic: float = 0.0
    lost: int = 0
    waits: int = 0
    blocked: int = 0
    detour: int = 0
    slow_steps: int = 0
    late: bool = False
    travelled: bool = False


@dataclass(frozen=True)
class TickOutput:
    """Everything a tick produces for storage. `positions[step][agent]` lists every agent
    in id order (a road tile, or traffic.inside(place)); `headings[step][agent]` is parallel
    to it (an index into routing.HEADINGS on a road, traffic.NO_HEADING inside). Both are
    None on night ticks."""

    tick: int
    agents: tuple[AgentTick, ...]
    stimuli: tuple[StimulusRecord, ...]
    index: tuple[IndexValue, ...]
    positions: tuple[tuple[int, ...], ...] | None
    headings: tuple[tuple[int, ...], ...] | None = None


def _check(cfg: WorldConfig, state: WorldState) -> None:
    if not 0 <= state.tick < cfg.n_ticks:
        raise ValueError(f"tick {state.tick} is outside the run's 0..{cfg.n_ticks - 1}")
    if [a.agent_id for a in state.agents] != [s.agent_id for s in cfg.specs]:
        raise ValueError("the state's agents do not match the configuration's")


Grid = tuple[tuple[int, ...], ...]


def _move(
    cfg: WorldConfig, state: WorldState, roads: Roads
) -> tuple[dict[int, TripResult], Grid, Grid]:
    """Trip results by agent id, and positions and headings per step for every agent."""
    tick = state.tick
    trips = []
    for a, d in zip(state.agents, cfg.destinations, strict=True):
        target = destination_for(d, a.agent_id, cfg.seed, tick)
        if target is not None and target != a.place_id:
            trips.append(Trip(a.agent_id, a.place_id, target))
    movement: Movement = run_movement(cfg.city, trips, cfg.seed, tick, roads, cfg.router)
    results = {t.agent_id: t for t in movement.trips}
    column = {aid: k for k, aid in enumerate(movement.agent_ids)}

    def every_agent(rows: Grid, staying: Callable[[AgentState], int]) -> Grid:
        return tuple(
            tuple(
                row[column[a.agent_id]] if a.agent_id in column else staying(a)
                for a in state.agents
            )
            for row in rows
        )

    positions = every_agent(movement.positions, lambda a: inside(a.place_id))
    headings = every_agent(movement.headings, lambda a: NO_HEADING)
    return results, positions, headings


def _stats(trip: TripResult | None) -> tuple:
    """A trip's columns of the agent row: lost, waits, blocked, detour, slow_steps, late,
    travelled."""
    if trip is None:
        return ()
    return trip.lost, trip.waits, trip.blocks, trip.detour, trip.slow_steps, trip.late, True


def step(cfg: WorldConfig, state: WorldState) -> tuple[WorldState, TickOutput]:
    """Advance the world by one tick."""
    _check(cfg, state)
    tick = state.tick
    world = world_at(cfg.city, cfg.disruptions, tick)

    recovered, charges, stimuli = [], [], []
    for i, a in enumerate(state.agents):
        persona = cfg.personas[i]
        recovered.append(burden.recover(a.burden, persona.tru))
        anchors = cfg.anchors(i)
        if cfg.distance_rule:
            charge = distance_charge(
                cfg.city, a.agent_id, persona, anchors, cfg.disruptions, tick, a.leader, a.charged
            )
        else:
            charge = Charge(0.0, 0.0, None)
        charges.append(charge)
        if charge.record is not None:
            stimuli.append(charge.record)

    results: dict[int, TripResult] = {}
    positions = headings = None
    if phase_of(tick) != Phase.NIGHT:
        results, positions, headings = _move(cfg, state, world.roads)

    agents, rows = [], []
    for i, a in enumerate(state.agents):
        persona, charge = cfg.personas[i], charges[i]
        trip = results.get(a.agent_id)
        d_traffic = 0.0
        if trip is not None and not (trip.stranded or trip.no_destination):
            d_traffic = burden.traffic_cost(trip.lost, persona.pat)
        b = burden.add(recovered[i], charge.delta + d_traffic)
        place = trip.place if trip is not None else a.place_id
        agents.append(AgentState(a.agent_id, place, b, charge.charged, charge.leader))
        rows.append(AgentTick(a.agent_id, place, b, charge.delta, d_traffic, *_stats(trip)))

    index = tick_index(
        [(s.agent_id, a.burden, s.zone) for s, a in zip(cfg.specs, agents, strict=True)]
    )
    new_state = WorldState(tick + 1, tuple(agents))
    return new_state, TickOutput(tick, tuple(rows), tuple(stimuli), index, positions, headings)
