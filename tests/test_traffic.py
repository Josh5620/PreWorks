import pytest

from sandbox.core.routing import Router
from sandbox.core.traffic import (
    ARRIVAL_BOUND,
    NO_HEADING,
    STEPS,
    GridlockError,
    Roads,
    Trip,
    inside,
    place_at,
    run_movement,
)
from sandbox.domain.citymap import CityMap, Place, PlaceKind, Tile, generate_map
from sandbox.domain.population import sample_population
from sandbox.domain.rng import stream
from sandbox.domain.routine import assign_destinations, destination_for
from sandbox.tables import load_respondents


def ascii_map(rows, kinds=None):
    """A map from text rows: '#' road, '.' empty, a letter a building place (WORK unless
    `kinds` says otherwise). Returns the map and each letter's place id."""
    kinds = kinds or {}
    height, width = len(rows), len(rows[0])
    chars = "".join(rows)
    tiles = tuple(
        Tile.ROAD if c == "#" else Tile.EMPTY if c == "." else Tile.BUILDING for c in chars
    )
    places, ids = [], {}
    for tile, c in enumerate(chars):
        if c in "#.":
            continue
        x, y = tile % width, tile // width
        near = [(x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)]
        entrances = sorted(
            ny * width + nx
            for nx, ny in near
            if 0 <= nx < width and 0 <= ny < height and chars[ny * width + nx] == "#"
        )
        ids[c] = len(places)
        places.append(Place(len(places), kinds.get(c, PlaceKind.WORK), tile, tuple(entrances), 0))
    return CityMap(width, height, tiles, (0,) * len(tiles), tuple(places)), ids


OPEN = Roads()


def run(city, trips, seed=1, roads=OPEN, stagger=False):
    return run_movement(city, trips, seed, 0, roads, stagger=stagger)


STREET, STREET_IDS = ascii_map(["A...C...B", "#########"])


def test_lone_agent_loses_nothing():
    """A lone agent on the real map arrives in exactly its free-flow steps and loses 0."""
    city = generate_map(1)
    homes, works = city.places_of(PlaceKind.HOME, 2), city.places_of(PlaceKind.WORK, 0)
    result = run_movement(city, [Trip(0, homes[0].place_id, works[0].place_id)], 3, 0).trips[0]
    assert result.lost == 0 and result.waits == 0 and not result.late
    assert result.arrival - result.departure + 1 == result.free_flow


def test_head_on_agents_pass():
    """Two agents meeting head-on use different slots, share a tile and both lose 0."""
    a, b = STREET_IDS["A"], STREET_IDS["B"]
    movement = run(STREET, [Trip(0, a, b), Trip(1, b, a)])
    assert [t.lost for t in movement.trips] == [0, 0]
    assert movement.positions[4] == (STREET.tile(4, 1),) * 2
    assert movement.headings[4][0] != movement.headings[4][1]


def test_lane_queue_advances_together():
    """Five agents in one lane, nose to tail, all move every step: no waits, no lost steps."""
    city, ids = ascii_map(["ABCDE.....Z", "###########"])
    trips = [Trip(i, ids[c], ids["Z"]) for i, c in enumerate("ABCDE")]
    for seed in range(5):
        movement = run(city, trips, seed)
        assert all(t.waits == 0 and t.lost == 0 for t in movement.trips)


def test_final_step_into_building_is_exempt():
    """Two agents reaching the same entrance from both sides enter the building on the same
    step; the step into the building needs no slot."""
    c = STREET_IDS["C"]
    movement = run(STREET, [Trip(0, STREET_IDS["A"], c), Trip(1, STREET_IDS["B"], c)])
    assert [t.arrival for t in movement.trips] == [5, 5]
    assert movement.positions[5] == (inside(c), inside(c))


def test_slow_tile_costs_one_extra_step():
    """Entering a slow-zone tile costs one extra step dwelling on it."""
    a, b = STREET_IDS["A"], STREET_IDS["B"]
    result = run(STREET, [Trip(0, a, b)], roads=Roads(slow=frozenset({STREET.tile(4, 1)}))).trips[0]
    assert result.slow_steps == 1 and result.lost == 1 and result.waits == 0


