"""Stage 4's API: naming and stopping a run, one resident across a run, comparing runs,
exporting a run, map sizes, and the choice of respondent table. Each test states what it
sends and what must come back. No test makes a model call."""

import csv
import io
import json
import sqlite3
import time
import zipfile
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from sandbox.api.app import create_app
from sandbox.runner import db
from sandbox.runner.scenarios import CLOSURE_TILES, ROADBLOCK_TILE
from sandbox.settings import Settings, get_settings

ROADBLOCK = {
    "kind": "roadblock",
    "tiles": [ROADBLOCK_TILE],
    "severity": 0.8,
    "start_tick": 1,
    "duration": 4,
}
CLOSURE = {
    "kind": "road_closure",
    "tiles": list(CLOSURE_TILES),
    "severity": 0.8,
    "start_tick": 1,
    "duration": 4,
}
SHORT = {"seed": 1, "agents": 40, "ticks": 8, "disruptions": [ROADBLOCK]}
POLL_LIMIT_S = 60


def make_client(db_path, **overrides):
    app = create_app()
    values = {
        "database_path": db_path,
        "call_log_dir": db_path.parent / "calls",
        "openrouter_api_key": None,
        "sim_model": None,
        "respondents": "synthetic",
        **overrides,
    }
    settings = Settings(_env_file=None, **values)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def wait_for(client, run_id):
    deadline = time.monotonic() + POLL_LIMIT_S
    while True:
        body = client.get(f"/api/runs/{run_id}").json()
        if body["status"] not in ("pending", "running") or time.monotonic() > deadline:
            return body
        time.sleep(0.02)


def start(client, **extra):
    response = client.post("/api/runs", json={**SHORT, **extra})
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("product") / "sandbox.db"
    with make_client(db_path) as client:
        first = start(client, name="Scenario A")
        second = start(client, seed=2, decider="scripted")
        assert wait_for(client, first)["status"] == "complete"
        assert wait_for(client, second)["status"] == "complete"
        yield client, first, second


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path / "sandbox.db") as c:
        yield c


def test_a_name_given_at_the_start_is_kept_and_listed(two_runs):
    """A run started with a name reports it, in its own record and in the list; an unnamed
    run reports null. The name is not part of the stored configuration."""
    client, first, second = two_runs
    body = client.get(f"/api/runs/{first}").json()
    assert body["name"] == "Scenario A"
    assert "name" not in body["config"]
    assert {r["run_id"]: r["name"] for r in client.get("/api/runs").json()} == {
        first: "Scenario A",
        second: None,
    }


def test_a_stored_run_can_be_renamed_and_cleared(two_runs):
    """PATCH sets a name on a finished run and null clears it; an unknown run is 404."""
    client, _, second = two_runs
    assert client.patch(f"/api/runs/{second}", json={"name": "B"}).json()["name"] == "B"
    assert client.get(f"/api/runs/{second}").json()["name"] == "B"
    assert client.patch(f"/api/runs/{second}", json={"name": None}).json()["name"] is None
    assert client.patch("/api/runs/nope", json={"name": "B"}).status_code == 404
    assert client.patch(f"/api/runs/{second}", json={"name": ""}).status_code == 422


def test_a_finished_run_can_be_deleted_with_all_its_rows(client):
    """DELETE removes the run and everything stored with it; a second delete is 404."""
    run_id = start(client, ticks=4)
    assert wait_for(client, run_id)["status"] == "complete"
    assert client.delete(f"/api/runs/{run_id}").status_code == 204
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert all(r["run_id"] != run_id for r in client.get("/api/runs").json())
    assert client.delete(f"/api/runs/{run_id}").status_code == 404


def test_a_name_cleared_during_the_run_stays_cleared(client):
    """A run named at the start, cleared while it runs (after the name was saved), then
    stopped; expected: the stored run has no name."""
    run_id = start(client, ticks=480, name="A")
    deadline = time.monotonic() + POLL_LIMIT_S
    while client.get(f"/api/runs/{run_id}").json()["ticks_done"] < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert client.patch(f"/api/runs/{run_id}", json={"name": None}).status_code == 200
    assert client.post(f"/api/runs/{run_id}/stop").status_code == 202
    assert wait_for(client, run_id)["status"] == "stopped"
    assert client.get(f"/api/runs/{run_id}").json()["name"] is None


