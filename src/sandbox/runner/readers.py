"""Read-only queries over a run database, for the API, the CLI and exports.

Every function takes a connection from `db.connect_reader` (or `open_reader`) and refuses
any other: a reader never writes. They can be called while a run is being written; each
query sees the database as of the last committed tick.

Stage 3 adds a run's decision accounting (`decision_stats`, counted by
`run.decision_stats`) and the calls made at a tick (`tick_decisions`), one entry per agent
and call kind.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sandbox.domain.decision import REQUEUE_ATTEMPT
from sandbox.runner import db
from sandbox.runner.db import AgentTickRow, RunStatus
from sandbox.runner.frames import Position, decode_frames
from sandbox.runner.run import decision_stats as _decision_stats

AGENT_TICK_COLUMNS = (
    "agent_id, place_id, burden, d_distance, d_traffic, lost, waits, blocked, detour,"
    " slow_steps, late, travelled"
)
DECISION_COLUMNS = (
    "agent_id, call_kind, attempt, trigger_kind, origin_tick, action, target, utterance,"
    " rationale, delta_raw, delta_clamped, delta_charged, burden_channel, failure_reason,"
    " injected"
)
# A call whose last attempt failed with out_of_range still stands (D13: only its upset was
# clamped). D7: attempt 3 is the next-tick re-queue, which is never re-queued again.
APPLIED_FAILURES = frozenset({None, "out_of_range"})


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
    lost_rate: float | None = None
    flags: dict[str, Any] | None = None

    @property
    def ticks_done(self) -> int:
        return 0 if self.last_tick is None else self.last_tick + 1

    @property
    def decider(self) -> str:
        """Who decided: "none" for a run without decisions (Stage 2)."""
        decision = self.config.get("decision")
        return "none" if not decision else str(decision["decider"])

    @property
    def model(self) -> str | None:
        decision = self.config.get("decision")
        return None if not decision else decision.get("model")

    @property
    def invalid(self) -> bool:
        """Marked invalid on completion: more than 2% of its decisions lost (D7)."""
        return bool((self.flags or {}).get("invalid", False))


@dataclass(frozen=True)
class IndexPoint:
    tick: int
    value: float


@dataclass(frozen=True)
class DecisionStats:
    """A run's D7 accounting (see `run.decision_stats`)."""

    decisions: int
    lost: int
    lost_rate: float
    reflections: int
    reflections_lost: int
    calls: int
    cost: float


@dataclass(frozen=True)
class TickDecision:
    """One agent's call of one kind at a tick, as its last attempt at that tick.

    `attempts` counts every attempt so far, a re-queued call's attempts at the tick before
    included; `earlier_failures` are their failure reasons in order. `outcome` is "applied",
    "requeued" (failed; asked again next tick) or "lost". `injected` is set when any attempt
    was a deliberately garbled test reply. A reflection's text is its `rationale`.
    """

    agent_id: int
    call_kind: str
    trigger_kind: str | None
    origin_tick: int | None
    action: str | None
    target: str | None
    utterance: str | None
    rationale: str | None
    delta_raw: float | None
    delta_clamped: float | None
    delta_charged: float | None
    burden_channel: bool
    attempt: int
    attempts: int
    outcome: str
    failure_reason: str | None
    earlier_failures: tuple[str, ...]
    injected: bool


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


def run_names(conn: sqlite3.Connection) -> dict[str, str]:
    """Every named run's name."""
    rows = _read_only(conn).execute("SELECT run_id, name FROM runs WHERE name IS NOT NULL")
    return dict(rows)


