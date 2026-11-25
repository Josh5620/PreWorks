"""The pinned scenarios (council verdict 2026-10-28: the live gate's scenario is fixed in its
pre-registration before the mock count; trigger counts swing two to three times with
placement). Documented in docs/research/stage3-scenario.md. All are for town2
(map.layout "town2", map seed 1, 41 x 31), the town every new run uses, and were pinned by the
rules in
tests/town2_rules.py (centre c = (20, 15); "nearest" is Manhattan distance):

`stage3`: 120 ticks with three disruptions so leaders change and memory matters:
  0  roadblock, severity 0.8, tile 635 (20, 15), the road tile nearest c, ticks 8-47
  1  construction, severity 0.6, closes place 120 (the workplace at (16, 13), the nearest
     one to c whose building is at least 6 tiles from the roadblock), ticks 30-89
  2  road closure, severity 0.9, tiles 517, 558, 599 (x = 25, y = 12-14, the first all-road
     three-tile run east of c ending a row above it that is valid with the other two),
     ticks 60-89
On the 31 x 21 grid town (2026-11-06 to 2026-11-18) the same rules gave tile 325, place 77 and
tiles 237, 268, 299; on the 41 x 31 grid before it, tile 635, place 209 and tiles 517, 558, 599.

`stage3-dev`: the same placements compressed into 24 ticks for prompt tuning on
development seeds 101-103, so every trigger kind (onset, change, ended) is seen before the
live gate: roadblock ticks 2-13, construction 6-21, closure 12-23.

`scenario-a` and `scenario-b`: UAT recordings: one four-tile road closure, severity 0.8,
ticks 8-47, in 120 ticks.
  A, the central closure: tiles 633-636 (x = 18-21, y = 15), the run x0 - 2 .. x0 + 1 on the
     stage3 roadblock's row.
  B, the edge closure: tiles 87-90 (x = 5-8, y = 2), from the road tile nearest (0, 0) the
     vertical run of four downwards, else (as here) the horizontal run rightwards.
"""

from sandbox.domain.disruptions import Disruption, DisruptionType

MAP_SEED = 1
ROADBLOCK_TILE = 635
CONSTRUCTION_PLACE = 120
CLOSURE_TILES = (517, 558, 599)
SCENARIO_A_TILES = (633, 634, 635, 636)
SCENARIO_B_TILES = (87, 88, 89, 90)


def _three(starts: tuple[int, int, int], durations: tuple[int, int, int]) -> tuple[Disruption, ...]:
    return (
        Disruption(0, DisruptionType.ROADBLOCK, 0.8, starts[0], durations[0], (ROADBLOCK_TILE,)),
        Disruption(
            1, DisruptionType.CONSTRUCTION, 0.6, starts[1], durations[1], (), CONSTRUCTION_PLACE
        ),
        Disruption(2, DisruptionType.ROAD_CLOSURE, 0.9, starts[2], durations[2], CLOSURE_TILES),
    )


def _uat(tiles: tuple[int, ...]) -> tuple[int, tuple[Disruption, ...]]:
    return 120, (Disruption(0, DisruptionType.ROAD_CLOSURE, 0.8, 8, 40, tiles),)


SCENARIOS: dict[str, tuple[int, tuple[Disruption, ...]]] = {
    "stage3": (120, _three((8, 30, 60), (40, 60, 30))),
    "stage3-dev": (24, _three((2, 6, 12), (12, 16, 12))),
    "scenario-a": _uat(SCENARIO_A_TILES),
    "scenario-b": _uat(SCENARIO_B_TILES),
}


def scenario(name: str) -> tuple[int, tuple[Disruption, ...]]:
    """(ticks, disruptions) for a pinned scenario."""
    try:
        return SCENARIOS[name]
    except KeyError:
        raise ValueError(f"unknown scenario {name!r}; known: {sorted(SCENARIOS)}") from None
