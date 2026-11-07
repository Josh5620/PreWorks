"""The pinned Stage 3 scenarios (council verdict 2026-10-28: the live gate's scenario is
fixed in its pre-registration before the mock count; trigger counts swing two to three
times with placement). Documented in docs/stage3-scenario.md; both are for map seed 1 on
the town runs use (TOWN_WIDTH x TOWN_HEIGHT, a road every TOWN_BLOCK tiles).

`stage3`: 120 ticks with three disruptions so leaders change and memory matters:
  0  roadblock, severity 0.8, tile 325 (15, 10), the centre, ticks 8–47
  1  construction, severity 0.6, closes place 77 (the workplace at (9, 9), the nearest
     one to the centre at least 6 tiles from the roadblock), ticks 30–89
  2  road closure, severity 0.9, tiles 237, 268, 299 (x = 20, y = 7–9, the first valid
     three-tile run on the first road east of the centre, ending a row above it), ticks 60–89
Re-pinned 2026-11-06 by the same rules for the smaller town. On the earlier 41 x 31 town
(a road every 5 tiles) they were tile 635, place 209 and tiles 517, 558, 599.

`stage3-dev`: the same placements compressed into 24 ticks for prompt tuning on
development seeds 101–103, so every trigger kind (onset, change, ended) is seen before the
live gate: roadblock ticks 2–13, construction 6–21, closure 12–23.
"""

from sandbox.domain.disruptions import Disruption, DisruptionType

MAP_SEED = 1
ROADBLOCK_TILE = 325
CONSTRUCTION_PLACE = 77
CLOSURE_TILES = (237, 268, 299)


def _three(starts: tuple[int, int, int], durations: tuple[int, int, int]) -> tuple[Disruption, ...]:
    return (
        Disruption(0, DisruptionType.ROADBLOCK, 0.8, starts[0], durations[0], (ROADBLOCK_TILE,)),
        Disruption(
            1, DisruptionType.CONSTRUCTION, 0.6, starts[1], durations[1], (), CONSTRUCTION_PLACE
        ),
        Disruption(2, DisruptionType.ROAD_CLOSURE, 0.9, starts[2], durations[2], CLOSURE_TILES),
    )


SCENARIOS: dict[str, tuple[int, tuple[Disruption, ...]]] = {
    "stage3": (120, _three((8, 30, 60), (40, 60, 30))),
    "stage3-dev": (24, _three((2, 6, 12), (12, 16, 12))),
}


def scenario(name: str) -> tuple[int, tuple[Disruption, ...]]:
    """(ticks, disruptions) for a pinned scenario."""
    try:
        return SCENARIOS[name]
    except KeyError:
        raise ValueError(f"unknown scenario {name!r}; known: {sorted(SCENARIOS)}") from None