def test_stopping_a_run_lists_it_as_stopped_never_complete(client):
    """POST stop on a run in progress is accepted; the run ends stopped with fewer ticks than
    asked for and a reason. Stopping it again is 409, and so is an unknown run 404."""
    run_id = start(client, ticks=480)
    assert client.post(f"/api/runs/{run_id}/stop").status_code == 202
    body = wait_for(client, run_id)
    assert body["status"] == "stopped"
    assert body["ticks_done"] < 480
    assert body["failure_reason"]
    assert client.post(f"/api/runs/{run_id}/stop").status_code == 409
    assert client.post("/api/runs/nope/stop").status_code == 404
    listed = {r["run_id"]: r["status"] for r in client.get("/api/runs").json()}
    assert listed[run_id] == "stopped"


def test_a_finished_run_cannot_be_stopped(two_runs):
    """POST stop on a complete run is 409, and the run stays complete."""
    client, first, _ = two_runs
    assert client.post(f"/api/runs/{first}/stop").status_code == 409
    assert client.get(f"/api/runs/{first}").json()["status"] == "complete"


def test_stopping_one_run_leaves_the_next_one_running(client):
    """Two runs queued at once: stopping the first does not touch the second, which
    completes."""
    long_run = start(client, ticks=480)
    next_run = start(client, ticks=4)
    client.post(f"/api/runs/{long_run}/stop")
    assert wait_for(client, long_run)["status"] == "stopped"
    assert wait_for(client, next_run)["status"] == "complete"


def test_stopping_a_waiting_run_lists_it_as_stopped_at_once(client):
    """A run waiting behind another: stop takes effect without waiting for its turn, so it
    reads stopped straight away, and it never runs once the first run has gone."""
    long_run = start(client, ticks=480)
    deadline = time.monotonic() + POLL_LIMIT_S
    while client.get(f"/api/runs/{long_run}").json()["status"] != "running":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    waiting = start(client, ticks=4)
    assert client.get(f"/api/runs/{waiting}").json()["status"] == "pending"
    assert client.post(f"/api/runs/{waiting}/stop").status_code == 202
    body = client.get(f"/api/runs/{waiting}").json()
    assert body["status"] == "stopped"
    assert body["failure_reason"] == "stopped: stopped before the run started"
    client.post(f"/api/runs/{long_run}/stop")
    assert wait_for(client, long_run)["status"] == "stopped"
    assert wait_for(client, waiting)["ticks_done"] == 0


@pytest.mark.parametrize("start_tick", [8, 500])
def test_a_disruption_that_could_never_happen_is_refused(client, start_tick):
    """A disruption starting at or after the end of an 8-tick run; expected: 400 naming the
    last tick, and no run stored or queued."""
    late = {**ROADBLOCK, "start_tick": start_tick}
    response = client.post("/api/runs", json={**SHORT, "disruptions": [late]})
    assert response.status_code == 400
    assert "ends at tick 7" in response.json()["detail"]
    assert client.get("/api/runs").json() == []


def test_a_disruption_on_the_last_tick_is_allowed(client):
    """Starting on the last tick still happens, even with a duration past the end; expected:
    the run completes."""
    last = {**ROADBLOCK, "start_tick": 7, "duration": 40}
    response = client.post("/api/runs", json={**SHORT, "disruptions": [last]})
    assert response.status_code == 202
    assert wait_for(client, response.json()["run_id"])["status"] == "complete"


def test_a_run_left_running_by_a_crash_is_listed_stopped_on_the_next_start(tmp_path):
    """A stored run still marked running when the server starts: no process is writing it, so
    it reads stopped with a reason, not running forever. A complete run is left alone."""
    path = tmp_path / "r.db"
    with make_client(path) as client:
        first, second = start(client, ticks=4), start(client, ticks=4)
        wait_for(client, first), wait_for(client, second)
    with closing(db.connect_writer(path)) as conn:
        conn.execute("UPDATE runs SET status = 'running' WHERE run_id = ?", (first,))
    with make_client(path) as client:
        crashed = client.get(f"/api/runs/{first}").json()
        assert crashed["status"] == "stopped"
        assert crashed["failure_reason"] == db.INTERRUPTED
        assert client.get(f"/api/runs/{second}").json()["status"] == "complete"


def test_a_run_name_is_saved_while_the_run_is_going(client, tmp_path):
    """A named run mid-way: its name is already in the database, so a crash cannot lose it."""
    run_id = client.post("/api/runs", json={**SHORT, "ticks": 480, "name": "Kept"}).json()["run_id"]
    deadline = time.monotonic() + POLL_LIMIT_S
    while client.get(f"/api/runs/{run_id}").json()["ticks_done"] < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    with closing(db.connect_reader(tmp_path / "sandbox.db")) as conn:
        assert conn.execute("SELECT name FROM runs WHERE run_id = ?", (run_id,)).fetchone() == (
            "Kept",
        )
    client.post(f"/api/runs/{run_id}/stop")
    assert wait_for(client, run_id)["name"] == "Kept"


