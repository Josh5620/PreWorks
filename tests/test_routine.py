import pytest

from sandbox.domain.citymap import PlaceKind, generate_map
from sandbox.domain.population import AgentSpec, sample_population
from sandbox.domain.routine import (
    NEAREST_SHOPS,
    UNREACHABLE,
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


def test_homes_are_home_places_and_not_shared():
    """40 agents for seed 1, homes drawn among every home in the town; expected: each home
    is a HOME place and no two agents share one while unused homes remain."""
    dests = assign_destinations(CITY, population(1), 1)
    assert all(CITY.places[d.home].kind == PlaceKind.HOME for d in dests)
    assert len({d.home for d in dests}) == len(dests)


def test_running_out_of_homes_reuses_them():
    """Five more agents than the town has homes; expected: no error, and every home in the
    town is taken before any is reused."""
    homes = {p.place_id for p in CITY.places_of(PlaceKind.HOME)}
    specs = [AgentSpec(i, f"R{i}", "0" * 12) for i in range(len(homes) + 5)]
    dests = assign_destinations(CITY, specs, 3)
    assert {d.home for d in dests[: len(homes)]} == homes
    assert {d.home for d in dests} == homes


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_workplace_within_road_radius(seed):
    """Each workplace is a WORK place within 36 road tiles of home."""
    for d in assign_destinations(CITY, population(seed), seed):
        work = CITY.places[d.work]
        assert work.kind == PlaceKind.WORK
        assert 0 <= distance_to(home_field(d), work) <= WORK_RADIUS


def in_middle_third(place):
    x, y = CITY.xy(place.building)
    return CITY.width / 3 <= x < 2 * CITY.width / 3 and CITY.height / 3 <= y < 2 * CITY.height / 3


def test_workplace_is_drawn_evenly_among_those_in_reach():
    """Over seeds 1-20 (800 agents), the share of workplaces drawn in the middle third of
    the map, against the share an even draw over each agent's workplaces within WORK_RADIUS
    gives (about 13%); expected: within 4 points, so the draw does not lean to the centre."""
    drawn = even = 0.0
    total = 0
    for seed in range(1, 21):
        for d in assign_destinations(CITY, population(seed), seed):
            field = home_field(d)
            near = [
                w
                for w in CITY.places_of(PlaceKind.WORK)
                if distance_to(field, w) != UNREACHABLE and distance_to(field, w) <= WORK_RADIUS
            ]
            even += sum(map(in_middle_third, near)) / len(near)
            drawn += in_middle_third(CITY.places[d.work])
            total += 1
    assert abs(drawn / total - even / total) <= 0.04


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
