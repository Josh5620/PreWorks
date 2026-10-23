# Stage 2 traffic experiment: results

Pre-registered in docs/stage2-traffic-preregistration.md (2026-10-21). Map seed 1; seeds [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]; 40 agents; 120 ticks; roadblock severity 0.8, ticks [8, 80]; H1 window [8, 80]; H2 window [20, 80].

Code: commit a1e8b97accd188c245e5077644c04174deeaf87f (frozen paths unmodified: True); code version 0.1.0+state1.frames1.schema2; Python 3.11.7.

## H1: lost steps per trip, roadblock minus control

Mean 0.7378; t 95% [0.6172, 0.8584]; bootstrap 95% [0.6349, 0.8324]. **Verdict: supported.**

## H2: burden increase over control by distance, rule off

| bin | tiles | pairs | mean | t 95% | bootstrap 95% |
|---|---|---:|---:|---|---|
| street | 0-4 | 62 | 0.1083 | [0.0827, 0.1394] | [0.0900, 0.1320] |
| near | 5-10 | 165 | 0.0215 | [0.0139, 0.0336] | [0.0142, 0.0297] |
| mid | 11-19 | 143 | 0.0092 | [0.0029, 0.0170] | [0.0039, 0.0152] |
| far | >= 20 | 30 | -0.0001 | [-0.0003, 0.0002] | [-0.0003, 0.0002] |

Street minus far: 0.1084, bootstrap [0.0901, 0.1320].

Decision: {"eligible_bins": ["street", "near", "mid", "far"], "a_street_above_zero": true, "b_street_minus_far_above_zero": true, "c_means_non_increasing": true, "any_bin_excludes_zero": true, "verdict": "supported"}. **Verdict: supported.**

## H3 (descriptive): rule on

| bin | tiles | pairs | mean | t 95% | bootstrap 95% |
|---|---|---:|---:|---|---|
| street | 0-4 | 62 | 0.1661 | [0.1359, 0.2023] | [0.1442, 0.1940] |
| near | 5-10 | 165 | 0.0671 | [0.0581, 0.0812] | [0.0594, 0.0767] |
| mid | 11-19 | 143 | 0.0415 | [0.0348, 0.0496] | [0.0359, 0.0479] |
| far | >= 20 | 30 | -0.0001 | [-0.0003, 0.0002] | [-0.0003, 0.0002] |

Street minus far: 0.1662, bootstrap [0.1444, 0.1939].

## Per seed

| seed | roadblock (x, y) | rank | lost/trip control | rule off | detour/trip rule off | late (c/off/on) | at burden 1 (off/on) | trips identical |
|---|---|---:|---:|---:|---:|---|---|---|
| 1 | (25, 15) | 0 | 0.071 | 0.643 | 0.565 | 0/0/0 | 0.000/0.000 | True |
| 2 | (25, 15) | 0 | 0.090 | 0.950 | 0.847 | 0/0/0 | 0.000/0.000 | True |
| 3 | (15, 15) | 0 | 0.063 | 0.840 | 0.767 | 0/0/0 | 0.000/0.000 | True |
| 4 | (20, 15) | 0 | 0.085 | 0.943 | 0.844 | 0/0/0 | 0.000/0.000 | True |
| 5 | (20, 15) | 0 | 0.070 | 0.477 | 0.396 | 0/0/0 | 0.000/0.000 | True |
| 6 | (15, 15) | 0 | 0.082 | 0.708 | 0.575 | 0/0/0 | 0.000/0.000 | True |
| 7 | (15, 15) | 0 | 0.052 | 0.867 | 0.772 | 0/0/0 | 0.000/0.000 | True |
| 8 | (20, 20) | 0 | 0.086 | 1.052 | 0.942 | 0/0/0 | 0.000/0.000 | True |
| 9 | (10, 15) | 0 | 0.054 | 0.897 | 0.829 | 0/0/0 | 0.000/0.000 | True |
| 10 | (20, 15) | 0 | 0.095 | 0.749 | 0.646 | 0/0/0 | 0.000/0.000 | True |
