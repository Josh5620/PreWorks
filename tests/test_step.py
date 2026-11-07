import json

import pytest

from sandbox.core.effects import anchor_distance
from sandbox.core.state import WorldConfig, WorldState, initial_state
from sandbox.core.step import step
from sandbox.domain import burden
from sandbox.domain.citymap import generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType, validate_placement
from sandbox.domain.population import AgentSpec, sample_population
from sandbox.domain.routine import Phase, assign_destinations, phase_of
from sandbox.domain.synthetic import synthetic_respondents

CITY = generate_map(1)
SEED = 1
SPECS = tuple(sample_population(synthetic_respondents(0), 40, SEED, gate=None))
DESTS = tuple(assign_destinations(CITY, SPECS, SEED))
CENTRE_BLOCK = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 2, 6, (CITY.tile(20, 15),))
# 12 ticks, 40 synthetic agents, roadblock at (20, 15) from tick 2 to 7, severity 0.8.
COMMITTED_FINGERPRINT = "1458dd1b4bd190925ef2dfae248262a975474274b528bec4c0ea445898baef72"


def config(disruptions=(), n_ticks=12, specs=SPECS, dests=DESTS):
    for d in disruptions:
        validate_placement(CITY, d)
    return WorldConfig(CITY, specs, dests, tuple(disruptions), seed=SEED, n_ticks=n_ticks)


def run(cfg, state=None, ticks=None):
    state = state or initial_state(cfg)
    outputs = []
    for _ in range(cfg.n_ticks - state.tick if ticks is None else ticks):
        state, out = step(cfg, state)
        outputs.append(out)
    return state, outputs


def test_committed_fingerprint():
    """A 12-tick run on generate_map(1) with 40 synthetic agents and one roadblock is
    deterministic and ends at the committed fingerprint."""
    cfg = config([CENTRE_BLOCK])
    first, out_a = run(cfg)
    second, out_b = run(config([CENTRE_BLOCK]))
    assert first == second and out_a == out_b
    assert first.fingerprint() == COMMITTED_FINGERPRINT


def test_night_has_no_movement():
    """On a night tick nobody moves: no positions, no trip stats, every place unchanged."""
    cfg = config()
    state, _ = run(cfg, ticks=3)
    assert phase_of(state.tick) == Phase.NIGHT
    after, out = step(cfg, state)
    assert out.positions is None
    assert [a.place_id for a in after.agents] == [a.place_id for a in state.agents]
    assert all(r.lost == r.waits == r.d_traffic == 0 for r in out.agents)


def traffic_config(n_traffic, disruptions=(), n_ticks=12):
    everyone = assign_destinations(CITY, SPECS, SEED, n_traffic)
    dests, traffic = tuple(everyone[: len(SPECS)]), tuple(everyone[len(SPECS) :])
    return WorldConfig(
        CITY, SPECS, dests, tuple(disruptions), seed=SEED, n_ticks=n_ticks, traffic=traffic
    )


def test_traffic_only_agents_take_road_space_but_have_no_mood():
    """60 traffic-only agents travel with the 40 residents (listed after them at every step)
    and slow them down, but get no agent row and no part of the index; the residents keep
    their own destinations."""
    _, alone = run(config())
    _, busy = run(traffic_config(60))
    day = next(o for o in busy if o.positions is not None)
    assert all(len(row) == len(SPECS) + 60 for row in day.positions)
    assert any(p >= 0 for row in day.positions for p in row[len(SPECS) :])
    assert all(len(o.agents) == len(SPECS) for o in busy)
    assert all(o.index == burden.burden_index([r.burden for r in o.agents]) for o in busy)
    lost = sum(r.lost for o in busy for r in o.agents)
    assert lost > sum(r.lost for o in alone for r in o.agents)
    assert assign_destinations(CITY, SPECS, SEED, 60)[: len(SPECS)] == list(DESTS)


def test_traffic_only_places_survive_a_checkpoint():
    """The traffic-only agents' places round-trip through the canonical state, and a state
    without them keeps its earlier form (no `traffic` key)."""
    state, _ = run(traffic_config(5), ticks=2)
    assert len(state.traffic) == 5
    assert WorldState.from_json(state.to_json()) == state
    assert "traffic" not in initial_state(config()).to_canonical()


