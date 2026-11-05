"""The run database: one SQLite file in WAL mode with a single writer (decision D15).

This module and the rest of the runner are the only code that touches the file. The writer
writes one transaction per tick (`write_tick`), so a crash leaves the database at the end
of the last whole tick and a resume carries on from `runs.last_tick`. Readers open the file
read-only and can read while the writer is running.

Connections hold file handles: on Windows an open WAL connection keeps the database, `-wal`
and `-shm` files locked, so always close them (`with closing(connect_writer(p)) as conn:`).

Paths: `Settings.database_path` defaults to `data/sandbox.db`. A relative path is resolved
against the repository root by `resolve_db_path`, not against the working directory, so the
API, the CLI and the tests all find the same file wherever they are started from. An
absolute path is used as given.
"""

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass, fields
from importlib import resources
from pathlib import Path
from typing import Literal

INTERRUPTED = "stopped: the server stopped before this run finished"
SCHEMA_VERSION = 5
# Version 4 added `run_names`. Version 5 (2026-11-04) drops the `zone` column from `places`
# and `agents`: the town has no zones. A writer upgrades a version 3 or 4 file in place,
# after copying it to a backup beside it (`<name>.v<N>-backup.db`); readers (which never
# write) can still read an older file, so results already recorded stay usable.
UPGRADABLE_VERSIONS = frozenset({3, 4})
ZONE_COLUMNS = (("places", "zone"), ("agents", "zone"))
REPO_ROOT = Path(__file__).resolve().parents[3]
BUSY_TIMEOUT_MS = 5000

RunStatus = Literal["pending", "running", "complete", "failed", "stopped"]


class SchemaVersionError(RuntimeError):
    pass


class TickOrderError(RuntimeError):
    """A tick was written for a missing run, or not after the run's last written tick."""


# Rows. Field names are column names; run_id and tick are passed separately.


@dataclass(frozen=True, slots=True)
class RunRow:
    run_id: str
    config_json: str
    config_hash: str
    seed: int
    map_seed: int
    map_fingerprint: str
    code_version: str


@dataclass(frozen=True, slots=True)
class PlaceRow:
    place_id: int
    kind: str
    building: int
    entrances_json: str


@dataclass(frozen=True, slots=True)
class AgentRow:
    agent_id: int
    respondent_id: str
    code: str
    home_place: int
    work_place: int
    shops_json: str


@dataclass(frozen=True, slots=True)
class DisruptionRow:
    disruption_id: int
    kind: str
    severity: float
    start_tick: int
    duration: int
    tiles_json: str
    place_id: int | None = None


@dataclass(frozen=True, slots=True)
class AgentTickRow:
    agent_id: int
    place_id: int
    burden: float
    d_distance: float = 0.0
    d_traffic: float = 0.0
    lost: int = 0
    waits: int = 0
    blocked: int = 0
    detour: int = 0
    slow_steps: int = 0
    late: bool = False
    travelled: bool = False
    d_decision: float = 0.0


@dataclass(frozen=True, slots=True)
class StimulusRow:
    agent_id: int
    disruption_id: int
    kind: Literal["onset", "change", "ended"]
    distance: int
    band: str
    delta_raw: float
    delta_applied: float


@dataclass(frozen=True, slots=True)
class IndexRow:
    scope: Literal["all"]
    value: float


@dataclass(frozen=True, slots=True)
class Checkpoint:
    state_json: str
    fingerprint: str
    mind_json: str | None = None
    mind_fingerprint: str | None = None


# Stage 3 rows. The tick is the tick the row is written in (a re-queued call is keyed by
# the tick it is made at; origin_tick says which tick triggered it).


@dataclass(frozen=True, slots=True)
class DecisionRow:
    agent_id: int
    call_kind: Literal["decide", "reflect"]
    attempt: int
    prompt_hash: str
    prompt_version: str = ""
    trigger_kind: str | None = None
    origin_tick: int | None = None
    disruption_id: int | None = None
    burden_channel: bool = False
    raw_reply: str | None = None
    parsed_json: str | None = None
    action: str | None = None
    target: str | None = None
    utterance: str | None = None
    rationale: str | None = None
    delta_raw: float | None = None
    delta_clamped: float | None = None
    delta_charged: float | None = None
    rule_level: float | None = None
    raw_increase: float | None = None
    failure_reason: str | None = None
    warnings_json: str | None = None
    memory_ids_json: str | None = None
    targets_json: str | None = None
    action_top5_json: str | None = None
    model: str | None = None
    provider_served: str | None = None
    output_mode: str | None = None
    seed: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    latency_ms: int | None = None
    cost: float | None = None
    injected: bool = False


