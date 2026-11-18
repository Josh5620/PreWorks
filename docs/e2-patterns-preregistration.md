# E2 behaviour patterns: pre-registration

Written 2026-10-28, before any live model call. The patterns, measures, cells, statistics
and decision rule below are fixed; results are reported whether reproduced or not, and a
pattern that is not reproduced is not tuned into one. Sources: the Final Report roadmap's
E2 item, the Stage 3 plan and its council verdict (vault `02-Architecture/stage-3-plan.md`,
`00-Meta/confirmed-decisions.md` "Stage 3 build decisions").

## What E2 can and cannot show

Every pattern is measured on what the **model** produced: its raw `upset` (the number it
returned, before the D16 clamp, stored as `decisions.delta_raw`) and its chosen action.
Never on burden or on clamped values: those carry the engine's own distance decay and band
bounds, so patterns on them would be true by construction.

Not counted as E2, because the engine imposes them: dip-and-recover after a disruption is
lifted (recovery), the baseline's distance decay, traffic burden by distance, band
differences on clamped values.

Two kinds of pattern:

- **Model tests (P1, P5, P6, P7):** behaviour the prompt does not state.
- **Persona fidelity (P2, P3, P4):** the persona cue text describes the trait (for example
  "you do not trust the council at all"), so these show the model follows its persona, not
  that it reasons beyond it. Reported under that name.

## Data

The pinned `stage3` scenario (docs/stage3-scenario.md), 40 agents, 120 ticks, seeds 1-5,
the real respondents, the D1 model, prompt version `s3-1` or the version the live gate
passed with, baseline constants frozen after the live gate. A decision is the applied
attempt of a `decide` call (attempt 1, or its same-tick repair, or its re-queue). Unless a
pattern says otherwise, the decisions are those on **onset and change** triggers.

## Patterns

