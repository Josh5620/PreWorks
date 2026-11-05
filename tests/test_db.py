import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from sandbox.runner import db, readers
from sandbox.runner import run as run_module
from sandbox.runner.db import (
    SCHEMA_VERSION,
    AgentRow,
    AgentTickRow,
    Checkpoint,
    DisruptionRow,
    IndexRow,
    PlaceRow,
    RunRow,
    SchemaVersionError,
    StimulusRow,
    TickOrderError,
    connect_reader,
    connect_writer,
    insert_run,
    resolve_db_path,
    set_run_status,
    transaction,
    write_tick,
)
from sandbox.runner.frames import InPlace, OnRoad, encode_frames

ERD_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen_erd.py"
TABLES = {
    "schema_meta", "runs", "agents", "places", "disruptions", "agent_ticks", "stimuli",
    "index_series", "frames", "checkpoints", "decisions", "memories", "triggers",
}  # fmt: skip
RUN_TABLES = sorted(TABLES - {"schema_meta", "runs"})


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "nested" / "sandbox.db"


@pytest.fixture
def writer(db_path):
    conn = connect_writer(db_path)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def reader(writer, db_path):
    conn = connect_reader(db_path)
    try:
        yield conn
    finally:
        conn.close()


def run_row(run_id="r1"):
    return RunRow(run_id, '{"agents": 2}', "cfg-hash", 7, 3, "map-fp", "0.1.0")


def add_run(conn, run_id="r1"):
    places = [
        PlaceRow(0, "home", 100, "[59]"),
        PlaceRow(1, "work", 200, "[160]"),
        PlaceRow(2, "shop", 300, "[260]"),
    ]
    agents = [
        AgentRow(0, "S001", "C1", 0, 1, "[2]"),
        AgentRow(1, "S002", "C2", 0, 1, "[2]"),
    ]
    disruptions = [
        DisruptionRow(0, "roadblock", 0.8, 4, 24, "[160]"),
        DisruptionRow(1, "construction", 0.5, 8, 12, "[]", place_id=2),
    ]
    insert_run(conn, run_row(run_id), places, agents, disruptions)


def tick_rows(burden=0.1):
    agents = [AgentTickRow(0, 0, burden, lost=2, waits=1), AgentTickRow(1, 1, burden)]
    stimuli = [StimulusRow(0, 0, "onset", 3, "street", 0.4, 0.3)]
    index = [IndexRow("all", 100 * burden)]
    return agents, stimuli, index


def add_tick(conn, tick, run_id="r1", frame=True, **changes):
    agents, stimuli, index = tick_rows()
    rows = {"agent_rows": agents, "stimuli_rows": stimuli, "index_rows": index} | changes
    blob = encode_frames([[OnRoad(59), InPlace(1)]] * 60) if frame else None
    write_tick(conn, run_id, tick, frame_blob=blob, checkpoint=Checkpoint("{}", "fp"), **rows)


def count(conn, table, run_id="r1"):
    return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE run_id = ?", (run_id,)).fetchone()[0]


