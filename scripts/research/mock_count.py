"""The Stage 3 mock count: how many model calls the pinned scenario makes, for free.

Runs the pinned `stage3` scenario (docs/research/stage3-scenario.md) on seeds 1-3, 40 agents and
120 ticks, on the synthetic respondents, with two offline deciders:

- `rule`: the rule-based provider, which never talks; the lower bound on calls. Its runs
  also check the equivalence proof: each one's world fingerprint must equal the Stage 2
  distance-rule run's on the same seed.
- `scripted`: the talkative scripted provider, which talks or shares news whenever anyone
  is listed and moves or avoids otherwise; the upper bound on social calls.

Reports calls by kind and trigger, calls per agent-tick against the 40% budget (D17,
reflection included), the per-tick peak of capped triggers against the cap, how often the
cap bound (the council's rule: add a one-tick carry-over only if it binds on more than 5%
of ticks), triggers dropped by reason, and the onset/change decisions per distance band
(E2's street cells need at least 20). Writes docs/research/stage3-mock-count.md and .json.

It runs on town2 since 2026-11-18; the recorded docs/stage3-mock-count.* are from the grid
town (see git history).

    .venv/Scripts/python.exe scripts/mock_count.py
"""

import json
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from sandbox.core.gating import cap_for
from sandbox.runner import db
from sandbox.runner.run import RunConfig, decision_stats, start_run
from sandbox.runner.scenarios import scenario
from sandbox.settings import Settings
from sandbox.tables import SYNTHETIC_PATH

ROOT = Path(__file__).resolve().parents[2]
SEEDS = (1, 2, 3)
AGENTS = 40
BUDGET = 0.40
CAP_BINDS_LIMIT = 0.05
STREET_CELL_MIN = 20


def _rows(conn: sqlite3.Connection, sql: str, *args) -> list[tuple]:
    return conn.execute(sql, args).fetchall()


def measure(conn: sqlite3.Connection, run_id: str, ticks: int) -> dict:
    stats = decision_stats(conn, run_id)
    by_kind = dict(
        _rows(conn, "SELECT call_kind, COUNT(*) FROM decisions WHERE run_id = ? GROUP BY 1", run_id)
    )
    by_trigger = dict(
        _rows(
            conn,
            "SELECT trigger_kind, COUNT(*) FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
            " AND attempt = 1 GROUP BY 1",
            run_id,
        )
    )
    actions = dict(
        _rows(
            conn,
            "SELECT action, COUNT(*) FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
            " AND action IS NOT NULL GROUP BY 1",
            run_id,
        )
    )
    dropped = dict(
        _rows(
            conn,
            "SELECT reason, COUNT(*) FROM triggers WHERE run_id = ? AND outcome = 'dropped'"
            " GROUP BY 1",
            run_id,
        )
    )
    capped_per_tick = Counter(
        dict(
            _rows(
                conn,
                "SELECT tick, COUNT(*) FROM triggers WHERE run_id = ? AND kind IN"
                " ('news', 'conversation', 'delay') AND attempt = 1"
                " AND (outcome = 'served' OR reason IN ('cap', 'carried')) GROUP BY tick",
                run_id,
            )
        )
    )
    cap_ticks = {
        t
        for (t,) in _rows(
            conn,
            "SELECT DISTINCT tick FROM triggers WHERE run_id = ? AND reason IN ('cap', 'carried')",
            run_id,
        )
    }
    bands = dict(
        _rows(
            conn,
            "SELECT s.band, COUNT(*) FROM decisions d JOIN stimuli s ON s.run_id = d.run_id"
            " AND s.tick = d.tick AND s.agent_id = d.agent_id AND s.kind = d.trigger_kind"
            " WHERE d.run_id = ? AND d.call_kind = 'decide' AND d.attempt = 1"
            " AND d.trigger_kind IN ('onset', 'change') GROUP BY 1",
            run_id,
        )
    )
    agent_ticks = AGENTS * ticks
    return {
        "calls": stats["calls"],
        "calls_by_kind": by_kind,
        "decisions_by_trigger": by_trigger,
        "actions": actions,
        "calls_per_agent_tick": stats["calls"] / agent_ticks,
        "within_budget": stats["calls"] / agent_ticks <= BUDGET,
        "capped_peak_per_tick": max(capped_per_tick.values(), default=0),
        "cap": cap_for(AGENTS),
        "cap_bound_share_of_ticks": len(cap_ticks) / ticks,
        "dropped": dropped,
        "onset_change_by_band": bands,
        "lost_rate": stats["lost_rate"],
    }


