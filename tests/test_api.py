import time
import typing
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import sandbox
from sandbox.api import jobs, schemas
from sandbox.api.app import create_app
from sandbox.core import traffic
from sandbox.domain.actions import Action
from sandbox.domain.citymap import (
    GRID_BLOCK,
    GRID_HEIGHT,
    GRID_WIDTH,
    LAYOUTS,
    PlaceKind,
    generate_map,
    town2_map,
)
from sandbox.domain.decision import CallKind, FailureReason, TriggerKind
from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.domain.routine import Phase, phase_of
from sandbox.domain.town2 import PLACE_NAMES, ROWS, STREETS
from sandbox.providers.models import MODEL_CHOICES
from sandbox.providers.scripted import ScriptedProvider
from sandbox.runner import db, run
from sandbox.runner.scenarios import ROADBLOCK_TILE
from sandbox.settings import Settings, get_settings

CITY = town2_map()
ROADBLOCK = {
    "kind": "roadblock",
    "tiles": [ROADBLOCK_TILE],
    "severity": 0.8,
    "start_tick": 2,
    "duration": 6,
}
SHORT_RUN = {"seed": 1, "agents": 40, "ticks": 12, "disruptions": [ROADBLOCK]}
PARK = next(p.place_id for p in CITY.places if p.kind == PlaceKind.PARK)
CONSTRUCTION = {
    "kind": "construction",
    "place_id": next(p.place_id for p in CITY.places if p.kind != PlaceKind.PARK),
    "severity": 0.5,
    "start_tick": 2,
    "duration": 6,
}
DAY_TICK = next(t for t in range(12) if phase_of(t) != Phase.NIGHT)
NIGHT_TICK = next(t for t in range(12) if phase_of(t) == Phase.NIGHT)
POLL_LIMIT_S = 60
FAKE_KEY = "sk-or-test-not-a-real-key"


def app_settings(db_path, **overrides):
    """Settings for a test app: `db_path`, call logs beside it, and no key or model from the
    environment (so a test never makes a live call)."""
    values = {
        "database_path": db_path,
        "call_log_dir": db_path.parent / "calls",
        "openrouter_api_key": None,
        "sim_model": None,
        **overrides,
    }
    return Settings(_env_file=None, **values)


def make_client(db_path, **overrides):
    """A client whose app writes and reads `db_path`, never the configured data/ file."""
    app = create_app()
    settings = app_settings(db_path, **overrides)
    app.dependency_overrides[get_settings] = lambda: settings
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


def test_map_defaults_to_town2_with_street_and_place_names():
    body = TestClient(create_app()).get("/api/map").json()
    town = town2_map()
    assert set(body) == {"width", "height", "tiles", "places", "streets"}
    assert (body["width"], body["height"]) == (41, 31)
    assert body["tiles"] == [int(t) for t in town.tiles]
    letters = {ch: [] for ch in STREETS}
    for i, ch in enumerate("".join(ROWS)):
        if ch in letters:
            letters[ch].append(i)
    assert body["streets"] == [{"name": STREETS[k], "tiles": v} for k, v in letters.items()]
    named = {town.tile(x, y): n for (x, y), (n, _) in PLACE_NAMES.items()}
    assert {p["building"]: p["name"] for p in body["places"] if "name" in p} == named


@pytest.mark.parametrize(
    ("params", "city"),
    [
        (
            {"layout": "grid", "seed": 1, "width": 31, "height": 21, "block": 10},
            generate_map(1, GRID_WIDTH, GRID_HEIGHT, GRID_BLOCK),
        ),
        ({"layout": "grid", "seed": 1, "width": 41, "height": 31, "block": 5}, generate_map(1)),
    ],
)
def test_an_old_run_gets_its_grid_map_exactly_as_before(params, city):
    body = TestClient(create_app()).get("/api/map", params=params).json()
    assert set(body) == {"width", "height", "block", "tiles", "places"}
    assert body["tiles"] == [int(t) for t in city.tiles] and body["block"] == params["block"]
    assert all(set(p) == {"place_id", "kind", "building", "entrances"} for p in body["places"])


