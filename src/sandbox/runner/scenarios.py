"""The pinned Stage 3 scenarios (council verdict 2026-10-28: the live gate's scenario is
fixed in its pre-registration before the mock count; trigger counts swing two to three
times with placement). Documented in docs/stage3-scenario.md; both are for map seed 1.

`stage3`: 120 ticks with three disruptions so leaders change and memory matters:
  0  roadblock, severity 0.8, tile 635 (20, 15), ticks 8–47 (the Stage 2 experiment's)
  1  construction, severity 0.6, closes place 209 (the workplace at (22, 11), the nearest
     one to the centre at least 6 tiles from the roadblock), ticks 30–89. Re-pinned
     2026-11-04 when the zones were removed: the rule was "the nearest inner-city
     workplace", which picked place 206 at (18, 11) on the three-zone map.
  2  road closure, severity 0.9, tiles 517, 558, 599 (x = 25, y = 12–14, the first valid
     three-tile run east of the centre), ticks 60–89

`stage3-dev`: the same placements compressed into 24 ticks for prompt tuning on
development seeds 101–103, so every trigger kind (onset, change, ended) is seen before the
live gate: roadblock ticks 2–13, construction 6–21, closure 12–23.
"""

from sandbox.domain.disruptions import Disruption, DisruptionType

MAP_SEED = 1
ROADBLOCK_TILE = 635
CONSTRUCTION_PLACE = 209
CLOSURE_TILES = (517, 558, 599)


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
