# Runs on the 31 x 21 town (2026-11-11)

Paid runs made on the `User` PC after the town change (vault `confirmed-decisions`,
"The town's open items settled", 2026-11-11). Model `deepseek/deepseek-v4.1-flash`, prompt
`s3-3`, real respondents, seed 1 unless stated, map seed 1, 40 residents plus 60
traffic-only, 120 ticks. Commit `d0ee03d`. Runs are in `data/sandbox.db` on that PC
(git-ignored).

## Map seed

Experiments keep map seed 1. The map seed never moves a road or a building, only each
building's kind, so a disruption cannot land off a road. Place 77, the pinned construction
site, is a workplace only on map seed 1 (a shop on 2 and 4, a home on 3 and 5). Free check,
pinned `stage3` scenario, distance rule, seeds 1-5, mean index over ticks 8-89:

| Town | Seeds 1-5 | Mean ± SD |
|---|---|---:|
| Map seed 1 for every seed | 27.8, 25.7, 34.4, 28.5, 31.0 | 29.5 ± 3.3 |
| Map seed = run seed | 27.8, 24.6, 27.2, 29.3, 27.2 | 27.2 ± 1.7 |

## Scenario A and B (UAT recordings)

One four-tile road closure each, severity 0.8, ticks 8-47 (day 3 morning, for 10 days).

| | Scenario A | Scenario B |
|---|---|---|
| Closure | centre road, x 13-16, y 10 (tiles 323-326) | corner, x 0, y 0-3 (tiles 0, 31, 62, 93) |
| Run | `run-82329a333663` | `run-cfafe993486f` |
| Index, whole run (the compare screen's average) | 21.2 | 15.9 |
| Index during the closure | 31.8 | 17.5 |
| Index after it | 16.8 | 15.9 |
| Peak (tick) | 54.8 (8, day 3 morning) | 29.4 (8, day 3 morning) |
| Calls (decisions + reflections) | 1,126 (783 + 343) | 854 (578 + 276) |
| Lost decisions | 0 | 0 |
| Cost | $0.160 | $0.102 |
| Wall clock | 6.1 min | 5.4 min |

Free check before the paid runs (distance rule, no AI): index during the closure A 23.0,
B 9.7, no disruption 5.2.

These two were recorded with 60 traffic-only residents, before the change to 30 below.

## Live gate, first attempt (60 traffic-only): not passed

Pinned `stage3` scenario, seeds 1-3, `scripts/live_gate.py`, commit `d0ee03d`. Full output
in `docs/stage3-live-gate-31x21-60traffic.md` and `.json`. Seed 3 stopped at tick 72 when
the provider failed 14 of 14 calls after retries; it was resumed from its checkpoint and its
rule-based run made afterwards with the same settings.

| Seed | Live run | Decisions | Valid | Lost | Agents at burden 0.99 | Cost |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `run-e3471d06261f` | 1,059 | 100.00% | 0.00% | 4 of 40 (10.0%) | $0.205 |
| 2 | `run-699e26ddcfd5` | 1,019 | 99.80% | 0.00% | 4 of 40 (10.0%) | $0.198 |
| 3 | `run-8ac7e2a93b84` | 1,166 | 99.74% | 0.09% | 9 of 40 (22.5%) | $0.225 |

Every reply check passed (3,244 decisions, 99.85% valid, Wilson lower bound 99.64%). The
at-the-limit check (under 10% of agents every run) failed. Agents reached the ceiling at the
roadblock's onset (tick 8): replies about everyday hold-ups had raised their burden to about
0.45, and the onset charge (0.5-0.75) was added on top.

A free check (replaying the three runs with every reply reused) showed that raising burden
*to* the onset level instead of adding it would pass the gate (0 agents at the limit, index
1-2 points lower). The owner chose fewer traffic-only residents instead.

## Traffic-only residents: 60 to 30

Free, distance rule, pinned scenario, seeds 1-3 (means). "Late" = trips four or more steps
late.

| Traffic-only | Late before the disruptions (ticks 0-7) | Late, ticks 8-119 | Late during the closure (60-89) | Index 8-119 |
|---:|---:|---:|---:|---:|
| 60 | 15% | 29% | 44% | 26.4 |
| 40 | 8% | 25% | 41% | 22.8 |
| 30 | 4% | 24% | 39% | 21.3 |
| 20 | 1% | 23% | 39% | 20.3 |

## Seeds share most residents

Each run copies 40 of the 45 respondents, so any two seeds share 36-37 of the same people
(seeds 1-3 above); only homes, workplaces and the model's replies differ. Results across
seeds are therefore closer than independent samples would be. Kept as a limitation.

## Live gate, second attempt (30 traffic-only): not passed

Commit `a0abc1c`. Full output in `docs/stage3-live-gate-31x21-30traffic.md` and `.json`.

| Seed | Live run | Decisions | Valid | Lost | Agents at burden 0.99 | Burden at tick 7 |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `run-d4d44a34bb88` | 844 | 100.00% | 0.00% | 0 of 40 | 0.05 |
| 2 | `run-05216f39a5b4` | 835 | 100.00% | 0.00% | 3 of 40 (7.5%) | 0.03 |
| 3 | `run-307aa338ba66` | 980 | 100.00% | 0.00% | 9 of 40 (22.5%) | 0.10 |

$0.48 for the three. Fewer traffic-only residents removed the everyday build-up (burden at
tick 7 fell from 0.12-0.21 to 0.03-0.10), but seven of the twelve agents at the limit reached
it at tick 48, when the roadblock ended and the construction's change charge was added on
top of the burden the roadblock had left.

## The fix: a disruption reply raises burden to its level

Owner's choice, 2026-11-11 (E2 Addendum 4). Free check by replay, every reply reused:

| Runs replayed | Agents at burden 0.99, before → after | Index 8-119, before → after | Gate |
|---|---|---|---|
| First attempt (60 traffic-only) | 4, 4, 9 → 0, 0, 0 | 32.9, 32.9, 40.4 → 31.6, 31.5, 38.2 | passes |
| Second attempt (30 traffic-only) | 0, 3, 9 → 0, 0, 0 | 27.1, 26.9, 33.6 → 26.4, 26.3, 32.6 | passes |

## Live gate on this town: passed

The second attempt's three runs replayed at commit `65a7244` (every call reproduced, $0),
checked with `scripts/live_gate.py --analyse` against the rule-based runs made with them
(`run-0eb5a70de187`, `run-7aa1b2375203`, `run-b494680da01a`). Output in
`docs/stage3-live-gate.md` and `.json`.

| Seed | Replay | Source run | Decisions | Valid | Lost | Agents at burden 0.99 |
|---:|---|---|---:|---:|---:|---:|
| 1 | `run-e429d58f73c9` | `run-d4d44a34bb88` | 844 | 100.00% | 0.00% | 0 |
| 2 | `run-ce38f0b5959b` | `run-05216f39a5b4` | 835 | 100.00% | 0.00% | 0 |
| 3 | `run-6f1aab20ae3a` | `run-307aa338ba66` | 980 | 100.00% | 0.00% | 0 |

All six checks pass: 2,659 decisions, 100% valid (Wilson lower bound 99.86%), none lost,
`move_to` 12.15%, a reflection reaches a later prompt. A replay makes no calls, so its
latency is read from the source runs: median 1.62-1.69 s, p90 2.24-2.43 s (D17: 3 s / 8 s),
7 to 7.5 minutes a run at 8 concurrent calls. The D18 margin rule gives m = 2.37 here; D18
itself is not repeated on this town.

Spend for the live gate on this town: $0.63 (first attempt) + $0.48 (second) = $1.11.

## Scenario A and B, recorded again (30 traffic-only, commit `65a7244`)

Same placements and settings as above, with 30 traffic-only residents and the to-level
charge. These are the UAT recordings; the first pair is renamed "(60 traffic-only,
superseded)" in `data/sandbox.db`.

