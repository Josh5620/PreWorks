import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from sandbox.core import traffic
from sandbox.core.state import WorldConfig, WorldState, initial_state
from sandbox.core.step import step
from sandbox.domain import burden
from sandbox.domain.citymap import generate_map, town2_map
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.domain.population import sample_population
from sandbox.domain.routine import Phase, assign_destinations, phase_of
from sandbox.runner import readers, run
from sandbox.runner.db import connect_writer
from sandbox.runner.frames import InPlace, OnRoad
from sandbox.runner.run import RunConfig, config_hash, start_run
from sandbox.runner.scenarios import ROADBLOCK_TILE
from sandbox.tables import load_respondents

GRID31 = dict(map_layout="grid", map_width=31, map_height=21, map_block=10)
TOWN2 = dict(map_layout="town2", map_width=41, map_height=31, map_block=None)
CITY = generate_map(1, 31, 21, 10)
ROADBLOCK = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 4, 24, (CITY.tile(15, 10),))
CONFIG = RunConfig(
    seed=1, n_agents=40, n_traffic=30, n_ticks=120, disruptions=(ROADBLOCK,),
    reach=burden.WIDE_REACH, tuning=burden.LEGACY_TUNING, **GRID31,
)  # fmt: skip
# 40 synthetic agents (committed table) and 30 traffic-only, 120 ticks, the 31 x 21 grid town
# and the wide reach (explicit: grid runs must still replay exactly, NFR-01), roadblock at
# (15, 10) from tick 4 for 24 ticks at severity 0.8; no model.
COMMITTED_FINGERPRINT = "c72df3b8efa7c4fe11ffa3dab73885b97e297fe924208aa5fa3476a725ae8d20"
# The same run on town2, the town new runs use, roadblock at ROADBLOCK_TILE (20, 15).
TOWN2_COMMITTED_FINGERPRINT = "f0bb310c133a7cfc19fb756f38d6da3fc14aca8af7ca0da92c5ecb981ab360be"
# The same town2 run on the near reach new runs use (2026-11-20).
TOWN2_NEAR_FINGERPRINT = "3fc216b9b3e13ee657b4913e7e4aaf85730d6d5e3c4a6da5ec1e57f54f6ed1f1"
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
        assert count(conn, "agents", run_id) == 40  # traffic-only agents are not stored
        assert count(conn, "checkpoints", run_id) == 1
        assert count(conn, "stimuli", run_id) > 0


def test_runner_matches_the_bare_tick_loop(completed):
    """The stored run ends where calling step() 120 times in memory ends: the runner adds
    storage and nothing else."""
    specs = tuple(sample_population(load_respondents(), 40, 1))
    everyone = assign_destinations(CITY, specs, 1, 30)
    dests, traffic_dests = tuple(everyone[:40]), tuple(everyone[40:])
    cfg = WorldConfig(CITY, specs, dests, (ROADBLOCK,), 1, 120, traffic=traffic_dests)
    state = initial_state(cfg)
    while state.tick < cfg.n_ticks:
        state, _ = step(cfg, state)
    assert state.fingerprint() == summary(*completed).final_fingerprint


def test_index_rows_for_every_tick_of_the_town(completed):
    """The stored 120-tick run's index for the whole town; expected: a value 0-100 for every
    tick."""
    path, run_id = completed
    with readers.open_reader(path) as conn:
        series = readers.index_series(conn, run_id)
    assert [p.tick for p in series] == list(range(120))
    assert all(0 <= p.value <= 100 for p in series)


def test_every_day_tick_has_a_frame_that_decodes(completed):
    """Every day tick has a frame of 60 steps by 100 agents (40 residents, then 60
    traffic-only) that decodes; night ticks have none. After the last step every resident's
    frame position is its stored place or road."""
    path, run_id = completed
    day_ticks = [t for t in range(120) if phase_of(t) != Phase.NIGHT]
    with readers.open_reader(path) as conn:
        for tick in range(120):
            positions = readers.frames_for_tick(conn, run_id, tick)
            if tick not in day_ticks:
                assert positions is None
                continue
            assert len(positions) == traffic.STEPS
            assert all(len(row) == 70 for row in positions)
            assert all(isinstance(p, OnRoad | InPlace) for row in positions for p in row)
            rows = readers.agent_rows(conn, run_id, tick)
            for p, row in zip(positions[-1][:40], rows, strict=True):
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
        last = readers.run_summary(conn, run_id).last_tick
    [(tick, state_json, fingerprint)] = rows
    state = WorldState.from_json(state_json)
    assert tick == last and state.tick == tick + 1 and state.fingerprint() == fingerprint
    assert fingerprint == COMMITTED_FINGERPRINT


def test_a_run_stored_without_a_block_size_keeps_the_earlier_town():
    """A configuration stored before runs recorded their road spacing reads back with a road
    every 5 tiles and rebuilds that town; a 31 x 21 grid record stores 10; expected: 5, the
    earlier town's fingerprint, and 10 for the grid record."""
    record = run.config_dict(CONFIG, run._file_sha256(CONFIG.respondents_path))
    assert record["map"]["block"] == 10
    old = {**record, "map": {"seed": 1, "width": 41, "height": 31}}
    assert run.run_config_from_record(old).map_block == 5
    assert run._generate(old).fingerprint() == generate_map(1).fingerprint()


