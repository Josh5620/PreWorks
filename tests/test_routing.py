from collections import deque

import pytest

from sandbox.core.routing import HEADINGS, Router, heading
from sandbox.domain.citymap import generate_map
from sandbox.domain.rng import stream

CITY = generate_map(1)
T = CITY.tile
ROADS = sorted(CITY.roads)


def bfs(start, goal, blocked=frozenset()):
    seen, queue = {start: 0}, deque([start])
    while queue:
        tile = queue.popleft()
        if tile == goal:
            return seen[tile]
        for n in CITY.road_neighbours(tile, blocked):
            if n not in seen:
                seen[n] = seen[tile] + 1
                queue.append(n)
    return None


def is_walk(path, blocked=frozenset()):
    return all(t in CITY.roads and t not in blocked for t in path) and all(
        b in CITY.neighbours(a) for a, b in zip(path, path[1:], strict=False)
    )


@pytest.mark.parametrize("case", range(20))
def test_path_length_equals_bfs_distance(case):
    """A path is a walk on open road whose length equals the BFS distance."""
    rng = stream(case, "routing-test")
    start, goal = rng.choice(ROADS), rng.choice(ROADS)
    blocked = frozenset(t for t in rng.sample(ROADS, 5) if t not in (start, goal))
    if not CITY.is_connected(blocked):
        blocked = frozenset()
    path = Router(CITY).path(start, [goal], blocked)
    assert path[0] == start and path[-1] == goal and is_walk(path, blocked)
    assert len(path) - 1 == bfs(start, goal, blocked)


def test_ties_go_east_then_south():
    """Between equally short first steps, east is taken before south, west and north."""
    path = Router(CITY).path(T(0, 0), [T(5, 5)])
    assert path[1] == T(1, 0)
    path = Router(CITY).path(T(5, 5), [T(0, 0)])
    assert path[1] == T(4, 5)


def test_paths_are_deterministic_and_cached():
    """The same query gives the same path, from a fresh router or a cached one."""
    router = Router(CITY)
    first = router.path(T(0, 0), [T(40, 30)])
    assert router.path(T(0, 0), [T(40, 30)]) == first == Router(CITY).path(T(0, 0), [T(40, 30)])


def test_blocked_tiles_are_avoided():
    """A path never steps on a blocked tile and goes around it."""
    free = Router(CITY).path(T(0, 5), [T(10, 5)])
    blocked = frozenset({T(5, 5)})
    path = Router(CITY).path(T(0, 5), [T(10, 5)], blocked)
    assert T(5, 5) in free and T(5, 5) not in path and is_walk(path, blocked)
    assert len(path) > len(free)


def test_unreachable_goal_gives_no_path():
    """A goal cut off by blocked tiles has no path."""
    corner = T(0, 0)
    assert Router(CITY).path(T(10, 10), [corner], {T(1, 0), T(0, 1)}) is None


def test_replan_changes_the_path_when_an_alternative_exists():
    """Re-planning around the blocking tile gives a different path that avoids it."""
    router = Router(CITY)
    path = router.path(T(0, 5), [T(10, 5)])
    new = router.replan(T(0, 5), [T(10, 5)], frozenset(), avoid=path[1])
    assert new != path and path[1] not in new and is_walk(new)
    assert router.path(T(0, 5), [T(10, 5)]) == path


def test_replan_without_alternative_gives_none():
    """When the blocking tile is the only way, re-planning finds no path."""
    router = Router(CITY)
    assert router.replan(T(0, 0), [T(2, 0)], {T(0, 1)}, avoid=T(1, 0)) is None


def test_replan_drops_a_blocked_goal():
    """If the blocking tile is one of several goals, re-planning heads for another goal."""
    router = Router(CITY)
    new = router.replan(T(0, 0), [T(1, 0), T(0, 1)], frozenset(), avoid=T(1, 0))
    assert new == [T(0, 0), T(0, 1)]


@pytest.mark.parametrize("dx, dy, index", [(1, 0, 0), (0, 1, 1), (-1, 0, 2), (0, -1, 3)])
@pytest.mark.expected("index")
def test_heading_index(dx, dy, index):
    """Headings are indexed east, south, west, north."""
    assert heading(CITY, T(5, 5), T(5 + dx, 5 + dy)) == index
    assert HEADINGS[index] == (dx, dy)