def run_summary(conn: sqlite3.Connection, run_id: str) -> RunSummary | None:
    """A run's status and configuration, or None if there is no such run."""
    row = (
        _read_only(conn)
        .execute(
            "SELECT run_id, status, failure_reason, seed, map_seed, last_tick,"
            " final_fingerprint, config_hash, code_version, created_at, config_json,"
            " lost_rate, flags_json FROM runs WHERE run_id = ?",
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
        lost_rate=row[11],
        flags=None if row[12] is None else json.loads(row[12]),
    )


def index_series(conn: sqlite3.Connection, run_id: str) -> list[IndexPoint]:
    """The burden index for the whole town, in tick order. Files from before 2026-11-04
    also hold zone rows, which are left out."""
    rows = _read_only(conn).execute(
        "SELECT tick, value FROM index_series WHERE run_id = ? AND scope = 'all' ORDER BY tick",
        (run_id,),
    )
    return [IndexPoint(t, v) for t, v in rows]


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


def iter_agent_ticks(conn: sqlite3.Connection, run_id: str) -> Iterator[tuple[int, AgentTickRow]]:
    """(tick, row) for the whole run, by tick then agent id."""
    rows = _read_only(conn).execute(
        f"SELECT tick, {AGENT_TICK_COLUMNS} FROM agent_ticks WHERE run_id = ?"
        " ORDER BY tick, agent_id",
        (run_id,),
    )
    for tick, *rest in rows:
        yield tick, _agent_tick(tuple(rest))


def decision_stats(conn: sqlite3.Connection, run_id: str) -> DecisionStats:
    """The run's decisions, lost decisions, reflections, calls and cost so far, counted
    from its stored attempts (all zero for a run without decisions)."""
    return DecisionStats(**_decision_stats(_read_only(conn), run_id))


def _outcome(failure: str | None, requeued: bool) -> str:
    if failure in APPLIED_FAILURES:
        return "applied"
    return "requeued" if requeued else "lost"


def tick_decisions(conn: sqlite3.Connection, run_id: str, tick: int) -> list[TickDecision]:
    """The calls made at `tick`, one per agent and call kind (decide before reflect), in
    agent-id order; empty for a tick without calls, an unwritten tick or a run without
    decisions."""
    rows = _read_only(conn).execute(
        f"SELECT {DECISION_COLUMNS} FROM decisions WHERE run_id = ? AND tick = ?"
        " ORDER BY agent_id, call_kind, attempt",
        (run_id, tick),
    )
    groups: dict[tuple[int, str], list[tuple]] = {}
    for row in rows:
        groups.setdefault((row[0], row[1]), []).append(row)
    # A re-queued call (attempt 3) made its earlier attempts at the tick before.
    before: dict[int, list[tuple[str | None, int]]] = {}
    for agent_id, failure, injected in conn.execute(
        "SELECT e.agent_id, e.failure_reason, e.injected FROM decisions AS d"
        " JOIN decisions AS e ON e.run_id = d.run_id AND e.agent_id = d.agent_id"
        " AND e.call_kind = d.call_kind AND e.origin_tick = d.origin_tick"
        " AND e.tick = d.tick - 1 AND e.attempt < d.attempt"
        " WHERE d.run_id = ? AND d.tick = ? AND d.call_kind = 'decide' AND d.attempt = ?"
        " ORDER BY e.agent_id, e.attempt",
        (run_id, tick, REQUEUE_ATTEMPT),
    ):
        before.setdefault(agent_id, []).append((failure, injected))
    # A failed call counts as re-queued only if its re-queue was made; one dropped as stale,
    # or still pending when the run ended, is lost (as run.decision_stats counts it).
    requeued_next = {
        a
        for (a,) in conn.execute(
            "SELECT agent_id FROM decisions WHERE run_id = ? AND tick = ?"
            " AND call_kind = 'decide' AND attempt = ?",
            (run_id, tick + 1, REQUEUE_ATTEMPT),
        )
    }
    out = []
    for (agent_id, call_kind), tried in groups.items():
        last = tried[-1]
        attempt, trigger_kind, failure = last[2], last[3], last[13]
        earlier = before.get(agent_id, []) if call_kind == "decide" else []
        earlier = earlier + [(r[13], r[14]) for r in tried[:-1]]
        out.append(
            TickDecision(
                agent_id=agent_id,
                call_kind=call_kind,
                trigger_kind=trigger_kind,
                origin_tick=last[4],
                action=last[5],
                target=last[6],
                utterance=last[7],
                rationale=last[8],
                delta_raw=last[9],
                delta_clamped=last[10],
                delta_charged=last[11],
                burden_channel=bool(last[12]),
                attempt=attempt,
                attempts=len(earlier) + 1,
                outcome=_outcome(
                    failure,
                    call_kind == "decide"
                    and attempt < REQUEUE_ATTEMPT
                    and agent_id in requeued_next,
                ),
                failure_reason=failure,
                earlier_failures=tuple(f for f, _ in earlier if f is not None),
                injected=bool(last[14]) or any(bool(i) for _, i in earlier),
            )
        )
    return out


@dataclass(frozen=True)
class AgentProfile:
    agent_id: int
    code: str


@dataclass(frozen=True)
class AgentMemory:
    memory_id: int
    tick: int
    kind: str
    content: str


@dataclass(frozen=True)
class ScopeSummary:
    """One index series in four numbers. Higher is worse."""

    mean: float
    peak: float
    peak_tick: int
    final: float


def agent_profile(conn: sqlite3.Connection, run_id: str, agent_id: int) -> AgentProfile | None:
    """An agent's trait code, or None if the run has no such agent."""
    row = (
        _read_only(conn)
        .execute(
            "SELECT agent_id, code FROM agents WHERE run_id = ? AND agent_id = ?",
            (run_id, agent_id),
        )
        .fetchone()
    )
    return None if row is None else AgentProfile(*row)


def agent_burden(conn: sqlite3.Connection, run_id: str, agent_id: int) -> list[tuple[int, float]]:
    """(tick, burden) for one agent, in tick order."""
    rows = _read_only(conn).execute(
        "SELECT tick, burden FROM agent_ticks WHERE run_id = ? AND agent_id = ? ORDER BY tick",
        (run_id, agent_id),
    )
    return [(r[0], r[1]) for r in rows]


def agent_decisions(
    conn: sqlite3.Connection, run_id: str, agent_id: int
) -> list[tuple[int, TickDecision]]:
    """(tick, call) for every call one agent made, in tick order."""
    ticks = _read_only(conn).execute(
        "SELECT DISTINCT tick FROM decisions WHERE run_id = ? AND agent_id = ? ORDER BY tick",
        (run_id, agent_id),
    )
    return [
        (tick, d)
        for (tick,) in ticks.fetchall()
        for d in tick_decisions(conn, run_id, tick)
        if d.agent_id == agent_id
    ]


def agent_memories(conn: sqlite3.Connection, run_id: str, agent_id: int) -> list[AgentMemory]:
    """One agent's memories, in the order they were formed."""
    rows = _read_only(conn).execute(
        "SELECT memory_id, tick, kind, content FROM memories WHERE run_id = ? AND agent_id = ?"
        " ORDER BY tick, memory_id",
        (run_id, agent_id),
    )
    return [AgentMemory(*r) for r in rows]


def summarise_index(points: list[IndexPoint]) -> ScopeSummary:
    """The mean, the peak and its first tick, and the last value of one series."""
    if not points:
        return ScopeSummary(0.0, 0.0, 0, 0.0)
    peak = max(points, key=lambda p: p.value)
    mean = sum(p.value for p in points) / len(points)
    return ScopeSummary(mean, peak.value, peak.tick, points[-1].value)


@dataclass(frozen=True)
class StoredReport:
    model: str
    created_at: str
    analysis_json: str


def stored_report(conn: sqlite3.Connection, run_id: str) -> StoredReport | None:
    """A run's kept written analysis, or None (also for a file from before the table)."""
    if not db.has_table(_read_only(conn), "run_reports"):
        return None
    row = conn.execute(
        "SELECT model, created_at, analysis_json FROM run_reports WHERE run_id = ?", (run_id,)
    ).fetchone()
    return None if row is None else StoredReport(*row)


def stored_compare_report(conn: sqlite3.Connection, run_ids: str) -> StoredReport | None:
    """A comparison's kept written analysis by its sorted run ids, or None (also for a file
    from before the table)."""
    if not db.has_table(_read_only(conn), "compare_reports"):
        return None
    row = conn.execute(
        "SELECT model, created_at, analysis_json FROM compare_reports WHERE run_ids = ?",
        (run_ids,),
    ).fetchone()
    return None if row is None else StoredReport(*row)
