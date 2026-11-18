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

The reference matches the recorded grid values (before 4%, closure 39%, day 24%, index 21.3)
within a point. Chosen: **30**, unchanged (gap 6.5 points against 10.2 at 40 and more above):
more residents raise the pre-disruption lateness far faster than the closure lateness.
Commit: the one adding this file, 2026-11-18.
