import pytest

from sandbox.domain.burden import (
    DECAY,
    LEGACY_TUNING,
    NEAR_REACH,
    RECOVERY_FACTOR,
    WIDE_REACH,
    Band,
    Reach,
    Stimulus,
    Tuning,
    add,
    band,
    burden_index,
    charge,
    delay_increase,
    distance_band,
    half_life,
    leader,
    onset_increase,
    reactivity,
    recover,
    stimulus_radius,
    traffic_cost,
)
from sandbox.domain.persona import Persona


def persona(opt=2, chg=2, pat=2, tru=2):
    return Persona(
        age=1, hhd=1, emp=0, zone=0, yrs=2, ten=0, med=1, opt=opt, chg=chg, eng=2, pat=pat, tru=tru
    )


CALM = persona(opt=1, chg=2, pat=4, tru=0)  # R = 0.35, the calm edge
REACTIVE = persona(opt=0, chg=0, pat=0, tru=4)  # R = 1.0
REACTIVE_EDGE = persona(opt=1, chg=1, pat=2, tru=4)  # R = 0.65, the reactive edge


@pytest.mark.expected("r", "expected_band")
@pytest.mark.parametrize(
    "opt, chg, pat, r, expected_band",
    [
        (0, 0, 0, 1.0, Band.REACTIVE),
        (4, 4, 4, 0.0, Band.CALM),
        (2, 2, 2, 0.5, Band.MIDDLE),
        (1, 2, 4, 0.35, Band.CALM),
        (1, 1, 2, 0.65, Band.REACTIVE),
        (0, 2, 4, 0.4, Band.MIDDLE),
        (0, 2, 2, 0.6, Band.MIDDLE),
    ],
)
def test_reactivity_and_band_of_known_personas(opt, chg, pat, r, expected_band):
    """R = 1 - (OPT + 2*CHG + 2*PAT)/20 equals the literal value exactly, and the persona
    falls in the expected band, including the edges R = 0.35 (calm) and 0.65 (reactive)."""
    value = reactivity(persona(opt=opt, chg=chg, pat=pat))
    assert value == r
    assert band(value) == expected_band


@pytest.mark.expected("expected_band")
@pytest.mark.parametrize(
    "r, expected_band",
    [
        (0.0, Band.CALM),
        (0.35, Band.CALM),
        (0.3500001, Band.MIDDLE),
        (0.6499999, Band.MIDDLE),
        (0.65, Band.REACTIVE),
        (1.0, Band.REACTIVE),
    ],
)
def test_band_edges_are_inclusive(r, expected_band):
    """Calm is R <= 0.35 and reactive is R >= 0.65; anything strictly between is middle."""
    assert band(r) == expected_band


@pytest.mark.parametrize("tru", range(5))
def test_recovery_factor_literals_match_formula(tru):
    """Each literal recovery factor equals 0.5 ** (1 / (12 - TRU)) within 1e-12."""
    assert RECOVERY_FACTOR[tru] == pytest.approx(0.5 ** (1 / (12 - tru)), abs=1e-12)


@pytest.mark.expected("h")
@pytest.mark.parametrize("tru, h", [(0, 12), (1, 11), (2, 10), (3, 9), (4, 8)])
def test_burden_halves_after_one_half_life(tru, h):
    """Half-life is 12 - TRU ticks; after that many recoveries a burden of 0.8 is 0.4."""
    assert half_life(tru) == h
    value = 0.8
    for _ in range(h):
        value = recover(value, tru)
    assert value == pytest.approx(0.4, abs=1e-9)


@pytest.mark.expected("radius")
@pytest.mark.parametrize("severity, radius", [(0.0, 12), (0.5, 16), (1.0, 20)])
def test_stimulus_radius(severity, radius):
    """The stimulus radius is 12 + round(8 x severity)."""
    assert stimulus_radius(severity) == radius


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "severity, distance, expected",
    [
        (0.0, 0, 0), (0.0, 4, 0), (0.0, 5, 1), (0.0, 10, 1),
        (0.0, 11, 2), (0.0, 12, 2), (0.0, 13, None),
        (0.5, 4, 0), (0.5, 5, 1), (0.5, 11, 2), (0.5, 16, 2), (0.5, 17, None),
        (1.0, 0, 0), (1.0, 10, 1), (1.0, 20, 2), (1.0, 21, None),
    ],
)  # fmt: skip
def test_distance_band(severity, distance, expected):
    """Band 0 up to 4 tiles, band 1 at 5-10, band 2 from 11 to the radius, None beyond."""
    assert distance_band(distance, severity) == expected


