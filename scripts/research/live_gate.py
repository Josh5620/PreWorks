"""The Stage 3 live gate: three paid runs and the gate's checks.

PAID (about $1-1.5, about 10 minutes a run). Needs OPENROUTER_API_KEY, refuses without
--yes and refuses on a working tree with uncommitted changes to tracked files, so the
results are tied to a commit.

Runs the pinned `stage3` scenario (docs/research/stage3-scenario.md) on seeds 1-3, 40 agents, the
real respondents (U3), with the model deciding, each run capped at the configured spend
(U4: $2), then the same seeds with the rule-based provider (free; their mean index fixes
the D18 margin, docs/research/d18-memory-off-preregistration.md). Computes the checks in
`gate_checks` (alongside) and writes docs/research/stage3-live-gate.md and .json.

    .venv/Scripts/python.exe scripts/live_gate.py --yes
    .venv/Scripts/python.exe scripts/live_gate.py --analyse RUN_A RUN_B RUN_C --rule R1 R2 R3
"""

import argparse
import json
import subprocess
import sys
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from analysis import mean_index
from gate_checks import gate

from sandbox.runner import db
from sandbox.runner.run import DEFAULT_MODEL, RunConfig, new_run_id, start_run
from sandbox.runner.scenarios import scenario
from sandbox.settings import get_settings
from sandbox.tables import REAL_PATH

ROOT = Path(__file__).resolve().parents[2]
SEEDS = (1, 2, 3)


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="make the paid runs")
    parser.add_argument("--model", default=None)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--analyse", nargs="+", metavar="RUN_ID", help="check stored runs")
    parser.add_argument("--rule", nargs="+", metavar="RUN_ID", help="their rule-based runs")
    args = parser.parse_args(argv)
    settings = get_settings()
    path = db.resolve_db_path(args.db or settings.database_path)
    model = args.model or settings.sim_model or DEFAULT_MODEL
    ticks, disruptions = scenario("stage3")
    timing: dict[str, float] = {}

    if args.analyse:
        live_ids, rule_ids = list(args.analyse), list(args.rule or [])
    else:
        if git("status", "--porcelain"):
            print(
                "error: commit or stash every change first (untracked files too)", file=sys.stderr
            )
            return 1
        if not REAL_PATH.is_file():
            print(f"error: the real respondent table {REAL_PATH} is missing", file=sys.stderr)
            return 1
        print(f"live gate: {model}, seeds {SEEDS}, spend cap ${settings.spend_cap_usd} a run")
        if not args.yes:
            print("dry run: nothing sent. Re-run with --yes to make the paid runs.")
            return 0
        live_ids, rule_ids = [], []
        for seed in SEEDS:
            base = RunConfig(
                seed=seed,
                n_agents=40,
                n_ticks=ticks,
                disruptions=disruptions,
                respondents_path=REAL_PATH,
            )
            live = replace(base, decider="live", model=model, spend_cap=settings.spend_cap_usd)
            run_id = new_run_id()
            started = time.perf_counter()
            start_run(path, live, run_id=run_id, settings=settings)
            timing[run_id] = round(time.perf_counter() - started, 1)
            live_ids.append(run_id)
            rule = replace(base, decider="rule")
            rule_id = new_run_id()
            start_run(path, rule, run_id=rule_id, settings=settings)
            rule_ids.append(rule_id)
            print(f"seed {seed}: live {run_id} ({timing[run_id]} s), rule {rule_id}")

    with closing(db.connect_reader(path)) as conn:
        result = gate(conn, live_ids)
        gaps = [
            abs(mean_index(conn, a) - mean_index(conn, b))
            for a, b in zip(live_ids, rule_ids, strict=False)
        ]
    result["model"] = model
    result["commit"] = git("rev-parse", "HEAD")
    result["wall_clock_s"] = timing
    result["rule_runs"] = rule_ids
    if gaps:
        mean_gap = sum(gaps) / len(gaps)
        result["d18_margin"] = {"mean_index_gap": mean_gap, "m": max(1.0, mean_gap / 3)}
    out = ROOT / "docs" / "research"
    out.mkdir(parents=True, exist_ok=True)
    (out / "stage3-live-gate.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str), encoding="utf-8"
    )
    (out / "stage3-live-gate.md").write_text(render(result), encoding="utf-8")
    print(json.dumps({"passed": result["passed"], "checks": result["checks"]}, indent=2))
    return 0 if result["passed"] else 3


def render(r: dict) -> str:
    lines = [
        "# Stage 3 live gate",
        "",
        f"Model `{r['model']}`, commit `{r['commit']}`, runs {', '.join(r['runs'])}."
        " Made by `scripts/live_gate.py`.",
        "",
        f"**Gate {'passed' if r['passed'] else 'NOT passed'}.**",
        "",
        "## Checks",
        "",
    ]
    lines += [f"- {k}: **{v}**" for k, v in r["checks"].items()]
    lines += [
        "",
        f"- Logical decisions: {r['decisions']}; valid {r['valid']}"
        f" ({100 * r['valid_share']:.2f}%),"
        f" Wilson lower 95% {100 * r['valid_wilson_lower_95']:.2f}%",
        f"- Suspected garbled (a language or length warning; the hard checks miss these):"
        f" {r['suspected_garbled']}; Wilson lower 95% if counted invalid"
        f" {100 * r['valid_wilson_lower_95_if_suspects_invalid']:.2f}% (reported, not gated)",
        f"- move_to share: {100 * r['move_to_share']:.2f}%",
        f"- Bands for D16 review (clamp above 30%): {', '.join(r['clamp_review_bands']) or 'none'}",
    ]
    if "d18_margin" in r:
        lines.append(
            f"- D18 margin m = {r['d18_margin']['m']:.2f} index points (mean |model - rule|"
            f" index gap {r['d18_margin']['mean_index_gap']:.2f})"
        )
    lines += ["", "## Per run", ""]
    for run_id, m in r["runs"].items():
        lines += [
            f"### {run_id}",
            "",
            f"- decisions {m['decisions']}, valid {100 * m['valid_share']:.2f}%, first attempt"
            f" {100 * m['first_attempt_valid_share']:.2f}%, lost {100 * m['lost_rate']:.2f}%",
            f"- move_to {100 * m['move_to_share']:.2f}% (without delay calls"
            f" {100 * m['move_to_share_without_delay']:.2f}%); actions {json.dumps(m['actions'])}",
            f"- agents at the limit {100 * m['agents_at_limit_share']:.1f}%",
            f"- latency median {m['latency_median_ms']} ms, p90 {m['latency_p90_ms']} ms;"
            f" wall clock {r['wall_clock_s'].get(run_id, '-')} s",
            f"- calls {m['calls']}, cost ${m['cost']:.4f} (${m['cost_per_decision']:.5f} a"
            " decision)",
            f"- reflections {m['reflections']} (lost {m['reflections_lost']}); reached a later"
            f" prompt: {json.dumps(m['reflection_reached'])}",
            f"- clamp by band: {json.dumps(m['clamp_by_band'])}",
            "",
        ]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