def last_tick(conn, run_id="r1"):
    return conn.execute("SELECT last_tick FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]


def fill_stage3_tables(conn, run_id="r1"):
    with transaction(conn):
        conn.execute(
            "INSERT INTO decisions (run_id, tick, agent_id, call_kind, prompt_hash, raw_reply,"
            " action, delta_raw, delta_clamped, failure_reason, action_top5_json, prompt_blob)"
            " VALUES (?, 0, 0, 'decide', 'h', '{}', 'avoid', -0.4, 0.25, 'out_of_range', '[]',"
            " x'00')",
            (run_id,),
        )
        conn.execute(
            "INSERT INTO triggers (run_id, tick, agent_id, seq, kind, origin_tick, outcome)"
            " VALUES (?, 0, 0, 0, 'onset', 0, 'served')",
            (run_id,),
        )
        conn.execute(
            "INSERT INTO memories VALUES (?, 0, 0, 0, 'event', 'roadblock nearby', 0.7, 1, 0)",
            (run_id,),
        )


# Schema


def test_schema_applies_with_wal_and_foreign_keys(writer, db_path):
    """A new file gets every table, the schema version, WAL mode and foreign keys on, and
    its parent directory is created."""
    names = {r[0] for r in writer.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert names == TABLES
    assert writer.execute("SELECT version FROM schema_meta").fetchall() == [(SCHEMA_VERSION,)]
    assert writer.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert writer.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db_path.parent.is_dir()


def test_every_run_table_cascades_from_runs(writer):
    """Every run-scoped table has a foreign key to runs(run_id) with ON DELETE CASCADE."""
    for table in RUN_TABLES:
        fks = writer.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        to_runs = [fk for fk in fks if fk[2] == "runs" and fk[3] == "run_id"]
        assert to_runs and to_runs[0][6] == "CASCADE", table


def test_reopening_keeps_data(writer, db_path):
    """Opening an existing file again does not reapply or wipe the schema."""
    add_run(writer)
    with closing(connect_writer(db_path)) as again:
        assert count(again, "agents") == 2
        assert again.execute("SELECT COUNT(*) FROM schema_meta").fetchone()[0] == 1


def test_wrong_schema_version_is_refused(writer, db_path):
    """A file written by another schema version is refused by both writer and reader."""
    writer.execute("UPDATE schema_meta SET version = ?", (SCHEMA_VERSION + 1,))
    with pytest.raises(SchemaVersionError):
        connect_writer(db_path).close()
    with pytest.raises(SchemaVersionError):
        connect_reader(db_path).close()


def test_agent_for_missing_run_is_rejected(writer):
    """Foreign keys are enforced: an agent naming a run that does not exist is rejected."""
    with pytest.raises(sqlite3.IntegrityError), transaction(writer):
        writer.execute("INSERT INTO agents VALUES ('no-such-run', 0, 'S001', 'C1', 0, 1, '[]')")
    assert count(writer, "agents", "no-such-run") == 0


def test_agent_with_missing_home_place_is_rejected(writer):
    """An agent's home must be one of its run's places."""
    add_run(writer)
    with pytest.raises(sqlite3.IntegrityError), transaction(writer):
        writer.execute("INSERT INTO agents VALUES ('r1', 5, 'S005', 'C5', 99, 1, '[]')")


def test_deleting_a_run_cascades_to_every_table(writer):
    """Deleting a run removes its rows from every run-scoped table and leaves other runs
    untouched."""
    for run_id in ("r1", "r2"):
        add_run(writer, run_id)
        add_tick(writer, 0, run_id)
        fill_stage3_tables(writer, run_id)
    assert all(count(writer, t) > 0 for t in RUN_TABLES)
    with transaction(writer):
        writer.execute("DELETE FROM runs WHERE run_id = 'r1'")
    assert {t: count(writer, t) for t in RUN_TABLES} == dict.fromkeys(RUN_TABLES, 0)
    assert all(count(writer, t, "r2") > 0 for t in RUN_TABLES)


@pytest.mark.expected("accepted")
@pytest.mark.parametrize(
    ("status", "accepted"),
    [
        ("pending", True),
        ("running", True),
        ("complete", True),
        ("failed", True),
        ("stopped", True),
        ("done", False),
        ("RUNNING", False),
        ("", False),
    ],
)
def test_status_check(writer, status, accepted):
    """runs.status accepts only pending, running, complete, failed and stopped."""
    add_run(writer)
    if accepted:
        set_run_status(writer, "r1", status)
        assert writer.execute("SELECT status FROM runs").fetchone()[0] == status
    else:
        with pytest.raises(sqlite3.IntegrityError):
            set_run_status(writer, "r1", status)


def test_failure_reason_only_on_failed_or_stopped_runs(writer):
    """A failure reason is stored with a failed run and refused on a running one."""
    add_run(writer)
    set_run_status(writer, "r1", "failed", failure_reason="GridlockError")
    with pytest.raises(sqlite3.IntegrityError):
        set_run_status(writer, "r1", "running", failure_reason="GridlockError")
    set_run_status(writer, "r1", "running")
    row = writer.execute("SELECT status, failure_reason FROM runs").fetchone()
    assert row == ("running", None)


def test_new_run_starts_pending_with_no_tick(writer):
    """insert_run stores the run as pending, with no tick, a creation time and its setup."""
    add_run(writer)
    status, tick, created = writer.execute(
        "SELECT status, last_tick, created_at FROM runs"
    ).fetchone()
    assert (status, tick) == ("pending", None)
    assert created.endswith("Z")
    assert (count(writer, "places"), count(writer, "agents"), count(writer, "disruptions")) == (
        3,
        2,
        2,
    )


# Writing ticks


def test_write_tick_stores_everything_and_advances_last_tick(writer):
    """Two write_tick calls (ticks 0 and 3) for two agents; expected: agent rows, stimuli,
    one index row per tick (the town's "all") and the frame are stored, runs.last_tick is
    3, only the latest checkpoint (tick 3) is kept, and the night tick stores no frame."""
    add_run(writer)
    add_tick(writer, 0)
    add_tick(writer, 3, frame=False)
    assert last_tick(writer) == 3
    assert count(writer, "agent_ticks") == 4
    assert count(writer, "stimuli") == 2
    assert count(writer, "index_series") == 2
    assert [r[0] for r in writer.execute("SELECT tick FROM checkpoints")] == [3]
    assert [r[0] for r in writer.execute("SELECT tick FROM frames")] == [0]
    late = writer.execute("SELECT late, lost FROM agent_ticks WHERE agent_id = 0 AND tick = 0")
    assert late.fetchone() == (0, 2)


def _rows_then_crash():
    yield AgentTickRow(0, 0, 0.2)
    raise RuntimeError("engine crashed mid-write")


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        pytest.param(
            {"stimuli_rows": [StimulusRow(0, 0, "bogus", 3, "street", 0.1, 0.1)]},
            sqlite3.IntegrityError,
            id="bad-stimulus-kind",
        ),
        pytest.param(
            {"agent_rows": [AgentTickRow(0, 0, 0.1), AgentTickRow(9, 0, 0.1)]},
            sqlite3.IntegrityError,
            id="unknown-agent",
        ),
        pytest.param(
            {"agent_rows": [AgentTickRow(0, None, 0.1)]},
            sqlite3.IntegrityError,
            id="null-place",
        ),
        pytest.param(
            {"index_rows": [IndexRow("all", 10.0), IndexRow("all", 11.0)]},
            sqlite3.IntegrityError,
            id="duplicate-index-row",
        ),
        pytest.param(
            {"index_rows": [IndexRow("all", 10.0), IndexRow("inner", 10.0)]},
            sqlite3.IntegrityError,
            id="zone-scope-index-row",
        ),
        pytest.param({"agent_rows": _rows_then_crash()}, RuntimeError, id="engine-crash"),
    ],
)
def test_write_tick_is_atomic(writer, changes, error):
    """A failure part-way through a tick's write leaves nothing of that tick behind and
    leaves runs.last_tick at the previous tick."""
    add_run(writer)
    add_tick(writer, 0)
    before = {t: count(writer, t) for t in RUN_TABLES}
    with pytest.raises(error):
        add_tick(writer, 1, **changes)
    assert not writer.in_transaction
    assert last_tick(writer) == 0
    assert {t: count(writer, t) for t in RUN_TABLES} == before


