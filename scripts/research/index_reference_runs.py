"""Record the reference runs for the index retune (paid model calls).

Each copies the high reference run (run-dd8868927f20: town2, residents seed 4242, real
respondents, the same model, the legacy upset rules) and changes only the disruptions, so
the runs differ in nothing else. run-ref-low's roadblock reached nobody, so it became the
"everyday traffic" run and run-ref-light (5 residents reached) the low reference. A run
already in the database is skipped. Run with the owner's OK:

    .venv\\Scripts\\python.exe scripts\\research\\index_reference_runs.py --yes-spend
"""

import json
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace

from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.runner import db
from sandbox.runner.db import resolve_db_path
from sandbox.runner.run import run_config_from_record, start_run
from sandbox.settings import get_settings

HIGH = "run-dd8868927f20"
RB, RC = DisruptionType.ROADBLOCK, DisruptionType.ROAD_CLOSURE
RUNS = {
    "run-ref-low": (
        "Reference everyday traffic (AI)",
        (Disruption(0, RB, 0.4, 8, 8, (99,)),),
    ),
    "run-ref-light": (
        "Reference low (AI)",
        (Disruption(0, RB, 0.3, 8, 8, (128,)),),
    ),
    "run-ref-medium": (
        "Reference medium (AI)",
        (Disruption(0, RC, 0.6, 8, 16, (100, 101, 102)), Disruption(1, RB, 0.5, 28, 12, (630,))),
    ),
}


def main() -> int:
    if "--yes-spend" not in sys.argv:
        print("this makes paid model calls; pass --yes-spend to run", file=sys.stderr)
        return 2
    path = resolve_db_path(get_settings().database_path)
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
        record = json.loads(
            conn.execute("SELECT config_json FROM runs WHERE run_id = ?", (HIGH,)).fetchone()[0]
        )
        done = {r for (r,) in conn.execute("SELECT run_id FROM runs")}
    base = run_config_from_record(record)
    for run_id, (name, disruptions) in RUNS.items():
        if run_id in done:
            with closing(db.connect_writer(path)) as conn, conn:
                db.set_run_name(conn, run_id, name)
            continue
        config = replace(base, disruptions=disruptions, decider="live", spend_cap=1.0)
        start_run(path, config, run_id=run_id)
        with closing(db.connect_writer(path)) as conn, conn:
            db.set_run_name(conn, run_id, name)
        print(f"{run_id} done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