@pytest.mark.expected("radius")
@pytest.mark.parametrize("severity, radius", [(0.0, 4), (0.5, 6), (0.8, 7), (1.0, 8)])
def test_near_stimulus_radius(severity, radius):
    """New runs' radius is 4 + round(4 x severity): 7 tiles at severity 0.8."""
    assert stimulus_radius(severity, NEAR_REACH) == radius


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "severity, distance, expected",
    [
        (0.0, 0, 0), (0.0, 2, 0), (0.0, 3, 1), (0.0, 4, 1), (0.0, 5, None),
        (0.8, 2, 0), (0.8, 3, 1), (0.8, 4, 1), (0.8, 5, 2), (0.8, 7, 2), (0.8, 8, None),
        (1.0, 8, 2), (1.0, 9, None),
    ],
)  # fmt: skip
def test_near_distance_band(severity, distance, expected):
    """Near reach: band 0 at 0-2 tiles, band 1 at 3-4, band 2 from 5 to the radius, None
    beyond; the onset increase uses the same bands and DECAY."""
    assert distance_band(distance, severity, NEAR_REACH) == expected
    value = onset_increase(CALM, severity, distance, NEAR_REACH)
    assert value == (
        0.0 if expected is None else onset_increase(CALM, severity, 0) * DECAY[expected]
    )


def test_wide_reach_is_the_default():
    """Without a reach the functions keep the wide reach every stored run used."""
    assert WIDE_REACH == Reach(12, 8, 4, 10)
    assert stimulus_radius(0.8) == stimulus_radius(0.8, WIDE_REACH) == 18


def test_negative_distance_rejected():
    """A negative distance is an error, not band 0."""
    with pytest.raises(ValueError):
        distance_band(-1, 0.5)


@pytest.mark.expected("expected")
@pytest.mark.parametrize("distance, expected", [(0, 0.25), (4, 0.25), (7, 0.2075), (15, 0.16)])
def test_calm_agent_clamped_then_decayed(distance, expected):
    """A calm agent on the most severe event (raw 0.612) is clamped to 0.25 on the street,
    then scaled by distance: 0.25 x 0.83 a few streets away, 0.25 x 0.64 further out."""
    assert onset_increase(CALM, 1.0, distance) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("severity", [0.1, 0.5, 0.71, 0.9, 1.0])
@pytest.mark.parametrize("tru", range(5))
def test_calm_agent_never_exceeds_cap(severity, tru):
    """No calm agent's increase exceeds 0.25 at any severity, trust or distance, and it
    never grows with distance."""
    agent = persona(opt=4, chg=4, pat=4, tru=tru)
    values = [onset_increase(agent, severity, d) for d in range(0, 21)]
    assert max(values) <= 0.25
    assert values == sorted(values, reverse=True)


@pytest.mark.parametrize("agent", [REACTIVE, REACTIVE_EDGE], ids=["R=1.0", "R=0.65"])
def test_reactive_floor_on_severe_event_then_decayed(agent):
    """A reactive agent on severity 0.9 gets at least 0.65 on the street, and exactly that
    floor times DECAY further away when the raw value is below it."""
    assert onset_increase(agent, 0.9, 0) >= 0.65
    assert onset_increase(agent, 0.9, 0) == pytest.approx(0.65, abs=1e-12)
    assert onset_increase(agent, 0.9, 8) == pytest.approx(0.65 * DECAY[1], abs=1e-12)
    assert onset_increase(agent, 0.9, 19) == pytest.approx(0.65 * DECAY[2], abs=1e-12)


@pytest.mark.parametrize("severity", [0.5, 0.7])
def test_reactive_has_no_floor_at_or_below_threshold(severity):
    """At severity 0.7 or less a reactive agent gets the raw value, with no 0.65 floor."""
    raw = 0.6 * severity * 0.8 * 1.15  # TRU 4, R 0.65
    assert onset_increase(REACTIVE_EDGE, severity, 0) == pytest.approx(raw, abs=1e-12)
    assert onset_increase(REACTIVE_EDGE, severity, 0) < 0.65


def test_middle_agent_gets_raw_value():
    """A middle agent gets the raw formula with no band clamp: 0.6 x 0.5 x 1.0 x 1.0."""
    assert onset_increase(persona(tru=2), 0.5, 0) == pytest.approx(0.3, abs=1e-12)


def test_cap_applies_before_decay():
    """The 0.9 cap applies on the street (raw 1.08), and the decay scales the capped value."""
    agent = persona(opt=0, chg=0, pat=0, tru=0)
    assert onset_increase(agent, 1.0, 0) == pytest.approx(0.9, abs=1e-12)
    assert onset_increase(agent, 1.0, 11) == pytest.approx(0.9 * 0.64, abs=1e-12)


