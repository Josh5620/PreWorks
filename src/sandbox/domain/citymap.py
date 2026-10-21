"""The grid map: road tiles, buildings that are places, and three zones.

Tiles are numbered row by row: tile = y * width + x. Roads are two-way; occupancy per
direction is the world's concern, not the map's.

Roads run every `block` tiles and divide the map into city blocks. Each block lies wholly in
one zone. Zones are rings of blocks around the centre: the inner city in the middle, then
the established suburbs, then the outer suburbs. Ring sizes follow the respondent shares.
"""

import hashlib
import json
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from sandbox.domain.rng import stream

ZONE_COUNT = 3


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


# How likely each building is to be each kind, per zone. The inner city is mostly work and
# shops; the suburbs are mostly homes.
KIND_WEIGHTS: tuple[dict[PlaceKind, float], ...] = (
    {PlaceKind.HOME: 0.30, PlaceKind.WORK: 0.35, PlaceKind.SHOP: 0.25, PlaceKind.CIVIC: 0.10},
    {
        PlaceKind.HOME: 0.60,
        PlaceKind.WORK: 0.15,
        PlaceKind.SHOP: 0.15,
        PlaceKind.CIVIC: 0.05,
        PlaceKind.PARK: 0.05,
    },
    {PlaceKind.HOME: 0.75, PlaceKind.WORK: 0.10, PlaceKind.SHOP: 0.10, PlaceKind.PARK: 0.05},
)


class MapError(ValueError):
    pass


@dataclass(frozen=True)
class Place:
    place_id: int
    kind: PlaceKind
    building: int
    entrances: tuple[int, ...]
    zone: int

    @property
    def entrance(self) -> int:
        return self.entrances[0]


@dataclass(frozen=True)
class CityMap:
    width: int
    height: int
    tiles: tuple[Tile, ...]
    zones: tuple[int, ...]
    places: tuple[Place, ...]
    _roads: frozenset[int] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if len(self.tiles) != self.width * self.height or len(self.zones) != len(self.tiles):
            raise MapError("tiles and zones must cover the grid exactly")
        roads = frozenset(i for i, t in enumerate(self.tiles) if t == Tile.ROAD)
        object.__setattr__(self, "_roads", roads)

    @property
    def roads(self) -> frozenset[int]:
        return self._roads

    def xy(self, tile: int) -> tuple[int, int]:
        return tile % self.width, tile // self.width

    def tile(self, x: int, y: int) -> int:
        return y * self.width + x

    def block_of(self, tile: int, block: int) -> tuple[int, int]:
        """The city block a tile belongs to: roads go with the block below and to the right."""
        x, y = self.xy(tile)
        last_x, last_y = (self.width - 1) // block - 1, (self.height - 1) // block - 1
        return min(x // block, last_x), min(y // block, last_y)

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

    def places_of(self, kind: PlaceKind, zone: int | None = None) -> list[Place]:
        return [p for p in self.places if p.kind == kind and (zone is None or p.zone == zone)]

    def fingerprint(self) -> str:
        payload = {
            "size": [self.width, self.height],
            "tiles": [int(t) for t in self.tiles],
            "zones": list(self.zones),
            "places": [
                [p.place_id, p.kind.value, p.building, list(p.entrances), p.zone]
                for p in self.places
            ],
        }
        return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def block_zones(
    blocks_x: int, blocks_y: int, zone_shares: Sequence[float]
) -> dict[tuple[int, int], int]:
    """Zone of each city block: blocks nearest the centre are inner city, the next ring the
    established suburbs, the rest outer suburbs, with block counts in proportion to the shares.

    Distance is elliptical, scaled by the grid's half-size, so the rings follow the map's
    shape. Ties go to the block higher up, then further left.
    """
    if len(zone_shares) != ZONE_COUNT or min(zone_shares) <= 0:
        raise MapError("three positive zone shares are needed")
    total_blocks = blocks_x * blocks_y
    total_share = sum(zone_shares)
    inner = round(total_blocks * zone_shares[0] / total_share)
    middle = round(total_blocks * (zone_shares[0] + zone_shares[1]) / total_share)
    cx, cy = (blocks_x - 1) / 2, (blocks_y - 1) / 2

    def distance(b: tuple[int, int]) -> tuple[float, int, int]:
        bx, by = b
        return (((bx - cx) / (blocks_x / 2)) ** 2 + ((by - cy) / (blocks_y / 2)) ** 2, by, bx)

    ranked = sorted(((bx, by) for by in range(blocks_y) for bx in range(blocks_x)), key=distance)
    return {b: 0 if rank < inner else 1 if rank < middle else 2 for rank, b in enumerate(ranked)}


def generate_map(
    seed: int,
    width: int = 41,
    height: int = 31,
    block: int = 5,
    zone_shares: Sequence[float] = (11, 13, 21),
) -> CityMap:
    """A grid of two-way roads every `block` tiles, with a building on each tile beside a road.

    Roads run along both edges, so width - 1 and height - 1 must be multiples of `block`.
    The same seed and settings always give the same map.
    """
    if block < 3 or width < 2 * block + 1 or height < 2 * block + 1:
        raise MapError("the map needs at least two blocks each way and blocks of 3 or more")
    if (width - 1) % block or (height - 1) % block:
        raise MapError("width - 1 and height - 1 must be multiples of the block size")
    blocks_x, blocks_y = (width - 1) // block, (height - 1) // block
    block_zone = block_zones(blocks_x, blocks_y, zone_shares)
    tiles = [Tile.EMPTY] * (width * height)
    for y in range(height):
        for x in range(width):
            if x % block == 0 or y % block == 0:
                tiles[y * width + x] = Tile.ROAD
    zones = tuple(
        block_zone[(min(x // block, blocks_x - 1), min(y // block, blocks_y - 1))]
        for y in range(height)
        for x in range(width)
    )

    rng = stream(seed, "map")
    places: list[Place] = []
    for tile, kind in enumerate(tiles):
        if kind != Tile.EMPTY:
            continue
        x, y = tile % width, tile // width
        entrances = [n for n in _orthogonal(x, y, width, height) if tiles[n] == Tile.ROAD]
        if not entrances:
            continue
        zone = zones[tile]
        weights = KIND_WEIGHTS[zone]
        place_kind = rng.choices(list(weights), weights=list(weights.values()))[0]
        tiles[tile] = Tile.BUILDING
        places.append(Place(len(places), place_kind, tile, tuple(entrances), zone))

    city = CityMap(width, height, tuple(tiles), zones, tuple(places))
    _check(city)
    return city


def _orthogonal(x: int, y: int, width: int, height: int) -> list[int]:
    out = []
    for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            out.append(ny * width + nx)
    return out


def _check(city: CityMap) -> None:
    if not city.is_connected():
        raise MapError("the road network is not connected")
    for zone in range(ZONE_COUNT):
        if not city.places_of(PlaceKind.HOME, zone):
            raise MapError(f"zone {zone} has no homes")
    for kind in (PlaceKind.WORK, PlaceKind.SHOP, PlaceKind.CIVIC):
        if not city.places_of(kind):
            raise MapError(f"the map has no {kind.value} place")