@pytest.mark.parametrize("tick", [0, 1])
def test_ticks_must_move_forward(writer, tick):
    """Writing a tick at or before the last written tick raises TickOrderError."""
    add_run(writer)
    add_tick(writer, 1)
    with pytest.raises(TickOrderError):
        add_tick(writer, tick)
    assert last_tick(writer) == 1


def test_tick_for_missing_run_raises(writer):
    """Writing a tick for a run that does not exist raises TickOrderError."""
    with pytest.raises(TickOrderError):
        add_tick(writer, 0, run_id="ghost")


def test_transaction_rolls_back_and_refuses_nesting(writer):
    """transaction() rolls back on an error and refuses to open inside another one."""
    add_run(writer)
    with pytest.raises(ValueError), transaction(writer):
        writer.execute("UPDATE runs SET seed = 99")
        raise ValueError
    assert writer.execute("SELECT seed FROM runs").fetchone()[0] == 7
    with pytest.raises(RuntimeError), transaction(writer), transaction(writer):
        pass
    assert not writer.in_transaction


# Reading


def test_reader_reads_while_writer_is_open_and_mid_write(writer, reader):
    """A read-only connection reads committed ticks while the writer is open, keeps seeing
    the last commit while a write is in progress, and sees the new tick after commit."""
    add_run(writer)
    add_tick(writer, 0)
    assert count(reader, "agent_ticks") == 2
    writer.execute("BEGIN IMMEDIATE")
    try:
        writer.execute("UPDATE runs SET last_tick = 1")
        assert last_tick(reader) == 0
    finally:
        writer.rollback()
    add_tick(writer, 1)
    assert last_tick(reader) == 1
    assert count(reader, "agent_ticks") == 4


