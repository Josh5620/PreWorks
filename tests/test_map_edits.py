"""Hand edits to the map (2026-11-25): the rules that refuse an edit, the record they are
stored in, and the endpoint the New run page previews them with. No test makes a model call."""

import hashlib
import time

import pytest
from fastapi.testclient import TestClient

from sandbox.api import jobs
from sandbox.api.app import create_app
from sandbox.api.schemas import RunRequest
from sandbox.domain.citymap import (
    CityMap,
    MapError,
    Place,
    PlaceKind,
    Tile,
    build_map,
    edit_map,
    generate_map,
)
from sandbox.runner.run import (
    SURVEY_DIR,
    RunConfig,
    _generate,
    config_dict,
    resume_run,
    run_config_from_record,
    start_run,
)
from sandbox.settings import Settings, get_settings

TOWN2_FINGERPRINT = "2859314cee974686b6f30eea655e739b2d70157ba2ca4822a67bdbbbe34ff3eb"
GRID_SEED_1_FINGERPRINT = "7a331e00a749e51f63abe84d939a40d02bb5cabb80da64d43ba5b0d37527b3f8"
TOWN = build_map("town2", 1, 41, 31, None)
LETTERS = {"h": "home", "w": "work", "s": "shop", "c": "civic", "p": "park"}


def mini(*rows: str) -> CityMap:
    """A small map: R road, . empty, h/w/s/c/p a building of that kind."""
    width = len(rows[0])
    tiles, kinds = [], {}
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            tiles.append(Tile.ROAD if ch == "R" else Tile.EMPTY if ch == "." else Tile.BUILDING)
            if ch in LETTERS:
                kinds[y * width + x] = PlaceKind(LETTERS[ch])
    places = []
    for t, tile in enumerate(tiles):
        if tile == Tile.BUILDING:
            x, y = t % width, t // width
            near = [
                (y + dy) * width + x + dx
                for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1))
                if 0 <= x + dx < width and 0 <= y + dy < len(rows)
            ]
            ent = tuple(n for n in near if tiles[n] == Tile.ROAD)
            places.append(Place(len(places), kinds[t], t, ent))
    return CityMap(width, len(rows), tuple(tiles), tuple(places))


STREET = mini("hwsc..", "RRRRRR")


def refused(city, edits, text):
    with pytest.raises(MapError, match=text):
        edit_map(city, edits)


# No edits: nothing changes ----------------------------------------------------------------


def test_no_edits_leave_every_map_byte_identical():
    assert build_map("town2", 1, 41, 31, None, ()).fingerprint() == TOWN2_FINGERPRINT
    assert build_map("grid", 1, 41, 31, 5, ()).fingerprint() == GRID_SEED_1_FINGERPRINT
    assert generate_map(1).fingerprint() == GRID_SEED_1_FINGERPRINT


def test_the_record_has_no_edits_key_unless_there_are_edits():
    plain = config_dict(RunConfig(), "x")
    assert "edits" not in plain["map"]
    edited = config_dict(RunConfig(map_edits=((5, "road"),)), "x")
    assert edited["map"]["edits"] == [[5, "road"]]
    assert {k: v for k, v in edited["map"].items() if k != "edits"} == plain["map"]


# The rules --------------------------------------------------------------------------------


def test_a_building_changes_kind_and_unedited_buildings_keep_theirs():
    home = TOWN.places_of(PlaceKind.HOME)[0]
    city = build_map("town2", 1, 41, 31, None, ((home.building, "shop"),))
    assert [(p.place_id, p.kind, p.building) for p in city.places] == [
        (p.place_id, PlaceKind.SHOP if p is home else p.kind, p.building) for p in TOWN.places
    ]


def test_an_emptied_building_renumbers_the_places_after_it():
    first = TOWN.places[0]
    city = build_map("town2", 1, 41, 31, None, ((first.building, "empty"),))
    assert len(city.places) == len(TOWN.places) - 1
    assert [p.place_id for p in city.places] == list(range(len(city.places)))
    assert [p.building for p in city.places] == [p.building for p in TOWN.places[1:]]


def test_a_road_touching_a_road_becomes_part_of_the_network():
    city = edit_map(STREET, [(5, "road")])  # the empty tile above the last road tile
    assert city.tiles[5] == Tile.ROAD and 5 in city.roads


def test_a_new_road_must_touch_a_road():
    refused(mini("h...", "..R.", "...."), [(0, "road")], "must touch an existing road")


def test_a_road_may_not_leave_the_network_in_pieces():
    street = mini("hws.c...", "RRRRRRRR")
    refused(street, [(11, "empty")], "split into separate pieces")


def test_every_building_needs_a_road_beside_it():
    refused(STREET, [(6, "empty")], "no road next to it")  # the home's only road
    refused(mini("hwsc.", "RRRR."), [(4, "home")], "no road next to it")


def test_a_home_a_workplace_a_shop_and_a_civic_building_remain():
    for tile, kind in ((0, "home"), (1, "work"), (2, "shop"), (3, "civic")):
        other = "shop" if kind != "shop" else "work"
        refused(STREET, [(tile, other)], f"no {kind} place")


def test_tiles_outside_the_map_and_unknown_kinds_are_refused():
    refused(STREET, [(999, "road")], "outside the map")
    refused(STREET, [(4, "tower")], "not something")


