"""The daily routine: where each agent lives, works and shops, and which trip each tick makes.

A day is four ticks: morning (home to work), midday (work to shop), evening (shop to home)
and night (no travel). Everyone follows the same routine.
"""

from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import IntEnum

from sandbox.domain.citymap import CityMap, Place, PlaceKind
from sandbox.domain.population import AgentSpec
from sandbox.domain.rng import stream

TICKS_PER_DAY = 4
WORK_RADIUS = 36
NEAREST_SHOPS = 3
WORK_ZONE_WEIGHTS = (3.0, 1.5, 1.0)
UNREACHABLE = -1


class Phase(IntEnum):
    MORNING = 0
    MIDDAY = 1
    EVENING = 2
    NIGHT = 3


def phase_of(tick: int) -> Phase:
    return Phase(tick % TICKS_PER_DAY)


@dataclass(frozen=True)
class Destinations:
    home: int
    work: int
    shops: tuple[int, ...]


def road_distances(
    city: CityMap, sources: Iterable[int], blocked: Iterable[int] = ()
) -> tuple[int, ...]:
    """Steps along open road tiles from the nearest source to every tile.

    Indexed by tile; UNREACHABLE for tiles that are not open road or cannot be reached.
    Sources that are blocked or not road are ignored.
    """
    blocked = frozenset(blocked)
    roads = city.roads
    width, height = city.width, city.height
    dist = [UNREACHABLE] * (width * height)
    queue: deque[int] = deque()
    for s in sorted(set(sources)):
        if s in roads and s not in blocked and dist[s] == UNREACHABLE:
            dist[s] = 0
            queue.append(s)
    while queue:
        tile = queue.popleft()
        x, y = tile % width, tile // width
        d = dist[tile] + 1
        for nx, ny in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)):
            if 0 <= nx < width and 0 <= ny < height:
                n = ny * width + nx
                if dist[n] == UNREACHABLE and n in roads and n not in blocked:
                    dist[n] = d
                    queue.append(n)
    return tuple(dist)


def distance_to(field: Sequence[int], place: Place) -> int:
    """Road distance from a field's sources to the place's nearest reachable entrance."""
    reached = [field[e] for e in place.entrances if field[e] != UNREACHABLE]
    return min(reached) if reached else UNREACHABLE


def assign_destinations(city: CityMap, specs: Sequence[AgentSpec], seed: int) -> list[Destinations]:
    """Home, workplace and nearby shops for each agent, in agent-id order.

    Home: drawn among the HOME places in the agent's own zone, without replacement while any
    are unused; once a zone runs out, its homes are reused (drawn with replacement).
    Workplace: drawn once among WORK places within WORK_RADIUS road tiles of home, weighted
    by the workplace's zone (inner 3 : established 1.5 : outer 1).
    Shops: the NEAREST_SHOPS SHOP places nearest home by road distance, ties to the lower id.
    Road distance between places is the shortest road path between any of their entrances,
    on the undisrupted map.
    """
    ordered = sorted(specs, key=lambda s: s.agent_id)
    home_rng, work_rng = stream(seed, "homes"), stream(seed, "work")
    used: set[int] = set()
    works = city.places_of(PlaceKind.WORK)
    shops = city.places_of(PlaceKind.SHOP)
    out = []
    for spec in ordered:
        zone_homes = [p.place_id for p in city.places_of(PlaceKind.HOME, spec.zone)]
        if not zone_homes:
            raise ValueError(f"zone {spec.zone} has no homes")
        unused = [h for h in zone_homes if h not in used]
        home = home_rng.choice(unused or zone_homes)
        used.add(home)

        field = road_distances(city, city.places[home].entrances)
        near = [(distance_to(field, w), w) for w in works]
        near = [(d, w) for d, w in near if d != UNREACHABLE and d <= WORK_RADIUS]
        if not near:
            raise ValueError(f"home {home} has no workplace within {WORK_RADIUS} road tiles")
        weights = [WORK_ZONE_WEIGHTS[w.zone] for _, w in near]
        work = work_rng.choices([w.place_id for _, w in near], weights=weights)[0]

        ranked = sorted(
            (distance_to(field, s), s.place_id)
            for s in shops
            if distance_to(field, s) != UNREACHABLE
        )
        out.append(Destinations(home, work, tuple(pid for _, pid in ranked[:NEAREST_SHOPS])))
    return out


def shop_for(destinations: Destinations, agent_id: int, seed: int, tick: int) -> int:
    """The shop an agent visits on the day of this tick: one of its shops, drawn per day.

    Keyed by day, so the midday and evening trips of one day agree on the shop.
    """
    day = tick // TICKS_PER_DAY
    return stream(seed, f"shop:{day}:{agent_id}").choice(destinations.shops)


def destination_for(destinations: Destinations, agent_id: int, seed: int, tick: int) -> int | None:
    """The place this tick's trip heads for, or None at night."""
    phase = phase_of(tick)
    if phase == Phase.MORNING:
        return destinations.work
    if phase == Phase.MIDDAY:
        return shop_for(destinations, agent_id, seed, tick)
    if phase == Phase.EVENING:
        return destinations.home
    return None
