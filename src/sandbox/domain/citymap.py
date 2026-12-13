"""The grid map: road tiles and buildings that are places. The town is one area.

Tiles are numbered row by row: tile = y * width + x. Roads are two-way; occupancy per
direction is the world's concern, not the map's.

Roads run every `block` tiles and divide the map into city blocks. Every building draws its
kind from one mix for the whole town (the three survey zones were removed on 2026-11-04).
"""

import hashlib
import json
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from sandbox.domain.rng import stream
from sandbox.domain.town2 import ROWS, STATED_KINDS
from sandbox.domain.town_plans import PLAN_KINDS, PLANS


class Tile(IntEnum):
    EMPTY = 0
    ROAD = 1
    BUILDING = 2


class PlaceKind(StrEnum):
    HOME = "home"
    WORK = "work"
    SHOP = "shop"
    CIVIC = "civic"
    PARK = "park"


# How likely each building is to be each kind. One mix for the whole town: the block-weighted
# average of the three former zone mixes (12, 14 and 22 of 48 blocks), so the town as a whole
# keeps the same share of homes, workplaces, shops, public buildings and parks.
KIND_WEIGHTS: dict[PlaceKind, float] = {
    PlaceKind.HOME: 0.59,
    PlaceKind.WORK: 0.18,
    PlaceKind.SHOP: 0.15,
    PlaceKind.CIVIC: 0.04,
    PlaceKind.PARK: 0.04,
}


# The grid town runs used 2026-11-06 to 2026-11-18: smaller, with a road every 10 tiles, so
# that 100 residents crowd the roads enough to queue and a closure leaves few ways round it.
GRID_WIDTH, GRID_HEIGHT, GRID_BLOCK = 31, 21, 10
# Runs recorded before then store no block size; their town had a road every 5 tiles.
OLD_BLOCK = 5

# Map layouts a run's config can name (map.layout; absent means "grid"). New runs use the
# hand-authored town2 (decided 2026-11-18); every run stored before it keeps the grid.
# Since 2026-11-25 a run can also pick one of four further street plans (town_plans.PLANS),
# same size and ring road as town2.
LAYOUTS = ("grid", "town2", *PLANS)
TOWN_LAYOUT = "town2"
TOWN2_WIDTH, TOWN2_HEIGHT, TOWN2_SEED = 41, 31, 1
# The map seed shuffles the buildings on a fixed street plan. On town2, seed 1 is the original
# (every run before 2026-11-23); since 2026-11-25 New Run draws a random seed for every run
# (owner's decision), so any positive seed is allowed.


class MapError(ValueError):
    pass


@dataclass(frozen=True)
class Place:
    place_id: int
    kind: PlaceKind
    building: int
    entrances: tuple[int, ...]

    @property
    def entrance(self) -> int:
        return self.entrances[0]


