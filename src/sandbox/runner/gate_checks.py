"""The Stage 3 live gate's checks, computed from stored runs (build pipeline Stage 3;
vault note `stage-3-plan`, "Live gate checks").

Read-only: every number comes from the run database. The same code checks the paid live
gate and, in the tests, offline runs, so the checks themselves are tested before any money
is spent.

A logical decision is an agent's first decide attempt and what followed it (repair, re-
queue); see `run.decision_stats`. "Valid" means applied from the first attempt or its
same-tick repair; a decision applied only after the re-queue is not valid but not lost.
"""

import json
import math
import sqlite3
import zlib
from collections.abc import Sequence
from typing import Any

from sandbox.domain import burden
from sandbox.domain.persona import decode
from sandbox.runner import db
from sandbox.runner.run import LOST_LIMIT, decision_stats

MIN_DECISIONS = 500
VALID_LOWER_BOUND = 0.97
MOVE_TO_FLOOR = 0.05
AT_LIMIT_BURDEN = 0.99
AT_LIMIT_SHARE = 0.10
CLAMP_REVIEW_SHARE = 0.30
Z95 = 1.959963984540054

APPLIED = "(failure_reason IS NULL OR failure_reason = 'out_of_range')"
# The logical decision a decide row belongs to: its first attempt's tick (D7's re-queue
# is always made the tick after).
GROUP = "agent_id, tick - (attempt = 3)"


def wilson_lower(successes: int, n: int, z: float = Z95) -> float:
    """The lower end of the Wilson score interval for a proportion (0 when n is 0)."""
    if n == 0:
        return 0.0
    p = successes / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / (1 + z * z / n)


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile (q in 0-100); None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def _one(conn: sqlite3.Connection, sql: str, *args: Any) -> Any:
    return conn.execute(sql, args).fetchone()[0]


def run_checks(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    """One run's gate numbers."""
    stats = decision_stats(conn, run_id)
    valid = _one(
        conn,
        f"SELECT COUNT(*) FROM (SELECT MAX(CASE WHEN attempt <= 2 AND {APPLIED} THEN 1"
        f" ELSE 0 END) AS ok FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
        f" GROUP BY {GROUP}) WHERE ok = 1",
        run_id,
    )
    first = conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM(CASE WHEN {APPLIED} THEN 1 ELSE 0 END), 0)"
        " FROM decisions WHERE run_id = ? AND call_kind = 'decide' AND attempt = 1",
        (run_id,),
    ).fetchone()
    actions = dict(
        conn.execute(
            f"SELECT action, COUNT(*) FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
            f" AND {APPLIED} GROUP BY action",
            (run_id,),
        ).fetchall()
    )
    no_delay = conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM(action = 'move_to'), 0) FROM decisions"
        f" WHERE run_id = ? AND call_kind = 'decide' AND {APPLIED}"
        " AND trigger_kind != 'delay'",
        (run_id,),
    ).fetchone()
    agents = _one(conn, "SELECT COUNT(*) FROM agents WHERE run_id = ?", run_id)
    at_limit = _one(
        conn,
        "SELECT COUNT(*) FROM (SELECT agent_id FROM agent_ticks WHERE run_id = ?"
        " GROUP BY agent_id HAVING MAX(burden) >= ?)",
        run_id,
        AT_LIMIT_BURDEN,
    )
    suspect = conn.execute(
        f"SELECT COUNT(*) FROM (SELECT MAX(CASE WHEN attempt <= 2 AND {APPLIED}"
        " AND (warnings_json LIKE '%language:%' OR warnings_json LIKE '%long:%')"
        f" THEN 1 ELSE 0 END) AS s FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
        f" GROUP BY {GROUP}) WHERE s = 1",
        (run_id,),
    ).fetchone()[0]
    latencies = [
        r[0]
        for r in conn.execute(
            "SELECT latency_ms FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
            " AND attempt = 1 AND injected = 0 AND latency_ms IS NOT NULL",
            (run_id,),
        )
    ]
    logical = stats["decisions"]
    return {
        "decisions": logical,
        "valid": valid,
        "valid_share": valid / logical if logical else 0.0,
        "suspected_garbled": suspect,
        "first_attempt_valid_share": first[1] / first[0] if first[0] else 0.0,
        "lost": stats["lost"],
        "lost_rate": stats["lost_rate"],
        "lost_ok": stats["lost_rate"] < LOST_LIMIT,
        "actions": actions,
        "move_to_share": actions.get("move_to", 0) / logical if logical else 0.0,
        "move_to_share_without_delay": no_delay[1] / no_delay[0] if no_delay[0] else 0.0,
        "agents_at_limit_share": at_limit / agents if agents else 0.0,
        "latency_median_ms": percentile(latencies, 50),
        "latency_p90_ms": percentile(latencies, 90),
        "calls": stats["calls"],
        "cost": stats["cost"],
        "cost_per_decision": stats["cost"] / logical if logical else 0.0,
        "reflections": stats["reflections"],
        "reflections_lost": stats["reflections_lost"],
        "reflection_reached": reflection_reached(conn, run_id),
        "clamp_by_band": clamp_by_band(conn, run_id),
    }


