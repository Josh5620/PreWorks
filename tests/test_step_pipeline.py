"""The Stage 3 tick split: perceive, then resolve, with decisions in between.

The decisive property is equivalence: in decision mode "pipeline", charging each onset and
change with the distance rule's own value through `burden.clamp_level` and `burden.charge`
reproduces the Stage 2 run bit for bit. The model-vs-baseline comparison rests on it.
"""

from dataclasses import replace

import pytest

from sandbox.core.apply import observe
from sandbox.core.mind import MindState
from sandbox.core.state import WorldConfig, initial_state
from sandbox.core.step import Decided, perceive, resolve, step
from sandbox.domain import burden
from sandbox.domain.citymap import generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.domain.persona import Persona
from sandbox.domain.population import sample_population
from sandbox.domain.routine import assign_destinations
from sandbox.tables import SYNTHETIC_PATH, load_respondents

CITY = generate_map(1)
SEED = 3
SPECS = tuple(sample_population(load_respondents(SYNTHETIC_PATH), 40, SEED))
DESTS = tuple(assign_destinations(CITY, SPECS, SEED))


def in_middle_third(place) -> bool:
    x, y = CITY.xy(place.building)
    return CITY.width / 3 <= x < 2 * CITY.width / 3 and CITY.height / 3 <= y < 2 * CITY.height / 3


