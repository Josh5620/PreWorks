"""E2: check the pre-registered behaviour patterns on stored runs. Free: it makes no calls.

    .venv/Scripts/python.exe scripts/e2_patterns.py --runs RUN1 ... RUN5 [--memory-off OFF1 ...]
    .venv/Scripts/python.exe scripts/e2_patterns.py --runs RUN ... --exploratory

Runs that are not the pre-registered data (docs/research/e2-patterns-preregistration.md) are refused
unless --exploratory is given. Results go to docs/research/e2-results.md and .json; exploratory ones
go to the git-ignored reports/ folder and say so. P7 needs the memory-off arm, paired with
--runs by order.
"""

import argparse
import json
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

from analysis import check_pairs
from e2 import data_problems, load_patterns, p7

from sandbox.runner import db
from sandbox.settings import get_settings

ROOT = Path(__file__).resolve().parents[2]
KIND_WORDS = {"model": "model test", "persona": "persona fidelity"}


def _number(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.3f}"


def _finding(p: dict[str, Any]) -> str:
    """One line of a pattern's numbers."""
    if p.get("untestable"):
        return "too few decisions to test"
    if p["id"] == "P1":
        return (
            f"street {p['means']['street']:.3f}, nearby {p['means']['nearby']:.3f},"
            f" area {p['means']['area']:.3f}; street - area {_number(p['difference'])}"
            f" ({_number(p['low'])} to {_number(p['high'])})"
        )
    if p["id"] == "P3":
        every, no_floor = p["all_decisions"], p["severity_0_7_or_less"]
        return (
            f"all {_number(every['difference'])} ({_number(every['low'])} to"
            f" {_number(every['high'])}); severity 0.7 or less {_number(no_floor['difference'])}"
            f" ({_number(no_floor['low'])} to {_number(no_floor['high'])})"
        )
    if p["id"] == "P6":
        return (
            f"mean s {_number(p['mean_s'])} against a null 95th percentile"
            f" {_number(p['null_p95'])}; sign agreement {p['sign_agreement']:.0%} against"
            f" {p['null_sign_agreement']:.0%} by chance"
        )
    if p["id"] == "P7":
        return (
            f"{p['direction']}: {_number(p['mean'])} ({_number(p['low'])} to"
            f" {_number(p['high'])}), {p['matched']} matched"
        )
    return f"{_number(p['difference'])} ({_number(p['low'])} to {_number(p['high'])})"


def report(result: dict[str, Any]) -> str:
    lines = ["# E2 behaviour patterns: results", ""]
    if result["exploratory"]:
        lines += [
            "**Exploratory: these runs are not the pre-registered data, so this is not E2"
            " evidence.**",
            "",
            *[f"- {p}" for p in result["problems"]],
            "",
        ]
    lines += [
        f"Runs: {', '.join(result['runs'])}. Commit: `{result['commit']}`.",
        "",
        "| Pattern | Kind | Outcome | Finding |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {p['id']} | {KIND_WORDS[p['kind']]} | {p['outcome']} | {_finding(p)} |"
        for p in result["patterns"]
    ]
    lines += ["", "## Full numbers", "", "```json", json.dumps(result, indent=2), "```", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument(
        "--memory-off",
        nargs="+",
        help="the memory-off arm, paired in order with the first --runs",
    )
    parser.add_argument("--exploratory", action="store_true")
    args = parser.parse_args(argv)
    path = db.resolve_db_path(args.db or get_settings().database_path)
    with closing(db.connect_reader(path)) as conn:
        problems = data_problems(conn, args.runs)
        if problems and not args.exploratory:
            print("These runs are not the pre-registered E2 data:", file=sys.stderr)
            for problem in problems:
                print(f"- {problem}", file=sys.stderr)
            return 2
        found = load_patterns(conn, args.runs)
        if args.memory_off:
            # P7 may use fewer seeds than P1-P6 (Addendum 4: seeds 1-3); pair with the first runs
            pairs = list(zip(args.memory_off, args.runs[: len(args.memory_off)], strict=True))
            check_pairs(conn, pairs)
            found.append(p7(conn, pairs))
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    result = {
        "commit": commit,
        "exploratory": bool(problems),
        "problems": problems,
        "runs": args.runs,
        "memory_off": args.memory_off,
        "patterns": found,
    }
    out = ROOT / ("reports" if problems else "docs/research")
    out.mkdir(parents=True, exist_ok=True)
    name = "e2-exploratory" if problems else "e2-results"
    (out / f"{name}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    text = report(result)
    (out / f"{name}.md").write_text(text, encoding="utf-8")
    print(text.split("## Full numbers")[0])
    print(f"Written to {out / name}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