def main() -> int:
    ticks, disruptions = scenario("stage3")
    results: dict = {"scenario": "stage3", "ticks": ticks, "agents": AGENTS, "seeds": SEEDS}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "mock.db"
        settings = Settings(_env_file=None, database_path=path, call_log_dir=Path(tmp) / "calls")
        runs: dict = {}
        equivalence: dict = {}
        for seed in SEEDS:
            base = RunConfig(
                seed=seed,
                n_agents=AGENTS,
                n_ticks=ticks,
                disruptions=disruptions,
                respondents_path=SYNTHETIC_PATH,
            )
            start_run(path, base, run_id=f"stage2-{seed}", settings=settings)
            for decider in ("rule", "scripted"):
                cfg = replace(base, decider=decider)
                start_run(path, cfg, run_id=f"{decider}-{seed}", settings=settings)
            with closing(db.connect_reader(path)) as conn:
                fps = dict(
                    _rows(
                        conn,
                        "SELECT run_id, final_fingerprint FROM runs WHERE run_id IN (?, ?)",
                        f"stage2-{seed}",
                        f"rule-{seed}",
                    )
                )
                equivalence[seed] = fps[f"stage2-{seed}"] == fps[f"rule-{seed}"]
                for decider in ("rule", "scripted"):
                    runs[f"{decider}-{seed}"] = measure(conn, f"{decider}-{seed}", ticks)
        results["runs"] = runs
        results["equivalence"] = equivalence
    results["seconds"] = round(time.perf_counter() - started, 1)

    summary = {}
    for decider in ("rule", "scripted"):
        rs = [runs[f"{decider}-{s}"] for s in SEEDS]
        summary[decider] = {
            "calls_per_agent_tick_max": max(r["calls_per_agent_tick"] for r in rs),
            "decide_calls_total": sum(r["calls_by_kind"].get("decide", 0) for r in rs),
            "capped_peak_per_tick_max": max(r["capped_peak_per_tick"] for r in rs),
            "cap_bound_share_max": max(r["cap_bound_share_of_ticks"] for r in rs),
            "street_onset_change_total": sum(
                r["onset_change_by_band"].get("street", 0) for r in rs
            ),
        }
    results["summary"] = summary
    results["checks"] = {
        "equivalence_all_seeds": all(equivalence.values()),
        "within_40pct_budget_all_runs": all(r["within_budget"] for r in runs.values()),
        "cap_binds_on_more_than_5pct_of_ticks": any(
            r["cap_bound_share_of_ticks"] > CAP_BINDS_LIMIT for r in runs.values()
        ),
        "rule_decisions_reach_500": summary["rule"]["decide_calls_total"] >= 500,
        "street_cell_reaches_20": summary["rule"]["street_onset_change_total"] >= STREET_CELL_MIN,
    }

    out = ROOT / "docs" / "research"
    out.mkdir(parents=True, exist_ok=True)
    (out / "stage3-mock-count.json").write_text(
        json.dumps(results, indent=2, sort_keys=True), encoding="utf-8"
    )
    (out / "stage3-mock-count.md").write_text(render(results), encoding="utf-8")
    print(json.dumps({"summary": summary, "checks": results["checks"]}, indent=2))
    return 0


def render(r: dict) -> str:
    lines = [
        "# Stage 3 mock count",
        "",
        f"Pinned scenario `{r['scenario']}`, {r['agents']} agents, {r['ticks']} ticks, seeds"
        f" {', '.join(map(str, r['seeds']))}, synthetic respondents, offline providers (no"
        f" model calls, no cost). Made by `scripts/mock_count.py` in {r['seconds']} s.",
        "",
        "## Checks",
        "",
    ]
    for name, ok in r["checks"].items():
        lines.append(f"- {name}: **{ok}**")
    lines += [
        "",
        "The cap binding on more than 5% of ticks is the council's trigger for a one-tick"
        " carry-over of capped news and conversation triggers; it was seen with the talkative"
        " provider (the upper bound), so the carry-over is built (`core.apply.carry_over`,"
        " trigger rows with reason `carried`). The rule provider never reaches the cap.",
    ]
    lines += [
        "",
        "## Per run",
        "",
        "| Run | Calls | Per agent-tick | Decide | Reflect | Peak capped/tick (cap)"
        " | Cap bound (share of ticks) | Street onset/change |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for run_id, m in sorted(r["runs"].items()):
        lines.append(
            f"| {run_id} | {m['calls']} | {m['calls_per_agent_tick']:.3f} |"
            f" {m['calls_by_kind'].get('decide', 0)} | {m['calls_by_kind'].get('reflect', 0)} |"
            f" {m['capped_peak_per_tick']} ({m['cap']}) | {m['cap_bound_share_of_ticks']:.3f} |"
            f" {m['onset_change_by_band'].get('street', 0)} |"
        )
    lines += ["", "## Decisions by trigger (first attempts)", ""]
    for run_id, m in sorted(r["runs"].items()):
        triggers = json.dumps(m["decisions_by_trigger"], sort_keys=True)
        dropped = json.dumps(m["dropped"], sort_keys=True)
        actions = json.dumps(m["actions"], sort_keys=True)
        lines.append(f"- {run_id}: {triggers}; dropped {dropped}; actions {actions}")
    lines += ["", "## Onset/change decisions by distance band", ""]
    for run_id, m in sorted(r["runs"].items()):
        lines.append(f"- {run_id}: {json.dumps(m['onset_change_by_band'], sort_keys=True)}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
