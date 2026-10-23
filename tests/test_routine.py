import pytest

from sandbox.domain.citymap import PlaceKind, generate_map
from sandbox.domain.population import AgentSpec, sample_population
from sandbox.domain.routine import (
    NEAREST_SHOPS,
    WORK_RADIUS,
    Phase,
    assign_destinations,
    destination_for,
    distance_to,
    phase_of,
    road_distances,
    shop_for,
)
from sandbox.tables import load_respondents

CITY = generate_map(1)
RESPONDENTS = load_respondents()


def population(seed, n=40):
    return sample_population(RESPONDENTS, n, seed, gate=None)


def home_field(destinations):
    return road_distances(CITY, CITY.places[destinations.home].entrances)


@pytest.mark.parametrize(
    "tick, phase",
    [
        (0, Phase.MORNING),
        (1, Phase.MIDDAY),
        (2, Phase.EVENING),
        (3, Phase.NIGHT),
        (9, Phase.MIDDAY),
    ],
)
@pytest.mark.expected("phase")
def test_phase_follows_tick_of_day(tick, phase):
    """The tick within the day sets the phase: morning, midday, evening, night."""
    assert phase_of(tick) == phase


def test_homes_are_in_own_zone_and_not_shared():
    """Every home is a HOME place in the agent's own zone, and no two agents share one while
    the zone has unused homes."""
    specs = population(1)
    dests = assign_destinations(CITY, specs, 1)
    for spec, d in zip(specs, dests, strict=True):
        home = CITY.places[d.home]
        assert home.kind == PlaceKind.HOME and home.zone == spec.zone
    assert len({d.home for d in dests}) == len(dests)


def test_zone_out_of_homes_reuses_them():
    """A zone with more agents than homes reuses homes instead of failing."""
    homes = len(CITY.places_of(PlaceKind.HOME, 0))
    specs = [AgentSpec(i, f"R{i}", "0" * 12, 0) for i in range(homes + 5)]
    dests = assign_destinations(CITY, specs, 3)
    assert len({d.home for d in dests}) == homes


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_workplace_within_road_radius(seed):
    """Each workplace is a WORK place within 36 road tiles of home."""
    for d in assign_destinations(CITY, population(seed), seed):
        work = CITY.places[d.work]
        assert work.kind == PlaceKind.WORK
        assert 0 <= distance_to(home_field(d), work) <= WORK_RADIUS


def test_workplaces_lean_to_inner_city():
    """Over 20 seeds, inner-city workplaces are clearly more common than outer-suburb ones
    (weights 3 : 1.5 : 1; the planned share is about 71% inner)."""
    zones = [
        CITY.places[d.work].zone
        for seed in range(1, 21)
        for d in assign_destinations(CITY, population(seed), seed)
    ]
    inner, outer = zones.count(0) / len(zones), zones.count(2) / len(zones)
    assert inner > 0.6 and outer < 0.15


def test_shops_are_three_nearest_by_road():
    """Shops are the three SHOP places nearest home by road distance, ties to the lower id."""
    for d in assign_destinations(CITY, population(2), 2):
        field = home_field(d)
        ranked = sorted((distance_to(field, s), s.place_id) for s in CITY.places_of(PlaceKind.SHOP))
        assert d.shops == tuple(pid for _, pid in ranked[:NEAREST_SHOPS])


def test_assignment_is_deterministic():
    """The same seed gives the same destinations; another seed gives different ones."""
    specs = population(4)
    assert assign_destinations(CITY, specs, 4) == assign_destinations(CITY, specs, 4)
    assert assign_destinations(CITY, specs, 4) != assign_destinations(CITY, specs, 5)


def test_daily_shop_is_fixed_within_a_day():
    """The midday and evening trips of one day agree on the shop, which is one of the
    agent's shops; over many days more than one shop is visited."""
    d = assign_destinations(CITY, population(1), 1)[0]
    days = [shop_for(d, 0, 7, 4 * day + 1) for day in range(30)]
    assert all(shop in d.shops for shop in days)
    assert len(set(days)) > 1
    for day in range(30):
        assert shop_for(d, 0, 7, 4 * day + 1) == shop_for(d, 0, 7, 4 * day + 2)


def test_destination_per_phase():
    """Morning goes to work, midday to the day's shop, evening home, night nowhere."""
    d = assign_destinations(CITY, population(1), 1)[0]
    assert destination_for(d, 0, 7, 4) == d.work
    assert destination_for(d, 0, 7, 5) == shop_for(d, 0, 7, 5)
    assert destination_for(d, 0, 7, 6) == d.home
    assert destination_for(d, 0, 7, 7) is None
