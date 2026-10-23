"""Movement within one day tick: agents travel their trips over STEPS movement steps.

Rules (decision D2, the Stage 2 plan and its council review):
- A slot is (road tile, heading); one agent per slot. Heading is the direction of the move
  that brought the agent onto the tile. An agent stepping out of a building takes the
  heading of its first road move, or, if its entrance is also the destination's, the
  heading of the move into the destination building.
- Leaving a building onto the road needs a free slot. Only the step from the entrance tile
  into the destination building is exempt; on that step the agent leaves the road.
- Each step the order of agents is shuffled from a stream keyed by tick and step, and moves
  are resolved in passes until none succeeds, so a queue in one lane advances together.
  Agents heading opposite ways on one tile use different slots and pass.
- A blocked agent waits; after REPLAN_AFTER consecutive waits it re-plans with the blocking
  tile excluded. It takes the new path only if it is at most REPLAN_MAX_EXTRA tiles longer
  than the rest of its current path; otherwise it keeps waiting (decided 2026-10-21, after
  re-plans that circled a whole block for a blocker about to clear).
- Entering a slow-zone tile costs one extra step dwelling on it.
- Departure = min(U{0..MAX_DEPARTURE}, max(0, STEPS - planned - ARRIVAL_BOUND)), drawn per
  tick, where planned is the trip's step count on the disrupted map.
- Free flow (ff) is the trip's step count on the undisrupted map to the routine
  destination; lost = max(0, (arrival - departure + 1) - ff).
- A trip unfinished after the last step counts as arrived: it is placed at its destination,
  its remaining steps are added (arrival = last step + remaining) and it is marked late.
- A closed destination (closed place, or every entrance blocked) is replaced by the open
  place of the same kind nearest to it by road; the detour counts as lost steps.
- An agent whose origin has no open entrance cannot leave; it stays and is marked stranded.
- An agent for whom no open place of the destination's kind exists (or none can be reached
  from its origin's open entrances) stays and is marked no_destination, not stranded.
  Neither kind of stay loses steps, so neither carries a traffic cost.
- GridlockError if no travelling agent moves for GRIDLOCK_STEPS consecutive steps.

A trip's step count is: one step out onto the entrance, the road steps, one step into the
building, plus one per slow tile entered.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from sandbox.core.routing import Router, heading
from sandbox.domain.citymap import CityMap, Place
from sandbox.domain.rng import stream
from sandbox.domain.routine import UNREACHABLE, distance_to, road_distances

STEPS = 60
MAX_DEPARTURE = 9
ARRIVAL_BOUND = 12
REPLAN_AFTER = 2
REPLAN_MAX_EXTRA = 4
GRIDLOCK_STEPS = 10
NO_HEADING = -1


class GridlockError(RuntimeError):
    pass


def inside(place_id: int) -> int:
    """Position code for an agent inside a place; road tiles are coded as themselves."""
    return -1 - place_id


def place_at(position: int) -> int | None:
    """The place a position code is inside, or None for a road tile."""
    return -1 - position if position < 0 else None


@dataclass(frozen=True)
class Trip:
    agent_id: int
    origin: int
    destination: int


@dataclass(frozen=True)
class Roads:
    """The state of the map for this tick: impassable tiles, slow tiles and closed places."""

    blocked: frozenset[int] = frozenset()
    slow: frozenset[int] = frozenset()
    closed: frozenset[int] = frozenset()


OPEN_ROADS = Roads()


@dataclass(frozen=True)
class TripResult:
    agent_id: int
    destination: int
    place: int
    departure: int
    arrival: int | None
    planned: int
    free_flow: int
    lost: int
    waits: int
    blocks: int
    replans: int
    slow_steps: int
    detour: int
    late: bool = False
    stranded: bool = False
    no_destination: bool = False


@dataclass(frozen=True)
class Movement:
    agent_ids: tuple[int, ...]
    positions: tuple[tuple[int, ...], ...]
    headings: tuple[tuple[int, ...], ...]
    trips: tuple[TripResult, ...]


@dataclass
class _Agent:
    trip: Trip
    destination: int
    goals: tuple[int, ...]
    path: list[int]
    departure: int
    planned: int
    free_flow: int
    detour: int
    index: int = 0
    on_road: bool = False
    exit_heading: int = 0
    heading: int = 0
    dwell: int = 0
    waits: int = 0
    run: int = 0
    blocks: int = 0
    replans: int = 0
    slow_steps: int = 0
    arrival: int | None = None
    late: bool = False
    exits: tuple[int, ...] = field(default_factory=tuple)


def open_entrances(place: Place, blocked: frozenset[int]) -> tuple[int, ...]:
    return tuple(sorted(e for e in place.entrances if e not in blocked))


def is_closed(place: Place, roads: Roads) -> bool:
    return place.place_id in roads.closed or not open_entrances(place, roads.blocked)


def open_destination(city: CityMap, place_id: int, roads: Roads) -> int | None:
    """The place itself if open, else the nearest open place of its kind by road distance
    from the closed place's entrances (ties to the lower id); None if no place is open."""
    place = city.places[place_id]
    if not is_closed(place, roads):
        return place_id
    reach = road_distances(city, place.entrances, roads.blocked - set(place.entrances))
    ranked = sorted(
        (distance_to(reach, p), p.place_id)
        for p in city.places
        if p.kind == place.kind and p.place_id != place_id and not is_closed(p, roads)
    )
    ranked = [(d, pid) for d, pid in ranked if d != UNREACHABLE]
    return ranked[0][1] if ranked else None