@pytest.mark.parametrize("params", [{"seed": 0}, {"width": 31}, {"block": 5}])
def test_town2_map_refuses_other_settings(params):
    r = TestClient(create_app()).get("/api/map", params={"layout": "town2", **params})
    assert r.status_code == 400 and r.json()["detail"].startswith("setup: ")


def test_an_unknown_layout_is_a_422():
    assert TestClient(create_app()).get("/api/map", params={"layout": "town3"}).status_code == 422


def test_names_never_reach_the_engine():
    """Only the API reads the names, so they cannot reach a prompt or a result."""
    src = Path(sandbox.__file__).parent
    allowed = {src / "api" / "app.py", src / "domain" / "town2.py"}
    for path in src.rglob("*.py"):
        if path not in allowed:
            text = path.read_text(encoding="utf-8")
            assert "STREETS" not in text and "PLACE_NAMES" not in text, path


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


def test_index_has_every_tick_for_the_whole_town(finished):
    """GET the index of the 12-tick run; expected: one scope, "all", with [tick, value]
    pairs for ticks 0-11, every value 0-100."""
    client, run_id, _ = finished
    body = client.get(f"/api/runs/{run_id}/index").json()
    assert set(body) == {"all"}
    for series in body.values():
        assert [tick for tick, _ in series] == list(range(12))
        assert all(0 <= value <= 100 for _, value in series)


def test_day_frame_has_one_position_per_agent_per_step(finished):
    """A day tick's frame has one step per movement step and one position per agent (the
    40 residents, then the 30 traffic-only); a position >= 0 is a road tile, a negative one
    is -1 - place_id. A resident shown inside a place at the last step is in the place its
    agent row records."""
    client, run_id, _ = finished
    response = client.get(f"/api/runs/{run_id}/frames/{DAY_TICK}")
    assert response.status_code == 200
    body = response.json()
    assert body["tick"] == DAY_TICK and "headings" not in body
    assert len(body["steps"]) == traffic.STEPS
    assert all(len(step) == 70 for step in body["steps"])
    for step in body["steps"]:
        for pos in step:
            assert pos in CITY.roads if pos >= 0 else 0 <= -1 - pos < len(CITY.places)
    agents = client.get(f"/api/runs/{run_id}/agents/{DAY_TICK}").json()
    for pos, agent in zip(body["steps"][-1][:40], agents, strict=True):
        if pos < 0:
            assert -1 - pos == agent["place_id"]


def test_night_tick_has_no_frame(finished):
    """A night tick has no movement frame: 404."""
    client, run_id, _ = finished
    assert client.get(f"/api/runs/{run_id}/frames/{NIGHT_TICK}").status_code == 404


def test_agents_endpoint_lists_every_agent(finished):
    """GET the agents at a day tick; expected: the 40 agents in id order, each with its
    place, a burden 0-1, a lost-step count and a travelled flag, and no zone."""
    client, run_id, _ = finished
    response = client.get(f"/api/runs/{run_id}/agents/{DAY_TICK}")
    assert response.status_code == 200
    agents = response.json()
    assert [a["agent_id"] for a in agents] == list(range(40))
    assert all(0 <= a["burden"] <= 1 and a["lost"] >= 0 for a in agents)
    assert any(a["travelled"] for a in agents)
    assert set(agents[0]) == {"agent_id", "place_id", "burden", "lost", "travelled"}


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
        ({"disruptions": [ROADBLOCK, {**ROADBLOCK, "start_tick": 20}]},
         "placement: two disruptions can't share a tile"),
        ({"disruptions": [{**CONSTRUCTION, "place_id": PARK}]},
         "placement: construction can't go on a park"),
    ],
)  # fmt: skip
def test_refused_runs_return_400_and_create_nothing(fresh, body, reason):
    """A roadblock on a building, a roadblock of two tiles, construction naming tiles, two
    disruptions on one tile, or construction on a park is refused with 400 and the runner's
    reason; no run is queued or stored."""
    client, _ = fresh
    response = client.post("/api/runs", json=body)
    assert response.status_code == 400
    assert response.json()["detail"].startswith(reason)
    assert client.get("/api/runs").json() == []