def scenario() -> tuple[Disruption, ...]:
    """A roadblock, then a construction site (the first workplace in the middle third of the
    map) and a road closure that change leaders."""
    centre = CITY.tile(20, 15)
    work = next(p for p in CITY.places if p.kind.value == "work" and in_middle_third(p))
    road = sorted(CITY.roads)
    return (
        Disruption(0, DisruptionType.ROADBLOCK, 0.8, 4, 20, (centre,)),
        Disruption(1, DisruptionType.CONSTRUCTION, 0.6, 12, 20, (), work.place_id),
        Disruption(2, DisruptionType.ROAD_CLOSURE, 0.9, 20, 8, (road[len(road) // 3],)),
    )


def config(mode: str) -> WorldConfig:
    return WorldConfig(CITY, SPECS, DESTS, scenario(), seed=SEED, n_ticks=36, decision_mode=mode)


def rule_decisions(cfg: WorldConfig, state, perceived) -> Decided:
    """What the rule-based provider's answers do: each onset and change charged with the
    distance rule's own value, clamped and charged as a model's answer would be."""
    delta, charged = {}, {}
    for i, a in enumerate(state.agents):
        lead = perceived.leads[i]
        if lead is None or lead.kind == "ended":
            continue
        s = lead.stimulus
        level = burden.clamp_level(
            cfg.personas[i],
            lead.rule_level,
            s.severity,
            burden.distance_band(s.distance, s.severity),
        )
        d, c = burden.charge(perceived.charges[i].charged, level)
        delta[a.agent_id], charged[a.agent_id] = d, c
    return Decided(delta=delta, charged=charged)


def test_pipeline_with_rule_decisions_matches_the_distance_rule():
    """Every tick, the world fingerprint and the agent rows of a pipeline run charged with
    the rule's values equal the Stage 2 distance-rule run's; expected: identical."""
    rule_cfg, pipe_cfg = config("none"), config("pipeline")
    a = b = initial_state(rule_cfg)
    stimuli_seen = 0
    for _ in range(rule_cfg.n_ticks):
        a, out_a = step(rule_cfg, a)
        perceived = perceive(pipe_cfg, b)
        b, out_b = resolve(pipe_cfg, b, perceived, rule_decisions(pipe_cfg, b, perceived))
        assert b.fingerprint() == a.fingerprint()
        assert [r.burden for r in out_b.agents] == [r.burden for r in out_a.agents]
        assert [(s.kind, s.delta_raw, s.delta_applied) for s in out_b.stimuli] == [
            (s.kind, s.delta_raw, s.delta_applied) for s in out_a.stimuli
        ]
        stimuli_seen += len(out_a.stimuli)
    assert stimuli_seen > 40  # the scenario exercises onset, change and ended


def test_pipeline_without_decisions_charges_nothing():
    """In pipeline mode with no decisions, stimuli are still found (with their records) but
    no disruption burden is added; expected: d_distance and d_decision all 0."""
    cfg = config("pipeline")
    state = initial_state(cfg)
    kinds = set()
    for _ in range(cfg.n_ticks):
        state, out = step(cfg, state)
        assert all(r.d_distance == 0.0 and r.d_decision == 0.0 for r in out.agents)
        kinds |= {s.kind for s in out.stimuli}
    assert kinds == {"onset", "change", "ended"}


def test_leads_carry_the_rule_counterfactual():
    """Pipeline leads hold the distance rule's clamped and raw values for onsets and
    changes, and zeros for ended; expected: rule_level == onset_increase."""
    cfg = config("pipeline")
    state = initial_state(cfg)
    checked = 0
    for _ in range(cfg.n_ticks):
        perceived = perceive(cfg, state)
        for i, lead in enumerate(perceived.leads):
            if lead is None:
                continue
            s = lead.stimulus
            if lead.kind == "ended":
                assert (lead.rule_level, lead.raw_increase) == (0.0, 0.0)
            else:
                persona = cfg.personas[i]
                assert lead.rule_level == burden.onset_increase(persona, s.severity, s.distance)
                assert lead.raw_increase == burden.raw_increase(persona, s.severity, s.distance)
                checked += 1
        state, _ = resolve(cfg, state, perceived)
    assert checked > 0


def test_decided_targets_override_the_routine_trip():
    """A decided target replaces the routine's destination for this tick's trip;
    expected: the agent ends the morning tick at the chosen place, not at work."""
    cfg = config("pipeline")
    state = initial_state(cfg)
    agent = state.agents[0]
    shop = cfg.destinations[0].shops[0]
    perceived = perceive(cfg, state)
    new_state, out = resolve(cfg, state, perceived, Decided(targets={agent.agent_id: shop}))
    assert new_state.agents[0].place_id == shop
    assert out.agents[0].travelled


def test_resolve_refuses_a_perception_from_another_tick():
    """resolve() checks the perception belongs to the state's tick; expected: ValueError."""
    cfg = config("pipeline")
    state = initial_state(cfg)
    perceived = perceive(cfg, state)
    later, _ = resolve(cfg, state, perceived)
    with pytest.raises(ValueError):
        resolve(cfg, later, perceived)


def test_decision_mode_must_be_known():
    """WorldConfig accepts decision modes "none" and "pipeline" only; expected: ValueError."""
    with pytest.raises(ValueError):
        WorldConfig(CITY, SPECS, DESTS, decision_mode="model")


def persona(opt, chg, pat, tru):
    return Persona(
        age=1, hhd=1, emp=0, zone=0, yrs=2, ten=0, med=1, opt=opt, chg=chg, eng=2, pat=pat, tru=tru
    )


SEVERITIES = (0.1, 0.3, 0.6, 0.7, 0.71, 0.8, 0.93, 1.0)


@pytest.mark.parametrize("severity", SEVERITIES)
def test_clamp_level_leaves_the_rule_unchanged(severity):
    """clamp_level applied to onset_increase's own value returns it bit for bit, for every
    trait combination and distance; expected: no mismatch."""
    for opt in range(5):
        for chg in range(5):
            for pat in range(5):
                for tru in range(5):
                    p = persona(opt, chg, pat, tru)
                    for distance in range(31):
                        dband = burden.distance_band(distance, severity)
                        if dband is None:
                            continue
                        value = burden.onset_increase(p, severity, distance)
                        assert burden.clamp_level(p, value, severity, dband) == value


CALM = persona(4, 4, 4, 2)  # R = 0
REACTIVE = persona(0, 0, 0, 2)  # R = 1
MIDDLE = persona(2, 2, 2, 2)  # R = 0.5


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "who, level, severity, dband, expected",
    [
        ("calm", 0.9, 0.8, 0, 0.25),
        ("calm", 0.9, 0.8, 2, 0.25 * 0.64),
        ("calm", 0.1, 0.8, 0, 0.1),
        ("reactive", 0.1, 0.8, 0, 0.65),
        ("reactive", 0.1, 0.8, 1, 0.65 * 0.83),
        ("reactive", 0.1, 0.6, 0, 0.1),
        ("reactive", 1.0, 0.8, 2, 0.9 * 0.64),
        ("middle", 1.0, 0.8, 0, 0.9),
        ("middle", 1.0, 0.8, 1, 0.9 * 0.83),
        ("middle", -0.4, 0.8, 0, 0.0),
        ("middle", 0.5, 0.8, 2, 0.5),
    ],
)
def test_clamp_level_bounds_scale_with_distance(who, level, severity, dband, expected):
    """Calm at most 0.25 x DECAY; reactive on severity > 0.7 at least 0.65 x DECAY; everyone
    at most 0.9 x DECAY and at least 0; expected: the listed level."""
    p = {"calm": CALM, "reactive": REACTIVE, "middle": MIDDLE}[who]
    assert burden.clamp_level(p, level, severity, dband) == expected


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "level, dband, expected",
    [
        (0.9, 0, 0.9),
        (0.95, 0, 0.9),
        (0.95, 1, 0.9 * 0.83),
        (0.95, 2, 0.9 * 0.64),
        (0.3, 2, 0.3),
        (-0.2, 0, 0.0),
        (1.4, 1, 0.9 * 0.83),
    ],
)
def test_cap_level_keeps_only_the_distance_cap(level, dband, expected):
    """U8: the model's level is held to [0, 1] and at most 0.9 x DECAY, with no calm or
    reactive bound; expected: the listed level."""
    assert burden.cap_level(level, dband) == expected


@pytest.mark.parametrize("severity", SEVERITIES)
def test_cap_level_leaves_the_rule_unchanged(severity):
    """cap_level applied to onset_increase's own value returns it bit for bit, so the rule
    through the pipeline still equals the Stage 2 rule; expected: no mismatch."""
    for opt in range(5):
        for chg in range(5):
            for pat in range(5):
                for tru in range(5):
                    p = persona(opt, chg, pat, tru)
                    for distance in range(31):
                        dband = burden.distance_band(distance, severity)
                        if dband is None:
                            continue
                        value = burden.onset_increase(p, severity, distance)
                        assert burden.cap_level(value, dband) == value


def test_a_reacted_to_disruption_that_ends_behind_another_leader_still_ends():
    """The roadblock (0) ends at tick 24 while disruptions 1 and 2 are still on, so for many
    agents it is not the leader when it ends. Every agent that reacted to it still gets its
    end-of-disruption reflection; expected: all agents flagged, nothing left as reacted-to."""
    cfg = config("pipeline")
    state = initial_state(cfg)
    while state.tick < 24:
        state, _ = resolve(cfg, state, perceive(cfg, state), Decided())
    mind = MindState.empty([a.agent_id for a in state.agents])
    for a in state.agents:
        mind.agent(a.agent_id).charged.add(0)
    seen = observe(cfg, state, perceive(cfg, state), mind)
    assert seen.ended_charged == {a.agent_id for a in state.agents}
    assert not any(mind.agent(a.agent_id).charged for a in state.agents)


def test_pipeline_burden_holds_while_reached():
    """Pipeline mode with the hold: an agent whose stimulus still leads recovers no lower than
    what the disruption charged it, and one with none recovers as usual; expected: both seen
    at least once."""
    cfg = replace(config("pipeline"), tuning=replace(burden.LEGACY_TUNING, hold_while_reached=True))
    state, held, free = initial_state(cfg), 0, 0
    for _ in range(cfg.n_ticks):
        p = perceive(cfg, state)
        for i, a in enumerate(state.agents):
            if a.burden == 0:
                continue
            if p.current[i] is not None:
                fell = burden.recover(a.burden, cfg.personas[i].tru)
                assert p.recovered[i] == max(fell, min(a.burden, a.charged))
                held += p.recovered[i] > fell
            else:
                assert p.recovered[i] == burden.recover(a.burden, cfg.personas[i].tru)
                free += 1
        state, _ = resolve(cfg, state, p, rule_decisions(cfg, state, p))
    assert held > 0 and free > 0
