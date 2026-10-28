"""Command line for runs: `python -m sandbox.runner run | resume | export`.

    python -m sandbox.runner run --seed 1 --agents 40 --ticks 120 --roadblock 20,15,4,24,0.8
    python -m sandbox.runner run --scenario stage3 --decider rule
    python -m sandbox.runner run --scenario stage3-dev --seed 101 --decider live --spend-cap 1
    python -m sandbox.runner resume RUN_ID [--spend-cap 2]
    python -m sandbox.runner replay RUN_ID
    python -m sandbox.runner export RUN_ID OUTDIR

The database is `--db`, or the configured `database_path` (resolved from the repo root).
Prints the run id, status, final fingerprint, decision statistics and timing. Exits 1 when
the run fails and 2 when it completes but is invalid (more than 2% of decisions lost, D7).
A live run calls the model and costs money; it needs OPENROUTER_API_KEY.
"""

import argparse
import sys
import time
from pathlib import Path

from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.domain.population import MATCH_GATE
from sandbox.providers.errors import ProviderError
from sandbox.runner import readers
from sandbox.runner.db import resolve_db_path
from sandbox.runner.export import export_run
from sandbox.runner.run import (
    DECIDERS,
    DEFAULT_MODEL,
    RunConfig,
    RunError,
    decision_stats,
    new_run_id,
    replay_config,
    resume_run,
    start_run,
)
from sandbox.runner.scenarios import SCENARIOS, scenario
from sandbox.tables import SYNTHETIC_PATH


def _roadblock(text: str) -> tuple[int, int, int, int, float]:
    try:
        x, y, start, duration, severity = text.split(",")
        return int(x), int(y), int(start), int(duration), float(severity)
    except ValueError as e:
        raise argparse.ArgumentTypeError(
            f"expected X,Y,START,DURATION,SEVERITY, got {text!r}"
        ) from e


def _pair(text: str) -> tuple[int, int]:
    try:
        tick, agent = text.split(",")
        return int(tick), int(agent)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"expected TICK,AGENT, got {text!r}") from e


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
    run.add_argument(
        "--scenario",
        choices=sorted(SCENARIOS),
        help="a pinned Stage 3 scenario (sets the disruptions and the ticks)",
    )
    run.add_argument(
        "--decider", choices=DECIDERS, default="none", help="who decides (default: none)"
    )
    run.add_argument("--model", help=f"model for --decider live (default: {DEFAULT_MODEL})")
    run.add_argument("--activation", choices=("gated", "full"), default="gated")
    run.add_argument("--no-memory", action="store_true", help="the memory-off arm (U2)")
    run.add_argument("--spend-cap", type=float, help="stop the run at this spend in US$")
    run.add_argument("--call-cap", type=int, help="stop the run after this many calls")
    run.add_argument(
        "--inject",
        type=_pair,
        action="append",
        default=[],
        metavar="TICK,AGENT",
        help="answer that decision's first attempt with a garbled reply; repeatable",
    )

    resume = sub.add_parser("resume", help="continue a run from its last checkpoint")
    resume.add_argument("run_id")
    resume.add_argument("--spend-cap", type=float)
    resume.add_argument("--call-cap", type=int)

    replay = sub.add_parser("replay", help="replay a run from its replay log, no model calls")
    replay.add_argument("run_id")
    replay.add_argument("--run-id", dest="new_run_id", help="the replay's run id")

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
    if args.scenario and args.roadblock:
        parser.error("--scenario sets the disruptions; leave out --roadblock")
    decision = _decision_args(args)
    if args.scenario:
        ticks, pinned = scenario(args.scenario)
        if args.map_seed != 1 or (args.map_width, args.map_height) != (41, 31):
            parser.error("the pinned scenarios are for map seed 1, 41 x 31")
        return RunConfig(
            seed=args.seed,
            n_agents=args.agents,
            n_ticks=ticks,
            disruptions=pinned,
            respondents_path=args.respondents,
            gate=None if args.no_gate else MATCH_GATE,
            distance_rule=not args.no_distance_rule,
            **decision,
        )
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
        **decision,
    )


def _decision_args(args: argparse.Namespace) -> dict:
    if args.decider == "none":
        return {}
    model = None
    if args.decider == "live":
        from sandbox.settings import get_settings

        model = args.model or get_settings().sim_model or DEFAULT_MODEL
    return {
        "decider": args.decider,
        "model": model,
        "activation": args.activation,
        "memory": not args.no_memory,
        "spend_cap": args.spend_cap,
        "call_cap": args.call_cap,
        "inject": tuple(args.inject),
    }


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
    with readers.open_reader(db_path) as conn:
        stats = decision_stats(conn, run_id)
    invalid = False
    if stats["calls"]:
        print(
            f"decisions: {stats['decisions']}, lost {stats['lost']}"
            f" ({100 * stats['lost_rate']:.2f}%), reflections {stats['reflections']}"
            f" (lost {stats['reflections_lost']}), calls {stats['calls']},"
            f" cost ${stats['cost']:.4f}"
        )
        invalid = summary.invalid
        if invalid:
            print("INVALID: more than 2% of decisions were lost (D7)")
    print(f"time: {seconds:.2f} s")
    print(f"database: {db_path}")
    if summary.status != "complete":
        return 1
    return 2 if invalid else 0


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
        elif args.command == "replay":
            config = replay_config(db_path, args.run_id)
            args.run_id = args.new_run_id or new_run_id()
            print(f"run id: {args.run_id} (replay of {config.replay_of})", flush=True)
            run_id = start_run(db_path, config, run_id=args.run_id)
        else:
            run_id = resume_run(
                db_path, args.run_id, spend_cap=args.spend_cap, call_cap=args.call_cap
            )
    except (RunError, ProviderError, ValueError, RuntimeError) as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        run_id = getattr(args, "run_id", None)
        if run_id:
            _report(db_path, run_id, time.perf_counter() - started)
        return 1
    return _report(db_path, run_id, time.perf_counter() - started)


if __name__ == "__main__":
    sys.exit(main())