@pytest.mark.parametrize(
    "path", ["/api/runs/nope", "/api/runs/nope/index", "/api/runs/nope/frames/1",
             "/api/runs/nope/agents/1", "/api/runs/nope/decisions/1", "/api/runs/nope/stats"],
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
        {"decider": "replay"},
        {"decider": "gpt"},
        {"activation": "half"},
        {"spend_cap": 0},
        {"decider": "live", "model": "a/" + "b" * 120},
    ],
)
def test_out_of_range_requests_are_422(fresh, body):
    """Agents above 200 or below 1, ticks outside 1-480, a non-integer seed, an unknown
    field, a severity above 1, an unknown kind, a zero duration, a replay or unknown
    decider, an unknown activation, a spend cap of 0 or a model id over 120 characters fail
    validation (422) before any check runs; nothing is queued or stored."""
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


# Stage 3: decisions ----------------------------------------------------------------------

DECISION_COLUMNS = (
    "tick, agent_id, call_kind, attempt, trigger_kind, origin_tick, action, target,"
    " utterance, rationale, delta_raw, delta_clamped, delta_charged, burden_channel,"
    " failure_reason, injected"
)


def stored_decisions(db_path, run_id):
    """Every `decisions` row of a run as a dict, by tick, agent, call kind and attempt."""
    names = [c.strip() for c in DECISION_COLUMNS.split(",")]
    with closing(db.connect_reader(db_path)) as conn:
        rows = conn.execute(
            f"SELECT {DECISION_COLUMNS} FROM decisions WHERE run_id = ?"
            " ORDER BY tick, agent_id, call_kind, attempt",
            (run_id,),
        ).fetchall()
    return [dict(zip(names, r, strict=True)) for r in rows]


@pytest.fixture(scope="module")
def decided(tmp_path_factory):
    """A rule-pipeline run started through the API, and a scripted run whose every reply
    is unparseable (stored directly; the API cannot take a provider), in one database."""
    db_path = tmp_path_factory.mktemp("decided") / "sandbox.db"
    with make_client(db_path) as client:
        response = client.post("/api/runs", json={**SHORT_RUN, "decider": "rule"})
        assert response.status_code == 202
        rule_id = response.json()["run_id"]
        assert wait_for(client, rule_id)["status"] == "complete"
        block = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 2, 6, tuple(ROADBLOCK["tiles"]))
        bad_id = run.start_run(
            db_path,
            run.RunConfig(n_ticks=12, disruptions=(block,), decider="scripted"),
            provider=ScriptedProvider(lambda request: "not json"),
            settings=app_settings(db_path),
        )
        yield client, db_path, rule_id, bad_id


def test_rule_run_reports_its_decider(decided):
    """A run started with decider "rule" is listed and read back with decider "rule", no
    model, not invalid, and a decision block in its stored configuration."""
    client, _, rule_id, _ = decided
    info = client.get(f"/api/runs/{rule_id}").json()
    assert (info["decider"], info["model"], info["invalid"]) == ("rule", None, False)
    assert info["config"]["decision"]["decider"] == "rule"
    listed = {r["run_id"]: r for r in client.get("/api/runs").json()}
    assert listed[rule_id]["decider"] == "rule" and listed[rule_id]["invalid"] is False


def test_stage2_run_has_no_decisions(finished):
    """A run without a decider reports decider "none", is not invalid, has no decisions at
    any tick and zero decision stats."""
    client, run_id, summary = finished
    assert (summary["decider"], summary["model"], summary["invalid"]) == ("none", None, False)
    for tick in range(12):
        response = client.get(f"/api/runs/{run_id}/decisions/{tick}")
        assert response.status_code == 200 and response.json() == []
    stats = client.get(f"/api/runs/{run_id}/stats").json()
    assert stats["decider"] == "none"
    assert stats["decisions"] == stats["calls"] == stats["reflections"] == 0
    assert stats["lost_rate"] == 0 and stats["invalid"] is False


