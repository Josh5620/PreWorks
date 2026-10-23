import time

import pytest
from fastapi.testclient import TestClient

from sandbox.api.app import create_app
from sandbox.core import traffic
from sandbox.domain.citymap import Tile, generate_map
from sandbox.domain.routine import Phase, phase_of
from sandbox.settings import Settings, get_settings

CITY = generate_map(1)
ROADBLOCK = {
    "kind": "roadblock",
    "tiles": [CITY.tile(20, 15)],
    "severity": 0.8,
    "start_tick": 2,
    "duration": 6,
}
SHORT_RUN = {"seed": 1, "agents": 40, "ticks": 12, "disruptions": [ROADBLOCK]}
DAY_TICK = next(t for t in range(12) if phase_of(t) != Phase.NIGHT)
NIGHT_TICK = next(t for t in range(12) if phase_of(t) == Phase.NIGHT)
POLL_LIMIT_S = 60


def make_client(db_path):
    """A client whose app writes and reads `db_path`, never the configured data/ file."""
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, database_path=db_path)
    return TestClient(app)


def wait_for(client, run_id):
    """Poll a run until it leaves pending/running; every poll must find it."""
    deadline = time.monotonic() + POLL_LIMIT_S
    while True:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        body = response.json()
        if body["status"] not in ("pending", "running") or time.monotonic() > deadline:
            return body
        time.sleep(0.05)


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("api") / "sandbox.db"
    with make_client(db_path) as client:
        response = client.post("/api/runs", json=SHORT_RUN)
        assert response.status_code == 202
        run_id = response.json()["run_id"]
        yield client, run_id, wait_for(client, run_id)


@pytest.fixture
def fresh(tmp_path):
    db_path = tmp_path / "sandbox.db"
    with make_client(db_path) as client:
        yield client, db_path


def test_map_matches_the_generated_map():
    """GET /api/map?seed=1 gives the 41 x 31 map: one tile code and one zone per tile, the
    same road count and places as generate_map(1), each place's building a building tile
    and its entrances road tiles."""
    response = TestClient(create_app()).get("/api/map", params={"seed": 1})
    assert response.status_code == 200
    body = response.json()
    assert (body["width"], body["height"]) == (41, 31)
    assert len(body["tiles"]) == len(body["zones"]) == 41 * 31
    assert body["tiles"].count(Tile.ROAD) == len(CITY.roads)
    assert set(body["tiles"]) <= {0, 1, 2} and set(body["zones"]) == {0, 1, 2}
    assert len(body["places"]) == len(CITY.places)
    for place, expected in zip(body["places"], CITY.places, strict=True):
        assert place["place_id"] == expected.place_id
        assert place["kind"] == expected.kind.value
        assert body["tiles"][place["building"]] == Tile.BUILDING
        assert all(body["tiles"][t] == Tile.ROAD for t in place["entrances"])


def test_run_completes_and_reports_its_summary(finished):
    """A 40-agent, 12-tick run with one roadblock, started with POST, completes on the
    background thread; its summary shows every tick done and the stored configuration."""
    _, run_id, summary = finished
    assert summary["run_id"] == run_id
    assert summary["status"] == "complete", summary["failure_reason"]
    assert summary["ticks_done"] == summary["n_ticks"] == 12
    assert summary["failure_reason"] is None and summary["created_at"]
    config = summary["config"]
    assert config["n_agents"] == 40 and config["n_ticks"] == 12
    assert config["disruptions"][0]["tiles"] == ROADBLOCK["tiles"]


def test_index_has_every_tick_in_four_scopes(finished):
    """The index has [tick, value] pairs for ticks 0-11 in each of all, inner, established
    and outer, every value 0-100."""
    client, run_id, _ = finished
    body = client.get(f"/api/runs/{run_id}/index").json()
    assert set(body) == {"all", "inner", "established", "outer"}
    for series in body.values():
        assert [tick for tick, _ in series] == list(range(12))
        assert all(0 <= value <= 100 for _, value in series)