def _steps(path: Sequence[int], slow: frozenset[int]) -> int:
    return len(path) + 1 + sum(1 for t in path if t in slow)


def _exit_heading(city: CityMap, path: Sequence[int], destination: int) -> int:
    if len(path) > 1:
        return heading(city, path[0], path[1])
    return heading(city, path[0], city.places[destination].building)


def _best_exit(
    router: Router,
    exits: Sequence[int],
    goals: Sequence[int],
    blocked: frozenset[int],
    avoid: int | None = None,
) -> list[int] | None:
    best = None
    for e in exits:
        if e == avoid:
            continue
        p = (
            router.path(e, goals, blocked)
            if avoid is None
            else router.replan(e, goals, blocked, avoid)
        )
        if p is not None and (best is None or len(p) < len(best)):
            best = p
    return best


def run_movement(
    city: CityMap,
    trips: Sequence[Trip],
    seed: int,
    tick: int,
    roads: Roads = OPEN_ROADS,
    router: Router | None = None,
    stagger: bool = True,
) -> Movement:
    """Move every trip through one day tick; positions per step and stats per agent.

    Positions are listed per step in agent-id order: a road tile, or inside(place_id).
    Headings are listed the same way: an index into HEADINGS on the road, NO_HEADING inside.
    """
    router = router or Router(city)
    ordered = sorted(trips, key=lambda t: t.agent_id)
    if len({t.agent_id for t in ordered}) != len(ordered):
        raise ValueError("each agent makes at most one trip per tick")
    blocked, slow = roads.blocked, roads.slow
    departures = stream(seed, f"departure:{tick}")

    agents: list[_Agent] = []
    done: dict[int, TripResult] = {}
    for trip in ordered:
        draw = departures.randint(0, MAX_DEPARTURE)
        origin = city.places[trip.origin]
        target = city.places[trip.destination]
        ff_field = router.field(target.entrances)
        free_flow = 2 + distance_to(ff_field, origin)
        destination = open_destination(city, trip.destination, roads)
        exits = open_entrances(origin, blocked)
        path = None
        if destination is not None and destination != trip.origin and exits:
            goals = open_entrances(city.places[destination], blocked)
            path = _best_exit(router, exits, goals, blocked)
        if path is None:
            leaving = destination != trip.origin
            done[trip.agent_id] = TripResult(
                trip.agent_id, trip.destination, trip.origin, 0, None, 0, free_flow,
                0, 0, 0, 0, 0, 0, stranded=leaving and not exits,
                no_destination=leaving and (destination is None or bool(exits)),
            )  # fmt: skip
            continue
        planned = _steps(path, slow)
        departure = min(draw, max(0, STEPS - planned - ARRIVAL_BOUND)) if stagger else 0
        agents.append(
            _Agent(
                trip=trip,
                destination=destination,
                goals=goals,
                path=path,
                departure=departure,
                planned=planned,
                free_flow=free_flow,
                detour=max(0, len(path) + 1 - free_flow),
                exit_heading=_exit_heading(city, path, destination),
                exits=exits,
            )
        )

    slots: dict[tuple[int, int], int] = {}
    frames: list[tuple[tuple[int, int], ...]] = []
    stalled = 0
    for step in range(STEPS):
        order = [i for i, a in enumerate(agents) if a.arrival is None and a.departure <= step]
        stream(seed, f"priority:{tick}:{step}").shuffle(order)
        handled = set()
        for i in order:
            a = agents[i]
            if a.dwell:
                a.dwell -= 1
                a.slow_steps += 1
                handled.add(i)
        progress = True
        while progress:
            progress = False
            for i in order:
                if i not in handled and _try_move(city, agents[i], i, step, slots, slow):
                    handled.add(i)
                    progress = True
        for i in order:
            a = agents[i]
            if i in handled:
                a.run = 0
                continue
            a.waits += 1
            if a.run == 0:
                a.blocks += 1
            a.run += 1
            if a.run >= REPLAN_AFTER:
                a.run = 0
                _replan(city, router, a, blocked)
        if order and not handled:
            stalled += 1
            if stalled >= GRIDLOCK_STEPS:
                raise GridlockError(f"no agent moved for {GRIDLOCK_STEPS} steps at tick {tick}")
        else:
            stalled = 0
        frames.append(
            tuple((_position(a), a.heading if _on_road(a) else NO_HEADING) for a in agents)
        )

    results = dict(done)
    for a in agents:
        results[a.trip.agent_id] = _result(a, slow)
    agent_ids = tuple(t.agent_id for t in ordered)
    index = {a.trip.agent_id: k for k, a in enumerate(agents)}
    rows = [
        [
            frame[index[aid]] if aid in index else (inside(results[aid].place), NO_HEADING)
            for aid in agent_ids
        ]
        for frame in frames
    ]
    return Movement(
        agent_ids,
        tuple(tuple(p for p, _ in row) for row in rows),
        tuple(tuple(h for _, h in row) for row in rows),
        tuple(results[aid] for aid in agent_ids),
    )


