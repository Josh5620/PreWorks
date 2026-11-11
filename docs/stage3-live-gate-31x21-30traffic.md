# Stage 3 live gate

Model `deepseek/deepseek-v4.1-flash`, commit `a0abc1c27291d0fafed7dff7b9b3bd1ea715f390`, runs run-d4d44a34bb88, run-05216f39a5b4, run-307aa338ba66. Made by `scripts/live_gate.py`.

**Gate NOT passed.**

## Checks

- decisions_at_least_500: **True**
- valid_lower_bound_at_least_97pct: **True**
- lost_below_2pct_every_run: **True**
- move_to_at_least_5pct: **True**
- under_10pct_agents_at_limit_every_run: **False**
- a_reflection_reaches_a_later_prompt: **True**

- Logical decisions: 2659; valid 2659 (100.00%), Wilson lower 95% 99.86%
- Suspected garbled (a language or length warning; the hard checks miss these): 0; Wilson lower 95% if counted invalid 99.86% (reported, not gated)
- move_to share: 12.15%
- Bands for D16 review (clamp above 30%): reactive
- D18 margin m = 2.63 index points (mean |model - rule| index gap 7.89)

## Per run

### run-d4d44a34bb88

- decisions 844, valid 100.00%, first attempt 99.17%, lost 0.00%
- move_to 15.52% (without delay calls 10.16%); actions {"avoid": 32, "do_nothing": 215, "move_to": 131, "share_news": 363, "talk_to": 103}
- agents at the limit 0.0%
- latency median 1688 ms, p90 2270 ms; wall clock 434.9 s
- calls 1234, cost $0.1516 ($0.00018 a decision)
- reflections 383 (lost 0); reached a later prompt: {"tick": 8, "agent_id": 15, "memory_id": 9, "reflection_tick": 7, "prompt_line": "- Day 2, night: you reflected: Two days of this and I'm already worn down. Losing four steps in traffic this morning meant I left earlier, got home later, and the whole household routine is off. I'm staying away from P98 for now, but if this drags on, I've got to think about whether the extra hassle is worth it when we're only renting anyway."}
- clamp by band: {"calm": {"decisions": 32, "clamped": 0, "share": 0.0, "review": false}, "middle": {"decisions": 57, "clamped": 7, "share": 0.12280701754385964, "review": false}, "reactive": {"decisions": 26, "clamped": 15, "share": 0.5769230769230769, "review": true}}

### run-05216f39a5b4

- decisions 835, valid 100.00%, first attempt 99.28%, lost 0.00%
- move_to 14.49% (without delay calls 8.06%); actions {"avoid": 37, "do_nothing": 237, "move_to": 121, "share_news": 286, "talk_to": 154}
- agents at the limit 7.5%
- latency median 1682 ms, p90 2428 ms; wall clock 409.7 s
- calls 1211, cost $0.1514 ($0.00018 a decision)
- reflections 370 (lost 0); reached a later prompt: {"tick": 8, "agent_id": 3, "memory_id": 11, "reflection_tick": 7, "prompt_line": "- Day 2, night: you reflected: Yesterday's midday trip losing 8 steps in traffic really got under my skin, especially since I'm home most days and feel every delay. But I'm curious whether the new roadblock setup might actually make some routes quieter once everyone adjusts. As a renter I could move if it got bad, so I'll give it a few more days before I start complaining properly."}
- clamp by band: {"calm": {"decisions": 24, "clamped": 0, "share": 0.0, "review": false}, "middle": {"decisions": 68, "clamped": 9, "share": 0.1323529411764706, "review": false}, "reactive": {"decisions": 21, "clamped": 14, "share": 0.6666666666666666, "review": true}}

### run-307aa338ba66

- decisions 980, valid 100.00%, first attempt 99.69%, lost 0.00%
- move_to 7.24% (without delay calls 4.47%); actions {"avoid": 47, "do_nothing": 306, "move_to": 71, "share_news": 478, "talk_to": 78}
- agents at the limit 22.5%
- latency median 1624 ms, p90 2238 ms; wall clock 451.9 s
- calls 1411, cost $0.1801 ($0.00018 a decision)
- reflections 428 (lost 0); reached a later prompt: {"tick": 8, "agent_id": 1, "memory_id": 28, "reflection_tick": 7, "prompt_line": "- Day 2, night: you reflected: Two days in and the traffic is already eating my time, nine steps lost on a midday trip is a lot for me. As a government servant I know these works get planned somewhere, but the announcements never quite match what's actually on the ground. I rent here and could move if it got bad, so I'm just watching for now."}
- clamp by band: {"calm": {"decisions": 23, "clamped": 1, "share": 0.043478260869565216, "review": false}, "middle": {"decisions": 63, "clamped": 10, "share": 0.15873015873015872, "review": false}, "reactive": {"decisions": 26, "clamped": 12, "share": 0.46153846153846156, "review": true}}