@dataclass(frozen=True)
class CityMap:
    width: int
    height: int
    tiles: tuple[Tile, ...]
    places: tuple[Place, ...]
    _roads: frozenset[int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if len(self.tiles) != self.width * self.height:
            raise MapError("tiles must cover the grid exactly")
        roads = frozenset(i for i, t in enumerate(self.tiles) if t == Tile.ROAD)
        object.__setattr__(self, "_roads", roads)

    @property
    def roads(self) -> frozenset[int]:
        return self._roads

    def xy(self, tile: int) -> tuple[int, int]:
        return tile % self.width, tile // self.width

    def tile(self, x: int, y: int) -> int:
        return y * self.width + x

    def neighbours(self, tile: int) -> list[int]:
        """The four orthogonal neighbours inside the grid."""
        x, y = self.xy(tile)
        out = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < self.width and 0 <= ny < self.height:
                out.append(self.tile(nx, ny))
        return out

    def road_neighbours(self, tile: int, blocked: Iterable[int] = ()) -> list[int]:
        blocked = set(blocked)
        return [n for n in self.neighbours(tile) if n in self._roads and n not in blocked]

    def reachable(self, start: int, blocked: Iterable[int] = ()) -> set[int]:
        blocked = set(blocked)
        if start not in self._roads or start in blocked:
            return set()
        seen, queue = {start}, deque([start])
        while queue:
            for n in self.road_neighbours(queue.popleft(), blocked):
                if n not in seen:
                    seen.add(n)
                    queue.append(n)
        return seen

    def is_connected(self, blocked: Iterable[int] = ()) -> bool:
        """Whether every open road tile can reach every other open road tile."""
        blocked = set(blocked)
        open_roads = self._roads - blocked
        if not open_roads:
            return False
        return self.reachable(next(iter(open_roads)), blocked) == open_roads

    def cut_off_places(self, blocked: Iterable[int] = ()) -> list[Place]:
        """Places whose every entrance is blocked, so nobody can reach them for now."""
        blocked = set(blocked)
        return [p for p in self.places if all(e in blocked for e in p.entrances)]

    def places_of(self, kind: PlaceKind) -> list[Place]:
        return [p for p in self.places if p.kind == kind]

    def fingerprint(self) -> str:
        payload = {
            "size": [self.width, self.height],
            "tiles": [int(t) for t in self.tiles],
            "places": [
                [p.place_id, p.kind.value, p.building, list(p.entrances)] for p in self.places
            ],
        }
        return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def generate_map(
    seed: int,
    width: int = 41,
    height: int = 31,
    block: int = 5,
) -> CityMap:
    """A grid of two-way roads every `block` tiles, with a building on each tile beside a road.

    The defaults are the earlier town, kept for the recorded experiments and the tests; the
    runs of 2026-11-06 to 2026-11-18 used GRID_WIDTH, GRID_HEIGHT and GRID_BLOCK. Roads run
    along both edges, so width - 1 and height - 1 must be multiples of `block`.
    The same seed and settings always give the same map.
    """
    if block < 3 or width < 2 * block + 1 or height < 2 * block + 1:
        raise MapError("the map needs at least two blocks each way and blocks of 3 or more")
    if (width - 1) % block or (height - 1) % block:
        raise MapError("width - 1 and height - 1 must be multiples of the block size")
    tiles = [Tile.EMPTY] * (width * height)
    for y in range(height):
        for x in range(width):
            if x % block == 0 or y % block == 0:
                tiles[y * width + x] = Tile.ROAD

    rng = stream(seed, "map")
    places: list[Place] = []
    for tile, kind in enumerate(tiles):
        if kind != Tile.EMPTY:
            continue
        x, y = tile % width, tile // width
        entrances = [n for n in _orthogonal(x, y, width, height) if tiles[n] == Tile.ROAD]
        if not entrances:
            continue
        place_kind = rng.choices(list(KIND_WEIGHTS), weights=list(KIND_WEIGHTS.values()))[0]
        tiles[tile] = Tile.BUILDING
        places.append(Place(len(places), place_kind, tile, tuple(entrances)))

    city = CityMap(width, height, tuple(tiles), tuple(places))
    _check(city)
    return city


def town2_map(seed: int = TOWN2_SEED) -> CityMap:
    """The hand-authored town2 street plan (town2.ROWS), with kinds drawn from the map seed;
    a named place keeps its stated kind (on seed 1 it already has it, so seed 1 is unchanged)."""
    return plan_map(ROWS, seed, STATED_KINDS)


def plan_map(
    rows: tuple[str, ...], seed: int, stated_kinds: dict[tuple[int, int], str] | None = None
) -> CityMap:
    """A fixed street plan (rows in the town2 grammar) with kinds drawn from the map seed."""
    width, height = TOWN2_WIDTH, TOWN2_HEIGHT
    tiles = [
        Tile.ROAD if ch.isupper() else Tile.BUILDING if ch == "." else Tile.EMPTY
        for row in rows
        for ch in row
    ]
    rng = stream(seed, "map")
    stated = {y * width + x: PlaceKind(kind) for (x, y), kind in (stated_kinds or {}).items()}
    places: list[Place] = []
    for tile, kind in enumerate(tiles):
        if kind != Tile.BUILDING:
            continue
        x, y = tile % width, tile // width
        entrances = [n for n in _orthogonal(x, y, width, height) if tiles[n] == Tile.ROAD]
        if not entrances:
            raise MapError(f"the lot at ({x}, {y}) has no road entrance")
        place_kind = rng.choices(list(KIND_WEIGHTS), weights=list(KIND_WEIGHTS.values()))[0]
        place_kind = stated.get(tile, place_kind)
        places.append(Place(len(places), place_kind, tile, tuple(entrances)))

    city = CityMap(width, height, tuple(tiles), tuple(places))
    _check(city)
    return city


def build_map(
    layout: str,
    seed: int,
    width: int,
    height: int,
    block: int | None,
    edits: Sequence[tuple[int, str]] = (),
) -> CityMap:
    """The town a run's map settings name: the seeded grid, or a fixed street plan, with the
    run's hand edits (see `edit_map`) applied on top."""
    if layout == "grid":
        city = generate_map(seed, width=width, height=height, block=block)
    elif layout not in LAYOUTS:
        raise MapError(f"unknown map layout {layout!r}; known: {LAYOUTS}")
    elif seed < 1 or (width, height, block) != (TOWN2_WIDTH, TOWN2_HEIGHT, None):
        raise MapError(f"{layout} is 41 x 31, a map seed of 1 or more, no block size")
    else:
        city = (
            town2_map(seed)
            if layout == "town2"
            else plan_map(PLANS[layout], seed, PLAN_KINDS.get(layout))
        )
    return edit_map(city, edits) if edits else city


EDIT_KINDS = ("road", "empty", *(k.value for k in PlaceKind))


def edit_map(city: CityMap, edits: Sequence[tuple[int, str]]) -> CityMap:
    """The map with hand edits applied in order: a tile becomes road, empty or a building of
    a stated kind. Unedited buildings keep their kind; places are renumbered in tile order and
    their entrances recomputed. Raises MapError with a plain reason if the result is not a
    valid town (a road must join the network, every building needs a road beside it, the
    network stays in one piece, and a home, workplace, shop and civic building remain)."""
    tiles = list(city.tiles)
    kinds = {p.building: p.kind for p in city.places}
    new_roads: set[int] = set()
    for tile, kind in edits:
        if not 0 <= tile < len(tiles):
            raise MapError(f"tile {tile} is outside the map")
        if kind not in EDIT_KINDS:
            raise MapError(f"{kind!r} is not something a tile can be changed to")
        kinds.pop(tile, None)
        new_roads.discard(tile)
        if kind == "road":
            tiles[tile] = Tile.ROAD
            new_roads.add(tile)
        elif kind == "empty":
            tiles[tile] = Tile.EMPTY
        else:
            tiles[tile] = Tile.BUILDING
            kinds[tile] = PlaceKind(kind)
    w, h = city.width, city.height
    for tile in sorted(new_roads):
        x, y = tile % w, tile // w
        if tiles[tile] == Tile.ROAD and not any(
            tiles[n] == Tile.ROAD for n in _orthogonal(x, y, w, h)
        ):
            raise MapError(f"a new road at ({x}, {y}) must touch an existing road")
    places: list[Place] = []
    for tile, t in enumerate(tiles):
        if t != Tile.BUILDING:
            continue
        x, y = tile % w, tile // w
        entrances = tuple(n for n in _orthogonal(x, y, w, h) if tiles[n] == Tile.ROAD)
        if not entrances:
            raise MapError(f"the building at ({x}, {y}) would have no road next to it")
        places.append(Place(len(places), kinds[tile], tile, entrances))
    edited = CityMap(w, h, tuple(tiles), tuple(places))
    _check(edited)
    return edited


def _orthogonal(x: int, y: int, width: int, height: int) -> list[int]:
    out = []
    for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            out.append(ny * width + nx)
    return out


def _check(city: CityMap) -> None:
    if not city.is_connected():
        raise MapError("the road network would be split into separate pieces")
    for kind in (PlaceKind.HOME, PlaceKind.WORK, PlaceKind.SHOP, PlaceKind.CIVIC):
        if not city.places_of(kind):
            raise MapError(f"the map has no {kind.value} place")
