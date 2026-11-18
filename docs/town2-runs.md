# Runs on the 41 x 31 town (town2), 2026-11-18

## Traffic-only residents

Free runs (decider none, distance rule, synthetic respondents, no model call), pinned
`stage3`, seeds 1-3, `scripts/town2_checks.py tune`, full output in `docs/town2-checks.json`.
Measure: share of resident trips 4 or more steps late, before the disruptions (ticks 0-7) and
during the closure (ticks 60-89). Rule, fixed before measuring: of 30-100 in steps of 10, the
number with the smallest |before - ref| + |closure - ref|, ties to the smaller. The reference
is the 31 x 21 grid town with 30 traffic-only residents, measured in the same run.

| Town | Traffic-only | Before | Closure | Day | Index |
|---|---:|---:|---:|---:|---:|
| grid 31 x 21 (reference) | 30 | 4.2% | 39.4% | 24.1% | 22.4 |
| town2 | 30 | 4.6% | 33.3% | 24.6% | 24.8 |
| town2 | 40 | 9.7% | 34.7% | 26.4% | 25.9 |
| town2 | 50 | 13.2% | 34.9% | 27.4% | 27.0 |
| town2 | 60 | 14.6% | 36.5% | 28.8% | 28.1 |
| town2 | 70 | 16.5% | 37.2% | 29.8% | 29.1 |
| town2 | 80 | 18.9% | 38.4% | 31.3% | 30.1 |
| town2 | 90 | 24.7% | 38.6% | 32.5% | 31.6 |
| town2 | 100 | 26.8% | 40.8% | 34.5% | 33.0 |

The reference is close to the recorded grid values for before (4.2% against 4%), closure
(39.4% against 39%) and day (24.1% against 24%); its index is 22.4 against the recorded 21.3,
1.1 higher. Chosen: **30**, unchanged. The gap is 6.5 points at 30 and larger for every other
candidate (10.2 at 40, 13.6 at 50, 13.3 at 60, 14.5 at 70, 15.7 at 80, 21.4 at 90, 24.1 at
100): more residents raise the pre-disruption lateness far faster than the closure lateness.
Commit 3a59f60, 2026-11-18.

## Layout

`ROWS` in `src/sandbox/domain/town2.py`, west to east, north row first. A letter is a road
tile of that street, `.` a building lot whose kind comes from the seeded mix (map seed 1),
a space open ground with no place. Rows 0, 1, 29 and 30 are open countryside.

```
    00000000001111111111222222222233333333334
    01234567890123456789012345678901234567890
  0
  1
  2      RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRE
  3     WW......C............S..........EE
  4    WW.     .C.          .S.         .EE
  5   WW.      .CC.         .S.          .E
  6   W.        .C.         .S.          .E
  7   W..........CC.        .S.   ...    .E
  8   WMMMMMMMMMMMC.        .S....KKK.....E
  9   W...........CC.       .SPPPPK KPPPPPE
 10   W.          .C.       .S....KKK.....E
 11   W.          .CC.      .S.   .A.    .E
 12   W.           .CC.     .S.   .A.    .E
 13   W.     ...    .CC.    .S.   .A.    .E
 14   W......FFF......C......S.....A......E
 15   WHHHHHHF FHHHHHHHHHHHHHHHHHHHHHHHHHHE
 16   W......FFF........T................ E
 17   W      .G.       .T.                E
 18   W      .G.       .T.                E
 19   W      .G.       .TT.               E
 20   W      .G.        .TT.   ...        E
 21   W      .G......    .TT...QQQ........E
 22   W      .GOOOOOO.    .TTTTQ QVVVVVVVVE
 23   W      .G......      ....QQQ........E
 24   W      .G.               .X.       .E
 25   W      .G.               .X.       .E
 26   WW.    .G.               .X.      .EE
 27    WW.....G                .X.......EE
 28     WWBBBBBBBBBBBBBBBBBBBBBBBBBBBBBEE
 29
 30
```

- **Streets** (`STREETS`): A Alder Street, B Brook Road, C Church Lane, E East Road,
  F Fountain Circle, G Green Lane, H High Street, K Kings Circle, M Mill Lane, O Orchard
  Close, P Park Road, Q Queens Circle, R Ridge Road, S Station Road, T Tanners Way, V Vale
  Road, W West Lane, X Weir Lane.
- **Ring road:** Ridge Road, East Road, Brook Road and West Lane, with staircase corners.
  High Street crosses the town at y = 15; the centre (20, 15) is its T-junction with Tanners
  Way.
- **Roundabouts:** three rings of road tiles round an open centre: Fountain Circle at
  (10, 15), 3 arms; Kings Circle at (31, 9), 3 arms; Queens Circle at (28, 22), 3 arms.
- **Curves:** Church Lane (Ridge Road down to High Street) and Tanners Way (the centre to
  Queens Circle) are staircases.
- **Cul-de-sac:** Orchard Close, dead end at (16, 22).
- **Named places** (`PLACE_NAMES`, kind on map seed 1): Town Hall (22, 16) civic; Public
  Library (25, 16) civic; Brookside School (35, 27) civic; Central Stores (19, 14) shop;
  Fountain Bakery (12, 14) shop; Elm Park (23, 14) park; Riverside Park (33, 27) park;
  Station Works (26, 6) work.