@pytest.mark.parametrize("severity, distance", [(0.0, 13), (0.5, 17), (1.0, 21), (1.0, 60)])
def test_out_of_radius_gives_zero(severity, distance):
    """Beyond the stimulus radius the onset increase is 0."""
    assert onset_increase(REACTIVE, severity, distance) == 0.0


def test_leader_is_most_severe_then_nearer_then_lower_id():
    """The leader is the most severe stimulus; ties go to the nearer, then the lower id."""
    a = Stimulus(3, 0.6, 8)
    b = Stimulus(2, 0.8, 15)
    c = Stimulus(1, 0.8, 9)
    d = Stimulus(0, 0.8, 9)
    assert leader([a, b]) == b
    assert leader([a, b, c]) == c
    assert leader([a, b, c, d]) == d
    assert leader([]) is None


def test_charge_sequence_with_reset():
    """The first leader is charged in full; a stronger new leader adds only the excess; a
    weaker one adds nothing and leaves the record; once the caller resets the record to 0
    (nothing reaches the agent), the next disruption is charged in full again."""
    delta, charged = charge(0.0, 0.4)
    assert (delta, charged) == (0.4, 0.4)
    delta, charged = charge(charged, 0.6)
    assert delta == pytest.approx(0.2) and charged == 0.6
    delta, charged = charge(charged, 0.3)
    assert (delta, charged) == (0.0, 0.6)
    charged = 0.0
    delta, charged = charge(charged, 0.3)
    assert (delta, charged) == (0.3, 0.3)


@pytest.mark.expected("cap_at")
@pytest.mark.parametrize("pat, cap_at", [(0, 14), (4, 40)])
def test_traffic_cost_reaches_cap(pat, cap_at):
    """The 0.10 cap is first reached at 14 lost steps for PAT 0 and 40 for PAT 4."""
    assert traffic_cost(cap_at - 1, pat) < 0.10
    assert traffic_cost(cap_at, pat) == pytest.approx(0.10, abs=1e-15)
    assert traffic_cost(cap_at + 5, pat) == 0.10


@pytest.mark.expected("delta")
@pytest.mark.parametrize(
    "upset, current, delta",
    [(0.6, 0.2, 0.4), (0.3, 0.5, 0.0), (1.0, 0.0, 0.9), (1.7, 0.95, 0.0), (-0.2, 0.0, 0.0)],
)
def test_delay_reply_raises_burden_to_its_level(upset, current, delta):
    """A reply about a hold-up raises burden to its upset, held to [0, 0.9], and never
    lowers it."""
    assert delay_increase(upset, current) == pytest.approx(delta, abs=1e-15)


@pytest.mark.expected("cost")
@pytest.mark.parametrize("lost, pat, cost", [(0, 0, 0.0), (1, 0, 0.0075), (2, 2, 0.01)])
def test_traffic_cost_values(lost, pat, cost):
    """Cost is 0.005 x lost x (1.5 - 0.25 x PAT) below the cap."""
    assert traffic_cost(lost, pat) == pytest.approx(cost, abs=1e-15)


@pytest.mark.expected("result")
@pytest.mark.parametrize(
    "burden, delta, result", [(0.2, 0.3, 0.5), (0.9, 0.5, 1.0), (1.0, 0.1, 1.0), (0.0, 0.0, 0.0)]
)
def test_add_clamps_to_one(burden, delta, result):
    """add() sums and clamps to [0, 1]."""
    assert add(burden, delta) == pytest.approx(result, abs=1e-15)


def test_add_rejects_negative_delta():
    """Burden never falls through add(); only recover() lowers it."""
    with pytest.raises(ValueError):
        add(0.5, -0.1)


def test_burden_index_is_100_times_mean():
    """Index = 100 x mean burden: 0.2, 0.4, 0.6 gives 40; all zero gives 0; all one 100."""
    assert burden_index([0.2, 0.4, 0.6]) == pytest.approx(40.0, abs=1e-12)
    assert burden_index([0.0, 0.0]) == 0.0
    assert burden_index([1.0, 1.0, 1.0]) == 100.0


def test_burden_index_is_order_independent():
    """The exactly rounded sum gives the same index in any order."""
    values = [0.1, 1e-17, 0.7, 0.3333333333333333, 0.9, 1e-16]
    assert burden_index(values) == burden_index(list(reversed(values)))


def test_burden_index_needs_agents():
    """An empty population has no index."""
    with pytest.raises(ValueError):
        burden_index([])


def test_legacy_tuning_changes_nothing():
    """The legacy tuning is every rule as it was before 2026-12-01; expected: no hold, the
    hold-ups never adding up, replies raising burden only to their level."""
    assert LEGACY_TUNING == Tuning(False, 0.0, False)
