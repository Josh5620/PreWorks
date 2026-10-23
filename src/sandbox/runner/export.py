"""Export a run's burden index and agent rows to CSV and JSON Lines.

Writes into one directory, one file per table and format:

    index_series.csv / .jsonl   tick, scope, value
    agent_ticks.csv / .jsonl    tick and every agent_ticks column
    run.json                    the run summary, with its configuration
"""

import csv
import json
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from sandbox.runner import readers
from sandbox.runner.db import AgentTickRow

FORMATS = ("csv", "jsonl")
INDEX_FIELDS = ("tick", "scope", "value")
AGENT_FIELDS = ("tick", *(f.name for f in fields(AgentTickRow)))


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