def test_reader_snapshot_does_not_see_ticks_committed_inside_it(writer, reader):
    """Inside readers.snapshot every query sees the same committed tick, even when the
    writer commits another tick in between; after it the new tick is visible."""
    add_run(writer)
    add_tick(writer, 0)
    with readers.snapshot(reader):
        assert last_tick(reader) == 0
        add_tick(writer, 1)
        assert last_tick(reader) == 0 and count(reader, "agent_ticks") == 2
    assert not reader.in_transaction
    assert last_tick(reader) == 1 and count(reader, "agent_ticks") == 4


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO runs (run_id, config_json, config_hash, seed, map_seed, map_fingerprint,"
        " code_version) VALUES ('x', '{}', 'h', 1, 1, 'f', 'v')",
        "UPDATE runs SET status = 'complete'",
        "DELETE FROM agents",
        "CREATE TABLE extra (x)",
    ],
    ids=["insert", "update", "delete", "create"],
)
def test_reader_cannot_write(writer, reader, sql):
    """Any write through the read-only connection raises and changes nothing."""
    add_run(writer)
    with pytest.raises(sqlite3.OperationalError):
        reader.execute(sql)
    assert reader.total_changes == 0
    assert writer.execute("SELECT status FROM runs").fetchone()[0] == "pending"
    assert count(writer, "agents") == 2


def test_run_name_is_set_cleared_and_refused_for_a_missing_run(writer, reader):
    """set_run_name stores a name on the run, None clears it, and a run that does not
    exist is a KeyError."""
    add_run(writer)
    db.set_run_name(writer, "r1", "Rush hour")
    assert readers.run_names(reader) == {"r1": "Rush hour"}
    db.set_run_name(writer, "r1", None)
    assert readers.run_names(reader) == {}
    with pytest.raises(KeyError):
        db.set_run_name(writer, "ghost", "x")


def test_reader_needs_an_existing_file(tmp_path):
    """The reader never creates a database."""
    with pytest.raises(FileNotFoundError):
        connect_reader(tmp_path / "missing.db")
    assert not (tmp_path / "missing.db").exists()


# Upgrading older files

