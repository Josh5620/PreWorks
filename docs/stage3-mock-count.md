# Stage 3 mock count

Pinned scenario `stage3`, 40 agents, 120 ticks, seeds 1, 2, 3, synthetic respondents, offline providers (no model calls, no cost). Made by `scripts/mock_count.py` in 20.9 s.

## Checks

- equivalence_all_seeds: **True**
- within_40pct_budget_all_runs: **True**
- cap_binds_on_more_than_5pct_of_ticks: **True**
- rule_decisions_reach_500: **True**
- street_cell_reaches_20: **True**

The cap binding on more than 5% of ticks is the council's trigger for a one-tick carry-over of capped news and conversation triggers; it was seen with the talkative provider (the upper bound), so the carry-over is built (`core.apply.carry_over`, trigger rows with reason `carried`). The rule provider never reaches the cap.

## Per run

| Run | Calls | Per agent-tick | Decide | Reflect | Peak capped/tick (cap) | Cap bound (share of ticks) | Street onset/change |
|---|---|---|---|---|---|---|---|
| rule-1 | 487 | 0.101 | 278 | 209 | 6 (12) | 0.000 | 20 |
| rule-2 | 566 | 0.118 | 337 | 229 | 11 (12) | 0.000 | 20 |
| rule-3 | 507 | 0.106 | 290 | 217 | 10 (12) | 0.000 | 14 |
| scripted-1 | 1251 | 0.261 | 827 | 424 | 21 (12) | 0.067 | 20 |
| scripted-2 | 1455 | 0.303 | 995 | 460 | 20 (12) | 0.217 | 20 |
| scripted-3 | 1365 | 0.284 | 912 | 453 | 20 (12) | 0.100 | 14 |

## Decisions by trigger (first attempts)

- rule-1: {"change": 73, "delay": 119, "ended": 43, "onset": 43}; dropped {"debounced": 55, "superseded": 1}; actions {"do_nothing": 278}
- rule-2: {"change": 70, "delay": 187, "ended": 40, "onset": 40}; dropped {"debounced": 92, "superseded": 5}; actions {"do_nothing": 337}
- rule-3: {"change": 67, "delay": 137, "ended": 43, "onset": 43}; dropped {"debounced": 77, "superseded": 4}; actions {"do_nothing": 290}
- scripted-1: {"change": 73, "conversation": 515, "delay": 82, "ended": 43, "news": 71, "onset": 43}; dropped {"cap": 28, "carried": 64, "debounced": 127, "superseded": 167}; actions {"move_to": 9, "share_news": 90, "talk_to": 728}
- scripted-2: {"change": 70, "conversation": 633, "delay": 136, "ended": 40, "news": 76, "onset": 40}; dropped {"cap": 48, "carried": 81, "debounced": 182, "superseded": 199}; actions {"move_to": 3, "share_news": 94, "talk_to": 898}
- scripted-3: {"change": 67, "conversation": 573, "delay": 110, "ended": 43, "news": 76, "onset": 43}; dropped {"cap": 30, "carried": 69, "debounced": 170, "superseded": 163}; actions {"move_to": 4, "share_news": 93, "talk_to": 815}

## Onset/change decisions by distance band

- rule-1: {"area": 45, "nearby": 51, "street": 20}
- rule-2: {"area": 39, "nearby": 51, "street": 20}
- rule-3: {"area": 45, "nearby": 51, "street": 14}
- scripted-1: {"area": 45, "nearby": 51, "street": 20}
- scripted-2: {"area": 39, "nearby": 51, "street": 20}
- scripted-3: {"area": 45, "nearby": 51, "street": 14}
