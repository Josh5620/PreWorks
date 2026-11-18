# Stage 3 scenarios: pinned

> **Amended 2026-11-18, before any E2 run on it: the town2 layout.** Every new run now uses
> one fixed, hand-authored 41 x 31 town of irregular streets (`map.layout = "town2"`, map
> seed 1; `src/sandbox/domain/town2.py`, layout and counts in `docs/town2-runs.md`). Runs
> stored on the 31 x 21 grid town keep that town. Runs have 40 residents and 30
> traffic-only residents (the number is unchanged from 2026-11-11). The three placements
> are re-pinned by rule on it, measured from the centre (20, 15):
>
> | Id | Kind | Severity | Where | Ticks |
> |---|---|---|---|---|
> | 0 | roadblock | 0.8 | tile 635, (20, 15): the centre, on High Street | 8-47 |
> | 1 | construction | 0.6 | closes place 120, the workplace at (16, 13) | 30-89 |
> | 2 | road closure | 0.9 | tiles 517, 558, 599: x = 25, y = 12-14 (Station Road) | 60-89 |
>
> The rules, as `tests/town2_rules.py` writes them. Centre c = (width // 2, height // 2);
> "nearest" is Manhattan distance, ties to the lower tile or place id; each placement is
> checked with `validate_placements`.
>
> - **Roadblock:** "the road tile nearest c (0.8, ticks 8-47)".
> - **Construction:** "the WORK place whose building is nearest c among those whose building
>   is at least 6 from the roadblock (0.6, ticks 30-89)".
> - **Closure:** "for x in c.x + 1 .. width - 1, the first (x, c.y - 3..c.y - 1) that is all
>   road and valid with the other two (0.9, ticks 60-89)".
>
> The roadblock and closure keep the tile numbers they had on the first 41 x 31 town, because
> they sit at the same (x, y); the streets around them are new.
>
> **Scenario A and B** (the UAT recordings): one four-tile road closure each, severity 0.8,
> ticks 8-47, in 120 ticks.
>
> | Scenario | Where | Rule (`tests/town2_rules.py`) |
> |---|---|---|
> | A, the central closure | tiles 633-636: x = 18-21, y = 15 (High Street) | "from the stage3 roadblock (x0, y0), the horizontal run x0 - 2 .. x0 + 1 on y0, else the vertical run y0 - 2 .. y0 + 1 on x0" |
> | B, the edge closure | tiles 87-90: x = 5-8, y = 2 (Ridge Road) | "from the road tile nearest (0, 0), the vertical run of four downwards, else the horizontal run of four rightwards" |
>
> The road tile nearest (0, 0) is (5, 2); the run of four down from it is not all road, so B
> takes the run rightwards. On the 31 x 21 town A was x = 13-16, y = 10 and B x = 0,
> y = 0-3 (`docs/town-31x21-runs.md`). The 2026-11-06 table below and the tables after it
> describe the earlier towns and stand for the runs made on them.

> **Amended 2026-11-11, before any E2 run: 30 traffic-only residents, not 60.** On the
> 31 x 21 town with 60, everyday jams left residents half-upset before any disruption, and a
> disruption's upset then pushed some to the burden ceiling (the repeated live gate's
> at-the-limit check failed: 4, 4 and 9 of 40). With 30, trips four or more steps late fall
> from 15% to 4% before the disruptions and stay near 39% (44% with 60) during the road
> closure (no-model distance rule, seeds 1-3). The placements below are unchanged.

> **Amended 2026-11-06, before any E2 run: a smaller town.** Runs now use a 31 x 21 town
> with a road every 10 tiles, 40 residents and 60 traffic-only residents (they travel and take
> road space but have no AI, mood or decisions), so that the roads crowd and a disruption
> causes queues (on the 41 x 31 town, 40 residents almost never waited for each other).
> The three placements are re-pinned by the same rules, measured from the new centre
> (15, 10):
>
> | Id | Kind | Severity | Where | Ticks |
> |---|---|---|---|---|
> | 0 | roadblock | 0.8 | tile 325, (15, 10): the centre | 8-47 |
> | 1 | construction | 0.6 | closes place 77, the workplace at (9, 9) | 30-89 |
> | 2 | road closure | 0.9 | tiles 237, 268, 299: x = 20, y = 7-9 | 60-89 |
>
> The closure rule reads: the first straight three-tile run on the first road east of the
> centre, scanning down to end a row above the centre row, that passes the placement
> rules. The tables below describe the earlier town and stand for the runs made on it.

> **Amended 2026-11-04, before any E2 run: the town has no zones.** The owner removed the
> three survey zones from the simulation. Every building now draws its kind from one mix,
> so `generate_map(1)` gives a different town and place 206 is no longer a workplace. The
> construction rule below loses its "inner-city (zone 0)" condition and otherwise stands;
> on the new map it picks **place 209 at (22, 11)**. The roadblock and the closure are on
> roads, which did not move, and are unchanged. The live gate, D18 and memory-off runs
> (2026-10-29) used place 206 on the three-zone map and stand for their own commit.

Written 2026-10-28, before the mock count and before any model call. The council review of
the Stage 3 plan (vault `02-Architecture/stage-3-plan.md`) found that trigger counts swing
two to three times with where disruptions are placed, so the live gate's scenario is fixed
here first. The code is `src/sandbox/runner/scenarios.py`; `tests/test_scenarios.py` checks
it matches this page and places validly. Both scenarios are for `generate_map(1)` (41 x 31).

## `stage3`: the live gate, E2, D18 and memory-off runs

120 ticks (30 days). Three disruptions, so leaders change, agents meet a second and third
disruption with memories of the first, and every stimulus kind (onset, change, ended)
occurs.

| Id | Kind | Severity | Where | Ticks |
|---|---|---|---|---|
| 0 | roadblock | 0.8 | tile 635, (20, 15): the centre, the Stage 2 experiment's | 8-47 |
| 1 | construction | 0.6 | closes place 209, the workplace at (22, 11) (place 206 at (18, 11) before 2026-11-04) | 30-89 |
| 2 | road closure | 0.9 | tiles 517, 558, 599: x = 25, y = 12-14 | 60-89 |

How the places were chosen (by rule, not by looking at results):

- **Construction:** the workplace nearest the centre (20, 15) that is at least 6 tiles away
  from the roadblock, ties to the lower place id. (Until 2026-11-04 the rule also required
  the inner city, zone 0.)
- **Closure:** the first straight three-tile road run, scanning x = 24-27 then y = 12-19,
  that passes the placement rules alongside the other two.

Severity 0.6 for the construction gives E2 P3 its moderate-severity case (no reactive
floor below 0.7).

## `stage3-dev`: prompt tuning only

24 ticks, the same three placements, compressed so every trigger kind appears before the
live gate: roadblock ticks 2-13, construction 6-21, closure 12-23. Used only on development
seeds 101-103 with the synthetic respondents. No result from it is reported as evidence.

## Seeds and respondents

- Mock count: seeds 1-3, synthetic respondents, offline providers (free).
- Live gate: seeds 1-3, 40 agents, **real respondents** (U3).
- E2: seeds 1-5, real respondents (seeds 1-3 are the live-gate runs when the commit and the
  frozen constants are unchanged).
- D18 full arm and the memory-off arm: seeds 1-3, real respondents, same commit as the
  live gate.
