from collections import Counter

import pytest

from sandbox.domain.citymap import (
    KIND_WEIGHTS,
    CityMap,
    MapError,
    PlaceKind,
    Tile,
    generate_map,
)

SEED_1_FINGERPRINT = "7a331e00a749e51f63abe84d939a40d02bb5cabb80da64d43ba5b0d37527b3f8"
CITY = generate_map(1)
REQUIRED_KINDS = (PlaceKind.HOME, PlaceKind.WORK, PlaceKind.SHOP, PlaceKind.CIVIC)


def test_seeded_map_matches_committed_fingerprint():
    """Seed 1 at the default size gives exactly the committed map."""
    assert CITY.fingerprint() == SEED_1_FINGERPRINT


def test_same_seed_same_map_and_different_seed_differs():
    """The same seed repeats the map; another seed changes it."""
    assert generate_map(1) == CITY
    assert generate_map(2).fingerprint() != CITY.fingerprint()


def test_seed_1_has_the_pinned_mix_of_places():
    """Seed 1 at 41 x 31, one kind mix for the whole town; expected: 336 homes, 98
    workplaces, 92 shops, 27 parks and 23 public buildings, 576 places in all."""
    counts = Counter(p.kind for p in CITY.places)
    assert counts == {
        PlaceKind.HOME: 336,
        PlaceKind.WORK: 98,
        PlaceKind.SHOP: 92,
        PlaceKind.PARK: 27,
        PlaceKind.CIVIC: 23,
    }
    assert len(CITY.places) == 576


def test_kind_shares_follow_the_town_weights():
    """Over seeds 0-9, the share of each kind among all places; expected: within 2 points of
    its weight in KIND_WEIGHTS (home .59, work .18, shop .15, civic .04, park .04)."""
    counts, total = Counter(), 0
    for seed in range(10):
        places = generate_map(seed).places
        counts.update(p.kind for p in places)
        total += len(places)
    assert set(counts) == set(KIND_WEIGHTS)
    for kind, weight in KIND_WEIGHTS.items():
        assert abs(counts[kind] / total - weight) <= 0.02, kind


def test_places_of_lists_every_place_of_that_kind_in_id_order():
    """places_of(kind) for each of the five kinds; expected: exactly the places of that kind,
    in place-id order, and together the five lists hold every place once."""
    seen = []
    for kind in PlaceKind:
        listed = CITY.places_of(kind)
        assert listed == [p for p in CITY.places if p.kind == kind]
        assert [p.place_id for p in listed] == sorted(p.place_id for p in listed)
        seen.extend(p.place_id for p in listed)
    assert sorted(seen) == list(range(len(CITY.places)))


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
def test_the_map_has_every_required_kind(seed):
    """A default-size map for seeds 0-9; expected: at least one home, workplace, shop and
    public building."""
    city = generate_map(seed)
    for kind in REQUIRED_KINDS:
        assert city.places_of(kind), kind


def test_a_map_missing_a_required_kind_is_refused():
    """Seeds 0-49 on a small 11 x 11 map, where a kind can be missing by chance; expected:
    each map either has every required kind or raises MapError naming the missing kind, and
    at least one seed raises."""
    refused = 0
    for seed in range(50):
        try:
            city = generate_map(seed, 11, 11)
        except MapError as error:
            refused += 1
            assert any(f"no {kind.value} place" in str(error) for kind in REQUIRED_KINDS)
        else:
            assert all(city.places_of(kind) for kind in REQUIRED_KINDS), seed
    assert refused > 0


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
        CityMap(2, 2, (Tile.ROAD,) * 3, ())
