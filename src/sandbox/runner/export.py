"""Export a run's burden index and agent rows to CSV and JSON Lines.

Writes into one directory, one file per table and format:

    index_series.csv / .jsonl   tick, scope, value
    agent_ticks.csv / .jsonl    tick and every agent_ticks column
    run.json                    the run summary, with its configuration

`run_zip` gives the interface's download: the same data as one zip a person can open, with
the disruptions, decisions and memories too. Prompts, raw replies, trait codes and
respondent ids stay out of it (NFR-10).
"""

import csv
import io
import json
import sqlite3
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from sandbox.runner import readers
from sandbox.runner.db import AgentTickRow

FORMATS = ("csv", "jsonl")
INDEX_FIELDS = ("tick", "scope", "value")
AGENT_FIELDS = ("tick", *(f.name for f in fields(AgentTickRow)))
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
ZIP_AGENTS = ("tick", "agent_id", "zone", "place_id", "burden", "lost", "travelled")
ZIP_MEMORIES = ("tick", "agent_id", "kind", "content")


def _write(path: Path, names: tuple[str, ...], rows: list[dict[str, Any]], fmt: str) -> Path:
    if fmt == "csv":
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=names, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with path.open("w", encoding="utf-8", newline="\n") as f:
            for row in rows:
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
    return path


def export_run(
    db_path: Path, run_id: str, out_dir: Path, formats: tuple[str, ...] = FORMATS
) -> list[Path]:
    """Write the run's index series and agent rows in each format; returns the files written.
    Raises KeyError for a missing run. Reads only, in one read transaction, so an export of
    a run still being written never mixes ticks."""
    unknown = set(formats) - set(FORMATS)
    if unknown:
        raise ValueError(f"unknown formats {sorted(unknown)}; choose from {FORMATS}")
    with readers.open_reader(db_path) as conn, readers.snapshot(conn):
        summary = readers.run_summary(conn, run_id)
        if summary is None:
            raise KeyError(run_id)
        index_rows = [
            {"tick": p.tick, "scope": scope, "value": p.value}
            for scope, series in readers.index_table(conn, run_id).items()
            for p in series
        ]
        index_rows.sort(key=lambda r: (r["tick"], readers.SCOPES.index(r["scope"])))
        agent_rows = [
            {"tick": tick, **asdict(row)} for tick, row in readers.iter_agent_ticks(conn, run_id)
        ]

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for fmt in formats:
        written.append(_write(out_dir / f"index_series.{fmt}", INDEX_FIELDS, index_rows, fmt))
        written.append(_write(out_dir / f"agent_ticks.{fmt}", AGENT_FIELDS, agent_rows, fmt))
    run_json = out_dir / "run.json"
    run_json.write_text(json.dumps(asdict(summary), indent=2) + "\n", encoding="utf-8")
    written.append(run_json)
    return written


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
    zones = readers.agent_zones(conn, run_id)
    table = readers.index_table(conn, run_id)
    index_rows = [
        (p.tick, scope, p.value) for scope in readers.SCOPES for p in table.get(scope, [])
    ]
    agent_rows = [
        (tick, r.agent_id, zones[r.agent_id], r.place_id, r.burden, r.lost, int(r.travelled))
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
        "index_summary": {
            scope: asdict(readers.summarise_index(table.get(scope, []))) for scope in readers.SCOPES
        },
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