def test_decisions_are_the_last_attempt_per_agent_and_call_kind(decided):
    """For every tick, the decisions endpoint gives one entry per (agent, call kind) with a
    stored row at that tick, in agent order, and each entry's fields are that pair's last
    attempt: action, target, utterance, rationale, upset raw/applied, charge, channel and
    failure. Every applied onset entry with a burden channel has a charge."""
    client, db_path, rule_id, _ = decided
    rows = stored_decisions(db_path, rule_id)
    assert rows, "the rule run made no calls"
    last = {(r["tick"], r["agent_id"], r["call_kind"]): r for r in rows}
    seen = 0
    for tick in range(12):
        entries = client.get(f"/api/runs/{rule_id}/decisions/{tick}").json()
        keys = [(tick, e["agent_id"], e["call_kind"]) for e in entries]
        assert keys == sorted(k for k in last if k[0] == tick)
        for e, key in zip(entries, keys, strict=True):
            row = last[key]
            assert e["attempt"] == row["attempt"]
            assert e["trigger_kind"] == row["trigger_kind"]
            assert e["action"] == row["action"] and e["target"] == row["target"]
            assert e["utterance"] == row["utterance"] and e["rationale"] == row["rationale"]
            assert e["upset_raw"] == row["delta_raw"]
            assert e["upset_applied"] == row["delta_clamped"]
            assert e["charged"] == row["delta_charged"]
            assert e["burden_channel"] == bool(row["burden_channel"])
            assert e["failure_reason"] == row["failure_reason"]
            assert "zone" not in e
            if e["burden_channel"]:
                assert e["outcome"] == "applied" and e["charged"] is not None
        seen += len(entries)
    assert seen == len(last)


def test_reflections_carry_their_text(decided):
    """A reflection entry has no trigger, action or upset; its text is in rationale."""
    client, _, rule_id, _ = decided
    entries = [
        e
        for tick in range(12)
        for e in client.get(f"/api/runs/{rule_id}/decisions/{tick}").json()
        if e["call_kind"] == "reflect"
    ]
    assert entries, "the rule run made no reflections"
    for e in entries:
        assert e["trigger_kind"] is None and e["action"] is None and e["upset_raw"] is None
        assert e["rationale"] and e["outcome"] == "applied"


def test_stats_match_the_stored_decisions(decided):
    """The stats endpoint gives the runner's own D7 accounting (run.decision_stats) for the
    rule run, with its decider: decisions, nothing lost, reflections, calls, zero cost."""
    client, db_path, rule_id, _ = decided
    with closing(db.connect_reader(db_path)) as conn:
        expected = run.decision_stats(conn, rule_id)
    stats = client.get(f"/api/runs/{rule_id}/stats").json()
    assert {k: stats[k] for k in expected} == expected
    assert stats["decider"] == "rule" and stats["invalid"] is False
    assert stats["decisions"] > 0 and stats["lost"] == 0 and stats["cost"] == 0
    assert stats["output_fallback"] is False


def test_run_with_failing_replies_is_flagged_invalid(decided):
    """A run whose every reply is unparseable loses every decision: the run list and its
    info mark it invalid, and its stats show a lost rate of 1."""
    client, _, _, bad_id = decided
    listed = {r["run_id"]: r for r in client.get("/api/runs").json()}
    assert listed[bad_id]["invalid"] is True and listed[bad_id]["decider"] == "scripted"
    assert client.get(f"/api/runs/{bad_id}").json()["invalid"] is True
    stats = client.get(f"/api/runs/{bad_id}/stats").json()
    assert stats["invalid"] is True and stats["lost_rate"] == 1.0
    assert stats["lost"] == stats["decisions"] > 0
    assert stats["reflections_lost"] == stats["reflections"]