| Id | Kind | Pattern | Measure |
|---|---|---|---|
| P1 | model | Distance: raw upset falls from street to nearby to area | Mean raw upset per distance band (street 0-4, nearby 5-10, area 11 to the radius, as the `stimuli` row for that decision records it). Ratios nearby/street and area/street reported against the survey's 0.83 and 0.64 |
| P2 | persona | Low trust in authority gives more upset | Mean raw upset, TRU 0-1 minus TRU 3-4 |
| P3 | persona | Reactive agents are more upset than calm ones, also where no floor applies | Mean raw upset, reactive band minus calm band (D16 bands); reported for all decisions and for severity 0.7 or less (the construction) |
| P4 | persona | Engaged agents talk and share more | Share of `talk_to` + `share_news` among all decide calls whose prompt listed at least one talk or news target, ENG 3-4 minus ENG 0-1 |
| P5 | model | Agents nearer a disruption change their movement more | Share of `move_to` + `avoid`, street band minus area band, **onset and change calls only** (delay calls cluster on near agents and would confound it) |
| P6 | model | Conversation pulls a listener's upset toward the speaker's | For each decision on a conversation or news trigger: s = (listener's new raw upset - its previous raw upset) x sign(speaker's last raw upset - listener's previous raw upset). Statistic: mean s. Null: the speaker replaced by a random other agent who did not speak to the listener that tick |
| P7 | model | Memory changes reactions to later disruptions | Raw upset on onset and change decisions about disruptions 1 and 2 (ticks 30 and later) by agents disruption 0 already reached: memory-on minus memory-off, paired by (seed, agent, disruption, kind). Memory-off arm in docs/d18-memory-off-preregistration.md |

## Statistics and decision rule

- **Intervals:** 95% percentile bootstrap, resampling (seed, agent) clusters with seed as
  a stratum (agents within each seed resampled with replacement), 10,000 resamples,
  generator seed 2026. Clustering on seeds alone is not used: with 3-5 seeds it has 10-126
  distinct resamples and under-covers (council finding).
- **P1:** reproduced if the three band means fall in order street > nearby > area and the
  street-minus-area interval excludes 0. The ratios are descriptive.
- **P2, P3, P4, P5:** reproduced if the difference's interval lies entirely above 0.
- **P6:** permutation test, 10,000 permutations, generator seed 2026; reproduced if the
  observed mean s exceeds the 95th percentile of the null (one-sided p < 0.05). The plain
  sign-agreement share is also reported, with its null share (regression to the mean alone
  gives about 54-67%, council simulation), never against 50%.
- **P7:** reproduced if the paired difference's interval excludes 0 in either direction;
  the direction is reported. Action-mix total variation distance between the arms is
  descriptive.
- **Outcomes:** reproduced; contradicted (the interval lies entirely on the wrong side);
  inconclusive (anything else). A cell with fewer than 20 decisions makes its pattern
  **untestable**, reported as inconclusive with the counts.
- All seven are reported, with counts per cell and per seed. No pattern is added, dropped
  or redefined after the first live run; any later analysis is labelled exploratory.

## Addendum (2026-11-02, while writing the analysis code)

Live runs existed by now (the live gate, D18 and memory-off, on the `User` PC), but P1-P6
had never been computed on any of them. These details were left open above. They are fixed
here, before any P1-P6 number exists, and change no pattern, cell or threshold.

- **Applied attempt:** a `decide` row with no failure, or whose failure is `out_of_range`
  (the decision stands). Each call has one.
- **Differences:** each resample draws agents within each seed from all agents with a value
  in either cell, and recomputes both means, so an agent in both cells (P1, P5) moves
  together. A resample that leaves a cell empty is left out, and the number left out is
  reported.
- **P1, P3 and P5 cells:** the band comes from the `stimuli` row with the decision's agent,
  origin tick, disruption and trigger kind. P3's severity is that disruption's.
- **P3:** "also where no floor applies" makes both comparisons part of the pattern.
  Reproduced needs both intervals above 0, contradicted needs either entirely below 0, and a
  thin cell in either makes it untestable.
- **P6 upsets:** the listener's previous raw upset is its last applied decision before the
  decision's tick; a speaker's last raw upset is its last applied decision at or before the
  tick it spoke, of any trigger kind. A decision with no previous upset is left out and
  counted.
- **P6 null:** drawn per decision from the other agents in that run with an upset by then,
  excluding the listener and everyone who spoke to it that tick.
- **P6 sign agreement:** counted over decisions where the listener's upset changed and the
  speaker's differed from it; the null share is the mean over the permutations.
- **P6 contradicted:** the observed mean falls below the 5th percentile of the null, the
  mirror of the rule for reproduced.
- **Which runs count:** complete and valid (D7) runs of the pinned scenario, seeds 1-5, with
  the items under *Data* above. Anything else can only be run as exploratory, and is written
  to the git-ignored `reports/` folder and labelled as such.

## Addendum 2 (2026-11-04, before any E2 run): the town has no zones

The owner removed the three survey zones from the simulation (vault `confirmed-decisions`,
2026-11-04). This changes the world the E2 runs use. It changes no pattern, cell or
threshold, and none of P1-P7 uses zones.

- **Map:** every building draws its kind from one mix, so map seed 1 is a different town.
  The pinned scenario's construction site is re-pinned by its own rule without the
  inner-city condition: place 209 at (22, 11) (`docs/stage3-scenario.md`).
- **Population:** residents are copied from one pool of respondents, with homes anywhere and
  workplaces drawn evenly within 36 road tiles.
- **Prompt:** version `s3-2`. Zone names are gone from the place lines, the "You are at"
  line and the persona facts. Nothing else in the prompt changed.
- **The *Data* section** asks for "prompt version `s3-1` or the version the live gate passed
  with". The live gate passed with `s3-1` on the three-zone map. Either the live gate is
  repeated on `s3-2` before the E2 runs, or the E2 results report this as a deviation. The
  owner decides which.

## Addendum 3 (2026-11-06, before any E2 run): a smaller, busier town; prompt `s3-3`

The owner changed the world so that disruptions cause traffic queues (vault
`confirmed-decisions`, 2026-11-06). On the 41 x 31 town, 40 residents almost never waited for
each other, so no one was ever stuck in a jam. This changes the world the E2 runs use. It
changes no pattern, cell or threshold.

- **Town:** 31 x 21 with a road every 10 tiles (was every 5), map seed 1. The pinned
  scenario is re-pinned by its own rules on it: roadblock at the centre (15, 10), construction
  at place 77 (9, 9), closure x = 20, y = 7-9 (`docs/stage3-scenario.md`).
- **Population:** 40 agents, as before, plus 60 traffic-only agents (`n_traffic` in the
  run's configuration). Traffic-only agents follow the same daily routine and take road
  space, so they cause the queues, but they have no persona, burden, memory or decisions,
  make no calls, and are in no table except the movement frames. No pattern sees them. With
  them, the pinned scenario's trips four or more steps late are 25% (42% during the
  closure), against 28% (43%) with 100 full agents, for 1,906 calls a run instead of 4,841
  (scripted decider, seed 1).
- **Hold-ups count toward burden:** a decision on a delay trigger now raises the agent's
  burden to its upset (held to [0, 0.9]), never lowering it. Raw upset, which every pattern
  measures, is unchanged by this; only burden and the index see it. P5 still uses onset and
  change calls only.
- **Traffic cost cap:** 0.10 a tick (was 0.03).
- **Prompt:** version `s3-3` (the memory de-duplication fix of the same day). No line about
  traffic changed.
- **The *Data* section** reads "40 agents" and "prompt version `s3-1` or the version the
  live gate passed with". The 40 agents stand, with the 60 traffic-only agents added. The live gate passed on the
  41 x 31 three-zone town with `s3-1`; either it is repeated on this town and `s3-3` before
  the E2 runs, or the E2 results report the change as a deviation. The owner decides which.
- **P7's memory-off arm** (docs/d18-memory-off-preregistration.md) ran on the earlier town.
  The E2 comparison needs a memory-off arm on this town, seeds 1-5, before P7 is scored.

## Addendum 4 (2026-11-11, before any E2 run): 30 traffic-only agents; the live gate repeated; P7 on seeds 1-3

- **Live gate repeated on the 31 x 21 town** (the owner chose this over reporting a
  deviation). With 60 traffic-only agents it did not pass: every reply check passed
  (3,244 decisions, 99.85% valid, Wilson lower bound 99.64%, at most 0.09% lost a run), but
  the share of agents reaching burden 0.99 was 10.0%, 10.0% and 22.5% against a limit under
  10%. Cause: replies about everyday hold-ups raised burden to about 0.45 before the first
  disruption, and the onset charge added on top of it. Kept in
  `docs/stage3-live-gate-31x21-60traffic.md` and `.json`; the 41 x 31 gate is in
  `docs/stage3-live-gate-41x31.md` and `.json`.
- **Traffic-only agents: 30, not 60** (owner's choice, over changing how charges stack).
  `n_traffic` and `E2_TRAFFIC` are 30. Trips four or more steps late before the disruptions
  fall from 15% to 4%; during the road closure 39% against 44% (distance rule, seeds 1-3).
  The live gate is run again on this setting before any E2 run; its result replaces
  `docs/stage3-live-gate.md`. No pattern, cell or threshold changes.
- **Second attempt, 30 traffic-only: not passed either** (`docs/stage3-live-gate-31x21-30traffic.md`).
  Every reply check passed (2,659 decisions, 100% valid), but 0, 3 and 9 of 40 agents
  reached burden 0.99. Most reached it at tick 48, when the roadblock ended and the
  construction became the leader: its change charge was added on top of the burden the
  roadblock had left.
- **A disruption reply raises burden to its level, not on top** (owner, 2026-11-11). On an
  onset or change decision the charge is at most `level - burden`, the rule a reply about a
  hold-up already follows (Addendum 3): the model's `upset` says how bothered the agent is
  now, not by how much more. The rule-based provider's answer is the distance rule's
  increment, so rule runs and their replays keep adding it (still Stage 2's rule). Raw
  upset, which every pattern measures, is unchanged; only burden and the index see it.
  Recorded as `onset_raises_to_level` in each run's decision constants. Burden never enters
  a prompt, so the second attempt's three runs are replayed under this rule with every reply
  reused, as the U8 replay was (docs/d18-memory-off-preregistration.md); the replay is the
  live gate on this town.
- **P7's memory-off arm runs on seeds 1-3** (owner, 2026-11-11), paired with the live gate's
  three runs, not on seeds 1-5 as Addendum 3 asked. P7's rule, measure and interval are
  unchanged; it is scored on the pairs that exist.

## Addendum 5 (2026-11-18, before any E2 run on it): the town2 layout; 30 traffic-only agents

The owner replaced the 31 x 21 grid town with one fixed, hand-authored town for every new run
(spec `docs/superpowers/specs/2026-11-18-redesign-and-town-design.md`, 2026-11-18). This
changes the world the E2 runs use. It changes no pattern, cell or threshold.

- **Town:** 41 x 31, hand-authored as data (`src/sandbox/domain/town2.py`,
  `map.layout = "town2"`); building kinds still come from the seeded mix on map seed 1
  (home 167, work 42, shop 39, park 15, civic 12: 275 places, 276 road tiles). Fingerprint
  `2859314cee974686b6f30eea655e739b2d70157ba2ca4822a67bdbbbe34ff3eb`. Three roundabouts
  (rings of road tiles round an open centre), staircase curves, T-junctions and a cul-de-sac;
  the main roads keep straight stretches of six tiles or more. A road closure is still a
  straight run of tiles. The network is connected and every place has a road entrance
  (`tests/test_town2.py`). Runs stored on the grid town keep the grid town; the replay check
  is in `docs/town2-runs.md`.
- **Population:** 40 agents, as before, plus 30 traffic-only agents (`n_traffic`), the same
  number as before. It was chosen by a rule fixed before measuring
  (`scripts/town2_checks.py tune`): of 30-100 in steps of 10, the one whose shares of
  resident trips four or more steps late, before the disruptions (ticks 0-7) and during the
  closure (ticks 60-89), are closest to those of the 31 x 21 town with 30 traffic-only,
  measured in the same invocation (smallest sum of the two gaps, ties to the smaller
  number). Distance rule, no model, seeds 1-3. With 30: 4.6% before and 33.3% during the
  closure, against 4.2% and 39.4% on the grid town (the recorded grid values are about 4%
  and 39%). Table in `docs/town2-runs.md`.
- **Placements:** re-pinned by the rules in `tests/town2_rules.py`: roadblock tile 635
  (20, 15), construction place 120 (16, 13), closure tiles 517, 558, 599 (x = 25, y = 12-14)
  (`docs/stage3-scenario.md`).
- **Which runs count:** `E2_LAYOUT = "town2"` and `E2_TRAFFIC = 30`
  (`src/sandbox/runner/e2.py`). `data_problems` now names a run on any other town (a run
  with no `map.layout` is on the grid town), as it already names one with another number of
  traffic-only agents.
- **Names:** street and place names (`STREETS`, `PLACE_NAMES`) are display data for the
  screens and `GET /api/map`. They never enter a prompt.
- **Unchanged:** the prompt (`s3-3`), the decision rules and the constants. No pattern, cell
  or threshold changes.
- **Recorded E2 results:** the recorded E2 results (`docs/e2-results.md`, grid runs,
  2026-11-17) reproduce at commit 19ab5ee. At later commits `data_problems` refuses them as
  grid-town runs, and they will be superseded by the town2 runs.
- **Before E2 on this town:** the live gate (seeds 1-3), seeds 4 and 5 and the memory-off arm
  (seeds 1-3) are run on it, each paid run with the owner's go.
