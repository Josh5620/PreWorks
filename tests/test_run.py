import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from sandbox.core import traffic
from sandbox.core.state import WorldConfig, WorldState, initial_state
from sandbox.core.step import step
from sandbox.domain.citymap import generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.domain.population import sample_population
from sandbox.domain.routine import Phase, assign_destinations, phase_of
from sandbox.runner import readers, run
from sandbox.runner.db import connect_writer
from sandbox.runner.export import export_run
from sandbox.runner.frames import InPlace, OnRoad
from sandbox.runner.run import RunConfig, config_hash, start_run
from sandbox.tables import load_respondents

CITY = generate_map(1)
ROADBLOCK = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 4, 24, (CITY.tile(20, 15),))
CONFIG = RunConfig(seed=1, n_agents=40, n_ticks=120, disruptions=(ROADBLOCK,))
# 40 synthetic agents (committed table), 120 ticks, generate_map(1), roadblock at (20, 15)
# from tick 4 for 24 ticks at severity 0.8; no model.
COMMITTED_FINGERPRINT = "f0dabf76534ec718084d32f5b948fefacffdf4f46f736c7c87ead21eaeb23be3"
SETUP_AND_TICK_TABLES = (
    "places", "agents", "disruptions", "agent_ticks", "stimuli", "index_series", "frames",
    "checkpoints",
)  # fmt: skip


def count(conn, table, run_id):
    return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id = ?", (run_id,)).fetchone()[0]


@pytest.fixture(scope="module")
def completed(tmp_path_factory):
    path = tmp_path_factory.mktemp("run") / "sandbox.db"
    return path, start_run(path, CONFIG, run_id="full")


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "sandbox.db"


def summary(path, run_id):
    with readers.open_reader(path) as conn:
        return readers.run_summary(conn, run_id)


def test_full_run_completes_with_no_model(completed):
    """A 40-agent, 120-tick run with one roadblock runs to the end without any model: status
    complete, every tick written, one checkpoint (the last) kept, and the committed final
    fingerprint."""
    path, run_id = completed
    s = summary(path, run_id)
    assert (s.status, s.failure_reason, s.last_tick) == ("complete", None, 119)
    assert s.final_fingerprint == COMMITTED_FINGERPRINT
    with readers.open_reader(path) as conn:
        assert count(conn, "agent_ticks", run_id) == 40 * 120
        assert count(conn, "checkpoints", run_id) == 1
        assert count(conn, "stimuli", run_id) > 0


def test_runner_matches_the_bare_tick_loop(completed):
    """The stored run ends where calling step() 120 times in memory ends: the runner adds
    storage and nothing else."""
    specs = tuple(sample_population(load_respondents(), 40, 1))
    cfg = WorldConfig(CITY, specs, tuple(assign_destinations(CITY, specs, 1)), (ROADBLOCK,), 1, 120)
    state = initial_state(cfg)
    while state.tick < cfg.n_ticks:
        state, _ = step(cfg, state)
    assert state.fingerprint() == summary(*completed).final_fingerprint


def test_index_rows_for_every_tick_of_the_town(completed):
    """The stored 120-tick run's index; expected: one scope, "all" (the whole town), with a
    value 0-100 for every tick, and asking for a zone scope is refused with ValueError."""
    path, run_id = completed
    with readers.open_reader(path) as conn:
        table = readers.index_table(conn, run_id)
        with pytest.raises(ValueError):
            readers.index_series(conn, run_id, "inner")
    assert list(table) == list(readers.SCOPES) == ["all"]
    for series in table.values():
        assert [p.tick for p in series] == list(range(120))
        assert all(0 <= p.value <= 100 for p in series)


def test_every_day_tick_has_a_frame_that_decodes(completed):
    """Every day tick has a frame of 60 steps by 40 agents that decodes; night ticks have
    none. After the last step every agent's frame position is its stored place or road."""
    path, run_id = completed
    day_ticks = [t for t in range(120) if phase_of(t) != Phase.NIGHT]
    with readers.open_reader(path) as conn:
        assert readers.frame_ticks(conn, run_id) == day_ticks
        for tick in range(120):
            positions = readers.frames_for_tick(conn, run_id, tick)
            if tick not in day_ticks:
                assert positions is None
                continue
            assert len(positions) == traffic.STEPS
            assert all(len(row) == 40 for row in positions)
            assert all(isinstance(p, OnRoad | InPlace) for row in positions for p in row)
            rows = readers.agent_rows(conn, run_id, tick)
            for p, row in zip(positions[-1], rows, strict=True):
                assert p == InPlace(row.place_id) or (row.late and isinstance(p, OnRoad))


def test_only_the_last_checkpoint_is_kept_and_it_matches_its_fingerprint(completed):
    """A finished run keeps one checkpoint, for its last tick: it holds the state after
    that tick, recomputes to its stored fingerprint, and that is the run's final
    fingerprint."""
    path, run_id = completed
    with readers.open_reader(path) as conn:
        rows = conn.execute(
            "SELECT tick, state_json, fingerprint FROM checkpoints WHERE run_id = ?", (run_id,)
        ).fetchall()
        last = readers.last_tick(conn, run_id)
    [(tick, state_json, fingerprint)] = rows
    state = WorldState.from_json(state_json)
    assert tick == last and state.tick == tick + 1 and state.fingerprint() == fingerprint
    assert fingerprint == COMMITTED_FINGERPRINT