def test_later_edits_to_a_tile_win():
    city = edit_map(STREET, [(4, "road"), (4, "park")])
    assert city.places[-1].kind == PlaceKind.PARK


def test_every_home_needs_a_workplace_within_36_road_tiles():
    far = mini("h" + "." * 43 + "w", "R" * 45)
    with pytest.raises(MapError, match="no workplace within 36"):
        jobs._check_reach(far)
    jobs._check_reach(mini("h" + "." * 20 + "w", "R" * 22))


def test_city_for_builds_edited_and_plain_maps():
    home = TOWN.places_of(PlaceKind.HOME)[0]
    city = jobs.city_for("town2", 1, 41, 31, None, ((home.building, "shop"),))
    assert city.places[home.place_id].kind == PlaceKind.SHOP
    assert jobs.city_for("town2", 1, 41, 31, None).fingerprint() == TOWN2_FINGERPRINT


# Stored with the run, and resumed -----------------------------------------------------------


def edited_config():
    home = TOWN.places_of(PlaceKind.HOME)[0].building
    return RunConfig(seed=1, n_agents=10, n_traffic=0, n_ticks=8, map_edits=((home, "shop"),))


def test_edits_survive_the_record_round_trip():
    config = edited_config()
    sha = hashlib.sha256(config.respondents_path.read_bytes()).hexdigest()
    record = config_dict(config, sha)
    assert (SURVEY_DIR / record["respondents"]["name"]).is_file()
    assert run_config_from_record(record).map_edits == config.map_edits
    expected = jobs.city_for("town2", 1, 41, 31, None, config.map_edits)
    assert _generate(record).fingerprint() == expected.fingerprint()
    assert _generate(record).fingerprint() != TOWN2_FINGERPRINT


def test_an_edited_run_stops_and_resumes_on_its_edited_map(tmp_path):
    db = tmp_path / "t.db"
    config = edited_config()
    start_run(db, config, run_id="r", stop=lambda t: t == 3)
    assert resume_run(db, "r", run_config=config) == "r"


# The endpoint and the request ---------------------------------------------------------------


@pytest.fixture
def client(tmp_path):
    app = create_app()
    settings = Settings(
        _env_file=None,
        database_path=tmp_path / "s.db",
        call_log_dir=tmp_path / "calls",
        openrouter_api_key=None,
        sim_model=None,
        respondents="synthetic",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c


def test_preview_without_edits_is_the_plain_map(client):
    plain = client.get("/api/map?layout=town2&seed=1").json()
    out = client.post("/api/map/preview", json={"layout": "town2", "seed": 1, "edits": []})
    assert out.status_code == 200 and out.json() == plain


def test_preview_applies_edits_and_keeps_only_streets_that_are_still_roads(client):
    home = TOWN.places_of(PlaceKind.HOME)[0].building
    body = {"layout": "town2", "seed": 1, "edits": [{"tile": home, "kind": "park"}]}
    out = client.post("/api/map/preview", json=body).json()
    assert [p["kind"] for p in out["places"] if p["building"] == home] == ["park"]
    assert all(out["tiles"][t] == 1 for s in out["streets"] for t in s["tiles"])


def test_an_edited_place_loses_its_stated_name(client):
    plain = client.get("/api/map?layout=town2&seed=1").json()
    named = [p for p in plain["places"] if p.get("name") == "Fountain Bakery"][0]
    assert named["kind"] == "shop"
    body = {"layout": "town2", "seed": 1, "edits": [{"tile": named["building"], "kind": "home"}]}
    out = client.post("/api/map/preview", json=body).json()
    edited = [p for p in out["places"] if p["building"] == named["building"]][0]
    assert edited["kind"] == "home" and edited.get("name") is None
    assert sum(p.get("name") == "Fountain Bakery" for p in out["places"]) == 0


def test_preview_refuses_with_a_plain_reason(client):
    bad = {"layout": "town2", "seed": 1, "edits": [{"tile": 0, "kind": "road"}]}
    out = client.post("/api/map/preview", json=bad)
    assert out.status_code == 400 and "must touch an existing road" in out.json()["detail"]
    assert client.post("/api/map/preview", json={"layout": "grid", "edits": []}).status_code == 400


def test_a_run_with_a_bad_edit_is_refused_and_a_good_one_is_stored(client):
    base = {"seed": 1, "agents": 10, "traffic": 0, "ticks": 8}
    bad = {**base, "map_edits": [{"tile": 0, "kind": "road"}]}
    out = client.post("/api/runs", json=bad)
    assert out.status_code == 400 and "map edits" in out.json()["detail"]
    home = TOWN.places_of(PlaceKind.HOME)[0].building
    out = client.post("/api/runs", json={**base, "map_edits": [{"tile": home, "kind": "shop"}]})
    assert out.status_code == 202
    run_id = out.json()["run_id"]
    deadline = time.monotonic() + 60
    while client.get(f"/api/runs/{run_id}").json()["status"] in ("pending", "running"):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    info = client.get(f"/api/runs/{run_id}").json()
    assert info["status"] == "complete" and info["config"]["map"]["edits"] == [[home, "shop"]]


def test_the_request_caps_the_number_of_edits():
    with pytest.raises(ValueError):
        RunRequest(map_edits=[{"tile": 1, "kind": "road"}] * 201)