def test_a_resident_is_described_across_the_whole_run(two_runs):
    """A run with decisions, one resident; expected: one burden value per tick, traits in
    words with no zone trait, no zone field and no respondent id, and every decision and
    memory that agent's own, in tick order."""
    client, _, second = two_runs
    agents = client.get(f"/api/runs/{second}/agents/0").json()
    body = client.get(f"/api/runs/{second}/residents/{agents[0]['agent_id']}").json()
    assert [tick for tick, _ in body["burden"]] == list(range(8))
    assert all(0 <= burden <= 1 for _, burden in body["burden"])
    names = {t["name"] for t in body["traits"]}
    assert "Age" in names and "Zone" not in names
    assert all(not t["value"].isdigit() for t in body["traits"])
    assert "respondent_id" not in json.dumps(body)
    assert "zone" not in body
    ticks = [d["tick"] for d in body["decisions"]]
    assert ticks == sorted(ticks)
    assert all(d["decision"]["agent_id"] == body["agent_id"] for d in body["decisions"])


def test_a_resident_of_a_run_without_decisions_has_none(two_runs):
    """A distance-rule run: burden per tick, no decisions, no memories. An unknown resident
    or run is 404."""
    client, first, _ = two_runs
    body = client.get(f"/api/runs/{first}/residents/0").json()
    assert len(body["burden"]) == 8
    assert body["decisions"] == []
    assert body["memories"] == []
    assert client.get(f"/api/runs/{first}/residents/9999").status_code == 404
    assert client.get("/api/runs/nope/residents/0").status_code == 404


def test_compare_returns_series_and_summaries_for_each_run(two_runs):
    """Two finished runs, in the order asked; expected: each has its index for the whole
    town (scope "all", the only one) and a summary whose mean, peak and final agree with
    that series."""
    client, first, second = two_runs
    response = client.get("/api/compare", params={"runs": [second, first]})
    assert response.status_code == 200
    runs = response.json()["runs"]
    assert [r["run"]["run_id"] for r in runs] == [second, first]
    for entry in runs:
        assert set(entry["index"]) == set(entry["summary"]) == {"all"}
        series, summary = entry["index"]["all"], entry["summary"]["all"]
        values = [v for _, v in series]
        assert summary["mean"] == pytest.approx(sum(values) / len(values))
        assert summary["peak"] == max(values)
        assert series[summary["peak_tick"]][1] == summary["peak"]
        assert summary["final"] == values[-1]
        alone = client.get(f"/api/runs/{entry['run']['run_id']}/report").json()
        assert entry["hit_index"] == alone["hit_index"]  # the headline, as on the report


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"runs": ["only-one"]}, 422),
        ({}, 422),
        ({"runs": ["same", "same"]}, 400),
        ({"runs": [f"r{i}" for i in range(7)]}, 400),
        ({"runs": ["nope", "neither"]}, 404),
    ],
)
def test_compare_refuses_a_bad_list(client, params, status):
    """Fewer than two runs, a repeat, more than six, or unknown runs are refused."""
    assert client.get("/api/compare", params=params).status_code == status


def test_compare_refuses_a_run_cut_short(client):
    """A stopped run cannot be compared: it covers fewer ticks than a finished one."""
    stopped = start(client, ticks=480)
    client.post(f"/api/runs/{stopped}/stop")
    wait_for(client, stopped)
    finished = start(client)
    wait_for(client, finished)
    response = client.get("/api/compare", params={"runs": [finished, stopped]})
    assert response.status_code == 400
    assert "stopped" in response.json()["detail"]


def test_compare_keeps_out_an_invalid_run(two_runs, monkeypatch):
    """A run marked invalid (D7) is refused, as RunInfo says it is left out of comparisons."""
    client, first, second = two_runs
    db_path = client.app.dependency_overrides[get_settings]().database_path
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "UPDATE runs SET flags_json = ? WHERE run_id = ?",
            (json.dumps({"invalid": True}), second),
        )
    try:
        assert client.get("/api/compare", params={"runs": [first, second]}).status_code == 400
    finally:
        with closing(sqlite3.connect(db_path)) as conn, conn:
            conn.execute("UPDATE runs SET flags_json = NULL WHERE run_id = ?", (second,))


