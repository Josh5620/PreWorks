"""`run_zip` gives the interface's download: a run's index, agent rows, disruptions,
decisions and memories as one zip a person can open. Prompts, raw replies, trait codes and
respondent ids stay out of it (NFR-10).
"""

import csv
import io
import json
import sqlite3
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import asdict

from sandbox.runner import readers

INDEX_FIELDS = ("tick", "scope", "value")
ZIP_DISRUPTIONS = ("disruption_id", "kind", "severity", "start_tick", "duration")
ZIP_DECISIONS = (
    "tick",
    "agent_id",
    "call_kind",
    "attempt",
    "trigger_kind",
    "action",
    "target",
    "utterance",
    "rationale",
    "delta_raw",
    "delta_charged",
    "failure_reason",
)
ZIP_AGENTS = ("tick", "agent_id", "place_id", "burden", "lost", "travelled")
ZIP_MEMORIES = ("tick", "agent_id", "kind", "content")


def _csv_text(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def _select(
    conn: sqlite3.Connection, table: str, columns: Sequence[str], run_id: str, order: str
) -> list[tuple]:
    return conn.execute(
        f"SELECT {', '.join(columns)} FROM {table} WHERE run_id = ? ORDER BY {order}", (run_id,)
    ).fetchall()


def run_zip(conn: sqlite3.Connection, summary: readers.RunSummary, name: str | None) -> bytes:
    """The zip for a stored run. A run cut short exports what it wrote, and says so."""
    run_id = summary.run_id
    series = readers.index_series(conn, run_id)
    index_rows = [(p.tick, "all", p.value) for p in series]
    agent_rows = [
        (tick, r.agent_id, r.place_id, r.burden, r.lost, int(r.travelled))
        for tick, r in readers.iter_agent_ticks(conn, run_id)
    ]
    about = {
        "run_id": run_id,
        "name": name,
        "status": summary.status,
        "failure_reason": summary.failure_reason,
        "ticks_done": summary.ticks_done,
        "created_at": summary.created_at,
        "code_version": summary.code_version,
        "config_hash": summary.config_hash,
        "index_summary": {"all": asdict(readers.summarise_index(series))},
        "config": summary.config,
    }
    files = {
        "run.json": json.dumps(about, indent=2),
        "index.csv": _csv_text(INDEX_FIELDS, sorted(index_rows)),
        "agents.csv": _csv_text(ZIP_AGENTS, agent_rows),
        "disruptions.csv": _csv_text(
            ZIP_DISRUPTIONS, _select(conn, "disruptions", ZIP_DISRUPTIONS, run_id, "disruption_id")
        ),
        "decisions.csv": _csv_text(
            ZIP_DECISIONS,
            _select(conn, "decisions", ZIP_DECISIONS, run_id, "tick, agent_id, attempt"),
        ),
        "memories.csv": _csv_text(
            ZIP_MEMORIES,
            _select(conn, "memories", ZIP_MEMORIES, run_id, "tick, agent_id, memory_id"),
        ),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, text in files.items():
            archive.writestr(filename, text)
    return buffer.getvalue()
