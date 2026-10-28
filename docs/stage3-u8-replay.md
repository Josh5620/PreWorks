# U8: the model's own number counts (replay of the live gate)

Decided by the user on 2026-10-29 after the live gate flagged the D16 bounds (they changed
the model's level on 93-97% of calm and 67-70% of reactive decisions). The model's `upset`
is now held only to the distance cap (at most 0.9 x DECAY, and within 0-1); the calm and
reactive bounds no longer apply to it. The rule-based baseline keeps D16 unchanged.

No new model calls: prompts never contain burden, so the three live-gate runs were replayed
from their replay logs under the new rule. All three replays reproduced every call (no
prompt mismatch), which also confirms burden never reaches a prompt.

Runs: live gate `run-be4d0634b19a`, `run-85d30df83518`, `run-32a66500ad49` (commit
`9eb32d2`, D16 bounds on the model); replays `u8-seed1`, `u8-seed2`, `u8-seed3` (U8);
rule-based `run-27e9c507436f`, `run-cf83509985b6`, `run-ad2e9b85b587`.

## Mean index, ticks 8-119

| Seed | Rule baseline | Model, D16 bounds | Model, own number (U8) |
|---|---|---|---|
| 1 | 8.30 | 9.25 | 10.21 |
| 2 | 8.90 | 10.25 | 11.04 |
| 3 | 8.28 | 9.38 | 10.07 |

Peak index: rule 32.6-36.0, model 31.4-38.2 under either rule.

## By D16 band (mean burden x 100, ticks 8-119)

| Seed | Band | Rule | Model, D16 bounds | Model, own number |
|---|---|---|---|---|
| 1 | calm | 3.26 | 3.24 | 6.78 |
| 1 | middle | 9.33 | 10.63 | 10.63 |
| 1 | reactive | 12.54 | 13.91 | 13.84 |
| 2 | calm | 7.34 | 7.30 | 10.45 |
| 2 | middle | 7.78 | 9.61 | 9.61 |
| 2 | reactive | 13.23 | 15.03 | 15.03 |
| 3 | calm | 5.84 | 5.46 | 8.21 |
| 3 | middle | 7.83 | 9.54 | 9.54 |
| 3 | reactive | 12.58 | 13.84 | 13.83 |

Mean raw `upset` on charged decisions (live gate, all seeds): calm 0.33 (88), middle 0.47
(176), reactive 0.70 (72). The model orders the bands as the survey does, with a smaller
spread than D16's bounds.

## Gate and review under U8

- The live gate still passes every check (the decisions are the same; no agent reaches
  burden 0.99).
- The engine now changes the model's level on 0-4% of calm, 11-20% of middle and 48-52% of
  reactive decisions, all by the distance cap: reactive agents give high numbers for
  disruptions far from them (the model discounts distance less than the survey rule).
- D18 margin under U8, by its pre-registered rule: mean model-vs-rule index gap 1.95, one
  third 0.65, below the floor, so m stays **1.00**.
