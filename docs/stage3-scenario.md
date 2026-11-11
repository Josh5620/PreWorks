# Stage 3 scenarios: pinned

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