def test_day_tick_lists_every_agent_every_step():
    """A day tick records 60 steps of positions for all agents, in id order."""
    _, outputs = run(config(), ticks=1)
    assert len(outputs[0].positions) == 60
    assert all(len(row) == len(SPECS) for row in outputs[0].positions)


@pytest.mark.expected("half_life")
@pytest.mark.parametrize(("tru", "half_life"), [(0, 12), (4, 8)])
def test_recovery_halves_burden_after_half_life(tru, half_life):
    """With nothing else happening (one agent, no disruption), burden halves in 12 - TRU
    ticks, day ticks included."""
    spec = AgentSpec(0, "S01", f"00000002222{tru}")
    dests = tuple(assign_destinations(CITY, [spec], SEED))
    cfg = config(n_ticks=half_life, specs=(spec,), dests=dests)
    state, outputs = run(cfg, initial_state(cfg, [0.5]))
    assert all(r.d_traffic == 0 and r.d_distance == 0 for o in outputs for r in o.agents)
    assert state.agents[0].burden == pytest.approx(0.25, rel=1e-12)


def test_no_disruption_index_is_low():
    """Without disruptions only traffic adds burden, and the index stays below 1."""
    _, outputs = run(config())
    assert all(o.stimuli == () for o in outputs)
    assert max(o.index for o in outputs) < 1.0


def test_roadblock_raises_burden_near_more_than_far():
    """A roadblock raises burden (against the same run without it) more for agents near it
    than for agents beyond its stimulus radius."""
    block = Disruption(0, DisruptionType.ROADBLOCK, 0.2, 0, 12, (CITY.tile(10, 5),))
    radius = burden.stimulus_radius(block.severity)
    control, _ = run(config())
    disrupted, outputs = run(config([block]))
    distances = [anchor_distance(CITY, config().anchors(i), block) for i in range(len(SPECS))]
    rise = [d.burden - c.burden for d, c in zip(disrupted.agents, control.agents, strict=True)]
    near = [r for r, d in zip(rise, distances, strict=True) if d <= burden.NEARBY_MAX_DISTANCE]
    far = [r for r, d in zip(rise, distances, strict=True) if d > radius]
    assert near and far
    assert sum(near) / len(near) > sum(far) / len(far) + 0.03
    assert outputs[-1].index > 1.0


def test_resume_from_canonical_state_equals_uninterrupted():
    """Stopping after 6 ticks, round-tripping the state through canonical JSON and running
    on gives the same states and outputs as running straight through."""
    cfg = config([CENTRE_BLOCK])
    straight, out_straight = run(cfg)
    middle, out_first = run(cfg, ticks=6)
    resumed = WorldState.from_canonical(json.loads(json.dumps(middle.to_canonical())))
    end, out_rest = run(cfg, resumed)
    assert end == straight
    assert out_first + out_rest == out_straight
    assert end.fingerprint() == straight.fingerprint()


def test_step_refuses_a_finished_run():
    """Stepping past n_ticks is an error, not a silent extra tick."""
    cfg = config(n_ticks=1)
    state, _ = run(cfg)
    with pytest.raises(ValueError):
        step(cfg, state)


def test_distance_rule_off_leaves_traffic_only():
    """With the distance rule off, a roadblock adds no distance burden and no stimuli; the
    trips are the same as with it on, and burden comes only from traffic."""
    on = WorldConfig(CITY, SPECS, DESTS, (CENTRE_BLOCK,), seed=SEED, n_ticks=12)
    off = WorldConfig(
        CITY, SPECS, DESTS, (CENTRE_BLOCK,), seed=SEED, n_ticks=12, distance_rule=False
    )
    _, out_on = run(on)
    _, out_off = run(off)
    assert all(not out.stimuli for out in out_off)
    assert all(row.d_distance == 0 for out in out_off for row in out.agents)
    assert [out.positions for out in out_on] == [out.positions for out in out_off]
    assert [row.d_traffic for out in out_on for row in out.agents] == [
        row.d_traffic for out in out_off for row in out.agents
    ]
