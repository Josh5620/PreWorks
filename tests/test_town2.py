import string

import pytest

from sandbox.domain.citymap import (
    TOWN2_HEIGHT,
    TOWN2_SEEDS,
    TOWN2_WIDTH,
    CityMap,
    MapError,
    PlaceKind,
    Tile,
    build_map,
    generate_map,
    town2_map,
)
from sandbox.domain.routine import WORK_RADIUS, distance_to, road_distances
from sandbox.domain.town2 import PLACE_NAMES, ROWS, STREETS
from town2_rules import scenario_a_tiles, scenario_b_tiles, stage3_pins

TOWN2_FINGERPRINT = "2859314cee974686b6f30eea655e739b2d70157ba2ca4822a67bdbbbe34ff3eb"
CITY = town2_map()


def roundabout_centres(city: CityMap) -> list[int]:
    """Open-ground tiles whose 8 surrounding tiles are all road."""
    out = []
    for y in range(1, city.height - 1):
        for x in range(1, city.width - 1):
            ring = [city.tile(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
            centre = city.tile(x, y)
            if city.tiles[centre] == Tile.EMPTY and all(
                t in city.roads for t in ring if t != centre
            ):
                out.append(centre)
    return out


def straight_runs(city: CityMap, horizontal: bool) -> list[int]:
    """Lengths of the maximal straight road runs along rows (or columns)."""
    outer, inner = (city.height, city.width) if horizontal else (city.width, city.height)
    runs = []
    for a in range(outer):
        n = 0
        for b in range(inner + 1):
            x, y = (b, a) if horizontal else (a, b)
            if b < inner and city.tile(x, y) in city.roads:
                n += 1
            elif n:
                runs.append(n)
                n = 0
    return runs


def test_town2_is_41_by_31_and_matches_its_pinned_fingerprint():
    assert (CITY.width, CITY.height) == (TOWN2_WIDTH, TOWN2_HEIGHT) == (41, 31)
    assert town2_map() == CITY and CITY.fingerprint() == TOWN2_FINGERPRINT


def test_rows_hold_only_street_letters_lots_and_open_ground():
    assert len(ROWS) == 31 and all(len(r) == 41 for r in ROWS)
    assert set("".join(ROWS)) <= set(string.ascii_uppercase) | {".", " "}
    assert {ch for r in ROWS for ch in r if ch.isupper()} == set(STREETS)
    assert len(set(STREETS.values())) == len(STREETS)


def test_roads_connected_and_every_lot_is_a_place_with_a_road_entrance():
    lots = {CITY.tile(x, y) for y, r in enumerate(ROWS) for x, ch in enumerate(r) if ch == "."}
    assert CITY.is_connected() and {p.building for p in CITY.places} == lots
    for p in CITY.places:
        assert p.entrances
        assert all(e in CITY.roads and e in CITY.neighbours(p.building) for e in p.entrances)


def test_the_centre_is_a_road_tile():
    assert CITY.tile(20, 15) in CITY.roads


def test_the_town_has_roundabouts_t_junctions_and_a_cul_de_sac():
    assert len(roundabout_centres(CITY)) >= 2
    degrees = [len(CITY.road_neighbours(t)) for t in CITY.roads]
    assert 3 in degrees and 1 in degrees


def test_main_roads_keep_straight_stretches_of_six():
    assert sum(n >= 6 for n in straight_runs(CITY, horizontal=True)) >= 2
    assert sum(n >= 6 for n in straight_runs(CITY, horizontal=False)) >= 2


def test_every_home_has_a_workplace_within_reach():
    works = CITY.places_of(PlaceKind.WORK)
    for home in CITY.places_of(PlaceKind.HOME):
        field = road_distances(CITY, home.entrances)
        reach = [d for d in (distance_to(field, w) for w in works) if d >= 0]
        assert reach and min(reach) <= WORK_RADIUS, home.place_id


def test_all_five_kinds_are_drawn_and_named_places_have_their_stated_kind():
    assert {p.kind for p in CITY.places} == set(PlaceKind)
    by_tile = {p.building: p for p in CITY.places}
    for (x, y), (name, kind) in PLACE_NAMES.items():
        assert by_tile[CITY.tile(x, y)].kind.value == kind, name
    names = [n for n, _ in PLACE_NAMES.values()] + list(STREETS.values())
    assert len(names) == len(set(names))


@pytest.mark.parametrize("seed", TOWN2_SEEDS)
def test_every_arrangement_is_a_working_town(seed):
    """Same streets, buildings shuffled: connected, all kinds, named places kept, and every
    home within reach of a workplace."""
    city = build_map("town2", seed, 41, 31, None)
    assert city.tiles == CITY.tiles
    assert {p.kind for p in city.places} == set(PlaceKind)
    by_tile = {p.building: p for p in city.places}
    for (x, y), (name, kind) in PLACE_NAMES.items():
        assert by_tile[city.tile(x, y)].kind.value == kind, name
    works = city.places_of(PlaceKind.WORK)
    for home in city.places_of(PlaceKind.HOME):
        field = road_distances(city, home.entrances)
        reach = [d for d in (distance_to(field, w) for w in works) if d >= 0]
        assert reach and min(reach) <= WORK_RADIUS, (seed, home.place_id)
    if seed != 1:
        assert [p.kind for p in city.places] != [p.kind for p in CITY.places]


def test_build_map_dispatches_and_refuses_other_town2_settings():
    assert build_map("grid", 1, 31, 21, 10) == generate_map(1, 31, 21, 10)
    assert build_map("town2", 1, 41, 31, None) == CITY
    for bad in (
        ("town2", 5, 41, 31, None),
        ("town2", 1, 31, 21, None),
        ("town2", 1, 41, 31, 10),
        ("town3", 1, 41, 31, None),
    ):
        with pytest.raises(MapError):
            build_map(*bad)


def test_the_rules_reproduce_the_grid_pins():
    grid = generate_map(1, 31, 21, 10)
    assert stage3_pins(grid) == (325, 77, (237, 268, 299))
    assert scenario_a_tiles(grid) == (323, 324, 325, 326)
    assert scenario_b_tiles(grid) == (0, 31, 62, 93)


def test_the_rules_place_on_town2():
    roadblock, _, _ = stage3_pins(CITY)
    assert roadblock == CITY.tile(20, 15)
    scenario_a_tiles(CITY), scenario_b_tiles(CITY)  # raise if no valid placement