# P and Q both leave onto the slow tile (3, 2) heading east; P has a second entrance at
# (3, 0), Q has none. D has entrances (5, 2) and (6, 3).
EXITS, EXIT_IDS = ascii_map(["#######", "...P..#", "#######", "...Q.D#", "......#"])
EXIT_TRIPS = [Trip(0, EXIT_IDS["P"], EXIT_IDS["D"]), Trip(1, EXIT_IDS["Q"], EXIT_IDS["D"])]
EXIT_ROADS = Roads(slow=frozenset({EXITS.tile(3, 2)}))


def exit_runs():
    return [run(EXITS, EXIT_TRIPS, seed, EXIT_ROADS) for seed in range(30)]


def test_blocked_agent_replans_after_two_waits():
    """Leaving needs a free slot: the loser waits; after 2 waits P re-plans around the
    blocking tile and leaves by its other entrance, a different path."""
    lost_by_p = [m for m in exit_runs() if m.positions[0][0] == inside(EXIT_IDS["P"])]
    assert lost_by_p
    for m in lost_by_p:
        p = m.trips[0]
        assert p.waits == 2 and p.replans == 1
        assert m.positions[2][0] == EXITS.tile(3, 0)
        assert EXITS.tile(3, 2) not in [m.positions[s][0] for s in range(STEPS)]


def test_agent_without_alternative_keeps_its_path():
    """Q has no other way out: it waits, keeps its path and leaves once the slot frees."""
    lost_by_q = [m for m in exit_runs() if m.positions[0][1] == inside(EXIT_IDS["Q"])]
    assert lost_by_q
    for m in lost_by_q:
        q = m.trips[1]
        assert q.waits == 2 and q.replans == 0
        assert m.positions[2][1] == EXITS.tile(3, 2)


def test_late_trip_counts_as_arrived_and_charged():
    """A trip unfinished at the last step is placed at its destination, its remaining steps
    are charged as lost and it is marked late."""
    city, ids = ascii_map(["A" + "." * 48 + "B", "#" * 50])
    slow = frozenset(city.tile(x, 1) for x in range(50))
    result = run(city, [Trip(0, ids["A"], ids["B"])], roads=Roads(slow=slow)).trips[0]
    assert result.late and result.place == ids["B"]
    assert result.free_flow == 51 and result.lost == 50


def test_closed_destination_goes_to_nearest_open_place():
    """A closed destination is replaced by the nearest open place of its kind; the detour
    counts as lost steps because free flow is to the original destination."""
    city, ids = ascii_map(["A...Z.Y....X", "############"])
    roads = Roads(closed=frozenset({ids["Z"]}))
    result = run(city, [Trip(0, ids["A"], ids["Z"])], roads=roads).trips[0]
    assert result.place == ids["Y"] and result.detour == 2 and result.lost == 2


def test_cut_off_origin_strands_the_agent():
    """An agent whose origin has every entrance blocked stays inside and is marked."""
    a, b = STREET_IDS["A"], STREET_IDS["B"]
    roads = Roads(blocked=frozenset({STREET.tile(0, 1)}))
    movement = run(STREET, [Trip(0, a, b)], roads=roads)
    assert movement.trips[0].stranded and movement.trips[0].place == a
    assert not movement.trips[0].no_destination
    assert {p[0] for p in movement.positions} == {inside(a)}


def test_no_open_place_of_the_kind_is_not_stranding():
    """A closed destination with no other open place of its kind leaves the agent at its
    origin, marked no_destination (not stranded: its exits are open), losing nothing."""
    city, ids = ascii_map(["A...Z", "#####"], kinds={"A": PlaceKind.HOME})
    roads = Roads(closed=frozenset({ids["Z"]}))
    movement = run(city, [Trip(0, ids["A"], ids["Z"])], roads=roads)
    t = movement.trips[0]
    assert t.no_destination and not t.stranded
    assert t.place == ids["A"] and t.lost == 0 and t.arrival is None
    assert {p[0] for p in movement.positions} == {inside(ids["A"])}


