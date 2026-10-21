from collections import Counter

import pytest

from sandbox.domain.citymap import (
    CityMap,
    MapError,
    PlaceKind,
    Tile,
    block_zones,
    generate_map,
)

SEED_1_FINGERPRINT = "df9f2755f0783227eda57b15e799aa1afa06492fdaa36c2c7ab8e5832af1ca59"
CITY = generate_map(1)


def test_seeded_map_matches_committed_fingerprint():
    """Seed 1 at the default size gives exactly the committed map."""
    assert CITY.fingerprint() == SEED_1_FINGERPRINT


def test_same_seed_same_map_and_different_seed_differs():
    """The same seed repeats the map; another seed changes it."""
    assert generate_map(1) == CITY
    assert generate_map(2).fingerprint() != CITY.fingerprint()


@pytest.mark.parametrize("width, height", [(41, 31), (31, 31), (51, 26)])
def test_every_city_block_lies_in_exactly_one_zone(width, height):
    """All tiles of a city block share one zone, and all three zones are used."""
    city = generate_map(0, width, height)
    zones_by_block = {}
    for tile, zone in enumerate(city.zones):
        zones_by_block.setdefault(city.block_of(tile, 5), set()).add(zone)
    assert all(len(zones) == 1 for zones in zones_by_block.values())
    assert set(city.zones) == {0, 1, 2}


def test_inner_city_is_at_the_centre():
    """The centre tile is inner city and the corners are outer suburbs."""
    w, h = CITY.width, CITY.height
    assert CITY.zones[CITY.tile(w // 2, h // 2)] == 0
    for x, y in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
        assert CITY.zones[CITY.tile(x, y)] == 2


def test_zone_areas_follow_survey_shares():
    """Each zone's share of tiles is within 5 points of 11:13:21."""
    counts = Counter(CITY.zones)
    for zone, share in enumerate((11 / 45, 13 / 45, 21 / 45)):
        assert abs(counts[zone] / len(CITY.zones) - share) <= 0.05


def test_block_zone_counts_follow_shares():
    """Blocks split across zones in proportion to the shares, nearest the centre first."""
    zones = block_zones(8, 6, (1, 1, 2))
    assert sorted(Counter(zones.values()).items()) == [(0, 12), (1, 12), (2, 24)]
    assert zones[(3, 2)] == 0 and zones[(0, 0)] == 2


@pytest.mark.parametrize("seed", range(10))
def test_roads_connected_and_every_place_has_a_road_entrance(seed):
    """The road network is one piece and every place's entrances are road tiles beside it."""
    city = generate_map(seed)
    assert city.is_connected()
    for place in city.places:
        assert city.tiles[place.building] == Tile.BUILDING
        assert place.entrances
        for entrance in place.entrances:
            assert entrance in city.roads
            assert entrance in city.neighbours(place.building)


@pytest.mark.parametrize("seed", range(10))
def test_every_zone_has_homes_and_the_map_has_each_service(seed):
    """Each zone has homes; the map has work, shop and civic places."""
    city = generate_map(seed)
    for zone in range(3):
        assert city.places_of(PlaceKind.HOME, zone)
    for kind in (PlaceKind.WORK, PlaceKind.SHOP, PlaceKind.CIVIC):
        assert city.places_of(kind)


def test_place_zone_is_its_building_tile_zone():
    """A place's zone is the zone of the tile its building stands on."""
    for place in CITY.places:
        assert place.zone == CITY.zones[place.building]


def test_blocking_a_through_road_keeps_network_connected():
    """Blocking one tile on a long road leaves the network connected."""
    tile = CITY.tile(12, 5)
    assert tile in CITY.roads
    assert CITY.is_connected({tile})


def test_sealing_an_intersection_splits_network():
    """Blocking all four roads around an intersection cuts it off from the rest."""
    around = {CITY.tile(14, 5), CITY.tile(16, 5), CITY.tile(15, 4), CITY.tile(15, 6)}
    assert around <= CITY.roads
    assert not CITY.is_connected(around)


def test_roads_run_along_every_edge():
    """The default map has roads along all four edges, so there are no dead ends."""
    w, h = CITY.width, CITY.height
    for x in range(w):
        assert CITY.tile(x, 0) in CITY.roads and CITY.tile(x, h - 1) in CITY.roads
    for y in range(h):
        assert CITY.tile(0, y) in CITY.roads and CITY.tile(w - 1, y) in CITY.roads


def test_cut_off_places_lists_buildings_with_all_entrances_blocked():
    """A place shows as cut off only when every one of its entrances is blocked."""
    place = next(p for p in CITY.places if len(p.entrances) == 2)
    assert place not in CITY.cut_off_places({place.entrances[0]})
    assert place in CITY.cut_off_places(set(place.entrances))


@pytest.mark.parametrize(
    "width, height, block", [(8, 31, 5), (41, 8, 5), (41, 31, 2), (40, 31, 5), (41, 30, 5)]
)
def test_too_small_maps_are_rejected(width, height, block):
    """Maps under two blocks each way, blocks under 3, or edges off the road grid raise
    MapError."""
    with pytest.raises(MapError):
        generate_map(0, width, height, block)


def test_mismatched_grid_is_rejected():
    """A map whose tile list does not cover the grid raises MapError."""
    with pytest.raises(MapError):
        CityMap(2, 2, (Tile.ROAD,) * 3, (0,) * 3, ())
