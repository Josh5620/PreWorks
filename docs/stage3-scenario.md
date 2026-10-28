# Stage 3 scenarios: pinned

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
| 1 | construction | 0.6 | closes place 206, an inner-city workplace at (18, 11) | 30-89 |
| 2 | road closure | 0.9 | tiles 517, 558, 599: x = 25, y = 12-14 | 60-89 |

How the places were chosen (by rule, not by looking at results):

- **Construction:** the inner-city (zone 0) workplace nearest the centre (20, 15) that is at
  least 6 tiles away from the roadblock, ties to the lower place id.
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