@dataclass(frozen=True, slots=True)
class ReplayRow:
    agent_id: int
    call_kind: Literal["decide", "reflect"]
    attempt: int
    prompt_hash: str
    reply: str | None
    error_kind: str | None = None
    prompt_blob: bytes | None = None


@dataclass(frozen=True, slots=True)
class TriggerRow:
    agent_id: int
    seq: int
    kind: str
    origin_tick: int
    attempt: int = 1
    disruption_id: int | None = None
    source_agent: int | None = None
    outcome: Literal["served", "dropped"] = "served"
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class MemoryRow:
    memory_id: int
    agent_id: int
    kind: str
    content: str
    importance: float | None = None
    source_agent: int | None = None
    disruption_id: int | None = None


@dataclass(frozen=True, slots=True)
class TrustRow:
    truster: int
    trustee: int
    value: float


def resolve_db_path(settings_path: Path | str) -> Path:
    """The database file for a configured path: absolute paths as given, relative paths
    under the repository root (never the working directory)."""
    path = Path(settings_path).expanduser()
    return path if path.is_absolute() else REPO_ROOT / path


def schema_sql() -> str:
    return resources.files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")


def apply_schema(conn: sqlite3.Connection) -> None:
    """Create any missing tables and record the schema version. Safe to repeat."""
    script = (
        f"BEGIN IMMEDIATE;\n{schema_sql()}\n"
        f"INSERT OR IGNORE INTO schema_meta (id, version) VALUES (1, {SCHEMA_VERSION});\n"
        "COMMIT;"
    )
    try:
        conn.executescript(script)
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


def schema_version(conn: sqlite3.Connection) -> int | None:
    has_meta = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_meta'"
    ).fetchone()
    if not has_meta:
        return None
    row = conn.execute("SELECT version FROM schema_meta WHERE id = 1").fetchone()
    return None if row is None else row[0]


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row[1] == column for row in conn.execute(f"PRAGMA table_info({table})"))


def _upgrade(conn: sqlite3.Connection, path: Path) -> None:
    """Bring an older file up to this version: add missing tables, then drop the zone
    columns. The file is first copied to a backup beside it, once."""
    found = schema_version(conn)
    if found not in UPGRADABLE_VERSIONS:
        return
    backup = path.with_name(f"{path.stem}.v{found}-backup{path.suffix}")
    if not backup.exists():
        with closing(sqlite3.connect(backup)) as target:
            conn.backup(target)
    apply_schema(conn)
    with transaction(conn):
        for table, column in ZONE_COLUMNS:
            if _has_column(conn, table, column):
                conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("UPDATE schema_meta SET version = ?", (SCHEMA_VERSION,))


def _check_version(
    conn: sqlite3.Connection, path: Path, also: frozenset[int] = frozenset()
) -> None:
    found = schema_version(conn)
    if found != SCHEMA_VERSION and found not in also:
        raise SchemaVersionError(f"{path} has schema version {found}, expected {SCHEMA_VERSION}")


