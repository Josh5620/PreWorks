# Stage 2 traffic experiment: pre-registration

Written 2026-10-21, before the analysis code and before any run of the experiment. The
hypotheses, design, bins, statistics and decision rule below are fixed. Results are reported
whether positive or null; a null is not tuned away. Source: the Stage 2 plan and its council
review in the vault (`02-Architecture/stage-2-plan.md`).

## Question

Does traffic alone (lost steps and their burden cost) carry a distance signal, so that the
burden a roadblock causes is larger for agents nearer to it? With the distance rule on, the
gap shrinks with distance by construction, so only the rule-off arm tests this.

## Hypotheses

- **H1.** Lost steps per agent-trip are higher with a roadblock than in the control run.
- **H2.** In the **rule-off** arm (distance rule disabled, traffic cost only), the burden
  increase over control is larger for agents nearer the roadblock: the mean increase falls
  monotonically over the four distance bins below.
- **H3 (descriptive only, no test).** In the rule-on arm, the increase over control
  reproduces the distance rule's decay. This holds by construction and is reported only as
  a check that the arms are wired correctly.

## Design

- Map: `generate_map(1)` (41 x 31).
- Seeds 1-10. Each seed fixes the population, the destinations and every per-tick draw.
- Population: 40 agents from the committed synthetic respondent table
  (`survey/respondents.synthetic.csv`), `sample_population(..., 40, seed)` with the default
  match gate; destinations from `assign_destinations(city, specs, seed)`.
- Run length: 120 ticks (30 days), each tick through `sandbox.core.step.step`.
- Roadblock: one tile, severity 0.8, active ticks 8-80 inclusive (start 8, duration 73,
  so far longer than the 24 ticks the council's evidence needs). Placed on the seed's
  **busiest intersection in its control run**: the road tile with at least three road
  neighbours that holds the most agent-steps over all control day ticks (ties: lowest tile
  index). If that tile fails `validate_placement`, the next busiest is taken; the tile
  used is reported.
- Arms, paired by seed (same population, destinations and draws):
  1. **control**: no disruption;
  2. **roadblock, rule off**: the roadblock with the distance rule disabled, so burden
     changes only by recovery and traffic cost;
  3. **roadblock, rule on**: the roadblock with the distance rule as built.
- Movement does not depend on burden in Stage 2, so arms 2 and 3 have identical trips;
  H1 uses arm 2.
- Lost steps are measured against the **undisrupted** free-flow path (`ff`), as built in
  `core/traffic.py`.
- All model constants and code are frozen at the commit that adds this document; the
  results record that commit, and a full run refuses on a modified tree.

## Distance measure and bins

Each agent's distance is the Manhattan distance from the nearer of its home or work
building tile to the roadblock tile (the same anchor distance the distance rule uses),
fixed per agent and seed. The stimulus radius of a 0.8 roadblock (18 tiles) reaches most
of the map, so radius is not used to define bins.

| Bin | Distance (tiles) |
|---|---|
| street | 0-4 |
| near | 5-10 |
| mid | 11-19 |
| far | 20 or more |

Bins are pooled across seeds (agent-seed pairs). The number of agent-seed pairs in each
bin, and per seed, is reported. A bin with fewer than 10 pooled pairs is reported but left
out of the trend check; if the street or the far bin falls below 10, H2 is reported as
untestable, which counts as a null.

## Outcomes and statistics

- **H1 outcome:** per seed, mean lost steps per trip over all trips on day ticks 8-80, in
  the roadblock arm minus control. Report the 10 paired differences, their mean, a 95% t
  interval (t with 9 degrees of freedom) and a 95% percentile bootstrap interval over
  seeds (10,000 resamples, generator seed 2026).
- **H2 outcome:** for each agent, mean burden over ticks 20-80 in the rule-off arm minus
  the same in control. Per bin: the pooled mean of these differences, a 95% t interval over
  the per-seed bin means (seeds with no agents in the bin are skipped), and a 95% cluster
  bootstrap interval that resamples whole seeds (10,000 resamples, generator seed 2026).
  The trend check: the four pooled bin means in order, plus the street-minus-far difference
  with its cluster bootstrap interval.
- **H3:** the same table for rule-on minus control, descriptive only.
- Also reported: lost steps, detour and late trips per arm; share of agents at burden 1.

## Decision rule

- **H1** supported if both 95% intervals of the paired difference lie above 0; not
  supported if both lie below 0; null otherwise.
- **H2** supported if all three hold: (a) the street bin's bootstrap interval lies above 0;
  (b) the street-minus-far bootstrap interval lies above 0; (c) the bin means do not rise
  from one bin to the next (street >= near >= mid >= far, over the bins that pass the
  10-pair rule).
  **Null** if no bin's bootstrap interval excludes 0, or if H2 is untestable.
  **Not supported** otherwise (a traffic signal exists but does not fall with distance).
- A null or not-supported H2 is reported as found, with no change to the design, and brings
  decision D2 (traffic and occupancy) back to the user.

## Outputs

`scripts/traffic_experiment.py` writes `docs/stage2-traffic-results.json` (every number above,
per seed and pooled) and `docs/stage2-traffic-results.md` (tables and the verdict for each
hypothesis under this rule). Its `--smoke` mode (fewer seeds and ticks, for testing the code
only) writes to the git-ignored `reports/` instead and is not a result.

## Rule-off arm

Arm 2 is `WorldConfig(..., distance_rule=False)`: `step` charges no onset increase, so burden
changes only by recovery and traffic cost. Everything else in the configuration is identical
to arm 3.
