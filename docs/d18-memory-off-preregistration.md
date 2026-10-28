# D18 gating comparison and the memory-off arm: pre-registration

Written 2026-10-28, before any live model call. Results are reported pass, fail or
inconclusive; a fail goes to the user and is not tuned away. Sources: decisions D18 and U2
(vault `00-Meta/confirmed-decisions.md`), the Stage 3 plan and its council verdict.

## Shared design

- The pinned `stage3` scenario (docs/stage3-scenario.md), 40 agents, 120 ticks, seeds 1-3,
  real respondents, the model and prompt version the live gate passed with, on the **same
  commit** as the live gate, with the baseline constants frozen after it.
- The live gate's three runs are the reference arm (gated activation, memory on).
- Intervals: 90% (for equivalence) or 95% (for differences) percentile bootstrap over
  (seed, agent) clusters with seed as a stratum, 10,000 resamples, generator seed 2026.
- Both arms cost money and each needs the user's go at its stop.

## D18: gated versus full activation

Question: does calling the model only at decision points (gated, the 40% budget) change
the results, compared with calling it for every agent every tick (full activation)?

Arm: `--activation full`, otherwise identical. About 4,800 decision calls per seed.

Co-primary measures, both needed for "pass":

1. **Matched decisions.** Onset and change decisions both arms make (matched by seed,
   agent, tick and disruption): mean raw upset, full minus gated. Equivalent if the 90%
   interval lies within +/-0.05 (two one-sided tests at 5%).
2. **The index.** Mean index over ticks 8-119 per seed, full minus gated. Equivalent if the
   90% interval lies within +/-m, where m is fixed by this rule before the full arm runs:
   **m = one third of the mean absolute gap between the live gate's model runs and the
   rule-based runs on the same seeds (mean index over ticks 8-119), and at least 1 index
   point.** The value of m is written into this file, dated, after the live gate and before
   the full arm's first call.

Outcome: **pass** if both are equivalent; **fail** if either interval lies entirely outside
its margin; **inconclusive** otherwise.

Secondary (descriptive): agreement of the E2 verdicts between the arms; action mix (total
variation distance) on onset, change and delay decisions; calls per agent-tick; lost rate;
first-attempt latency; cost.

## Memory-off arm (U2)

Question: does memory change how agents react, or does it only reach the prompt?

Arm: `--no-memory` (no recent perceptions or memories shown, no reflections), otherwise
identical to the live gate.

Measures: E2 pattern P7 (docs/e2-patterns-preregistration.md) is the test. Descriptive:
mean index over ticks 8-119 per seed (memory-on minus memory-off) with its interval; action
mix (total variation distance) on onset, change and delay decisions.

## Addendum (2026-10-29, after the live gate, before any full-arm call)

- Live gate: runs run-be4d0634b19a, run-85d30df83518, run-32a66500ad49 at commit 9eb32d2,
  rule-based runs run-27e9c507436f, run-cf83509985b6, run-ad2e9b85b587 (docs/stage3-live-gate.json).
- Mean |model - rule| index gap over ticks 8-119, seeds 1-3: 1.13 points. One third is 0.38,
  under the floor, so **m = 1.00 index point**.
- 2026-10-29, still before any full-arm call: the user decided U8 (the model's own number
  counts; only the distance cap applies to it). The reference arm becomes the live gate
  replayed under U8 (`u8-seed1`, `u8-seed2`, `u8-seed3`; every call reproduced). By the same
  rule: mean gap 1.95, a third is 0.65, under the floor, so **m stays 1.00**.
