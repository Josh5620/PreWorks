"""The four further street plans (2026-11-25): each a working town on any map seed."""

import pytest
from fastapi.testclient import TestClient

from sandbox.api.app import create_app
from sandbox.domain.citymap import LAYOUTS, MapError, PlaceKind, Tile, build_map
from sandbox.domain.routine import WORK_RADIUS, distance_to, road_distances
from sandbox.domain.town2 import ROWS as TOWN2_ROWS
from sandbox.domain.town_plans import NAMES, PLANS

# Pinned on map seed 1; a change here means stored runs on the plan no longer rebuild.
FINGERPRINTS = {
    "roundabout": "0d2a29a2c3f8ad2751b0153982625dde2cd0ebc005431e5d095e05b63a63ee92",
    "highstreet": "35ca4d5342abeb10a8691c2f4580d3e56dac3ea289736218bba2e6b23bfe9a80",
    "innerloop": "c8dc17d1abc4307b94e981fd698acf62e4735a38f1664e3cabffa7a5bef7d2c6",
    "staggered": "520b91744b85f720ac7afed4de2823f94d13f75c7f1f368ac350965e3996cb91",
}


def test_every_plan_is_a_layout_and_has_a_pinned_fingerprint():
    assert set(PLANS) <= set(LAYOUTS)
    for layout in PLANS:
        assert build_map(layout, 1, 41, 31, None).fingerprint() == FINGERPRINTS[layout], layout


@pytest.mark.parametrize("layout", list(PLANS))
def test_rows_are_41_by_31_and_share_town2s_ring_road(layout):
    rows = PLANS[layout]
    assert len(rows) == 31 and all(len(r) == 41 for r in rows)
    assert set("".join(rows)) <= set(NAMES) | {".", " "}
    for y, (mine, town2) in enumerate(zip(rows, TOWN2_ROWS, strict=True)):
        for x, ch in enumerate(town2):
            if ch in "RWEB" and (x <= 5 or x >= 35 or y <= 3 or y >= 27):
                assert mine[x] == ch, (layout, x, y)


@pytest.mark.parametrize("layout", list(PLANS))
@pytest.mark.parametrize("seed", [1, 2, 3, 50, 9999, 123457])
def test_any_map_seed_gives_a_working_town(layout, seed):
    """Connected, every kind present, every home within reach of a workplace; the streets stay
    put and only the buildings move."""
    city = build_map(layout, seed, 41, 31, None)
    assert city.is_connected()
    assert {p.kind for p in city.places} == set(PlaceKind)
    assert city.tiles == build_map(layout, 1, 41, 31, None).tiles
    assert all(
        t != Tile.BUILDING or i in {p.building for p in city.places}
        for i, t in enumerate(city.tiles)
    )
    works = city.places_of(PlaceKind.WORK)
    for home in city.places_of(PlaceKind.HOME):
        field = road_distances(city, home.entrances)
        reach = [d for d in (distance_to(field, w) for w in works) if d >= 0]
        assert reach and min(reach) <= WORK_RADIUS, (layout, seed, home.place_id)


@pytest.mark.parametrize("layout", list(PLANS))
def test_plans_refuse_other_settings(layout):
    for bad in ((layout, 0, 41, 31, None), (layout, 1, 31, 21, None), (layout, 1, 41, 31, 10)):
        with pytest.raises(MapError):
            build_map(*bad)


@pytest.mark.parametrize("layout", list(PLANS))
def test_the_api_serves_each_plan_with_its_street_names(layout):
    body = TestClient(create_app()).get("/api/map", params={"layout": layout, "seed": 7}).json()
    assert body["tiles"] == [int(t) for t in build_map(layout, 7, 41, 31, None).tiles]
    road = {i for i, t in enumerate(body["tiles"]) if t == Tile.ROAD}
    named = {t for s in body["streets"] for t in s["tiles"]}
    assert named == road
    assert not any(p.get("name") for p in body["places"])
