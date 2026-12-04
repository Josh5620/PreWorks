"""Choose the tuned upset rules by replaying the reference runs (no cost).

Replays the everyday-traffic, low, medium and high reference AI runs
(scripts/research/index_reference_runs.py) from their logged replies under each setting, on a
temporary copy of the run database, and reads each one's headline index as the report counts
it (report.hit_facts) and the resident-quarter-days at 10 out of 10. Nothing is scaled.
Burden never enters a prompt, so every replay is exact whatever the setting.

    .venv\\Scripts\\python.exe scripts\\research\\calibrate_index.py            # the grid
    .venv\\Scripts\\python.exe scripts\\research\\calibrate_index.py --confirm  # TUNED only
"""

import itertools
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from dataclasses import replace
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="calibrate-index-"))
os.environ["CALL_LOG_DIR"] = str(TMP / "calls")  # keep data/calls clean

from sandbox.domain import burden  # noqa: E402
from sandbox.runner import readers, report  # noqa: E402
from sandbox.runner.db import resolve_db_path  # noqa: E402
from sandbox.runner.run import replay_config, start_run  # noqa: E402
from sandbox.settings import get_settings  # noqa: E402

REFERENCE = (
    ("everyday", "run-ref-low"),
    ("low", "run-ref-light"),
    ("medium", "run-ref-medium"),
    ("high", "run-dd8868927f20"),
)
TARGETS = (1.5, 2.0, 5.0, 7.0)


def headlines(db: Path, run_ids: list[str]) -> list[tuple[float, float, int]]:
    """(headline as the report shows it, whole-town run average), both out of 10, and the
    resident-ticks at 10 out of 10, per run."""
    out = []
    with readers.open_reader(db) as conn:
        for run_id in run_ids:
            hit, _, _ = report.hit_facts(conn, readers.run_summary(conn, run_id))
            town = readers.summarise_index(readers.index_series(conn, run_id)).mean
            sql = "SELECT COUNT(*) FROM agent_ticks WHERE run_id = ? AND burden >= 0.999"
            (top,) = conn.execute(sql, (run_id,)).fetchone()
            out.append((hit / 10, town / 10, top))
    return out


def replay_all(db: Path, tuning: burden.Tuning, tag: str) -> list[str]:
    ids = []
    for name, source in REFERENCE:
        run_id = f"cal-{tag}-{name}"
        start_run(db, replace(replay_config(db, source), tuning=tuning), run_id=run_id)
        ids.append(run_id)
    return ids


def series(conn: sqlite3.Connection, run_id: str) -> list[float]:
    sql = "SELECT value FROM index_series WHERE run_id = ? AND scope = 'all' ORDER BY tick"
    return [v for (v,) in conn.execute(sql, (run_id,))]


def main() -> int:
    source_db = resolve_db_path(get_settings().database_path)
    db = TMP / "calibrate.db"
    with (
        closing(sqlite3.connect(f"file:{source_db}?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(db)) as dst,
    ):
        src.backup(dst)

    # The legacy rules must reproduce what the reference runs stored.
    legacy = replay_all(db, burden.LEGACY_TUNING, "legacy")
    with closing(sqlite3.connect(db)) as conn:
        for (_, source), rep in zip(REFERENCE, legacy, strict=True):
            assert series(conn, source) == series(conn, rep), f"{rep} differs from {source}"
    print("legacy replays match; headline / town average:", headlines(db, legacy))

    if "--confirm" in sys.argv:
        print("TUNED", burden.TUNED, headlines(db, replay_all(db, burden.TUNED, "tuned")))
        return 0

    rows = []
    grid = itertools.product((1.0, 1.5, 2.0), (0.0, 0.5, 1.0), (1.0, 1.5))
    for traffic, everyday, stack in grid:
        tuning = burden.Tuning(True, stack, True, everyday_stack=everyday, traffic_scale=traffic)
        got = headlines(db, replay_all(db, tuning, f"{traffic}-{everyday}-{stack}"))
        miss = max(abs(h - t) for (h, _, _), t in zip(got, TARGETS, strict=True))
        rows.append((round(miss, 2), tuning, got))
        print(f"done traffic={traffic} everyday={everyday} stack={stack}", flush=True)

    rows.sort(key=lambda r: r[0])
    print("\n| traffic x | everyday stack | hold-up stack | everyday / low / medium / high"
          " | ticks at 10 | miss |")  # fmt: skip
    print("|---:|---:|---:|---|---|---:|")
    for miss, t, got in rows:
        head = " / ".join(f"{h:.1f}" for h, _, _ in got)
        top = " / ".join(str(n) for _, _, n in got)
        print(f"| {t.traffic_scale} | {t.everyday_stack} | {t.delay_stack} | {head} | {top}"
              f" | {miss:.2f} |")  # fmt: skip
    return 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)  # the database copy is about 300 MB
    sys.exit(code)
