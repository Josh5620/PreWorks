# Stage 3 live gate

Model `deepseek/deepseek-v4.1-flash`, commit `d0ee03dea494d41404e0b927c411d07f35fa547c`, runs run-e3471d06261f, run-699e26ddcfd5, run-8ac7e2a93b84. Made by `scripts/live_gate.py`.

**Gate NOT passed.**

## Checks

- decisions_at_least_500: **True**
- valid_lower_bound_at_least_97pct: **True**
- lost_below_2pct_every_run: **True**
- move_to_at_least_5pct: **True**
- under_10pct_agents_at_limit_every_run: **False**
- a_reflection_reaches_a_later_prompt: **True**

- Logical decisions: 3244; valid 3239 (99.85%), Wilson lower 95% 99.64%
- Suspected garbled (a language or length warning; the hard checks miss these): 0; Wilson lower 95% if counted invalid 99.64% (reported, not gated)
- move_to share: 9.93%
- Bands for D16 review (clamp above 30%): reactive
- D18 margin m = 3.00 index points (mean |model - rule| index gap 9.01)

## Per run

### run-e3471d06261f

- decisions 1059, valid 100.00%, first attempt 99.72%, lost 0.00%
- move_to 10.67% (without delay calls 6.61%); actions {"avoid": 32, "do_nothing": 250, "move_to": 113, "share_news": 550, "talk_to": 114}
- agents at the limit 10.0%
- latency median 1622 ms, p90 2129 ms; wall clock - s
- calls 1511, cost $0.2054 ($0.00019 a decision)
- reflections 449 (lost 0); reached a later prompt: {"tick": 8, "agent_id": 2, "memory_id": 58, "reflection_tick": 7, "prompt_line": "- Day 2, night: you reflected: Six steps lost on day one just to get through traffic, and I still haven't made it to P69 because everything takes twice as long now. I own here, so I can't just shrug off roadblocks that mess with my commute and my loan. But I'm not writing off the whole thing yet \u2014 if they fix what they're digging up, fine, just tell us the plan."}
- clamp by band: {"calm": {"decisions": 32, "clamped": 0, "share": 0.0, "review": false}, "middle": {"decisions": 57, "clamped": 10, "share": 0.17543859649122806, "review": false}, "reactive": {"decisions": 26, "clamped": 17, "share": 0.6538461538461539, "review": true}}

### run-699e26ddcfd5

- decisions 1019, valid 99.80%, first attempt 99.61%, lost 0.00%
- move_to 11.29% (without delay calls 7.18%); actions {"avoid": 34, "do_nothing": 312, "move_to": 115, "share_news": 410, "talk_to": 148}
- agents at the limit 10.0%
- latency median 1551 ms, p90 2130 ms; wall clock - s
- calls 1474, cost $0.1983 ($0.00019 a decision)
- reflections 449 (lost 0); reached a later prompt: {"tick": 8, "agent_id": 1, "memory_id": 58, "reflection_tick": 7, "prompt_line": "- Day 2, night: you reflected: Two days of roadworks and I'm already losing steps every trip, but I keep telling myself this chaos might actually fix the jam for good. I own here with a loan still hanging over me, so blocked access worries me, yet I'd rather welcome the upheaval than stew in it. The authorities say it'll be quick, but I'll believe that when my family's routine stops getting disrupted."}
- clamp by band: {"calm": {"decisions": 24, "clamped": 0, "share": 0.0, "review": false}, "middle": {"decisions": 68, "clamped": 16, "share": 0.23529411764705882, "review": false}, "reactive": {"decisions": 21, "clamped": 14, "share": 0.6666666666666666, "review": true}}

### run-8ac7e2a93b84

- decisions 1166, valid 99.74%, first attempt 99.57%, lost 0.09%
- move_to 8.06% (without delay calls 5.51%); actions {"avoid": 59, "do_nothing": 372, "move_to": 94, "share_news": 487, "talk_to": 153}
- agents at the limit 22.5%
- latency median 1579 ms, p90 2067 ms; wall clock - s
- calls 1677, cost $0.2252 ($0.00019 a decision)
- reflections 505 (lost 2); reached a later prompt: {"tick": 8, "agent_id": 0, "memory_id": 80, "reflection_tick": 7, "prompt_line": "- Day 2, night: you reflected: Two days in and I'm already losing eight steps of my journey to traffic \u2014 that's my whole morning routine thrown off, and for what? I keep seeing posts on Facebook saying it's just temporary works, but I've heard that before and I'm not holding my breath. My family's been here long enough to know how these things drag on."}
- clamp by band: {"calm": {"decisions": 23, "clamped": 1, "share": 0.043478260869565216, "review": false}, "middle": {"decisions": 63, "clamped": 13, "share": 0.20634920634920634, "review": false}, "reactive": {"decisions": 26, "clamped": 14, "share": 0.5384615384615384, "review": true}}