def read_zip(response):
    return zipfile.ZipFile(io.BytesIO(response.content))


def test_export_is_a_zip_a_person_can_open(two_runs):
    """A finished 8-tick, 40-agent run's export; expected: a zip named after the run,
    holding its configuration and CSV files: the index has one row per tick (scope "all"),
    the agents file one row per agent per tick and no zone column."""
    client, first, _ = two_runs
    response = client.get(f"/api/runs/{first}/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="Scenario-A.zip"' in response.headers["content-disposition"]
    archive = read_zip(response)
    assert set(archive.namelist()) == {
        "run.json",
        "index.csv",
        "agents.csv",
        "disruptions.csv",
        "decisions.csv",
        "memories.csv",
    }
    about = json.loads(archive.read("run.json"))
    assert about["name"] == "Scenario A" and about["status"] == "complete"
    index = list(csv.DictReader(io.StringIO(archive.read("index.csv").decode())))
    assert len(index) == 8 and {row["scope"] for row in index} == {"all"}
    agents = list(csv.DictReader(io.StringIO(archive.read("agents.csv").decode())))
    assert len(agents) == 8 * 40
    assert list(agents[0]) == ["tick", "agent_id", "place_id", "burden", "lost", "travelled"]
    disruptions = list(csv.DictReader(io.StringIO(archive.read("disruptions.csv").decode())))
    assert disruptions[0]["kind"] == "roadblock"


def test_export_leaves_out_prompts_and_trait_codes(two_runs):
    """NFR-10: nothing in a run with decisions exports its raw replies, prompts, trait codes
    or respondent ids."""
    client, _, second = two_runs
    archive = read_zip(client.get(f"/api/runs/{second}/export"))
    header = archive.read("decisions.csv").decode().splitlines()[0].split(",")
    assert "action" in header
    for private in ("raw_reply", "prompt_hash", "parsed_json"):
        assert private not in header
    everything = "".join(archive.read(n).decode() for n in archive.namelist())
    assert "respondent_id" not in everything


def test_export_of_a_stopped_run_says_it_was_stopped(client):
    """A stopped run exports what it wrote, labelled stopped."""
    run_id = start(client, ticks=480)
    client.post(f"/api/runs/{run_id}/stop")
    body = wait_for(client, run_id)
    archive = read_zip(client.get(f"/api/runs/{run_id}/export"))
    about = json.loads(archive.read("run.json"))
    assert about["status"] == "stopped"
    assert about["ticks_done"] == body["ticks_done"]


def test_export_of_an_unknown_run_is_404(client):
    assert client.get("/api/runs/nope/export").status_code == 404


def test_a_road_closure_runs_through_the_api(client):
    """A straight stretch of road is accepted as a closure and stored with all its tiles; a
    bent one is refused with nothing created."""
    run_id = start(client, disruptions=[CLOSURE])
    body = wait_for(client, run_id)
    assert body["status"] == "complete", body["failure_reason"]
    assert body["config"]["disruptions"][0]["tiles"] == CLOSURE["tiles"]
    # (25, 14) and (24, 15): road tiles that touch only diagonally, so not a straight run
    bent = {**CLOSURE, "tiles": [599, 639]}
    response = client.post("/api/runs", json={**SHORT, "disruptions": [bent]})
    assert response.status_code == 400
    assert "straight run" in response.json()["detail"]


@pytest.mark.parametrize(("width", "height"), [(21, 21), (41, 31)])
def test_a_grid_map_size_reaches_the_map(client, width, height):
    """GET /api/map still draws a grid town of any size the grid can make (stored grid runs
    of other sizes); expected: that size and one tile per square."""
    params = {"layout": "grid", "width": width, "height": height}
    body = client.get("/api/map", params=params).json()
    assert (body["width"], body["height"], len(body["tiles"])) == (width, height, width * height)


def test_new_runs_use_the_fixed_town(client):
    """A run with no map settings, or with the town's own (1, 41, 31), is on town2; expected:
    complete, recorded with layout town2 and no block."""
    for extra in ({}, {"map_seed": 1, "map_width": 41, "map_height": 31}):
        run = wait_for(client, start(client, disruptions=[], ticks=4, **extra))
        assert run["status"] == "complete"
        assert run["config"]["map"] == {"layout": "town2", "seed": 1, "width": 41, "height": 31}


def test_a_run_can_pick_a_street_plan_and_any_building_mix(client):
    """A run on another street plan with a large map seed completes and records both."""
    run = wait_for(
        client, start(client, disruptions=[], ticks=4, map_layout="staggered", map_seed=424242)
    )
    assert run["status"] == "complete"
    assert run["config"]["map"] == {
        "layout": "staggered",
        "seed": 424242,
        "width": 41,
        "height": 31,
    }


@pytest.mark.parametrize("extra", [{"map_width": 31}, {"map_height": 21}, {"map_layout": "grid"}])
def test_other_map_settings_are_refused_and_nothing_is_stored(client, extra):
    """New runs take no other town; expected: a 400 naming the setting, nothing created."""
    r = client.post("/api/runs", json={**SHORT, **extra})
    assert r.status_code == 400 and r.json()["detail"].startswith("setup: ")
    assert next(iter(extra)) in r.json()["detail"] and client.get("/api/runs").json() == []


def test_a_grid_size_the_grid_cannot_make_is_refused(client):
    """Width - 1 must be a multiple of the block size (10): 33 is a 400."""
    assert client.get("/api/map", params={"layout": "grid", "width": 33}).status_code == 400


def test_the_real_table_is_used_when_the_settings_say_so(tmp_path, monkeypatch):
    """RESPONDENTS=real points a run at survey/respondents.csv and the run records it; a
    missing file is a 400, not a silent fallback to the made-up table."""
    from sandbox.api import jobs

    real = tmp_path / "respondents.csv"
    monkeypatch.setattr(jobs, "REAL_PATH", real)
    with make_client(tmp_path / "sandbox.db", respondents="real") as client:
        response = client.post("/api/runs", json=SHORT)
        assert response.status_code == 400
        assert "respondents.csv is missing" in response.json()["detail"]
        real.write_bytes(jobs.SYNTHETIC_PATH.read_bytes())
        run = wait_for(client, start(client, ticks=4))
    assert run["status"] == "complete", run["failure_reason"]
    assert run["config"]["respondents"]["name"] == "respondents.csv"


def test_the_synthetic_table_is_the_default(two_runs):
    """With no setting, an API run records the synthetic table."""
    client, first, _ = two_runs
    config = client.get(f"/api/runs/{first}").json()["config"]
    assert config["respondents"]["name"] == "respondents.synthetic.csv"


def test_the_tick_pause_slows_a_run_without_changing_its_result(tmp_path):
    """TICK_PAUSE_S makes a run take at least the pauses, is not in its configuration, and
    gives the same final state as a run at full speed. Stopping does not wait it out."""
    with make_client(tmp_path / "fast.db") as client:
        fast = wait_for(client, start(client, ticks=4))
    with make_client(tmp_path / "slow.db", tick_pause_s=0.1) as client:
        began = time.monotonic()
        slow = wait_for(client, start(client, ticks=4))
        assert time.monotonic() - began >= 0.3
        long_run = start(client, ticks=480)
        client.post(f"/api/runs/{long_run}/stop")
        assert wait_for(client, long_run)["status"] == "stopped"
    assert "tick_pause_s" not in json.dumps(slow["config"])
    assert slow["config"] == fast["config"]
    fingerprints = []
    for name, body in (("fast.db", fast), ("slow.db", slow)):
        with closing(sqlite3.connect(tmp_path / name)) as conn:
            row = conn.execute(
                "SELECT final_fingerprint FROM runs WHERE run_id = ?", (body["run_id"],)
            ).fetchone()
        fingerprints.append(row[0])
    assert fingerprints[0] and fingerprints[0] == fingerprints[1]


def test_a_version_3_file_is_upgraded_and_keeps_its_runs(tmp_path):
    """A database from before run names: a reader refuses it until it is upgraded, and a
    writer adds the name column and version without touching the runs already stored."""
    path = tmp_path / "old.db"
    with closing(db.connect_writer(path)) as conn:
        conn.execute("ALTER TABLE runs DROP COLUMN name")
        conn.execute("UPDATE schema_meta SET version = 3")
        conn.execute(
            "INSERT INTO runs (run_id, config_json, config_hash, seed, map_seed,"
            " map_fingerprint, code_version) VALUES ('old', '{}', 'h', 1, 1, 'f', 'v')"
        )
    with pytest.raises(db.SchemaVersionError, match="upgrade"):
        db.connect_reader(path)
    with closing(db.connect_writer(path)) as conn:
        assert db.schema_version(conn) == db.SCHEMA_VERSION
        assert conn.execute("SELECT run_id FROM runs").fetchall() == [("old",)]
        db.set_run_name(conn, "old", "kept")