def test_failed_call_is_requeued_then_lost_with_its_attempts(decided):
    """In the failing run, an onset call fails its first attempt and its repair (outcome
    "requeued", 2 attempts) and its re-queue at the next tick fails too (attempt 3, outcome
    "lost", 3 attempts, two earlier parse errors)."""
    client, db_path, _, bad_id = decided
    rows = stored_decisions(db_path, bad_id)
    first = next(r for r in rows if r["trigger_kind"] == "onset" and r["attempt"] == 1)
    tick, agent = first["tick"], first["agent_id"]
    at_onset = client.get(f"/api/runs/{bad_id}/decisions/{tick}").json()
    entry = next(e for e in at_onset if e["agent_id"] == agent and e["call_kind"] == "decide")
    assert (entry["attempt"], entry["attempts"], entry["outcome"]) == (2, 2, "requeued")
    assert entry["failure_reason"] == "parse_error"
    assert entry["earlier_failures"] == ["parse_error"] and entry["action"] is None
    after = client.get(f"/api/runs/{bad_id}/decisions/{tick + 1}").json()
    entry = next(e for e in after if e["agent_id"] == agent and e["call_kind"] == "decide")
    assert (entry["attempt"], entry["attempts"], entry["outcome"]) == (3, 3, "lost")
    assert entry["origin_tick"] == tick
    assert entry["earlier_failures"] == ["parse_error", "parse_error"]


def test_a_call_whose_requeue_never_came_shows_lost(fresh):
    """A failing run whose roadblock ends on its last tick (8): the "ended" calls there fail
    and their re-queue never comes. Expected: those show "lost", not "requeued", and the
    decide entries shown lost equal the run's D7 lost count."""
    client, db_path = fresh
    block = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 2, 6, tuple(ROADBLOCK["tiles"]))
    bad_id = run.start_run(
        db_path,
        run.RunConfig(n_ticks=9, disruptions=(block,), decider="scripted"),
        provider=ScriptedProvider(lambda request: "not json"),
        settings=app_settings(db_path),
    )
    shown = [
        e
        for tick in range(9)
        for e in client.get(f"/api/runs/{bad_id}/decisions/{tick}").json()
        if e["call_kind"] == "decide"
    ]
    assert any(e["outcome"] == "lost" and e["attempt"] < 3 for e in shown)
    lost = client.get(f"/api/runs/{bad_id}/stats").json()["lost"]
    assert sum(e["outcome"] == "lost" for e in shown) == lost


def test_injected_attempt_is_marked_on_its_repaired_decision(fresh):
    """A run with an injected garbled first attempt for agent 0 at tick 2 (the lowest agent
    id the roadblock's onset reaches on the one-town map); expected: that call shows as applied
    after a repair, with 2 attempts, the garble's failure as an earlier failure, and
    injected set, and no other entry is marked injected."""
    client, db_path = fresh
    block = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 2, 6, tuple(ROADBLOCK["tiles"]))
    run_id = run.start_run(
        db_path,
        run.RunConfig(n_ticks=4, disruptions=(block,), decider="rule", inject=((2, 0),)),
        settings=app_settings(db_path),
    )
    entries = client.get(f"/api/runs/{run_id}/decisions/2").json()
    entry = next(e for e in entries if e["agent_id"] == 0 and e["call_kind"] == "decide")
    assert entry["injected"] is True and entry["outcome"] == "applied"
    assert entry["attempts"] == 2 and len(entry["earlier_failures"]) == 1
    assert not any(e["injected"] for e in entries if e["agent_id"] != 0)


def test_models_lists_known_models_and_the_key_state(tmp_path):
    """GET /api/models gives the default model first (the D1 default without SIM_MODEL,
    else SIM_MODEL), every model with capability flags, the spend cap, and whether a key is
    set, never the key itself."""
    with make_client(tmp_path / "a.db") as client:
        body = client.get("/api/models").json()
    assert body["default_model"] == run.DEFAULT_MODEL == body["models"][0]
    assert body["models"] == list(MODEL_CHOICES) and len(body["models"]) == 4
    assert all(body["model_labels"]) and len(body["model_labels"]) == 4
    assert body["default_traffic"] == schemas.RunRequest().traffic
    assert body["live_key_set"] is False and body["spend_cap_usd"] == 2.0
    with make_client(tmp_path / "b.db", openrouter_api_key=FAKE_KEY, sim_model="x/y") as client:
        response = client.get("/api/models")
    body = response.json()
    assert body["default_model"] == "x/y" and body["models"] == list(MODEL_CHOICES)
    assert body["live_key_set"] is True and FAKE_KEY not in response.text