def connect_writer(path: Path) -> sqlite3.Connection:
    """Open (and if needed create) the database for writing: WAL, foreign keys on, schema
    applied. The connection is in autocommit mode; group writes with `transaction`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if mode.lower() != "wal":
            raise sqlite3.OperationalError(f"could not switch {path} to WAL (got {mode})")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
        if schema_version(conn) is None:
            apply_schema(conn)
        _upgrade(conn, path)
        _check_version(conn, path)
    except BaseException:
        conn.close()
        raise
    return conn


def connect_reader(path: Path) -> sqlite3.Connection:
    """Open an existing database read-only. Works while the writer has it open; any write
    through this connection raises `sqlite3.OperationalError`."""
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, isolation_level=None)
    try:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA query_only = ON")
        _check_version(conn, path, also=UPGRADABLE_VERSIONS)
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """`BEGIN IMMEDIATE` (take the write lock now), then commit, or roll back on any error."""
    if conn.in_transaction:
        raise RuntimeError("a transaction is already open on this connection")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise


def _insert(
    conn: sqlite3.Connection, table: str, rows: Iterable, prefix: dict[str, object]
) -> None:
    rows = list(rows)
    if not rows:
        return
    names = [*prefix, *(f.name for f in fields(rows[0]))]
    sql = f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
    head = tuple(prefix.values())
    conn.executemany(sql, (head + astuple(row) for row in rows))


def insert_run(
    conn: sqlite3.Connection,
    run: RunRow,
    places: Iterable[PlaceRow],
    agents: Iterable[AgentRow],
    disruptions: Iterable[DisruptionRow] = (),
) -> None:
    """Store a new run and its setup (places, population, disruptions) in one transaction.
    The run starts as `pending` with no tick written."""
    with transaction(conn):
        _insert(conn, "runs", [run], {})
        scope = {"run_id": run.run_id}
        _insert(conn, "places", places, scope)
        _insert(conn, "agents", agents, scope)
        _insert(conn, "disruptions", disruptions, scope)


def set_run_status(
    conn: sqlite3.Connection,
    run_id: str,
    status: RunStatus,
    failure_reason: str | None = None,
    final_fingerprint: str | None = None,
) -> None:
    with transaction(conn):
        cur = conn.execute(
            "UPDATE runs SET status = ?, failure_reason = ?,"
            " final_fingerprint = COALESCE(?, final_fingerprint) WHERE run_id = ?",
            (status, failure_reason, final_fingerprint, run_id),
        )
        if cur.rowcount != 1:
            raise KeyError(run_id)


def stop_interrupted_runs(conn: sqlite3.Connection) -> int:
    """List runs left running by a crash as stopped, so nothing shows as running forever.
    Their checkpoints stay, so they can still be resumed. Call this before starting any run
    in this process; a run another process is writing would be listed stopped until it ends.
    Returns how many runs were changed."""
    return conn.execute(
        "UPDATE runs SET status = 'stopped', failure_reason = ?"
        " WHERE status IN ('pending', 'running')",
        (INTERRUPTED,),
    ).rowcount


def set_run_name(conn: sqlite3.Connection, run_id: str, name: str | None) -> None:
    """Name a stored run, or clear its name with None."""
    if name is None:
        conn.execute("DELETE FROM run_names WHERE run_id = ?", (run_id,))
    else:
        conn.execute(
            "INSERT INTO run_names (run_id, name) VALUES (?, ?)"
            " ON CONFLICT (run_id) DO UPDATE SET name = excluded.name",
            (run_id, name),
        )


def set_run_stats(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    lost_rate: float | None,
    flags_json: str | None,
    final_mind_fingerprint: str | None = None,
) -> None:
    """Record a run's Stage 3 statistics: the lost-decision rate, its flags and the mind's
    final fingerprint."""
    with transaction(conn):
        cur = conn.execute(
            "UPDATE runs SET lost_rate = ?, flags_json = ?,"
            " final_mind_fingerprint = COALESCE(?, final_mind_fingerprint) WHERE run_id = ?",
            (lost_rate, flags_json, final_mind_fingerprint, run_id),
        )
        if cur.rowcount != 1:
            raise KeyError(run_id)


def write_tick(
    conn: sqlite3.Connection,
    run_id: str,
    tick: int,
    agent_rows: Iterable[AgentTickRow],
    stimuli_rows: Iterable[StimulusRow],
    index_rows: Iterable[IndexRow],
    frame_blob: bytes | None,
    checkpoint: Checkpoint,
    *,
    decision_rows: Iterable[DecisionRow] = (),
    replay_rows: Iterable[ReplayRow] = (),
    trigger_rows: Iterable[TriggerRow] = (),
    memory_rows: Iterable[MemoryRow] = (),
    trust_rows: Iterable[TrustRow] = (),
) -> None:
    """Write one tick's rows, frame and checkpoint and advance `runs.last_tick`, all in one
    transaction: either the whole tick is stored or none of it is. `frame_blob` is None on
    night ticks. The Stage 3 rows (decisions, replies, triggers, memories, trust) are
    written in the same transaction. Raises `TickOrderError` if the run is missing or
    `tick` is not after its last written tick."""
    with transaction(conn):
        cur = conn.execute(
            "UPDATE runs SET last_tick = ?"
            " WHERE run_id = ? AND (last_tick IS NULL OR last_tick < ?)",
            (tick, run_id, tick),
        )
        if cur.rowcount != 1:
            raise TickOrderError(f"run {run_id!r} cannot take tick {tick}")
        scope = {"run_id": run_id, "tick": tick}
        _insert(conn, "agent_ticks", agent_rows, scope)
        _insert(conn, "stimuli", stimuli_rows, scope)
        _insert(conn, "index_series", index_rows, scope)
        if frame_blob is not None:
            conn.execute(
                "INSERT INTO frames (run_id, tick, blob) VALUES (?, ?, ?)",
                (run_id, tick, frame_blob),
            )
        _insert(conn, "triggers", trigger_rows, scope)
        _insert(conn, "decisions", decision_rows, scope)
        _insert(conn, "replay_log", replay_rows, scope)
        _insert(conn, "memories", memory_rows, scope)
        _insert(conn, "trust", trust_rows, scope)
        _insert(conn, "checkpoints", [checkpoint], scope)
