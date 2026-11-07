import hashlib
import subprocess
import sys
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from sandbox.core.step import step
from sandbox.domain.citymap import TOWN_BLOCK, TOWN_HEIGHT, TOWN_WIDTH, generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.runner import readers, run
from sandbox.runner.db import connect_writer
from sandbox.runner.run import (
    CheckpointMismatchError,
    ConfigMismatchError,
    NotResumableError,
    RunConfig,
    RunNotFoundError,
    resume_run,
    start_run,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CITY = generate_map(1, TOWN_WIDTH, TOWN_HEIGHT, TOWN_BLOCK)
ROADBLOCK = Disruption(0, DisruptionType.ROADBLOCK, 0.8, 4, 24, (CITY.tile(15, 10),))
CONFIG = RunConfig(seed=1, n_agents=40, n_ticks=120, disruptions=(ROADBLOCK,))
SHORT = replace(CONFIG, n_ticks=16)


def summary(path, run_id):
    with readers.open_reader(path) as conn:
        return readers.run_summary(conn, run_id)


def tamper(path, sql, *params):
    with closing(connect_writer(path)) as conn:
        assert conn.execute(sql, params).rowcount == 1


def stopped_at(path, config, k, run_id="r"):
    start_run(path, config, run_id=run_id, stop=lambda t: t == k)
    assert summary(path, run_id).status == "stopped"
    return run_id


# Per-tick tables compared row for row, with the key they are ordered by.
TICK_TABLES = {
    "agent_ticks": "tick, agent_id",
    "stimuli": "tick, agent_id, disruption_id, kind",
    "index_series": "tick, scope",
    "frames": "tick",
}


def rows_digest(path, run_id):
    """SHA-256 over a run's agent_ticks, stimuli, index_series and frames rows (every column
    but run_id, floats at full precision), each table ordered by its key."""
    digest = hashlib.sha256()
    with readers.open_reader(path) as conn:
        for table, key in TICK_TABLES.items():
            columns = [c[1] for c in conn.execute(f"PRAGMA table_info({table})")]
            columns.remove("run_id")
            rows = conn.execute(
                f"SELECT {', '.join(columns)} FROM {table} WHERE run_id = ? ORDER BY {key}",
                (run_id,),
            ).fetchall()
            digest.update(repr((table, columns, rows)).encode())
    return digest.hexdigest()


@pytest.fixture(scope="module")
def reference_db(tmp_path_factory):
    """A database holding the uninterrupted runs "full" and "short"."""
    path = tmp_path_factory.mktemp("reference") / "sandbox.db"
    start_run(path, CONFIG, run_id="full")
    start_run(path, SHORT, run_id="short")
    return path


@pytest.fixture(scope="module")
def reference(reference_db):
    """Final fingerprints of uninterrupted runs, by config."""
    return {r: summary(reference_db, r).final_fingerprint for r in ("full", "short")}


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "sandbox.db"


def test_stop_and_resume_matches_an_uninterrupted_run(db_path, reference, reference_db):
    """A 40-agent, 120-tick run stopped after tick 37 and resumed ends at the same final
    fingerprint as the same run never interrupted, with every tick stored exactly once and
    its agent, stimulus, index and frame rows identical to the uninterrupted run's."""
    stopped_at(db_path, CONFIG, 37)
    assert summary(db_path, "r").last_tick == 37
    resume_run(db_path, "r")
    s = summary(db_path, "r")
    assert (s.status, s.last_tick, s.failure_reason) == ("complete", 119, None)
    assert s.final_fingerprint == reference["full"]
    with readers.open_reader(db_path) as conn:
        ticks = conn.execute(
            "SELECT tick, COUNT(*) FROM agent_ticks WHERE run_id = 'r' GROUP BY tick"
        ).fetchall()
    assert ticks == [(t, 40) for t in range(120)]
    assert rows_digest(db_path, "r") == rows_digest(reference_db, "full")


def test_killed_process_resumes_to_the_same_fingerprint(db_path, reference):
    """A run started from the command line and killed mid-run (after at least 5 ticks are
    stored) resumes in-process to the uninterrupted run's final fingerprint."""
    cmd = [sys.executable, "-m", "sandbox.runner", "--db", str(db_path), "run"]
    cmd += ["--seed", "1", "--agents", "40", "--ticks", "120", "--run-id", "k"]
    cmd += ["--roadblock", "15,10,4,24,0.8"]
    proc = subprocess.Popen(
        cmd, cwd=REPO_ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    killed_after = None
    try:
        deadline = time.monotonic() + 60
        while killed_after is None and time.monotonic() < deadline:
            assert proc.poll() is None, "the run finished before it could be killed"
            try:
                with readers.open_reader(db_path) as conn:
                    run = readers.run_summary(conn, "k")
                    tick = None if run is None else run.last_tick
            except Exception:  # file or schema not there yet
                tick = None
            if tick is not None and tick >= 5:
                proc.kill()
                killed_after = tick
            else:
                time.sleep(0.01)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=30)
    assert killed_after is not None, "the run never reached tick 5"

    s = summary(db_path, "k")
    assert s.status == "running" and killed_after <= s.last_tick < 119
    resume_run(db_path, "k")
    s = summary(db_path, "k")
    assert s.status == "complete" and s.final_fingerprint == reference["full"]


def test_resume_refuses_a_different_config(db_path, reference):
    """Resuming with a configuration whose hash differs from the run's is refused and the
    run marked failed (config_mismatch); resuming with the right one then completes it."""
    stopped_at(db_path, SHORT, 6)
    with pytest.raises(ConfigMismatchError):
        resume_run(db_path, "r", run_config=replace(SHORT, seed=2))
    s = summary(db_path, "r")
    assert s.status == "failed" and s.failure_reason.startswith("config_mismatch: ")
    resume_run(db_path, "r", run_config=SHORT)
    assert summary(db_path, "r").final_fingerprint == reference["short"]


def test_resume_refuses_a_tampered_config(db_path):
    """A stored configuration edited after the run started no longer matches its hash, and
    resume refuses it."""
    stopped_at(db_path, SHORT, 6)
    tamper(db_path, "UPDATE runs SET config_json = replace(config_json, '\"n_ticks\":16',"
           " '\"n_ticks\":20')")  # fmt: skip
    with pytest.raises(ConfigMismatchError, match="recorded hash"):
        resume_run(db_path, "r")
    assert summary(db_path, "r").last_tick == 6


def test_resume_refuses_another_code_version(db_path):
    """A run recorded by a different code version is refused."""
    stopped_at(db_path, SHORT, 6)
    tamper(db_path, "UPDATE runs SET code_version = '0.0.0'")
    with pytest.raises(ConfigMismatchError, match="code version"):
        resume_run(db_path, "r")


@pytest.mark.parametrize(
    "sql, params",
    [
        ("UPDATE checkpoints SET fingerprint = ? WHERE tick = 6", ("0" * 64,)),
        (
            "UPDATE checkpoints SET state_json = replace(state_json,"
            ' \'"agent_id":0,"burden":\', \'"agent_id":0,"burden":0.5,"x":\')'
            " WHERE tick = 6",
            (),
        ),
    ],
    ids=["fingerprint", "state"],
)
def test_resume_refuses_a_tampered_checkpoint(db_path, sql, params):
    """A last checkpoint whose state no longer recomputes to its stored fingerprint (either
    edited) stops the resume loudly; the run is failed (checkpoint_mismatch) and cannot be
    resumed again."""
    stopped_at(db_path, SHORT, 6)
    tamper(db_path, sql, *params)
    with pytest.raises(CheckpointMismatchError):
        resume_run(db_path, "r")
    s = summary(db_path, "r")
    assert s.status == "failed" and s.failure_reason.startswith("checkpoint_mismatch: ")
    assert s.final_fingerprint is None
    with pytest.raises(NotResumableError):
        resume_run(db_path, "r")


def test_resume_refuses_a_complete_run(db_path, reference):
    """A complete run is not resumed and keeps its status and fingerprint."""
    start_run(db_path, SHORT, run_id="done")
    with pytest.raises(NotResumableError):
        resume_run(db_path, "done")
    s = summary(db_path, "done")
    assert s.status == "complete"
    assert s.final_fingerprint == reference["short"]


def test_resume_of_a_missing_run_is_refused(db_path):
    """Resuming a run id the database does not hold raises RunNotFoundError."""
    start_run(db_path, SHORT, run_id="other")
    with pytest.raises(RunNotFoundError):
        resume_run(db_path, "nope")


def test_unexpected_error_fails_the_run_and_resume_recovers(db_path, reference, monkeypatch):
    """An unexpected error at tick 9 marks the run failed (error) without completing it; the
    failure is resumable and the resumed run ends at the uninterrupted fingerprint."""

    def broken_at_9(cfg, state):
        if state.tick == 9:
            raise OSError("disk went away")
        return step(cfg, state)

    monkeypatch.setattr(run, "step", broken_at_9)
    with pytest.raises(OSError):
        start_run(db_path, SHORT, run_id="r")
    s = summary(db_path, "r")
    assert (s.status, s.last_tick, s.final_fingerprint) == ("failed", 8, None)
    assert s.failure_reason == "error: disk went away"

    monkeypatch.setattr(run, "step", step)
    resume_run(db_path, "r")
    assert summary(db_path, "r").final_fingerprint == reference["short"]


def test_distance_rule_off_is_stored_and_survives_resume(db_path, reference):
    """A run with the distance rule off charges no distance burden, hashes differently from
    the same run with it on, and resumes with the rule still off to the same rows as the
    uninterrupted rule-off run."""
    off = replace(SHORT, distance_rule=False)
    assert run.config_hash(off) != run.config_hash(SHORT)
    start_run(db_path, off, run_id="off")
    stopped_at(db_path, off, 6, run_id="off-r")
    resume_run(db_path, "off-r")
    fingerprints = {r: summary(db_path, r).final_fingerprint for r in ("off", "off-r")}
    assert fingerprints["off"] == fingerprints["off-r"] != reference["short"]
    assert rows_digest(db_path, "off-r") == rows_digest(db_path, "off")
    with readers.open_reader(db_path) as conn:
        total = conn.execute("SELECT SUM(d_distance) FROM agent_ticks").fetchone()[0]
        assert summary(db_path, "off-r").config["distance_rule"] is False
    assert total == 0