def _try_move(
    city: CityMap,
    a: _Agent,
    i: int,
    step: int,
    slots: dict[tuple[int, int], int],
    slow: frozenset[int],
) -> bool:
    if not a.on_road:
        slot = (a.path[0], a.exit_heading)
        if slot in slots:
            return False
        slots[slot] = i
        a.on_road, a.heading, a.index = True, a.exit_heading, 0
        a.dwell = 1 if a.path[0] in slow else 0
        return True
    here = a.path[a.index]
    if a.index == len(a.path) - 1:
        del slots[(here, a.heading)]
        a.arrival = step
        return True
    nxt = a.path[a.index + 1]
    h = heading(city, here, nxt)
    if (nxt, h) in slots:
        return False
    del slots[(here, a.heading)]
    slots[(nxt, h)] = i
    a.heading, a.index = h, a.index + 1
    a.dwell = 1 if nxt in slow else 0
    return True


def _replan(city: CityMap, router: Router, a: _Agent, blocked: frozenset[int]) -> None:
    if not a.on_road:
        new = _best_exit(router, a.exits, a.goals, blocked, avoid=a.path[0])
        if new is not None and len(new) - len(a.path) <= REPLAN_MAX_EXTRA:
            a.path, a.replans = new, a.replans + 1
            a.exit_heading = _exit_heading(city, new, a.destination)
        return
    here = a.path[a.index]
    new = router.replan(here, a.goals, blocked, avoid=a.path[a.index + 1])
    if new is not None and len(new) - len(a.path[a.index :]) <= REPLAN_MAX_EXTRA:
        a.path, a.index, a.replans = new, 0, a.replans + 1


def _on_road(a: _Agent) -> bool:
    return a.on_road and a.arrival is None


def _position(a: _Agent) -> int:
    if a.arrival is not None:
        return inside(a.destination)
    if not a.on_road:
        return inside(a.trip.origin)
    return a.path[a.index]


def _result(a: _Agent, slow: frozenset[int]) -> TripResult:
    arrival, late = a.arrival, False
    if arrival is None:
        if a.on_road:
            ahead = a.path[a.index + 1 :]
            remaining = len(ahead) + 1 + a.dwell
        else:
            ahead = a.path
            remaining = len(ahead) + 1
        remaining += sum(1 for t in ahead if t in slow)
        arrival, late = STEPS - 1 + remaining, True
    lost = max(0, (arrival - a.departure + 1) - a.free_flow)
    return TripResult(
        agent_id=a.trip.agent_id,
        destination=a.destination,
        place=a.destination,
        departure=a.departure,
        arrival=arrival,
        planned=a.planned,
        free_flow=a.free_flow,
        lost=lost,
        waits=a.waits,
        blocks=a.blocks,
        replans=a.replans,
        slow_steps=a.slow_steps,
        detour=a.detour,
        late=late,
    )