# The three tables as versions 3 and 4 had them: places and agents carried the home zone, and
# index_series also took the three zone scopes. Version 5 (2026-11-04) changed only these.
OLD_ZONE_TABLES = """
DROP TABLE index_series;
DROP TABLE agents;
DROP TABLE places;
CREATE TABLE places (
    run_id         TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    place_id       INTEGER NOT NULL CHECK (place_id >= 0),
    kind           TEXT NOT NULL CHECK (kind IN ('home', 'work', 'shop', 'civic', 'park')),
    building       INTEGER NOT NULL,
    zone           INTEGER NOT NULL CHECK (zone IN (0, 1, 2)),
    entrances_json TEXT NOT NULL,
    PRIMARY KEY (run_id, place_id)
);
CREATE TABLE agents (
    run_id        TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    agent_id      INTEGER NOT NULL CHECK (agent_id >= 0),
    respondent_id TEXT NOT NULL,
    code          TEXT NOT NULL,
    zone          INTEGER NOT NULL CHECK (zone IN (0, 1, 2)),
    home_place    INTEGER NOT NULL,
    work_place    INTEGER NOT NULL,
    shops_json    TEXT NOT NULL,
    PRIMARY KEY (run_id, agent_id),
    FOREIGN KEY (run_id, home_place) REFERENCES places (run_id, place_id),
    FOREIGN KEY (run_id, work_place) REFERENCES places (run_id, place_id)
);
CREATE TABLE index_series (
    run_id TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick   INTEGER NOT NULL CHECK (tick >= 0),
    scope  TEXT NOT NULL CHECK (scope IN ('all', 'inner', 'established', 'outer')),
    value  REAL NOT NULL CHECK (value BETWEEN 0 AND 100),
    PRIMARY KEY (run_id, tick, scope)
);
"""
# What version 6 (2026-11-06) changed: versions 3 to 5 kept the replies in replay_log, the
# run names in run_names (from version 4) and a trust log, had no runs.name and no
# decisions.error_kind or prompt_blob, and held these indexes.
V5_TABLES = """
ALTER TABLE runs DROP COLUMN name;
ALTER TABLE decisions DROP COLUMN error_kind;
ALTER TABLE decisions DROP COLUMN prompt_blob;
CREATE TABLE replay_log (
    run_id      TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick        INTEGER NOT NULL CHECK (tick >= 0),
    agent_id    INTEGER NOT NULL,
    call_kind   TEXT NOT NULL CHECK (call_kind IN ('decide', 'reflect')),
    attempt     INTEGER NOT NULL DEFAULT 1 CHECK (attempt BETWEEN 1 AND 3),
    prompt_hash TEXT NOT NULL,
    reply       TEXT,
    error_kind  TEXT,
    prompt_blob BLOB,
    CHECK (reply IS NOT NULL OR error_kind IS NOT NULL),
    PRIMARY KEY (run_id, tick, agent_id, call_kind, attempt),
    FOREIGN KEY (run_id, agent_id) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE
);
CREATE TABLE trust (
    run_id  TEXT NOT NULL REFERENCES runs (run_id) ON DELETE CASCADE,
    tick    INTEGER NOT NULL CHECK (tick >= 0),
    truster INTEGER NOT NULL,
    trustee INTEGER NOT NULL CHECK (trustee <> truster),
    value   REAL NOT NULL CHECK (value BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, tick, truster, trustee),
    FOREIGN KEY (run_id, truster) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id, trustee) REFERENCES agents (run_id, agent_id) ON DELETE CASCADE
);
CREATE TABLE run_names (
    run_id TEXT NOT NULL PRIMARY KEY REFERENCES runs (run_id) ON DELETE CASCADE,
    name   TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80)
);
CREATE INDEX idx_memories_tick ON memories (run_id, tick);
CREATE INDEX idx_runs_status ON runs (status);
CREATE INDEX idx_agent_ticks_place ON agent_ticks (run_id, place_id);
CREATE INDEX idx_agents_home ON agents (run_id, home_place);
CREATE INDEX idx_agents_work ON agents (run_id, work_place);
CREATE INDEX idx_disruptions_place ON disruptions (run_id, place_id);
CREATE INDEX idx_memories_source ON memories (run_id, source_agent);
CREATE INDEX idx_memories_disruption ON memories (run_id, disruption_id);
CREATE INDEX idx_trust_trustee ON trust (run_id, trustee);
"""
OLD_PLACES = [
    (0, "home", 100, 2, "[59]"),
    (1, "work", 200, 0, "[160]"),
    (2, "shop", 300, 1, "[260]"),
]
OLD_AGENTS = [(0, "S001", "C1", 2, 0, 1, "[2]"), (1, "S002", "C2", 1, 0, 1, "[2]")]
OLD_INDEX = [("all", 10.0), ("inner", 11.0), ("established", 12.0), ("outer", 13.0)]
# Two calls at tick 1, as replay_log held them: a reply, and a timeout with no reply.
# (agent_id, attempt, prompt_hash, reply, error_kind, prompt_blob)
OLD_CALLS = [(0, 1, "h0", "{}", None, b"prompt-0"), (1, 2, "h1", None, "timeout", b"prompt-1")]


