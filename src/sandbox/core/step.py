"""The tick function: the only code that advances the world.

Each tick, in order: the world from the active disruptions; recovery; the distance rule;
on day ticks, movement along the routine; the traffic cost of lost steps (none for an
agent that stayed, stranded or with no open destination); burden added and clamped; the
index. Night ticks have no movement.

Stage 3 splits the tick in two so decisions can sit between them: `perceive` (the world,
recovery and each agent's stimulus) and `resolve` (decisions' effects, movement, burden,
the index). The runner calls the model between the two; core stays pure. `step` is
`resolve(perceive(...))` with no decisions, so a run without a model is exactly Stage 2.

In decision mode "pipeline" (Stage 3) perceive finds every stimulus but charges nothing:
the burden for an onset or change comes from the decision about it (`Decided`), held to
the same bounds by `burden.clamp_level`. The distance rule's own value is kept beside it
(`Lead.rule_level`) as the counterfactual for the model-vs-baseline comparison.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

from sandbox.core.effects import (
    Charge,
    StimulusKind,
    StimulusRecord,
    World,
    distance_charge,
    ended_stimulus,
    leading_stimulus,
    stimulus_record,
    transition,
    world_at,
)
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
    """One row of the `agent_ticks` table. d_distance, d_traffic and d_decision are the
    increases the rules and decisions produced this tick, before the burden is clamped to 1.
    `travelled` is True when the agent made a trip this tick (its routine destination
    differed from its place), including a trip that could not leave. Traffic-only agents
    have no row."""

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
    d_decision: float = 0.0


@dataclass(frozen=True)
class TickOutput:
    """Everything a tick produces for storage. `positions[step][agent]` lists every agent
    in id order, residents then traffic-only agents (a road tile, or traffic.inside(place));
    `headings[step][agent]` is parallel
    to it (an index into routing.HEADINGS on a road, traffic.NO_HEADING inside). Both are
    None on night ticks."""

    tick: int
    agents: tuple[AgentTick, ...]
    stimuli: tuple[StimulusRecord, ...]
    index: float  # the burden index for the whole town (D4 revised)
    positions: tuple[tuple[int, ...], ...] | None
    headings: tuple[tuple[int, ...], ...] | None = None


@dataclass(frozen=True)
class Lead:
    """An agent's stimulus at a tick in pipeline mode: the transition `kind`, the leading
    stimulus (the old leader for an ended one), and the distance rule's clamped and raw
    values for it (both 0 for ended)."""

    kind: StimulusKind
    stimulus: burden.Stimulus
    rule_level: float
    raw_increase: float


@dataclass(frozen=True)
class Perceived:
    """The first half of a tick, per agent in id order. `charges` holds the distance rule's
    charges (decision mode "none") or the stimulus bookkeeping with nothing charged
    (pipeline). `leads` is each agent's stimulus transition this tick (pipeline only, else
    None) and `current` its leading stimulus now (pipeline only)."""

    tick: int
    world: World
    recovered: tuple[float, ...]
    charges: tuple[Charge, ...]
    leads: tuple[Lead | None, ...]
    current: tuple[burden.Stimulus | None, ...]


@dataclass(frozen=True)
class Decided:
    """What this tick's decisions change, by agent id: burden added through the burden
    channel (`delta`) with the charged record after it (`charged`; a reply about a hold-up
    adds to `delta` only), and the place this
    tick's trip heads for when a decision overrides the routine (`targets`)."""

    delta: Mapping[int, float] = field(default_factory=dict)
    charged: Mapping[int, float] = field(default_factory=dict)
    targets: Mapping[int, int] = field(default_factory=dict)


NO_DECISIONS = Decided()


def _check(cfg: WorldConfig, state: WorldState) -> None:
    if not 0 <= state.tick < cfg.n_ticks:
        raise ValueError(f"tick {state.tick} is outside the run's 0..{cfg.n_ticks - 1}")
    if [a.agent_id for a in state.agents] != [s.agent_id for s in cfg.specs]:
        raise ValueError("the state's agents do not match the configuration's")
    if len(state.traffic) != len(cfg.traffic):
        raise ValueError("the state's traffic does not match the configuration's")