def test_config_hash_is_stable_and_tracks_the_config(completed):
    """The stored config hash is the hash of the run's configuration; a different
    disruption gives a different hash."""
    assert summary(*completed).config_hash == config_hash(CONFIG)
    assert config_hash(CONFIG) == config_hash(replace(CONFIG))
    moved = replace(ROADBLOCK, start_tick=5)
    assert config_hash(replace(CONFIG, disruptions=(moved,))) != config_hash(CONFIG)


def test_invalid_placement_fails_the_run_and_writes_nothing_else(db_path):
    """A roadblock on a building is refused before any setup: the run is recorded as failed
    with a placement reason and has no places, agents, disruptions or ticks."""
    building = CITY.places[0].building
    bad = Disruption(0, DisruptionType.ROADBLOCK, 0.5, 0, 4, (building,))
    with pytest.raises(PlacementError):
        start_run(db_path, replace(CONFIG, disruptions=(bad,)), run_id="bad")
    s = summary(db_path, "bad")
    assert s.status == "failed" and s.failure_reason.startswith("placement: ")
    assert s.last_tick is None and s.final_fingerprint is None
    with readers.open_reader(db_path) as conn:
        assert [count(conn, t, "bad") for t in SETUP_AND_TICK_TABLES] == [0] * 8


def test_gridlock_fails_the_run_and_is_never_complete(db_path, monkeypatch):
    """A GridlockError at tick 10 marks the run failed with a gridlock reason; ticks 0-9 stay
    stored, there is no final fingerprint, and the error is raised."""

    def gridlock_at_10(cfg, state):
        if state.tick == 10:
            raise traffic.GridlockError("no agent moved for 10 steps at tick 10")
        return step(cfg, state)

    monkeypatch.setattr(run, "step", gridlock_at_10)
    with pytest.raises(traffic.GridlockError):
        start_run(db_path, replace(CONFIG, n_ticks=20), run_id="jam")
    s = summary(db_path, "jam")
    assert s.status == "failed" and s.failure_reason.startswith("gridlock: ")
    assert (s.last_tick, s.final_fingerprint) == (9, None)


def test_stop_callback_stops_the_run(db_path):
    """A stop callback that answers yes after tick 5 leaves the run stopped at tick 5."""
    start_run(db_path, replace(CONFIG, n_ticks=12), run_id="halt", stop=lambda t: t == 5)
    s = summary(db_path, "halt")
    assert (s.status, s.last_tick, s.final_fingerprint) == ("stopped", 5, None)
    assert s.failure_reason == "stopped after tick 5"


def test_readers_read_during_a_run_and_never_write(db_path):
    """While an 8-tick run is writing; expected: a reader sees each committed tick (status
    running, the town's index and frames up to that tick) and makes no changes; writes
    through it are refused."""
    seen = []

    def look(tick):
        with readers.open_reader(db_path) as conn:
            s = readers.run_summary(conn, "live")
            series = readers.index_series(conn, "live", "all")
            frame = readers.frames_for_tick(conn, "live", tick)
            rows = readers.agent_rows(conn, "live", tick)
            seen.append((s.status, s.last_tick, len(series), frame is None, len(rows)))
            with pytest.raises(sqlite3.OperationalError):
                conn.execute("UPDATE runs SET status = 'complete'")
            assert conn.total_changes == 0
        return False

    start_run(db_path, replace(CONFIG, n_ticks=8), run_id="live", stop=look)
    assert seen == [
        ("running", t, t + 1, phase_of(t) == Phase.NIGHT, 40) for t in range(7)
    ]  # the stop callback is not asked after the last tick
    assert summary(db_path, "live").status == "complete"


def test_readers_refuse_a_writer_connection(completed):
    """A reader function given a writable connection refuses it instead of reading."""
    path, run_id = completed
    with closing(connect_writer(path)) as conn:
        with pytest.raises(readers.NotReadOnlyError):
            readers.run_summary(conn, run_id)


def test_export_writes_index_and_agent_rows(completed, tmp_path):
    """Export of the stored run; expected: the index (120 ticks, one scope "all") and the
    agent rows (40 x 120) in CSV and JSON Lines, plus the run summary."""
    path, run_id = completed
    files = {p.name: p for p in export_run(path, run_id, tmp_path / "out")}
    assert set(files) == {
        "index_series.csv", "index_series.jsonl", "agent_ticks.csv", "agent_ticks.jsonl",
        "run.json",
    }  # fmt: skip
    lines = {name: p.read_text(encoding="utf-8").splitlines() for name, p in files.items()}
    assert len(lines["index_series.csv"]) == 1 + 120
    assert len(lines["index_series.jsonl"]) == 120
    assert len(lines["agent_ticks.csv"]) == 1 + 40 * 120
    assert len(lines["agent_ticks.jsonl"]) == 40 * 120
    assert lines["agent_ticks.csv"][0].startswith("tick,agent_id,place_id,burden")
    assert COMMITTED_FINGERPRINT in files["run.json"].read_text(encoding="utf-8")


def test_cli_run_and_export(tmp_path, capsys):
    """The command line runs a short run, prints its id, status and fingerprint, and exports
    it."""
    from sandbox.runner.__main__ import main

    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "run", "--ticks", "8", "--run-id", "cli", "--no-gate"]) == 0
    out = capsys.readouterr().out
    assert "run id: cli" in out and "status: complete" in out and "final fingerprint: " in out
    assert main(["--db", db, "export", "cli", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "agent_ticks.csv").is_file()
    args = ["--db", db, "run", "--ticks", "4", "--run-id", "off", "--no-distance-rule"]
    assert main(args) == 0
    assert summary(db, "off").config["distance_rule"] is False
    assert summary(db, "cli").config["distance_rule"] is True