def unzoned(rows, zone_at):
    return [row[:zone_at] + row[zone_at + 1 :] for row in rows]


def make_old_file(path, version):
    """A file as version 3, 4 or 5 left it, holding run "old" with ticks 0 and 1 written:
    the tick 1 replies in replay_log beside their decision rows, a trust row, a checkpoint
    for each tick, the run's name in run_names (versions 4 and 5) and, before version 5,
    zone columns on places and agents and zone rows in the index."""
    zoned = version < 5
    places = OLD_PLACES if zoned else unzoned(OLD_PLACES, 3)
    agents = OLD_AGENTS if zoned else unzoned(OLD_AGENTS, 3)
    with closing(connect_writer(path)) as conn:
        if zoned:
            conn.executescript(OLD_ZONE_TABLES)
            db.apply_schema(conn)  # puts back the indexes the dropped tables took with them
        conn.executescript(V5_TABLES)
        if version == 3:
            conn.execute("DROP TABLE run_names")
        conn.execute("UPDATE schema_meta SET version = ?", (version,))
        insert_run(conn, run_row("old"), [], [])
        with transaction(conn):
            marks = ", ".join("?" * len(places[0]))
            conn.executemany(f"INSERT INTO places VALUES ('old', {marks})", places)
            marks = ", ".join("?" * len(agents[0]))
            conn.executemany(f"INSERT INTO agents VALUES ('old', {marks})", agents)
        rows = [AgentTickRow(0, 0, 0.1), AgentTickRow(1, 1, 0.1)]
        index = [IndexRow(scope, value) for scope, value in OLD_INDEX[: 4 if zoned else 1]]
        write_tick(conn, "old", 0, rows, [], index, None, Checkpoint("{}", "fp0"))
        write_tick(conn, "old", 1, [], [], [], None, Checkpoint("{}", "fp1"))
        with transaction(conn):
            conn.execute(
                "INSERT INTO checkpoints (run_id, tick, state_json, fingerprint)"
                " VALUES ('old', 0, '{}', 'fp0')"
            )
            for agent, attempt, prompt_hash, reply, error, blob in OLD_CALLS:
                conn.execute(
                    "INSERT INTO decisions (run_id, tick, agent_id, call_kind, attempt,"
                    " prompt_hash, raw_reply, failure_reason)"
                    " VALUES ('old', 1, ?, 'decide', ?, ?, ?, ?)",
                    (agent, attempt, prompt_hash, reply, error),
                )
                conn.execute(
                    "INSERT INTO replay_log VALUES ('old', 1, ?, 'decide', ?, ?, ?, ?, ?)",
                    (agent, attempt, prompt_hash, reply, error, blob),
                )
            conn.execute("INSERT INTO trust VALUES ('old', 1, 0, 1, 0.55)")
            if version > 3:
                conn.execute("INSERT INTO run_names VALUES ('old', 'kept name')")