Grid = tuple[tuple[int, ...], ...]


def routine_target(cfg: WorldConfig, index: int, agent_id: int, tick: int) -> int | None:
    """Where the agent at this position's routine sends it at `tick` (None at night)."""
    return destination_for(cfg.destinations[index], agent_id, cfg.seed, tick)


def _move(
    cfg: WorldConfig, state: WorldState, roads: Roads, targets: Mapping[int, int]
) -> tuple[dict[int, TripResult], Grid, Grid, tuple[int, ...]]:
    """Trip results by agent id, positions and headings per step for every agent (traffic-
    only agents last), and where each traffic-only agent ends the tick."""
    tick = state.tick
    trips = []
    for i, a in enumerate(state.agents):
        target = targets.get(a.agent_id, routine_target(cfg, i, a.agent_id, tick))
        if target is not None and target != a.place_id:
            trips.append(Trip(a.agent_id, a.place_id, target))
    traffic = tuple(zip(cfg.traffic_ids, state.traffic, strict=True))
    for k, (aid, place) in enumerate(traffic):
        target = destination_for(cfg.traffic[k], aid, cfg.seed, tick)
        if target is not None and target != place:
            trips.append(Trip(aid, place, target))
    movement: Movement = run_movement(cfg.city, trips, cfg.seed, tick, roads, cfg.router)
    results = {t.agent_id: t for t in movement.trips}
    column = {aid: k for k, aid in enumerate(movement.agent_ids)}

    everyone = [(a.agent_id, a.place_id) for a in state.agents] + list(traffic)

    def every_agent(rows: Grid, staying: Callable[[int], int]) -> Grid:
        return tuple(
            tuple(row[column[aid]] if aid in column else staying(p) for aid, p in everyone)
            for row in rows
        )

    positions = every_agent(movement.positions, inside)
    headings = every_agent(movement.headings, lambda _: NO_HEADING)
    places = tuple(results[aid].place if aid in results else p for aid, p in traffic)
    return results, positions, headings, places


def _stats(trip: TripResult | None) -> tuple:
    """A trip's columns of the agent row: lost, waits, blocked, detour, slow_steps, late,
    travelled."""
    if trip is None:
        return ()
    return trip.lost, trip.waits, trip.blocks, trip.detour, trip.slow_steps, trip.late, True


def _pipeline_lead(
    cfg: WorldConfig, index: int, a: AgentState, tick: int
) -> tuple[Charge, Lead | None, burden.Stimulus | None]:
    """Pipeline mode: find the agent's stimulus without charging for it. The leader and its
    record follow the distance rule exactly; the charged record changes only when a
    decision charges (resolve) or when nothing reaches the agent any more (reset to 0)."""
    persona, anchors = cfg.personas[index], cfg.anchors(index)
    lead = leading_stimulus(cfg.city, anchors, cfg.disruptions, tick, cfg.reach)
    kind = transition(a.leader, lead)
    if kind is None:
        return Charge(0.0, a.charged if lead is not None else 0.0, a.leader), None, lead
    if kind == "ended":
        assert a.leader is not None
        old = ended_stimulus(cfg.city, a.agent_id, anchors, cfg.disruptions, a.leader)
        record = stimulus_record(a.agent_id, "ended", old, None, 0.0, cfg.reach)
        return Charge(0.0, 0.0, None, record), Lead("ended", old, 0.0, 0.0), None
    assert lead is not None
    rule = burden.onset_increase(persona, lead.severity, lead.distance, cfg.reach)
    raw = burden.raw_increase(persona, lead.severity, lead.distance, cfg.reach)
    record = stimulus_record(a.agent_id, kind, lead, persona, 0.0, cfg.reach)
    return Charge(0.0, a.charged, lead.disruption_id, record), Lead(kind, lead, rule, raw), lead


