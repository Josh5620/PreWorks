# Disruption index retune, 2026-12-01 to 2026-12-03

## Question

Light, middling and badly planned disruptions read about 1.0, 1.2 and 1.4 out of 10 on the
headline index (the whole town's average over the whole run), so a bad plan barely stood out.
The owner asked for about 2, 5 and 7, with the index still a real average of residents, no
ceiling it sticks at, and a measure that holds on any town. Everyday traffic is the starting
level, about 1.5 on the reference town, and every disruption must read above it.

## Why the old headline stayed low

Measured on the high reference run (`run-dd8868927f20`, legacy rules):

- **Time.** The disruptions were up for 6 of the 30 days; the average spread them over all 30.
- **People.** They reached 18 of 40 residents; the other 22 were averaged in too.
- **Everyday traffic.** Ordinary jams and hold-ups made up about 85% of all upset charged.
- **The engine.** The model rates a disruption that reaches it about 4 out of 10; upset then
  faded while the disruption was still up, a reply only raised a resident to its level (so it
  added nothing to someone traffic had already annoyed), and a second hold-up never added
  above the first.

Dropped on the way: multiplying the old average by 5.5 above a floor of 12.5 (it pinned the
index at 10 for days, stopped it being an average of residents and did not hold on other
towns); stopping all recovery while a disruption reached a resident (10 residents at 10 out of
10 for 143 quarter-days in the high run); and a headline that read 0 when nothing reached
anyone, below everyday traffic.

## The change

**Headline** (`report.hit_facts`). How upset the residents a disruption reached were while it
was up: 100 x the mean burden over every (resident, tick) a disruption reaching that resident
was up, each pair once (`hit_index`). Reached means within the run's stimulus reach of home or
work, the count the Run report shows. It counts in full once the disruptions reach a fifth of
the town; below that, the rest of that fifth counts at the everyday level
(`reach_weighted`). The everyday level is 100 x the mean burden over the run of the residents
no disruption reached (`everyday_level`). So:

- a run that reached nobody reads its everyday level, never 0;
- a disruption reaching a few people reads a little above everyday traffic, not below it;
- it is never above the reached residents' own average, and a fifth of the town scales with
  any town's size;
- a disruption a cut-short run never got to counts for nothing.

It is counted from stored rows, so it applies to every run, old or new. The Run report shows
the everyday level beside it. The whole-town line per quarter-day is unchanged (100 x mean
burden), now called "Whole-town upset", with its peak as the "whole-town peak".

**Engine** (`burden.Tuning`, new runs only; a record with no `tuning` key is the legacy rules,
so every earlier run replays exactly; Compare tags those runs "older rules" and warns when it
compares the two). While a disruption reaches a resident:

- burden does not recover below what that disruption itself charged; upset on top of it
  (traffic, hold-ups) still fades;
- a reply about the disruption adds its level on top of the upset the resident already had,
  instead of only raising burden to that level;
- a hold-up reply adds 1.5 x its level times the room left below 1, so repeated hold-ups
  build up and slow as they near 10.

For everyday traffic, on every resident:

- the traffic cost of steps lost in a jam is 1.5 times the legacy cost;
- an everyday hold-up reply also adds its level times the room left below 1, instead of only
  raising burden to that level.

`TUNED = Tuning(True, 1.5, True, everyday_stack=1.0, traffic_scale=1.5)`.

## Reference runs

All on town2 (map seed 1), residents seed 4242, real respondents,
`deepseek/deepseek-v4.1-flash`, 30 days, legacy rules when recorded. Only the disruptions
differ (`scripts/research/index_reference_runs.py`).

| Run | Disruptions | Reached |
|---|---|---:|
| `run-ref-low` (everyday traffic) | roadblock tile 99, 0.4, ticks 8-15 | 0 |
| `run-ref-light` (low) | roadblock tile 128, severity 0.3, ticks 8-15 | 5 |
| `run-ref-medium` | road closure tiles 100-102, 0.6, ticks 8-23; roadblock tile 630, 0.5, ticks 28-39 | 11 |
| `run-dd8868927f20` (high) | roadblock, road closure (0.8) and construction (0.6) on busy streets, ticks 8-31 | 18 |

`run-ref-low`'s roadblock reached nobody, so it became the everyday-traffic reference and
`run-ref-light` was recorded as the low one. The three paid runs cost $0.16.

## Result

Every AI run, replayed from its logged replies (no model calls; burden never enters a prompt,
so a replay is exact under any setting; legacy replays matched the stored runs exactly):

| Run | Reached | Everyday | Legacy rules | New rules | Quarter-days at 10 |
|---|---:|---:|---:|---:|---:|
| Reference everyday traffic | 0 | 1.5 | 1.0 | 1.5 | 0 |
| Reference low | 5 | 1.6 | 1.6 | 2.1 | 0 |
| Medium: staggered | 16 | 0.2 | 2.2 | 3.6 | 0 |
| Considerate: quiet streets, one at a time | 3 | 1.4 | 2.0 | 3.7 | 16 |
| Considerate: roundabout | 13 | 0.7 | 2.5 | 3.9 | 0 |
| Badly planned: High street | 14 | 0.6 | 2.6 | 4.3 | 21 |
| Reference medium | 11 | 1.7 | 3.3 | 5.5 | 12 |
| Badly planned: busy streets, all at once (high) | 18 | 1.5 | 4.0 | 6.9 | 48 |

The references read 2.1 / 5.5 / 6.9 on everyday traffic of 1.5. In the high run 10 residents
reach 10 at their worst moment, none for more than 3 quarter-days in a row, and fall back once
the disruptions end; with hold-ups adding 1.0 x their level the high run read 6.6 (longest
stretch 2 quarter-days). Settings were chosen from a replay grid of the four references:
traffic cost 1, 1.5 or 2 times, everyday hold-up share 0, 0.5 or 1, disruption hold-up share
1 or 1.5. Everyday traffic reached 1.5 only with traffic 1.5 times and everyday hold-ups
adding up; traffic 2 times read 1.6 and lifted the high run to 7.0 but held residents at 10
longer (61 to 78 quarter-days).

## What the numbers mean

- The headline starts from everyday traffic and rises with how upset the people a disruption
  reached were while it was up; each Run report shows how many it reached and the everyday
  level.
- Everyday traffic differs by street plan (0.2 to 1.5 on the towns above), and it is counted
  in, so plans on different towns are compared with their own traffic included: the
  considerate plan on the reference town (everyday 1.4) reads about the same as the
  staggered plan on a quiet town (everyday 0.2).
- The model rates a disruption that reaches it about 4 out of 10; the engine rules above lift
  the high reference to 6.9, with residents touching 10 only briefly at its worst.
- Runs made before 2026-12-01 keep the legacy engine rules; their headline is counted the
  same way (the references read 1.6 / 3.3 / 4.0 under them).
- Written analyses already kept for older runs quote the old run average; a new analysis is
  given the new headline and the everyday level.