def columns(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def shape(conn):
    """Every table's columns, in order, and every named index."""
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    indexes = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%' ORDER BY name"
    )
    return {t: columns(conn, t) for t in tables}, [r[0] for r in indexes]


@pytest.mark.parametrize("version", [3, 4, 5])
def test_an_old_file_is_backed_up_then_upgraded_to_the_current_schema(tmp_path, version):
    """A version 3, 4 or 5 file opened by the writer; expected: a copy old.v<N>-backup.db
    beside it keeps version N as it was; the file itself is version 6 with exactly the
    tables, columns and indexes of a new file; places, agents, index rows and tick rows are
    all kept; each call's reply, failure kind and prompt are on its decisions row; the
    run's name is on runs (none for version 3); only the last checkpoint is left; foreign
    keys hold; and a new run and a run name can be stored in it."""
    path = tmp_path / "old.db"
    make_old_file(path, version)
    with closing(connect_writer(tmp_path / "new.db")) as fresh:
        new_shape = shape(fresh)
    assert set(new_shape[0]) == TABLES
    with closing(connect_writer(path)) as conn:
        assert db.schema_version(conn) == SCHEMA_VERSION == 6
        assert shape(conn) == new_shape
        places = conn.execute(
            "SELECT place_id, kind, building, entrances_json FROM places ORDER BY place_id"
        )
        assert places.fetchall() == unzoned(OLD_PLACES, 3)
        agents = conn.execute(
            "SELECT agent_id, respondent_id, code, home_place, work_place, shops_json"
            " FROM agents ORDER BY agent_id"
        )
        assert agents.fetchall() == unzoned(OLD_AGENTS, 3)
        index = conn.execute("SELECT scope, value FROM index_series ORDER BY value")
        assert index.fetchall() == OLD_INDEX[: 4 if version < 5 else 1]
        assert (count(conn, "agent_ticks", "old"), last_tick(conn, "old")) == (2, 1)
        calls = conn.execute(
            "SELECT agent_id, attempt, prompt_hash, raw_reply, error_kind, prompt_blob"
            " FROM decisions ORDER BY agent_id"
        )
        assert calls.fetchall() == OLD_CALLS
        name = conn.execute("SELECT name FROM runs WHERE run_id = 'old'").fetchone()[0]
        assert name == (None if version == 3 else "kept name")
        assert [r[0] for r in conn.execute("SELECT fingerprint FROM checkpoints")] == ["fp1"]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        add_run(conn, "new")
        assert count(conn, "agents", "new") == 2
        db.set_run_name(conn, "new", "A new run")
    backup = tmp_path / f"old.v{version}-backup.db"
    assert backup.is_file()
    with closing(sqlite3.connect(backup)) as old:
        assert old.execute("SELECT version FROM schema_meta").fetchone() == (version,)
        assert old.execute("SELECT COUNT(*) FROM replay_log").fetchone() == (2,)
        assert old.execute("SELECT COUNT(*) FROM trust").fetchone() == (1,)
        assert old.execute("SELECT COUNT(*) FROM checkpoints").fetchone() == (2,)
        if version < 5:
            zones = old.execute("SELECT place_id, zone FROM places ORDER BY place_id").fetchall()
            assert zones == [(0, 2), (1, 0), (2, 1)]
            zones = old.execute("SELECT agent_id, zone FROM agents ORDER BY agent_id").fetchall()
            assert zones == [(0, 2), (1, 1)]
            assert old.execute("SELECT COUNT(*) FROM index_series").fetchone() == (4,)


