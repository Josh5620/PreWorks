"""The rules the grid pins were made by (docs/research/stage3-scenario.md,
docs/research/town-31x21-runs.md),
written once so the town2 scenarios are pinned by rule. Centre c = (width // 2, height // 2);
"nearest" is Manhattan distance, ties to the lower tile or place id. Each rule checks its
placement with validate_placements and raises AssertionError when nothing fits.
"""

from sandbox.domain.citymap import CityMap, PlaceKind, Tile
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.runner.run import validate_placements


def _valid(city: CityMap, disruptions: tuple[Disruption, ...]) -> bool:
    try:
        validate_placements(city, disruptions)
    except PlacementError:
        return False
    return True


def _all_road(city: CityMap, points: list[tuple[int, int]]) -> bool:
    return all(
        0 <= x < city.width and 0 <= y < city.height and city.tiles[city.tile(x, y)] == Tile.ROAD
        for x, y in points
    )


def _nearest_road(city: CityMap, x0: int, y0: int) -> int:
    return min(city.roads, key=lambda t: (abs(city.xy(t)[0] - x0) + abs(city.xy(t)[1] - y0), t))


def _closure(city: CityMap, points: list[tuple[int, int]]) -> tuple[int, ...] | None:
    """The run's tiles if all are road and the closure is valid alone (ticks 8-47)."""
    if not _all_road(city, points):
        return None
    tiles = tuple(city.tile(x, y) for x, y in points)
    ok = _valid(city, (Disruption(0, DisruptionType.ROAD_CLOSURE, 0.8, 8, 40, tiles),))
    return tiles if ok else None


def stage3_pins(city: CityMap) -> tuple[int, int, tuple[int, int, int]]:
    """(roadblock tile, construction place id, closure tiles) for the stage3 scenario.

    Roadblock: the road tile nearest c (0.8, ticks 8-47). Construction: the WORK place whose
    building is nearest c among those whose building is at least 6 from the roadblock (0.6,
    ticks 30-89). Closure: for x in c.x + 1 .. width - 1, the first (x, c.y - 3..c.y - 1)
    that is all road and valid with the other two (0.9, ticks 60-89).
    """
    cx, cy = city.width // 2, city.height // 2
    roadblock = _nearest_road(city, cx, cy)
    rx, ry = city.xy(roadblock)

    def dist(place, x0, y0):
        x, y = city.xy(place.building)
        return abs(x - x0) + abs(y - y0)

    works = [p for p in city.places_of(PlaceKind.WORK) if dist(p, rx, ry) >= 6]
    if not works:
        raise AssertionError("no construction placement")
    construction = min(works, key=lambda p: (dist(p, cx, cy), p.place_id)).place_id
    pins = (
        Disruption(0, DisruptionType.ROADBLOCK, 0.8, 8, 40, (roadblock,)),
        Disruption(1, DisruptionType.CONSTRUCTION, 0.6, 30, 60, (), construction),
    )
    for x in range(cx + 1, city.width):
        points = [(x, cy - 3), (x, cy - 2), (x, cy - 1)]
        if not _all_road(city, points):
            continue
        tiles = tuple(city.tile(px, py) for px, py in points)
        closure = Disruption(2, DisruptionType.ROAD_CLOSURE, 0.9, 60, 30, tiles)
        if _valid(city, (*pins, closure)):
            return roadblock, construction, tiles
    raise AssertionError("no closure placement")


def scenario_a_tiles(city: CityMap) -> tuple[int, int, int, int]:
    """Scenario A, the central closure: from the stage3 roadblock (x0, y0), the horizontal run
    x0 - 2 .. x0 + 1 on y0, else the vertical run y0 - 2 .. y0 + 1 on x0."""
    x0, y0 = city.xy(_nearest_road(city, city.width // 2, city.height // 2))
    for points in (
        [(x, y0) for x in range(x0 - 2, x0 + 2)],
        [(x0, y) for y in range(y0 - 2, y0 + 2)],
    ):
        if tiles := _closure(city, points):
            return tiles
    raise AssertionError("no scenario A placement")


def scenario_b_tiles(city: CityMap) -> tuple[int, int, int, int]:
    """Scenario B, the edge closure: from the road tile nearest (0, 0), the vertical run of four
    downwards, else the horizontal run of four rightwards."""
    x0, y0 = city.xy(_nearest_road(city, 0, 0))
    for points in (
        [(x0, y) for y in range(y0, y0 + 4)],
        [(x, y0) for x in range(x0, x0 + 4)],
    ):
        if tiles := _closure(city, points):
            return tiles
    raise AssertionError("no scenario B placement")