def test_a_run_stored_without_a_tuning_keeps_the_legacy_rules():
    """A record with no "tuning" key (every run before 2026-12-01) reads back as the legacy
    tuning, and a legacy config writes no key, so old hashes are unchanged; expected:
    legacy for the old record, no key written."""
    sha = run._file_sha256(CONFIG.respondents_path)
    assert run._record_tuning({}) == burden.LEGACY_TUNING
    old = run.config_dict(replace(CONFIG, tuning=burden.LEGACY_TUNING), sha)
    assert "tuning" not in old
    assert run.run_config_from_record(old).tuning == burden.LEGACY_TUNING


def test_tuning_round_trips_through_the_record():
    """A run's tuning is stored in its record and read back unchanged; expected: equal."""
    sha = run._file_sha256(CONFIG.respondents_path)
    cfg = replace(RunConfig(), tuning=burden.Tuning(True, 1.0))
    assert run.run_config_from_record(run.config_dict(cfg, sha)).tuning == cfg.tuning


def test_new_runs_use_the_tuned_rules():
    """New runs default to the tuned rules; expected: TUNED."""
    assert RunConfig().tuning == burden.TUNED


def test_a_run_stored_without_a_reach_keeps_the_wide_reach():
    """New runs record the near reach; a record with no "reach" key (every run before
    2026-11-20) reads back as the wide reach, and a wide-reach config still writes no key, so
    its hash is unchanged; expected: near in a new record, wide for the old one."""
    sha = run._file_sha256(CONFIG.respondents_path)
    new = run.config_dict(RunConfig(), sha)
    assert new["reach"] == {"radius_base": 4, "radius_per_severity": 4, "street_max": 2,
                            "nearby_max": 4}  # fmt: skip
    assert run.run_config_from_record(new).reach == burden.NEAR_REACH
    old = run.config_dict(CONFIG, sha)
    assert "reach" not in old
    assert run.run_config_from_record(old).reach == burden.WIDE_REACH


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
            series = readers.index_series(conn, "live")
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


def test_cli_run_and_export(tmp_path, capsys):
    """The command line runs a short run and prints its id, status and fingerprint."""
    from sandbox.runner.__main__ import main

    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "run", "--ticks", "8", "--run-id", "cli"]) == 0
    out = capsys.readouterr().out
    assert "run id: cli" in out and "status: complete" in out and "final fingerprint: " in out
    args = ["--db", db, "run", "--ticks", "4", "--run-id", "off", "--no-distance-rule"]
    assert main(args) == 0
    assert summary(db, "off").config["distance_rule"] is False
    assert summary(db, "cli").config["distance_rule"] is True
    assert summary(db, "cli").config["map"]["layout"] == "town2"


@pytest.mark.parametrize(
    "reach, fingerprint",
    [
        (burden.WIDE_REACH, TOWN2_COMMITTED_FINGERPRINT),
        (burden.NEAR_REACH, TOWN2_NEAR_FINGERPRINT),
    ],
)
def test_a_town2_run_matches_its_committed_fingerprint(db_path, reach, fingerprint):
    """The committed run on town2 with its roadblock at the centre road tile, on the wide
    reach stored town2 runs used and on the near reach new runs use; expected: complete with
    the committed town2 fingerprint for each."""
    roadblock = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 4, 24, (ROADBLOCK_TILE,))
    cfg = RunConfig(
        seed=1,
        n_agents=40,
        n_traffic=30,
        n_ticks=120,
        disruptions=(roadblock,),
        reach=reach,
        tuning=burden.LEGACY_TUNING,
    )
    start_run(db_path, cfg, run_id="t2full")
    s = summary(db_path, "t2full")
    assert (s.status, s.final_fingerprint) == ("complete", fingerprint)


def test_a_grid_record_is_unchanged_and_round_trips():
    cfg = RunConfig(**GRID31)
    sha = run._file_sha256(cfg.respondents_path)
    record = run.config_dict(cfg, sha)
    assert record["map"] == {"seed": 1, "width": 31, "height": 21, "block": 10}
    assert run.config_dict(run.run_config_from_record(record), sha) == record


def test_a_town2_record_names_its_layout_and_has_no_block():
    cfg = RunConfig(**TOWN2)
    sha = run._file_sha256(cfg.respondents_path)
    record = run.config_dict(cfg, sha)
    assert record["map"] == {"layout": "town2", "seed": 1, "width": 41, "height": 31}
    assert run.config_dict(run.run_config_from_record(record), sha) == record
    assert run._generate(record) == town2_map()


@pytest.mark.parametrize(
    "bad", [dict(map_layout="town3"), dict(GRID31, map_block=None), dict(TOWN2, map_block=10)]
)
def test_a_config_with_a_wrong_layout_is_refused(bad):
    with pytest.raises(ValueError):
        RunConfig(**bad)


def test_a_town2_run_stores_the_town2_map(db_path):
    start_run(db_path, RunConfig(n_ticks=8, **TOWN2), run_id="t2")
    assert summary(db_path, "t2").status == "complete"
    with readers.open_reader(db_path) as conn:
        stored = conn.execute("SELECT map_fingerprint FROM runs WHERE run_id = 't2'").fetchone()[0]
    assert stored == town2_map().fingerprint()