def test_an_upgrade_that_would_lose_a_reply_is_refused(tmp_path):
    """A version 5 file whose replay_log holds a reply with no matching decision row;
    expected: the writer refuses it with SchemaVersionError, and the file is left at
    version 5 with every replay_log row, so no reply is lost."""
    path = tmp_path / "old.db"
    make_old_file(path, 5)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(
            "INSERT INTO replay_log VALUES ('old', 1, 1, 'reflect', 1, 'h9', '{}', NULL, NULL)"
        )
        conn.commit()
    with pytest.raises(SchemaVersionError, match="replay_log"):
        connect_writer(path).close()
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT version FROM schema_meta").fetchone() == (5,)
        assert conn.execute("SELECT COUNT(*) FROM replay_log").fetchone() == (3,)
        assert "error_kind" not in columns(conn, "decisions")


def test_a_reader_reads_a_version_4_file_without_changing_it(tmp_path):
    """A version 4 file opened only by a reader; expected: it opens read-only at version 4,
    the index reads as the town's "all" series alone (the zone rows are ignored), agents and
    their profiles read as usual, the run's name and the replay entries come from the old
    run_names and replay_log tables, a write is refused, and the file is left as it was:
    zone columns kept and no backup made."""
    path = tmp_path / "old.db"
    make_old_file(path, 4)
    with closing(connect_reader(path)) as conn:
        assert db.schema_version(conn) == 4
        assert readers.list_runs(conn) == ["old"]
        assert readers.index_table(conn, "old") == {"all": [readers.IndexPoint(0, 10.0)]}
        assert readers.agent_profile(conn, "old", 1) == readers.AgentProfile(1, "C2")
        assert [r.agent_id for r in readers.agent_rows(conn, "old", 0)] == [0, 1]
        assert readers.run_names(conn) == {"old": "kept name"}
        assert db.replay_source(conn) == ("replay_log", "reply")
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("ALTER TABLE places DROP COLUMN zone")
        assert "zone" in columns(conn, "places") and "zone" in columns(conn, "agents")
    entries = run_module._replay_entries(path, "old")
    assert entries == [(1, a, "decide", n, h, r, e) for a, n, h, r, e, _ in OLD_CALLS]
    assert not (tmp_path / "old.v4-backup.db").exists()


# Paths


@pytest.mark.parametrize("configured", ["data/sandbox.db", Path("data") / "sandbox.db"])
def test_relative_path_resolves_against_repo_root(configured, tmp_path, monkeypatch):
    """A relative database path is resolved under the repository root, whatever the
    working directory."""
    monkeypatch.chdir(tmp_path)
    resolved = resolve_db_path(configured)
    assert resolved == db.REPO_ROOT / "data" / "sandbox.db"
    assert (db.REPO_ROOT / "pyproject.toml").is_file()


def test_absolute_path_is_kept(tmp_path):
    """An absolute database path is used as given."""
    assert resolve_db_path(tmp_path / "x.db") == tmp_path / "x.db"


# ERD


def load_gen_erd():
    spec = importlib.util.spec_from_file_location("gen_erd", ERD_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_gen_erd_names_every_table_and_foreign_key():
    """The generated Mermaid diagram has an entity for every table and an edge for every
    foreign key, including composite ones."""
    text = load_gen_erd().schema_erd()
    assert text.startswith("erDiagram\n")
    for table in TABLES:
        assert f"    {table} {{" in text
    for table in RUN_TABLES:
        assert f'runs ||--o{{ {table} : "run_id"' in text
    assert 'agents ||--o{ agent_ticks : "run_id, agent_id"' in text
    assert 'places ||--o{ agents : "run_id, home_place"' in text
    assert 'places ||--o{ agent_ticks : "run_id, place_id"' in text
    assert 'disruptions ||--o{ stimuli : "run_id, disruption_id"' in text
    assert 'agents |o--o{ memories : "run_id, source_agent"' in text
    assert "TEXT run_id PK, FK" in text


def test_gen_erd_writes_to_a_path(tmp_path):
    """Given a path, gen_erd writes the diagram there."""
    module = load_gen_erd()
    out = tmp_path / "docs" / "erd.mmd"
    module.main([str(out)])
    assert out.read_text(encoding="utf-8") == module.schema_erd()