def test_movement_is_deterministic():
    """The same trips, seed and tick give identical positions and stats."""
    city = generate_map(2)
    rng = stream(0, "traffic-test")
    ids = [p.place_id for p in city.places]
    trips = [Trip(i, *rng.sample(ids, 2)) for i in range(40)]
    assert run_movement(city, trips, 5, 8) == run_movement(city, trips, 5, 8)


RESPONDENTS = load_respondents()
CITIES = {seed: generate_map(seed) for seed in (1, 2, 3)}


def random_disruption(city, rng):
    roads = sorted(city.roads)
    blocked = frozenset(rng.sample(roads, rng.randint(0, 3)))
    if not city.is_connected(blocked):
        blocked = frozenset()
    slow = frozenset(rng.sample(roads, rng.randint(0, 12)))
    return blocked, slow


def routine_case(case):
    """A day tick on a real map: 20-80 agents on their routine trips, random disruptions."""
    rng = stream(case, "traffic-property")
    city = CITIES[1 + case % 3]
    specs = sample_population(RESPONDENTS, rng.randint(20, 80), case, gate=None)
    tick = rng.randint(0, 2)
    trips = []
    for spec, d in zip(specs, assign_destinations(city, specs, case), strict=True):
        origin = (d.home, d.work, destination_for(d, spec.agent_id, case, 1))[tick]
        trips.append(Trip(spec.agent_id, origin, destination_for(d, spec.agent_id, case, tick)))
    blocked, slow = random_disruption(city, rng)
    closed = frozenset(rng.sample([p.place_id for p in city.places], rng.randint(0, 1)))
    return city, trips, tick, Roads(blocked, slow, closed)


def check_slots(movement):
    for positions, headings in zip(movement.positions, movement.headings, strict=True):
        slots = [(p, h) for p, h in zip(positions, headings, strict=True) if place_at(p) is None]
        assert len(slots) == len(set(slots))
        assert all(h != NO_HEADING for _, h in slots)


@pytest.mark.parametrize("case", range(100))
def test_random_routine_ticks_keep_the_rules(case):
    """Random routine ticks on the real map: never two agents in one slot, no gridlock, no
    late trip, and every trip arrives within the tick and within departure + disrupted steps
    + the bound. Re-planned trips are held to the bound too, since a re-plan may add at most
    4 tiles."""
    city, trips, tick, roads = routine_case(case)
    try:
        movement = run_movement(city, trips, case, tick, roads, Router(city))
    except GridlockError:
        pytest.fail("gridlock")
    check_slots(movement)
    for t in movement.trips:
        assert not t.late
        if t.arrival is None:
            continue
        assert t.arrival < STEPS
        assert t.arrival - t.departure + 1 <= t.planned + ARRIVAL_BOUND


def test_random_ticks_exercise_replanning():
    """Across the random routine ticks some trips do re-plan, so the bound above also covers
    re-planned trips."""
    replanned = 0
    for case in range(100):
        city, trips, tick, roads = routine_case(case)
        movement = run_movement(city, trips, case, tick, roads, Router(city))
        replanned += sum(t.replans > 0 for t in movement.trips)
    assert replanned > 0


@pytest.mark.parametrize("case", range(50))
def test_dense_random_trips_never_share_a_slot(case):
    """Stress: up to 60 agents with random trips on a small map; slots stay single and the
    movement never gridlocks."""
    rng = stream(case, "traffic-stress")
    city = generate_map(case, width=21, height=16)
    ids = [p.place_id for p in city.places]
    trips = [Trip(i, *rng.sample(ids, 2)) for i in range(rng.randint(5, 60))]
    blocked, slow = random_disruption(city, rng)
    roads = Roads(blocked, slow, frozenset(rng.sample(ids, rng.randint(0, 2))))
    try:
        movement = run_movement(city, trips, case, case % 4, roads, Router(city))
    except GridlockError:
        pytest.fail("gridlock")
    check_slots(movement)