def perceive(cfg: WorldConfig, state: WorldState) -> Perceived:
    """The first half of a tick: the world from the active disruptions, recovery, and each
    agent's stimulus (charged by the distance rule in decision mode "none")."""
    _check(cfg, state)
    tick = state.tick
    world = world_at(cfg.city, cfg.disruptions, tick)
    pipeline = cfg.decision_mode == "pipeline"

    recovered, charges, leads, current = [], [], [], []
    tuning = cfg.tuning
    for i, a in enumerate(state.agents):
        persona = cfg.personas[i]
        if pipeline:
            charge, lead, now = _pipeline_lead(cfg, i, a, tick)
        elif cfg.distance_rule:
            charge = distance_charge(
                cfg.city,
                a.agent_id,
                persona,
                cfg.anchors(i),
                cfg.disruptions,
                tick,
                a.leader,
                a.charged,
                cfg.reach,
            )
            lead = now = None
        else:
            charge, lead, now = Charge(0.0, 0.0, None), None, None
        # Under the tuned rules, while a disruption still reaches the agent, the upset it charged
        # does not fade; upset on top of it (traffic, hold-ups) still does.
        fell = burden.recover(a.burden, persona.tru)
        reached = now is not None if pipeline else charge.leader is not None
        if tuning.hold_while_reached and reached:
            fell = max(fell, min(a.burden, a.charged))
        recovered.append(fell)
        charges.append(charge)
        leads.append(lead)
        current.append(now)
    return Perceived(tick, world, tuple(recovered), tuple(charges), tuple(leads), tuple(current))


def resolve(
    cfg: WorldConfig,
    state: WorldState,
    perceived: Perceived,
    decided: Decided = NO_DECISIONS,
) -> tuple[WorldState, TickOutput]:
    """The second half of a tick: movement (with decisions' trip targets), traffic cost,
    burden (rule, traffic and decision increases), the index."""
    _check(cfg, state)
    tick = state.tick
    if perceived.tick != tick:
        raise ValueError(f"perceived tick {perceived.tick} is not the state's tick {tick}")

    results: dict[int, TripResult] = {}
    positions = headings = None
    traffic = state.traffic
    if phase_of(tick) != Phase.NIGHT:
        roads = perceived.world.roads
        results, positions, headings, traffic = _move(cfg, state, roads, decided.targets)

    agents, rows, stimuli = [], [], []
    for i, a in enumerate(state.agents):
        persona, charge = cfg.personas[i], perceived.charges[i]
        trip = results.get(a.agent_id)
        d_traffic = 0.0
        if trip is not None and not (trip.stranded or trip.no_destination):
            d_traffic = burden.traffic_cost(trip.lost, persona.pat) * cfg.tuning.traffic_scale
        d_decision = decided.delta.get(a.agent_id, 0.0)
        charged = decided.charged.get(a.agent_id, charge.charged)
        b = burden.add(perceived.recovered[i], charge.delta + d_traffic + d_decision)
        place = trip.place if trip is not None else a.place_id
        agents.append(AgentState(a.agent_id, place, b, charged, charge.leader))
        rows.append(
            AgentTick(
                a.agent_id, place, b, charge.delta, d_traffic, *_stats(trip), d_decision=d_decision
            )
        )
        record = charge.record
        if record is not None:
            if a.agent_id in decided.charged and record.kind != "ended":
                record = replace(record, delta_applied=d_decision)
            stimuli.append(record)

    index = burden.burden_index([a.burden for a in agents])
    new_state = WorldState(tick + 1, tuple(agents), traffic)
    return new_state, TickOutput(tick, tuple(rows), tuple(stimuli), index, positions, headings)


def step(cfg: WorldConfig, state: WorldState) -> tuple[WorldState, TickOutput]:
    """Advance the world by one tick with no decisions."""
    return resolve(cfg, state, perceive(cfg, state))
