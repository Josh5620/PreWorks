"""The disruption catalogue: roadblock, road closure and construction.

All three are sudden and caused by the authorities. Roadblocks and road closures make road
tiles impassable; construction closes a building and slows the roads around it.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from sandbox.domain.citymap import CityMap, PlaceKind, Tile


class DisruptionType(StrEnum):
    ROADBLOCK = "roadblock"
    ROAD_CLOSURE = "road_closure"
    CONSTRUCTION = "construction"


class PlacementError(ValueError):
    pass


# Provisional; confirmed in Stage 2 (decision D3).
SLOW_ZONE_MIN_RADIUS = 1
SLOW_ZONE_MAX_RADIUS = 5


@dataclass(frozen=True)
class Disruption:
    disruption_id: int
    kind: DisruptionType
    severity: float
    start_tick: int
    duration: int
    tiles: tuple[int, ...] = ()
    place_id: int | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.severity <= 1.0:
            raise PlacementError(f"severity is 0-1, got {self.severity}")
        if self.start_tick < 0:
            raise PlacementError("start tick cannot be negative")
        if self.duration < 1:
            raise PlacementError("duration is at least one tick")
        if self.kind == DisruptionType.CONSTRUCTION:
            if self.place_id is None or self.tiles:
                raise PlacementError("construction names a building place and no road tiles")
        elif self.place_id is not None or not self.tiles:
            raise PlacementError(f"a {self.kind.value} names road tiles and no place")

    @property
    def end_tick(self) -> int:
        return self.start_tick + self.duration

    def active_at(self, tick: int) -> bool:
        return self.start_tick <= tick < self.end_tick

    def impassable_tiles(self) -> tuple[int, ...]:
        return self.tiles if self.kind != DisruptionType.CONSTRUCTION else ()


def slow_zone_radius(severity: float) -> int:
    span = SLOW_ZONE_MAX_RADIUS - SLOW_ZONE_MIN_RADIUS
    return SLOW_ZONE_MIN_RADIUS + round(severity * span)


def slow_zone_tiles(city: CityMap, disruption: Disruption) -> frozenset[int]:
    """Road tiles within the severity-scaled radius (Manhattan) of a construction site."""
    if disruption.kind != DisruptionType.CONSTRUCTION:
        return frozenset()
    site = city.places[disruption.place_id].building
    sx, sy = city.xy(site)
    radius = slow_zone_radius(disruption.severity)
    return frozenset(
        tile
        for tile in city.roads
        if abs(city.xy(tile)[0] - sx) + abs(city.xy(tile)[1] - sy) <= radius
    )


def _is_straight_segment(city: CityMap, tiles: Sequence[int]) -> bool:
    points = sorted(city.xy(t) for t in tiles)
    xs, ys = {p[0] for p in points}, {p[1] for p in points}
    if len(xs) == 1:
        span = sorted(p[1] for p in points)
    elif len(ys) == 1:
        span = sorted(p[0] for p in points)
    else:
        return False
    return span == list(range(span[0], span[0] + len(span)))


def _footprint(city: CityMap, disruption: Disruption) -> set[int]:
    """The tiles a disruption takes up: its road tiles, or construction's building."""
    if disruption.kind == DisruptionType.CONSTRUCTION:
        place_id = disruption.place_id
        return {city.places[place_id].building} if 0 <= place_id < len(city.places) else set()
    return set(disruption.tiles)


def validate_placement(
    city: CityMap, disruption: Disruption, others: Iterable[Disruption] = ()
) -> None:
    """Raise PlacementError unless the disruption can be placed on this map.

    `others` are the run's other disruptions. None of them may share a tile with this one,
    whenever they run; those that overlap it in time also count when checking that the road
    network stays in one piece. A placement may leave a building with no open entrance; the
    world re-routes agents bound for it.
    """
    others = tuple(o for o in others if o.disruption_id != disruption.disruption_id)
    if disruption.kind == DisruptionType.CONSTRUCTION:
        if not 0 <= disruption.place_id < len(city.places):
            raise PlacementError(f"no place {disruption.place_id}")
        if city.places[disruption.place_id].kind == PlaceKind.PARK:
            raise PlacementError("construction can't go on a park")
        _refuse_shared(city, disruption, others)
        return

    tiles = disruption.tiles
    if len(set(tiles)) != len(tiles):
        raise PlacementError("a tile is listed twice")
    for tile in tiles:
        if not 0 <= tile < len(city.tiles) or city.tiles[tile] != Tile.ROAD:
            raise PlacementError(f"tile {tile} is not a road")
    if disruption.kind == DisruptionType.ROADBLOCK and len(tiles) != 1:
        raise PlacementError("a roadblock covers exactly one road tile")
    if disruption.kind == DisruptionType.ROAD_CLOSURE:
        if len(tiles) < 2 or not _is_straight_segment(city, tiles):
            raise PlacementError("a road closure is a straight run of two or more road tiles")

    _refuse_shared(city, disruption, others)

    blocked = set(tiles)
    for other in others:
        if _overlaps(other, disruption):
            blocked.update(other.impassable_tiles())
    if not city.is_connected(blocked):
        raise PlacementError("this placement would split the road network")


def _refuse_shared(city: CityMap, disruption: Disruption, others: Sequence[Disruption]) -> None:
    mine = _footprint(city, disruption)
    if any(mine & _footprint(city, other) for other in others):
        raise PlacementError("two disruptions can't share a tile")


def _overlaps(a: Disruption, b: Disruption) -> bool:
    return a.start_tick < b.end_tick and b.start_tick < a.end_tick