def test_a_model_outside_the_list_is_refused(tmp_path):
    with make_client(tmp_path / "a.db", openrouter_api_key=FAKE_KEY) as client:
        r = client.post("/api/runs", json={"decider": "live", "model": "x/y"})
    assert r.status_code == 400 and "not one of the models offered" in r.text


def test_live_run_without_a_key_is_400(fresh):
    """A live run when no OpenRouter key is set is refused with 400 and an "auth: " reason
    naming the setting; nothing is queued or stored."""
    client, _ = fresh
    response = client.post("/api/runs", json={**SHORT_RUN, "decider": "live"})
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail.startswith("auth: ") and "OPENROUTER_API_KEY" in detail
    assert client.get("/api/runs").json() == []


@pytest.mark.parametrize(
    "body",
    [
        {"decider": "rule", "model": "deepseek/deepseek-v4.1-flash"},
        {"decider": "none", "activation": "full"},
        {"decider": "none", "memory": False},
    ],
)
def test_decision_options_without_their_decider_are_400(fresh, body):
    """A model for a non-live decider, or full activation or memory off without a decider,
    is refused with a "setup: " 400; nothing is queued or stored."""
    client, _ = fresh
    response = client.post("/api/runs", json={**SHORT_RUN, **body})
    assert response.status_code == 400 and response.json()["detail"].startswith("setup: ")
    assert client.get("/api/runs").json() == []


@pytest.mark.parametrize("model", ["gpt-4o", "deepseek v4", "a/b/c", "/x", "x/", "a/b:"])
def test_malformed_model_id_is_refused(tmp_path, model):
    """With a key set, a live request naming a malformed model id (no provider prefix, a
    space, two slashes, an empty part) is refused with a "setup: " error, before any run
    could start (checked without the queue, so no call can be made)."""
    settings = app_settings(tmp_path / "s.db", openrouter_api_key=FAKE_KEY)
    body = schemas.RunRequest(decider="live", model=model)
    with pytest.raises(jobs.RequestError, match="^setup: "):
        jobs.check_request(body, settings)


def test_live_request_defaults_its_model_and_spend_cap(tmp_path):
    """With a key set, a live request without a model or cap gets the D1 default model (or
    SIM_MODEL when set) and the configured $2 spend cap; a named model and cap are kept,
    and an OpenRouter variant suffix is accepted. No run is started."""
    settings = app_settings(tmp_path / "s.db", openrouter_api_key=FAKE_KEY)
    config = jobs.check_request(schemas.RunRequest(decider="live"), settings)
    assert (config.decider, config.model, config.spend_cap) == ("live", run.DEFAULT_MODEL, 2.0)
    named = schemas.RunRequest(decider="live", model="qwen/qwen3.8-flash", spend_cap=1)
    config = jobs.check_request(named, settings)
    assert (config.model, config.spend_cap) == ("qwen/qwen3.8-flash", 1.0)
    with_sim = app_settings(tmp_path / "s.db", openrouter_api_key=FAKE_KEY, sim_model="a/b")
    assert jobs.check_request(schemas.RunRequest(decider="live"), with_sim).model == "a/b"
    offline = jobs.check_request(schemas.RunRequest(decider="rule"), settings)
    assert (offline.model, offline.spend_cap, offline.activation) == (None, None, "gated")


@pytest.mark.parametrize(
    ("literal", "values"),
    [
        (schemas.CallKind, {k.value for k in CallKind}),
        (schemas.TriggerKind, {k.value for k in TriggerKind}),
        (schemas.ActionKind, {a.value for a in Action}),
        (schemas.FailureReason, {f.value for f in FailureReason}),
        (schemas.Decider, set(run.DECIDERS)),
        (schemas.Activation, set(run.ACTIVATIONS)),
        (schemas.RequestDecider, set(run.DECIDERS) - {"replay"}),
        (schemas.Layout, set(LAYOUTS)),
    ],
)
def test_api_literals_match_the_engine_enums(literal, values):
    """Each Stage 3 literal in the API models lists exactly the engine's values, so the
    generated TypeScript types cannot drift from what the runner stores."""
    assert set(typing.get_args(literal)) == values
