"""Command line for runs: `python -m sandbox.runner run | resume | export`.

    python -m sandbox.runner run --seed 1 --agents 40 --ticks 120 --roadblock 20,15,4,24,0.8
    python -m sandbox.runner resume RUN_ID
    python -m sandbox.runner export RUN_ID OUTDIR

The database is `--db`, or the configured `database_path` (resolved from the repo root).
Prints the run id, status, final fingerprint and timing. Exits 1 when the run fails.
"""

import argparse
import sys
import time
from pathlib import Path

from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.domain.population import MATCH_GATE
from sandbox.runner import readers
from sandbox.runner.db import resolve_db_path
from sandbox.runner.export import export_run
from sandbox.runner.run import RunConfig, RunError, new_run_id, resume_run, start_run
from sandbox.tables import SYNTHETIC_PATH


def _roadblock(text: str) -> tuple[int, int, int, int, float]:
    try:
        x, y, start, duration, severity = text.split(",")
        return int(x), int(y), int(start), int(duration), float(severity)
    except ValueError as e:
        raise argparse.ArgumentTypeError(
            f"expected X,Y,START,DURATION,SEVERITY, got {text!r}"
        ) from e


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m sandbox.runner", description=__doc__)
    parser.add_argument("--db", type=Path, help="database file (default: settings)")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="start a new run")
    run.add_argument("--seed", type=int, default=1)
    run.add_argument("--agents", type=int, default=40)
    run.add_argument("--ticks", type=int, default=120)
    run.add_argument("--map-seed", type=int, default=1)
    run.add_argument("--map-width", type=int, default=41)
    run.add_argument("--map-height", type=int, default=31)
    run.add_argument("--respondents", type=Path, default=SYNTHETIC_PATH)
    run.add_argument("--no-gate", action="store_true", help="accept any population match")
    run.add_argument(
        "--no-distance-rule",
        action="store_true",
        help="turn the no-model distance rule off (traffic is the only burden)",
    )
    run.add_argument("--run-id", help="run id (default: generated)")
    run.add_argument(
        "--roadblock",
        type=_roadblock,
        action="append",
        default=[],
        metavar="X,Y,START,DURATION,SEV",
        help="add a roadblock; repeatable",
    )

    resume = sub.add_parser("resume", help="continue a run from its last checkpoint")
    resume.add_argument("run_id")

    export = sub.add_parser("export", help="write a run's index and agent rows to files")
    export.add_argument("run_id")
    export.add_argument("out_dir", type=Path)
    return parser


def _db_path(args: argparse.Namespace) -> Path:
    if args.db is not None:
        return resolve_db_path(args.db)
    from sandbox.settings import get_settings

    return resolve_db_path(get_settings().database_path)


def _run_config(args: argparse.Namespace, parser: argparse.ArgumentParser) -> RunConfig:
    disruptions = []
    for i, (x, y, start, duration, severity) in enumerate(args.roadblock):
        if not (0 <= x < args.map_width and 0 <= y < args.map_height):
            parser.error(f"roadblock ({x}, {y}) is off the {args.map_width}x{args.map_height} map")
        tile = y * args.map_width + x
        disruptions.append(
            Disruption(i, DisruptionType.ROADBLOCK, severity, start, duration, (tile,))
        )
    return RunConfig(
        seed=args.seed,
        n_agents=args.agents,
        n_ticks=args.ticks,
        map_seed=args.map_seed,
        map_width=args.map_width,
        map_height=args.map_height,
        disruptions=tuple(disruptions),
        distance_rule=not args.no_distance_rule,
        respondents_path=args.respondents,
        gate=None if args.no_gate else MATCH_GATE,
    )


def _report(db_path: Path, run_id: str, seconds: float) -> int:
    with readers.open_reader(db_path) as conn:
        summary = readers.run_summary(conn, run_id)
    if summary is None:
        print(f"run {run_id}: not found", file=sys.stderr)
        return 1
    print(f"status: {summary.status}")
    if summary.failure_reason:
        print(f"reason: {summary.failure_reason}")
    print(f"ticks: {summary.ticks_done}/{summary.n_ticks}")
    print(f"final fingerprint: {summary.final_fingerprint or '-'}")
    print(f"time: {seconds:.2f} s")
    print(f"database: {db_path}")
    return 0 if summary.status == "complete" else 1


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    db_path = _db_path(args)
    if args.command == "export":
        for path in export_run(db_path, args.run_id, args.out_dir):
            print(path)
        return 0

    started = time.perf_counter()
    try:
        if args.command == "run":
            config = _run_config(args, parser)
            args.run_id = args.run_id or new_run_id()
            print(f"run id: {args.run_id}", flush=True)
            run_id = start_run(db_path, config, run_id=args.run_id)
        else:
            run_id = resume_run(db_path, args.run_id)
    except (RunError, ValueError, RuntimeError) as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        run_id = getattr(args, "run_id", None)
        if run_id:
            _report(db_path, run_id, time.perf_counter() - started)
        return 1
    return _report(db_path, run_id, time.perf_counter() - started)


if __name__ == "__main__":
    sys.exit(main())
