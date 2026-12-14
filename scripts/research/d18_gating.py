"""D18 (gated versus full activation) and U2's memory-off arm: runs and analysis.

PAID. The full-activation arm is about 4,800 decision calls a seed (about $5-8 for three
seeds); the memory-off arm about $1-1.5. Each needs the user's go at its own stop, the
live gate's commit (refuses on a dirty tree) and, for D18, the margin m written into
docs/research/d18-memory-off-preregistration.md first.

    .venv/Scripts/python.exe scripts/d18_gating.py run --arm full --gated RUN_A RUN_B RUN_C --yes
    .venv/Scripts/python.exe scripts/d18_gating.py run --arm memory-off --gated ... --yes
    .venv/Scripts/python.exe scripts/d18_gating.py analyse --gated ... --full ... --margin M \\
        [--memory-off ...]

The arms copy each gated run's configuration (seed, model, population, scenario) and change
only activation or memory. Writes docs/research/stage3-d18.md and .json.
"""

import argparse
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from analysis import (
    action_tvd,
    arm_measures,
    check_pairs,
    equivalence,
    index_difference,
    matched_upset_difference,
)
from e2 import load_patterns, p7

from sandbox.runner import db
from sandbox.runner.run import new_run_id, run_config_from_record, start_run
from sandbox.settings import get_settings

ROOT = Path(__file__).resolve().parents[2]
UPSET_MARGIN = 0.05


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def run_arm(
    path: Path, gated: list[str], arm: str, yes: bool, spend_cap: float | None
) -> list[str]:
    settings = get_settings()
    with closing(db.connect_reader(path)) as conn:
        records = [
            json.loads(
                conn.execute("SELECT config_json FROM runs WHERE run_id = ?", (r,)).fetchone()[0]
            )
            for r in gated
        ]
    print(f"{arm} arm: {len(records)} runs copying {', '.join(gated)}")
    if not yes:
        print("dry run: nothing sent. Re-run with --yes to make the paid runs.")
        return []
    if git("status", "--porcelain"):
        raise SystemExit("error: commit or stash every change first (untracked files too)")
    gate_commit = live_gate_commit()
    if gate_commit is None:
        raise SystemExit("error: no docs/research/stage3-live-gate.json; run the live gate first")
    changed = git("diff", "--name-only", gate_commit, "HEAD", "--", "src")
    if changed:
        raise SystemExit(
            f"error: code changed since the live gate's commit {gate_commit[:7]}: {changed}"
        )
    made = []
    for record in records:
        base = run_config_from_record(record)
        if base.decider == "replay":
            # The reference arm may be the live gate replayed under the current rule (U8); its
            # comparison arm calls the model live with the same setup.
            base = replace(base, decider="live", replay_of=None, inject=())
        if base.decider != "live" or not base.model:
            raise SystemExit(f"error: run seed {record['seed']} is not a live model run")
        cfg = replace(base, activation="full") if arm == "full" else replace(base, memory=False)
        cap = spend_cap if spend_cap is not None else settings.spend_cap_usd
        run_id = new_run_id()
        start_run(path, replace(cfg, spend_cap=cap), run_id=run_id, settings=settings)
        made.append(run_id)
        print(f"seed {record['seed']}: {run_id}")
    return made


def verdict(summary: dict, margin: float) -> str:
    if summary.get("outcome") == "untestable":
        return "inconclusive"
    return equivalence(summary["low"], summary["high"], margin)


def e2_agreement(conn: sqlite3.Connection, gated: list[str], full: list[str]) -> dict:
    """D18 secondary: whether P1-P6 reach the same outcome on the two arms (descriptive)."""
    arms = [{p["id"]: p["outcome"] for p in load_patterns(conn, runs)} for runs in (gated, full)]
    return {
        "gated": arms[0],
        "full": arms[1],
        "agree": sum(arms[0][k] == arms[1][k] for k in arms[0]),
        "of": len(arms[0]),
    }


def live_gate_commit() -> str | None:
    path = ROOT / "docs" / "research" / "stage3-live-gate.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("commit")


def analyse(path: Path, args: argparse.Namespace) -> dict:
    result: dict = {"commit": git("rev-parse", "HEAD"), "gated": args.gated}
    with closing(db.connect_reader(path)) as conn:
        if args.full:
            pairs = list(zip(args.gated, args.full, strict=True))
            check_pairs(conn, pairs)
            upset = matched_upset_difference(conn, pairs)
            index = index_difference(conn, pairs)
            verdicts = {
                "upset": verdict(upset, UPSET_MARGIN),
                "index": verdict(index, args.margin),
            }
            if all(v == "equivalent" for v in verdicts.values()):
                outcome = "pass"
            elif "not equivalent" in verdicts.values():
                outcome = "fail"
            else:
                outcome = "inconclusive"
            result["d18"] = {
                "full": args.full,
                "margin_upset": UPSET_MARGIN,
                "margin_index": args.margin,
                "matched_upset": upset,
                "index": index,
                "verdicts": verdicts,
                "outcome": outcome,
                "action_tvd": action_tvd(conn, args.gated, args.full),
                "secondary": {
                    "gated": arm_measures(conn, args.gated),
                    "full": arm_measures(conn, args.full),
                    "e2_verdicts": e2_agreement(conn, args.gated, args.full),
                },
            }
        if args.memory_off:
            pairs = list(zip(args.memory_off, args.gated, strict=True))
            check_pairs(conn, pairs)
            result["memory_off"] = {
                "runs": args.memory_off,
                "p7_memory_on_minus_off": p7(conn, pairs),
                "index_on_minus_off": index_difference(conn, pairs, level=0.95),
                "action_tvd": action_tvd(conn, args.gated, args.memory_off),
            }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--arm", choices=("full", "memory-off"), required=True)
    run.add_argument("--gated", nargs=3, required=True)
    run.add_argument("--yes", action="store_true")
    run.add_argument(
        "--spend-cap",
        type=float,
        help="US$ a run (default: settings; the full arm needs its own, agreed at its stop)",
    )
    an = sub.add_parser("analyse")
    an.add_argument("--gated", nargs=3, required=True)
    an.add_argument("--full", nargs=3)
    an.add_argument("--margin", type=float, help="D18 index margin m from the addendum")
    an.add_argument("--memory-off", nargs=3)
    args = parser.parse_args(argv)
    path = db.resolve_db_path(args.db or get_settings().database_path)
    if args.command == "run":
        if args.arm == "full" and args.spend_cap is None:
            parser.error("the full arm needs --spend-cap (about $2-3 a seed; agree it first)")
        run_arm(path, list(args.gated), args.arm, args.yes, args.spend_cap)
        return 0
    if args.full and args.margin is None:
        parser.error("D18 needs --margin (the addendum's m)")
    result = analyse(path, args)
    out = ROOT / "docs" / "research"
    out.mkdir(parents=True, exist_ok=True)
    (out / "stage3-d18.json").write_text(
        json.dumps(result, indent=2, sort_keys=True), encoding="utf-8"
    )
    (out / "stage3-d18.md").write_text(
        "# D18 and memory-off results\n\n```json\n"
        + json.dumps(result, indent=2, sort_keys=True)
        + "\n```\n",
        encoding="utf-8",
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
