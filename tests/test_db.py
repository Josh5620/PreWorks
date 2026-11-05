import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from sandbox.runner import db, readers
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
    "index_series", "frames", "checkpoints", "decisions", "replay_log", "memories", "trust",
    "triggers", "run_names",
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
    conn.execute("INSERT INTO run_names (run_id, name) VALUES (?, 'A name')", (run_id,))
    with transaction(conn):
        conn.execute(
            "INSERT INTO decisions (run_id, tick, agent_id, call_kind, prompt_hash, action,"
            " delta_raw, delta_clamped, failure_reason, action_top5_json)"
            " VALUES (?, 0, 0, 'decide', 'h', 'avoid', -0.4, 0.25, 'out_of_range', '[]')",
            (run_id,),
        )
        conn.execute(
            "INSERT INTO replay_log (run_id, tick, agent_id, call_kind, attempt, prompt_hash,"
            " reply) VALUES (?, 0, 0, 'decide', 1, 'h', '{}')",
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
        conn.execute("INSERT INTO trust VALUES (?, 0, 0, 1, 0.5)", (run_id,))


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
    one index row per tick (the town's "all"), the frame and the checkpoint are stored,
    runs.last_tick is 3, and the night tick stores no frame."""
    add_run(writer)
    add_tick(writer, 0)
    add_tick(writer, 3, frame=False)
    assert last_tick(writer) == 3
    assert count(writer, "agent_ticks") == 4
    assert count(writer, "stimuli") == 2
    assert count(writer, "index_series") == 2
    assert count(writer, "checkpoints") == 2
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
OLD_PLACES = [
    (0, "home", 100, 2, "[59]"),
    (1, "work", 200, 0, "[160]"),
    (2, "shop", 300, 1, "[260]"),
]
OLD_AGENTS = [(0, "S001", "C1", 2, 0, 1, "[2]"), (1, "S002", "C2", 1, 0, 1, "[2]")]
OLD_INDEX = [("all", 10.0), ("inner", 11.0), ("established", 12.0), ("outer", 13.0)]
PLACE_COLUMNS = ["run_id", "place_id", "kind", "building", "entrances_json"]
AGENT_COLUMNS = [
    "run_id", "agent_id", "respondent_id", "code", "home_place", "work_place", "shops_json",
]  # fmt: skip


def make_old_file(path, version):
    """A file as version 3 or 4 left it, holding run "old" with one tick written: zone
    columns on places and agents, zone rows in the index, and (version 3) no run_names."""
    with closing(connect_writer(path)) as conn:
        conn.executescript(OLD_ZONE_TABLES)
        db.apply_schema(conn)  # puts back the indexes the dropped tables took with them
        if version == 3:
            conn.execute("DROP TABLE run_names")
        conn.execute("UPDATE schema_meta SET version = ?", (version,))
        insert_run(conn, run_row("old"), [], [])
        with transaction(conn):
            conn.executemany("INSERT INTO places VALUES ('old', ?, ?, ?, ?, ?)", OLD_PLACES)
            conn.executemany("INSERT INTO agents VALUES ('old', ?, ?, ?, ?, ?, ?, ?)", OLD_AGENTS)
        agents = [AgentTickRow(0, 0, 0.1), AgentTickRow(1, 1, 0.1)]
        index = [IndexRow(scope, value) for scope, value in OLD_INDEX]
        write_tick(conn, "old", 0, agents, [], index, None, Checkpoint("{}", "fp"))


def columns(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


@pytest.mark.parametrize("version", [3, 4])
def test_an_old_file_is_backed_up_then_upgraded_without_its_zone_columns(tmp_path, version):
    """A version 3 or 4 file (zone columns on places and agents, zone rows in the index)
    opened by the writer; expected: a copy old.v<N>-backup.db beside it keeps version N and
    the zone columns with their values; the file itself is version 5 with no zone column,
    every stored row (zone index rows included) is still there, foreign keys still hold, and
    a new run and a run name can be stored in it."""
    path = tmp_path / "old.db"
    make_old_file(path, version)
    with closing(connect_writer(path)) as conn:
        assert db.schema_version(conn) == SCHEMA_VERSION == 5
        assert (columns(conn, "places"), columns(conn, "agents")) == (PLACE_COLUMNS, AGENT_COLUMNS)
        places = conn.execute(
            "SELECT place_id, kind, building, entrances_json FROM places ORDER BY place_id"
        )
        assert places.fetchall() == [(p, k, b, e) for p, k, b, _, e in OLD_PLACES]
        agents = conn.execute(
            "SELECT agent_id, respondent_id, code, home_place, work_place, shops_json"
            " FROM agents ORDER BY agent_id"
        )
        assert agents.fetchall() == [(a, r, c, h, w, s) for a, r, c, _, h, w, s in OLD_AGENTS]
        index = conn.execute("SELECT scope, value FROM index_series ORDER BY value")
        assert index.fetchall() == OLD_INDEX
        assert (count(conn, "agent_ticks", "old"), last_tick(conn, "old")) == (2, 0)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        add_run(conn, "new")
        assert count(conn, "agents", "new") == 2
        conn.execute("INSERT INTO run_names VALUES ('old', 'kept')")
    backup = tmp_path / f"old.v{version}-backup.db"
    assert backup.is_file()
    with closing(sqlite3.connect(backup)) as old:
        assert old.execute("SELECT version FROM schema_meta").fetchone() == (version,)
        assert "zone" in columns(old, "places") and "zone" in columns(old, "agents")
        zones = old.execute("SELECT place_id, zone FROM places ORDER BY place_id").fetchall()
        assert zones == [(0, 2), (1, 0), (2, 1)]
        zones = old.execute("SELECT agent_id, zone FROM agents ORDER BY agent_id").fetchall()
        assert zones == [(0, 2), (1, 1)]
        assert old.execute("SELECT COUNT(*) FROM index_series").fetchone() == (4,)


def test_a_reader_reads_a_version_4_file_without_changing_it(tmp_path):
    """A version 4 file opened only by a reader; expected: it opens read-only at version 4,
    the index reads as the town's "all" series alone (the zone rows are ignored), agents and
    their profiles read as usual, a write is refused, and the file is left as it was: zone
    columns kept and no backup made."""
    path = tmp_path / "old.db"
    make_old_file(path, 4)
    with closing(connect_reader(path)) as conn:
        assert db.schema_version(conn) == 4
        assert readers.list_runs(conn) == ["old"]
        assert readers.index_table(conn, "old") == {"all": [readers.IndexPoint(0, 10.0)]}
        assert readers.agent_profile(conn, "old", 1) == readers.AgentProfile(1, "C2")
        assert [r.agent_id for r in readers.agent_rows(conn, "old", 0)] == [0, 1]
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("ALTER TABLE places DROP COLUMN zone")
        assert "zone" in columns(conn, "places") and "zone" in columns(conn, "agents")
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