def test_day_frame_has_one_position_per_agent_per_step(finished):
    """A day tick's frame has one step per movement step and one position per agent; a
    position >= 0 is a road tile, a negative one is -1 - place_id. An agent shown inside a
    place at the last step is in the place its agent row records."""
    client, run_id, _ = finished
    response = client.get(f"/api/runs/{run_id}/frames/{DAY_TICK}")
    assert response.status_code == 200
    body = response.json()
    assert body["tick"] == DAY_TICK and "headings" not in body
    assert len(body["steps"]) == traffic.STEPS
    assert all(len(step) == 40 for step in body["steps"])
    for step in body["steps"]:
        for pos in step:
            assert pos in CITY.roads if pos >= 0 else 0 <= -1 - pos < len(CITY.places)
    agents = client.get(f"/api/runs/{run_id}/agents/{DAY_TICK}").json()
    for pos, agent in zip(body["steps"][-1], agents, strict=True):
        if pos < 0:
            assert -1 - pos == agent["place_id"]


def test_night_tick_has_no_frame(finished):
    """A night tick has no movement frame: 404."""
    client, run_id, _ = finished
    assert client.get(f"/api/runs/{run_id}/frames/{NIGHT_TICK}").status_code == 404


def test_agents_endpoint_lists_every_agent(finished):
    """The agents endpoint gives the 40 agents in id order with a zone 0-2, a burden 0-1,
    a lost-step count and a travelled flag."""
    client, run_id, _ = finished
    response = client.get(f"/api/runs/{run_id}/agents/{DAY_TICK}")
    assert response.status_code == 200
    agents = response.json()
    assert [a["agent_id"] for a in agents] == list(range(40))
    assert {a["zone"] for a in agents} == {0, 1, 2}
    assert all(0 <= a["burden"] <= 1 and a["lost"] >= 0 for a in agents)
    assert any(a["travelled"] for a in agents)
    assert set(agents[0]) == {"agent_id", "place_id", "burden", "zone", "lost", "travelled"}


def test_runs_are_listed_newest_first(finished):
    """A second run is listed before the first."""
    client, first, _ = finished
    second = client.post("/api/runs", json={"ticks": 2}).json()["run_id"]
    assert wait_for(client, second)["status"] == "complete"
    listed = [r["run_id"] for r in client.get("/api/runs").json()]
    assert listed[:2] == [second, first]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"disruptions": [{**ROADBLOCK, "tiles": [CITY.places[0].building]}]}, "placement: "),
        ({"disruptions": [{**ROADBLOCK, "tiles": [CITY.tile(0, 0), CITY.tile(1, 0)]}]},
         "placement: "),
        ({"disruptions": [{**ROADBLOCK, "kind": "construction"}]}, "placement: "),
        ({"agents": 20}, "setup: "),
    ],
)  # fmt: skip
def test_refused_runs_return_400_and_create_nothing(fresh, body, reason):
    """A roadblock on a building, a roadblock of two tiles, construction naming tiles, or a
    population too small for the gate is refused with 400 and the runner's reason; no run is
    queued or stored."""
    client, _ = fresh
    response = client.post("/api/runs", json=body)
    assert response.status_code == 400
    assert response.json()["detail"].startswith(reason)
    assert client.get("/api/runs").json() == []


@pytest.mark.parametrize(
    "path", ["/api/runs/nope", "/api/runs/nope/index", "/api/runs/nope/frames/1",
             "/api/runs/nope/agents/1"],
)  # fmt: skip
def test_unknown_run_is_404(fresh, path):
    """Every run endpoint answers 404 for a run id that does not exist."""
    client, _ = fresh
    assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"agents": 201},
        {"agents": 0},
        {"ticks": 0},
        {"ticks": 481},
        {"seed": "one"},
        {"colour": "red"},
        {"disruptions": [{**ROADBLOCK, "severity": 1.5}]},
        {"disruptions": [{**ROADBLOCK, "kind": "flood"}]},
        {"disruptions": [{**ROADBLOCK, "duration": 0}]},
    ],
)
def test_out_of_range_requests_are_422(fresh, body):
    """Agents above 200 or below 1, ticks outside 1-480, a non-integer seed, an unknown
    field, a severity above 1, an unknown kind or a zero duration fail validation (422)
    before any check runs; nothing is queued or stored."""
    client, _ = fresh
    assert client.post("/api/runs", json=body).status_code == 422
    assert client.get("/api/runs").json() == []


def test_startup_creates_the_database_so_the_run_list_never_fails(fresh):
    """Starting the app creates the database and its schema, so listing runs works before,
    and while, the first run's writer creates its tables (an empty file once gave a 500)."""
    client, db_path = fresh
    assert db_path.is_file()
    response = client.get("/api/runs")
    assert response.status_code == 200 and response.json() == []