def reflection_reached(conn: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    """The first decision whose prompt showed a reflection memory written at an earlier
    tick, with the line of the prompt that carries it; None if there is none."""
    reflections = {
        mid: (tick, content)
        for mid, tick, content in conn.execute(
            "SELECT memory_id, tick, content FROM memories WHERE run_id = ?"
            " AND kind = 'reflection'",
            (run_id,),
        )
    }
    if not reflections:
        return None
    for tick, agent, attempt, ids in conn.execute(
        "SELECT tick, agent_id, attempt, memory_ids_json FROM decisions WHERE run_id = ?"
        " AND call_kind = 'decide' AND memory_ids_json IS NOT NULL ORDER BY tick, agent_id",
        (run_id,),
    ):
        shown = [m for m in json.loads(ids) if m in reflections and reflections[m][0] < tick]
        if not shown:
            continue
        blob = conn.execute(
            f"SELECT prompt_blob FROM {db.replay_source(conn)[0]} WHERE run_id = ? AND tick = ?"
            " AND agent_id = ? AND call_kind = 'decide' AND attempt = ?",
            (run_id, tick, agent, attempt),
        ).fetchone()
        excerpt = None
        text = reflections[shown[0]][1]
        if blob is not None and blob[0] is not None:
            messages = json.loads(zlib.decompress(blob[0]).decode("utf-8"))
            prompt = "\n".join(content for _, content in messages)
            needle = text[-40:]
            excerpt = next((line for line in prompt.splitlines() if needle in line), None)
        return {
            "tick": tick,
            "agent_id": agent,
            "memory_id": shown[0],
            "reflection_tick": reflections[shown[0]][0],
            "prompt_line": excerpt,
        }
    return None


def clamp_by_band(conn: sqlite3.Connection, run_id: str) -> dict[str, dict[str, Any]]:
    """Per D16 band, how often the engine changed the model's level on applied burden-
    channel decisions (the D16 bounds when they apply to the model, else only the distance
    cap, U8). Above 30% in a band is flagged for review."""
    codes = dict(conn.execute("SELECT agent_id, code FROM agents WHERE run_id = ?", (run_id,)))
    counts: dict[str, list[int]] = {}
    for agent, raw, level in conn.execute(
        f"SELECT agent_id, delta_raw, delta_clamped FROM decisions WHERE run_id = ?"
        f" AND burden_channel = 1 AND {APPLIED}",
        (run_id,),
    ):
        b = burden.band(burden.reactivity(decode(codes[agent]))).value
        seen = counts.setdefault(b, [0, 0])
        seen[0] += 1
        if level != max(0.0, min(1.0, raw)):
            seen[1] += 1
    return {
        b: {"decisions": n, "clamped": c, "share": c / n, "review": c / n > CLAMP_REVIEW_SHARE}
        for b, (n, c) in sorted(counts.items())
    }


def gate(conn: sqlite3.Connection, run_ids: Sequence[str]) -> dict[str, Any]:
    """The live gate over its runs: every check, and whether the gate passes."""
    runs = {r: run_checks(conn, r) for r in run_ids}
    decisions = sum(r["decisions"] for r in runs.values())
    valid = sum(r["valid"] for r in runs.values())
    lower = wilson_lower(valid, decisions)
    # Garbled text the hard checks miss counts as valid (calibration: 0 of 9 caught). Report
    # the share with every decision that drew a language or length warning counted invalid.
    suspect = sum(r["suspected_garbled"] for r in runs.values())
    strict_lower = wilson_lower(valid - suspect, decisions)
    move_to = sum(r["actions"].get("move_to", 0) for r in runs.values())
    checks = {
        "decisions_at_least_500": decisions >= MIN_DECISIONS,
        "valid_lower_bound_at_least_97pct": lower >= VALID_LOWER_BOUND,
        "lost_below_2pct_every_run": all(r["lost_ok"] for r in runs.values()),
        "move_to_at_least_5pct": (move_to / decisions if decisions else 0.0) >= MOVE_TO_FLOOR,
        "under_10pct_agents_at_limit_every_run": all(
            r["agents_at_limit_share"] < AT_LIMIT_SHARE for r in runs.values()
        ),
        "a_reflection_reaches_a_later_prompt": any(
            r["reflection_reached"] is not None for r in runs.values()
        ),
    }
    return {
        "runs": runs,
        "decisions": decisions,
        "valid": valid,
        "valid_share": valid / decisions if decisions else 0.0,
        "valid_wilson_lower_95": lower,
        "suspected_garbled": suspect,
        "valid_wilson_lower_95_if_suspects_invalid": strict_lower,
        "move_to_share": move_to / decisions if decisions else 0.0,
        "checks": checks,
        "passed": all(checks.values()),
        "clamp_review_bands": sorted(
            {b for r in runs.values() for b, c in r["clamp_by_band"].items() if c["review"]}
        ),
    }
