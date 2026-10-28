# Stage 3 live gate (D16 bounds on the model; superseded by U8, see stage3-u8-replay.md)

Model `deepseek/deepseek-v4.1-flash`, commit `9eb32d2065125808ffeafcda8b9fff929681f0a3`, runs run-be4d0634b19a, run-85d30df83518, run-32a66500ad49. Made by `scripts/live_gate.py`.

**Gate passed.**

## Checks

- decisions_at_least_500: **True**
- valid_lower_bound_at_least_97pct: **True**
- lost_below_2pct_every_run: **True**
- move_to_at_least_5pct: **True**
- under_10pct_agents_at_limit_every_run: **True**
- a_reflection_reaches_a_later_prompt: **True**

- Logical decisions: 1304; valid 1304 (100.00%), Wilson lower 95% 99.71%
- Suspected garbled (a language or length warning; the hard checks miss these): 0; Wilson lower 95% if counted invalid 99.71% (reported, not gated)
- move_to share: 12.73%
- Bands for D16 review (clamp above 30%): calm, reactive
- D18 margin m = 1.00 index points (mean |model - rule| index gap 1.13)

## Per run

### run-be4d0634b19a

- decisions 467, valid 100.00%, first attempt 100.00%, lost 0.00%
- move_to 8.78% (without delay calls 6.58%); actions {"avoid": 36, "do_nothing": 124, "move_to": 41, "share_news": 224, "talk_to": 42}
- agents at the limit 0.0%
- latency median 2494 ms, p90 3795 ms; wall clock 578.4 s
- calls 715, cost $0.0963 ($0.00021 a decision)
- reflections 248 (lost 0); reached a later prompt: {"tick": 17, "agent_id": 3, "memory_id": 79, "reflection_tick": 15, "prompt_line": "- Day 4, night: you reflected: The roadblock a few streets over has cost me about six or seven steps on every trip these past two days, which is annoying but manageable since I'm not tied to a fixed schedule. I've been avoiding the civic area anyway, and honestly, as a renter with no job, I can just adjust my days or go out less. I'll keep an eye on the news, but it hasn't been bad enough to make me think about moving."}
- clamp by band: {"calm": {"decisions": 31, "clamped": 30, "share": 0.967741935483871, "review": true}, "middle": {"decisions": 62, "clamped": 7, "share": 0.11290322580645161, "review": false}, "reactive": {"decisions": 23, "clamped": 16, "share": 0.6956521739130435, "review": true}}

### run-85d30df83518

- decisions 457, valid 100.00%, first attempt 99.78%, lost 0.00%
- move_to 12.69% (without delay calls 9.64%); actions {"avoid": 52, "do_nothing": 191, "move_to": 58, "share_news": 117, "talk_to": 39}
- agents at the limit 0.0%
- latency median 2173 ms, p90 3578 ms; wall clock 510.3 s
- calls 724, cost $0.0854 ($0.00019 a decision)
- reflections 266 (lost 0); reached a later prompt: {"tick": 16, "agent_id": 6, "memory_id": 91, "reflection_tick": 15, "prompt_line": "- Day 4, night: you reflected: Day four and I'm already losing eight steps to traffic just getting around. I owe on this house, so any road mess that drags on worries me about access and value. A24 keeps saying it's a chance to find new routes, but I've seen these ten-day promises stretch before, and I just want our family routine back to normal."}
- clamp by band: {"calm": {"decisions": 29, "clamped": 27, "share": 0.9310344827586207, "review": true}, "middle": {"decisions": 54, "clamped": 11, "share": 0.2037037037037037, "review": false}, "reactive": {"decisions": 27, "clamped": 18, "share": 0.6666666666666666, "review": true}}

### run-32a66500ad49

- decisions 380, valid 100.00%, first attempt 100.00%, lost 0.00%
- move_to 17.63% (without delay calls 13.20%); actions {"avoid": 37, "do_nothing": 163, "move_to": 67, "share_news": 85, "talk_to": 28}
- agents at the limit 0.0%
- latency median 1927 ms, p90 4600 ms; wall clock 515.3 s
- calls 622, cost $0.0698 ($0.00018 a decision)
- reflections 242 (lost 0); reached a later prompt: {"tick": 17, "agent_id": 12, "memory_id": 82, "reflection_tick": 15, "prompt_line": "- Day 4, night: you reflected: The roadblock three streets over is messing with our routine, and I've lost time in traffic twice now. I don't trust the authorities' explanations, but I can shift my days around, so it's more annoying than disastrous. For now I'll just stay home and keep an eye on social media."}
- clamp by band: {"calm": {"decisions": 28, "clamped": 26, "share": 0.9285714285714286, "review": true}, "middle": {"decisions": 60, "clamped": 8, "share": 0.13333333333333333, "review": false}, "reactive": {"decisions": 22, "clamped": 15, "share": 0.6818181818181818, "review": true}}
