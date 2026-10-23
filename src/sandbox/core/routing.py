"""Shortest road paths from cached BFS distance fields.

A field holds every tile's road distance to the nearest goal tile, with some tiles blocked.
Fields are cached by (goal tiles, blocked tiles). A path follows the field downhill, and
ties between equally short next steps go to the first of east, south, west, north.
"""

from collections.abc import Iterable, Sequence

from sandbox.domain.citymap import CityMap
from sandbox.domain.routine import UNREACHABLE, road_distances

# Headings in tie order: east, south, west, north.
HEADINGS = ((1, 0), (0, 1), (-1, 0), (0, -1))
MAX_CACHED_FIELDS = 4096


def heading(city: CityMap, src: int, dst: int) -> int:
    """Index in HEADINGS of the move from one tile to an orthogonal neighbour."""
    (sx, sy), (dx, dy) = city.xy(src), city.xy(dst)
    return HEADINGS.index((dx - sx, dy - sy))


class Router:
    """Distance fields and paths on one map; the cache never changes a result."""

    def __init__(self, city: CityMap) -> None:
        self.city = city
        self._fields: dict[tuple[tuple[int, ...], frozenset[int]], tuple[int, ...]] = {}

    def field(self, goals: Iterable[int], blocked: Iterable[int] = ()) -> tuple[int, ...]:
        key = (tuple(sorted(set(goals))), frozenset(blocked))
        cached = self._fields.get(key)
        if cached is None:
            if len(self._fields) >= MAX_CACHED_FIELDS:
                self._fields.clear()
            cached = road_distances(self.city, key[0], key[1])
            self._fields[key] = cached
        return cached

    def distance(self, start: int, goals: Iterable[int], blocked: Iterable[int] = ()) -> int:
        return self.field(goals, blocked)[start]

    def next_step(self, tile: int, field: Sequence[int]) -> int | None:
        """The first neighbour, in E, S, W, N order, one step closer to a goal."""
        d = field[tile]
        if d in (UNREACHABLE, 0):
            return None
        width, height = self.city.width, self.city.height
        x, y = tile % width, tile // width
        for dx, dy in HEADINGS:
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and field[ny * width + nx] == d - 1:
                return ny * width + nx
        return None

    def path(
        self, start: int, goals: Iterable[int], blocked: Iterable[int] = ()
    ) -> list[int] | None:
        """Road tiles from start to the nearest goal, both included; None if unreachable."""
        field = self.field(goals, blocked)
        if field[start] == UNREACHABLE:
            return None
        tiles = [start]
        while field[tiles[-1]] > 0:
            tiles.append(self.next_step(tiles[-1], field))
        return tiles

    def replan(
        self,
        start: int,
        goals: Iterable[int],
        blocked: Iterable[int],
        avoid: int,
    ) -> list[int] | None:
        """A path that avoids one more tile (the one blocking the agent); None if there is none.

        Re-planning on the same field would return the same path, so the blocking tile is
        added to the blocked set; if it was a goal it stops being one.
        """
        goals = [g for g in goals if g != avoid]
        if not goals or start == avoid:
            return None
        return self.path(start, goals, frozenset(blocked) | {avoid})