| | Scenario A | Scenario B |
|---|---|---|
| Run | `run-04724fa3d76e` | `run-7c604581e9dc` |
| Index, whole run (the compare screen's average) | 13.5 | 7.8 |
| Index during the closure | 25.1 | 10.5 |
| Index after it | 8.2 | 7.0 |
| Peak (tick) | 41.8 (8, day 3 morning) | 19.6 (8, day 3 morning) |
| Calls (decisions + reflections) | 673 (452 + 218) | 441 (274 + 166) |
| Lost decisions | 0 | 0 |
| Agents at burden 0.99 | 0 | 0 |
| Cost | $0.076 | $0.047 |
| Wall clock | 4.7 min | 4.2 min |

## Memory-off arm (P7), seeds 1-3

Copies of the three live-gate runs with memory off (no memories in the prompt, no
reflections), made live at commit `8ad4fa7` by `d18_gating.py`'s rule. Seed 1 stopped at
tick 45 when the provider failed 10 of 12 calls after retries and was resumed from its
checkpoint. Paired with the replayed gate runs. Output in
`docs/stage3-memory-off-31x21.md` and `.json` (`docs/stage3-d18.*` keep the 41 x 31 results).

| Seed | Memory off | Memory on (pair) | Decisions | Lost | Cost |
|---:|---|---|---:|---:|---:|
| 1 | `run-7ab34c984f47` | `run-e429d58f73c9` | 837 | 0 | $0.078 |
| 2 | `run-78f83e0ee719` | `run-ce38f0b5959b` | 800 | 0 | $0.074 |
| 3 | `run-51fa988d40ff` | `run-6f1aab20ae3a` | 926 | 0 | $0.085 |

- **P7 reproduced:** raw upset on later-disruption calls, memory on minus off, +0.061
  (95% interval +0.045 to +0.077, 219 matched pairs). On the 41 x 31 town: +0.074.
- Index, ticks 8-119, on minus off: +1.77 (95% interval +1.09 to +2.47).
- Action mix, total variation distance: 0.10.
