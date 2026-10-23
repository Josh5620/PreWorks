"""Read-only queries over a run database, for the API, the CLI and exports.

Every function takes a connection from `db.connect_reader` (or `open_reader`) and refuses
any other: a reader never writes. They can be called while a run is being written; each
query sees the database as of the last committed tick.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sandbox.core.index import ZONE_SCOPES
from sandbox.runner import db
from sandbox.runner.db import AgentTickRow, RunStatus
from sandbox.runner.frames import Position, decode_frames

SCOPES = ("all", *ZONE_SCOPES)
AGENT_TICK_COLUMNS = (
    "agent_id, place_id, burden, d_distance, d_traffic, lost, waits, blocked, detour,"
    " slow_steps, late, travelled"
)


class NotReadOnlyError(RuntimeError):
    """A reader was given a connection that can write."""


@dataclass(frozen=True)
class RunSummary:
    run_id: str
    status: RunStatus
    failure_reason: str | None
    seed: int
    map_seed: int
    n_agents: int
    n_ticks: int
    last_tick: int | None
    final_fingerprint: str | None
    config_hash: str
    code_version: str
    created_at: str
    config: dict[str, Any]

    @property
    def ticks_done(self) -> int:
        return 0 if self.last_tick is None else self.last_tick + 1


@dataclass(frozen=True)
class IndexPoint:
    tick: int
    value: float


@contextmanager
def open_reader(path: Path) -> Iterator[sqlite3.Connection]:
    """A read-only connection that is always closed."""
    with closing(db.connect_reader(path)) as conn:
        yield conn


def _read_only(conn: sqlite3.Connection) -> sqlite3.Connection:
    if conn.execute("PRAGMA query_only").fetchone()[0] != 1:
        raise NotReadOnlyError("readers take a connection from db.connect_reader")
    return conn


@contextmanager
def snapshot(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One read transaction (`BEGIN` ... `COMMIT`): every query inside sees the database as
    of the same committed tick, even while the writer goes on writing (WAL keeps the
    snapshot). The connection stays read-only."""
    _read_only(conn).execute("BEGIN")
    try:
        yield conn
    finally:
        if conn.in_transaction:
            conn.execute("COMMIT")


def list_runs(conn: sqlite3.Connection, *, newest_first: bool = False) -> list[str]:
    """Run ids, oldest first (or newest first). Runs created in the same second keep their
    insertion order."""
    order = "created_at DESC, rowid DESC" if newest_first else "created_at, rowid"
    rows = _read_only(conn).execute(f"SELECT run_id FROM runs ORDER BY {order}")
    return [r[0] for r in rows]


def run_summary(conn: sqlite3.Connection, run_id: str) -> RunSummary | None:
    """A run's status and configuration, or None if there is no such run."""
    row = (
        _read_only(conn)
        .execute(
            "SELECT run_id, status, failure_reason, seed, map_seed, last_tick,"
            " final_fingerprint, config_hash, code_version, created_at, config_json"
            " FROM runs WHERE run_id = ?",
            (run_id,),
        )
        .fetchone()
    )
    if row is None:
        return None
    config = json.loads(row[10])
    return RunSummary(
        run_id=row[0],
        status=row[1],
        failure_reason=row[2],
        seed=row[3],
        map_seed=row[4],
        n_agents=config["n_agents"],
        n_ticks=config["n_ticks"],
        last_tick=row[5],
        final_fingerprint=row[6],
        config_hash=row[7],
        code_version=row[8],
        created_at=row[9],
        config=config,
    )


def last_tick(conn: sqlite3.Connection, run_id: str) -> int | None:
    """The last tick written, None before the first (or for a missing run)."""
    row = (
        _read_only(conn)
        .execute("SELECT last_tick FROM runs WHERE run_id = ?", (run_id,))
        .fetchone()
    )
    return None if row is None else row[0]


def index_series(conn: sqlite3.Connection, run_id: str, scope: str = "all") -> list[IndexPoint]:
    """The burden index for one scope ("all" or a zone), in tick order."""
    if scope not in SCOPES:
        raise ValueError(f"scope is one of {SCOPES}, got {scope!r}")
    rows = _read_only(conn).execute(
        "SELECT tick, value FROM index_series WHERE run_id = ? AND scope = ? ORDER BY tick",
        (run_id, scope),
    )
    return [IndexPoint(t, v) for t, v in rows]


def index_table(conn: sqlite3.Connection, run_id: str) -> dict[str, list[IndexPoint]]:
    """Every scope's series, by scope; scopes with no rows are left out."""
    out: dict[str, list[IndexPoint]] = {}
    for scope in SCOPES:
        series = index_series(conn, run_id, scope)
        if series:
            out[scope] = series
    return out


def frames_for_tick(
    conn: sqlite3.Connection, run_id: str, tick: int
) -> list[list[Position]] | None:
    """Decoded `positions[step][agent]` for a day tick; None for a night or unwritten tick."""
    row = (
        _read_only(conn)
        .execute("SELECT blob FROM frames WHERE run_id = ? AND tick = ?", (run_id, tick))
        .fetchone()
    )
    return None if row is None else decode_frames(row[0])


def frame_ticks(conn: sqlite3.Connection, run_id: str) -> list[int]:
    """Ticks that have a frame, in order."""
    rows = _read_only(conn).execute(
        "SELECT tick FROM frames WHERE run_id = ? ORDER BY tick", (run_id,)
    )
    return [r[0] for r in rows]


def _agent_tick(row: tuple) -> AgentTickRow:
    *head, late, travelled = row
    return AgentTickRow(*head, late=bool(late), travelled=bool(travelled))


def agent_rows(conn: sqlite3.Connection, run_id: str, tick: int) -> list[AgentTickRow]:
    """Every agent's row for one tick, in agent-id order."""
    rows = _read_only(conn).execute(
        f"SELECT {AGENT_TICK_COLUMNS} FROM agent_ticks WHERE run_id = ? AND tick = ?"
        " ORDER BY agent_id",
        (run_id, tick),
    )
    return [_agent_tick(r) for r in rows]


def agent_zones(conn: sqlite3.Connection, run_id: str) -> list[int]:
    """Every agent's home zone, in agent-id order (empty before setup is stored)."""
    rows = _read_only(conn).execute(
        "SELECT zone FROM agents WHERE run_id = ? ORDER BY agent_id", (run_id,)
    )
    return [r[0] for r in rows]


def iter_agent_ticks(conn: sqlite3.Connection, run_id: str) -> Iterator[tuple[int, AgentTickRow]]:
    """(tick, row) for the whole run, by tick then agent id."""
    rows = _read_only(conn).execute(
        f"SELECT tick, {AGENT_TICK_COLUMNS} FROM agent_ticks WHERE run_id = ?"
        " ORDER BY tick, agent_id",
        (run_id,),
    )
    for tick, *rest in rows:
        yield tick, _agent_tick(tuple(rest))