Names are display data: only the API reads them, and they never enter a prompt.

| Kind | Places |
|---|---:|
| home | 167 |
| work | 42 |
| shop | 39 |
| park | 15 |
| civic | 12 |
| all | 275 |

276 road tiles (the 31 x 21 grid: 165 road tiles, 192 places).
`TOWN2_FINGERPRINT` (`tests/test_town2.py`):
`2859314cee974686b6f30eea655e739b2d70157ba2ca4822a67bdbbbe34ff3eb`.

## Pinned placements

`src/sandbox/runner/scenarios.py`, pinned by the rules in `tests/town2_rules.py` (centre
c = (20, 15); "nearest" is Manhattan distance, ties to the lower tile or place id; each
checked with `validate_placements`). Full wording in `docs/stage3-scenario.md`.

| Scenario | Disruption | Tiles | (x, y) | Rule |
|---|---|---|---|---|
| stage3 | roadblock, 0.8, ticks 8-47 | 635 | (20, 15) | the road tile nearest c |
| stage3 | construction, 0.6, ticks 30-89 | place 120 (building 549) | (16, 13) | the workplace nearest c whose building is at least 6 from the roadblock |
| stage3 | road closure, 0.9, ticks 60-89 | 517, 558, 599 | x = 25, y = 12-14 | for x from c.x + 1 eastwards, the first all-road (x, c.y - 3 .. c.y - 1) valid with the other two |
| scenario-a | road closure, 0.8, ticks 8-47 | 633-636 | x = 18-21, y = 15 | from the roadblock (x0, y0), x0 - 2 .. x0 + 1 on y0, else y0 - 2 .. y0 + 1 on x0 |
| scenario-b | road closure, 0.8, ticks 8-47 | 87-90 | x = 5-8, y = 2 | from the road tile nearest (0, 0), four downwards, else four rightwards (here rightwards) |

The committed town2 run (`tests/test_run.py`, `TOWN2_COMMITTED_FINGERPRINT`: seed 1, 40
agents, 30 traffic-only, 120 ticks, one roadblock at tile 635, 0.8, from tick 4 for 24 ticks,
no model) ends on `f0bb310c133a7cfc19fb756f38d6da3fc14aca8af7ca0da92c5ecb981ab360be`.

## Free checks

`scripts/town2_checks.py scenarios`, full output in `docs/town2-checks.json` (`"scenarios"`
key). Decider none, distance rule, synthetic respondents, no model call, the default
`RunConfig` (town2, 30 traffic-only). Scenario A, B and no disruption on seed 1,
mean index over ticks 8-47 (the closure, as in `docs/town-31x21-runs.md`); `stage3` on seeds
1-3, mean index over ticks 8-119 and the late shares.

| Run | Index (ticks) |
|---|---:|
| scenario-a, seed 1 | 34.0 (8-47) |
| scenario-b, seed 1 | 9.9 (8-47) |
| no disruption, seed 1 | 2.2 (8-47) |

| stage3 | Before | Closure | Day | Index (8-119) |
|---|---:|---:|---:|---:|
| seed 1 | 2.5% | 26.4% | 21.3% | 22.6 |
| seed 2 | 4.2% | 38.6% | 28.4% | 28.0 |
| seed 3 | 7.1% | 34.8% | 24.0% | 23.9 |
| mean | 4.6% | 33.3% | 24.6% | 24.8 |

Before, closure and day are the shares of resident trips 4 or more steps late in ticks 0-7,
60-89 and 8-119, as in the traffic table above (the stage3 mean is the 30 row of that table).

Expected order: A > B > no disruption, as on the 31 x 21 town (23.0, 9.7 and 5.2, with 60
traffic-only). Result: the order held, A 34.0 > B 9.9 > none 2.2.

Measured 2026-11-18.

## Old runs

Runs stored on the grid town keep the grid town (a config with no `map.layout` is a grid
run) and rebuild it from their config. Free check: the newest complete grid run with decider
`live` and the newest with decider `rule`, both on this code version, replayed on a copy of
the owner's database (`data/sandbox.db`), reusing every stored reply, with no model call.

Code version `0.1.0+state1.frames1.schema6`:

| Source run | Decider | Source final fingerprint | Replay | Replay final fingerprint | Match |
|---|---|---|---|---|---|
| `run-141f42daf716` (2026-11-17, grid 31 x 21) | live | `e2c7dcc1f84eb26addeeec0846f3e903466fb703604edd0cd5a629ab2741a873` | complete | `e2c7dcc1f84eb26addeeec0846f3e903466fb703604edd0cd5a629ab2741a873` | yes |
| `run-b494680da01a` (2026-11-11, grid 31 x 21) | rule | `1c2ea454badbfe228c8d734fcfc025ec5554f5774786aef7bb6038b0e9b3d51f` | complete | `1c2ea454badbfe228c8d734fcfc025ec5554f5774786aef7bb6038b0e9b3d51f` | yes |

Result: both replays ended `complete` on the source run's final fingerprint.
