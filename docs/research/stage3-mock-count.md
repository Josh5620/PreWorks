# Stage 3 mock count

Pinned scenario `stage3`, 40 agents, 120 ticks, seeds 1, 2, 3, synthetic respondents, offline providers (no model calls, no cost). Made by `scripts/mock_count.py` in 26.8 s.

## Checks

- equivalence_all_seeds: **True**
- within_40pct_budget_all_runs: **True**
- cap_binds_on_more_than_5pct_of_ticks: **True**
- rule_decisions_reach_500: **True**
- street_cell_reaches_20: **False**

The cap binding on more than 5% of ticks is the council's trigger for a one-tick carry-over of capped news and conversation triggers; it was seen with the talkative provider (the upper bound), so the carry-over is built (`core.apply.carry_over`, trigger rows with reason `carried`). The rule provider never reaches the cap.

## Per run

| Run | Calls | Per agent-tick | Decide | Reflect | Peak capped/tick (cap) | Cap bound (share of ticks) | Street onset/change |
|---|---|---|---|---|---|---|---|
| rule-1 | 675 | 0.141 | 470 | 205 | 17 (12) | 0.033 | 3 |
| rule-2 | 802 | 0.167 | 568 | 234 | 21 (12) | 0.133 | 3 |
| rule-3 | 746 | 0.155 | 529 | 217 | 16 (12) | 0.050 | 5 |
| scripted-1 | 1627 | 0.339 | 1156 | 471 | 22 (12) | 0.400 | 3 |
| scripted-2 | 1681 | 0.350 | 1202 | 479 | 29 (12) | 0.442 | 3 |
| scripted-3 | 1716 | 0.357 | 1226 | 490 | 23 (12) | 0.442 | 5 |

## Decisions by trigger (first attempts)

- rule-1: {"change": 8, "delay": 406, "ended": 28, "onset": 28}; dropped {"cap": 8, "debounced": 296, "superseded": 11}; actions {"do_nothing": 470}
- rule-2: {"change": 6, "delay": 504, "ended": 29, "onset": 29}; dropped {"cap": 32, "debounced": 425, "superseded": 4}; actions {"do_nothing": 568}
- rule-3: {"change": 16, "delay": 457, "ended": 28, "onset": 28}; dropped {"cap": 10, "debounced": 345, "superseded": 11}; actions {"do_nothing": 529}
- scripted-1: {"change": 8, "conversation": 723, "delay": 283, "ended": 28, "news": 86, "onset": 28}; dropped {"cap": 115, "carried": 121, "debounced": 372, "superseded": 288}; actions {"move_to": 2, "share_news": 114, "talk_to": 1040}
- scripted-2: {"change": 6, "conversation": 798, "delay": 307, "ended": 29, "news": 33, "onset": 29}; dropped {"cap": 242, "carried": 173, "debounced": 415, "superseded": 362}; actions {"move_to": 5, "share_news": 38, "talk_to": 1159}
- scripted-3: {"change": 16, "conversation": 795, "delay": 304, "ended": 28, "news": 55, "onset": 28}; dropped {"cap": 161, "carried": 128, "debounced": 401, "superseded": 327}; actions {"move_to": 2, "share_news": 71, "talk_to": 1153}

## Onset/change decisions by distance band

- rule-1: {"area": 16, "nearby": 17, "street": 3}
- rule-2: {"area": 23, "nearby": 9, "street": 3}
- rule-3: {"area": 20, "nearby": 19, "street": 5}
- scripted-1: {"area": 16, "nearby": 17, "street": 3}
- scripted-2: {"area": 23, "nearby": 9, "street": 3}
- scripted-3: {"area": 20, "nearby": 19, "street": 5}
