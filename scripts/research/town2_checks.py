"""Free checks for the town2 change (no model call, no key: decider "none", the distance rule
on, synthetic respondents, a temporary database).

`tune` picks the number of traffic-only residents on town2. The target is the grid town
(31 x 21, 30 traffic-only, the grid pins below, seeds 1-3) measured in the same invocation:
the share of resident trips 4 or more steps late before the disruptions (ticks 0-7) and
during the closure (ticks 60-89). The selection rule was fixed before any measurement: of
the candidates, the one with the smallest round(|before - ref| + |closure - ref|, 4), ties to
the smaller number. Results go to the "tune" key of docs/research/town2-checks.json.

`scenarios` runs town2 at the default traffic-only number with no model call: scenario-a,
scenario-b and no disruption (seed 1, mean index over the closure, ticks 8-47), and stage3
(seeds 1-3, mean index ticks 8-119 and late shares). Results go to the "scenarios" key.

Usage: python scripts/town2_checks.py tune|scenarios
"""

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from analysis import mean_index

from sandbox.domain.citymap import GRID_BLOCK, GRID_HEIGHT, GRID_WIDTH
from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.runner import readers
from sandbox.runner.run import RunConfig, start_run
from sandbox.runner.scenarios import scenario

OUT = Path(__file__).resolve().parents[2] / "docs" / "research" / "town2-checks.json"
SEEDS = (1, 2, 3)
CANDIDATES = (30, 40, 50, 60, 70, 80, 90, 100)
WINDOWS = {"before": (0, 7), "day": (8, 119), "closure": (60, 89)}
TICKS = 120  # run length of the scenario checks
UAT_WINDOW = (8, 47)  # the Scenario A/B window, as docs/research/town-31x21-runs.md
LATE = 4  # steps lost on a trip for it to count as late

# stage3 as pinned on the 31 x 21 grid town (2026-11-06 to 2026-11-18).
GRID_STAGE3 = (
    Disruption(0, DisruptionType.ROADBLOCK, 0.8, 8, 40, (325,)),
    Disruption(1, DisruptionType.CONSTRUCTION, 0.6, 30, 60, (), 77),
    Disruption(2, DisruptionType.ROAD_CLOSURE, 0.9, 60, 30, (237, 268, 299)),
)


def late_shares(conn: sqlite3.Connection, run_id: str) -> dict[str, float | None]:
    """Per window, the share of resident trips that lost LATE or more steps (None: no trips).
    Traffic-only agents are in no table, so they never count."""
    return {
        name: conn.execute(
            "SELECT AVG(lost >= ?) FROM agent_ticks"
            " WHERE run_id = ? AND travelled = 1 AND tick BETWEEN ? AND ?",
            (LATE, run_id, *window),
        ).fetchone()[0]
        for name, window in WINDOWS.items()
    }


def choose_traffic(measured: dict[int, dict[str, float]], reference: dict[str, float]) -> int:
    def gap(n: int) -> float:
        m = measured[n]
        return round(
            abs(m["before"] - reference["before"]) + abs(m["closure"] - reference["closure"]), 4
        )

    return min(sorted(measured), key=gap)  # min keeps the first: the smaller number


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _measure(path: Path, label: str, base: RunConfig) -> dict:
    """Run seeds 1-3 of `base`; per-seed and mean late shares and index."""
    seeds = {}
    for seed in SEEDS:
        run_id = f"{label}-{seed}"
        start_run(path, replace(base, seed=seed), run_id=run_id)
        with readers.open_reader(path) as conn:
            seeds[seed] = {
                **late_shares(conn, run_id),
                "index": mean_index(conn, run_id, WINDOWS["day"]),
            }
        print(f"  {label} seed {seed}: {seeds[seed]}", flush=True)
    mean = {k: _mean([s[k] for s in seeds.values()]) for k in (*WINDOWS, "index")}
    return {"seeds": seeds, "mean": mean}


def tune() -> int:
    workdir = Path(tempfile.mkdtemp())
    path = workdir / "tune.db"
    try:
        grid = RunConfig(
            n_traffic=30, map_layout="grid", map_width=GRID_WIDTH, map_height=GRID_HEIGHT,
            map_block=GRID_BLOCK, disruptions=GRID_STAGE3,
        )  # fmt: skip
        ticks, disruptions = scenario("stage3")
        results = {"grid": _measure(path, "grid", grid)}
        for n in CANDIDATES:
            town2 = RunConfig(n_traffic=n, n_ticks=ticks, disruptions=disruptions)
            results[n] = _measure(path, f"t{n}", town2)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    ref = results["grid"]["mean"]
    measured = {n: results[n]["mean"] for n in CANDIDATES}
    chosen = choose_traffic(measured, ref)
    print(
        "\n| Town | Traffic-only | Before | Closure | Day | Index |\n|---|---:|---:|---:|---:|---:|"
    )
    rows = [("grid 31 x 21", 30, ref)] + [("town2", n, measured[n]) for n in CANDIDATES]
    for town, n, m in rows:
        cells = (f"{m[k]:.1%}" for k in ("before", "closure", "day"))
        print(f"| {town} | {n} | {' | '.join(cells)} | {m['index']:.1f} |")
    print(f"chosen: {chosen}")

    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    candidates = {str(n): results[n] for n in CANDIDATES}
    data["tune"] = {"reference": results["grid"], "candidates": candidates, "chosen": chosen}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=2) + "\n")
    return 0


def scenario_checks(db_path: Path) -> dict:
    def run(label: str, name: str | None, seed: int) -> str:
        disruptions = scenario(name)[1] if name else ()
        run_id = f"{label}-{seed}"
        start_run(
            db_path, RunConfig(seed=seed, n_ticks=TICKS, disruptions=disruptions), run_id=run_id
        )
        return run_id

    result: dict = {}
    for key, name in (("scenario-a", "scenario-a"), ("scenario-b", "scenario-b"), ("none", None)):
        run_id = run(key, name, 1)
        with readers.open_reader(db_path) as conn:
            result[key] = mean_index(conn, run_id, UAT_WINDOW)
        print(f"  {key}: {result[key]}", flush=True)
    result["stage3"] = {}
    for seed in SEEDS:
        run_id = run("stage3", "stage3", seed)
        with readers.open_reader(db_path) as conn:
            result["stage3"][str(seed)] = {
                **late_shares(conn, run_id),
                "index": mean_index(conn, run_id, WINDOWS["day"]),
            }
        print(f"  stage3 seed {seed}: {result['stage3'][str(seed)]}", flush=True)
    return result


def scenarios() -> int:
    workdir = Path(tempfile.mkdtemp())
    try:
        result = scenario_checks(workdir / "scenarios.db")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    stage3 = result["stage3"].values()
    mean = {k: _mean([s[k] for s in stage3]) for k in (*WINDOWS, "index")}
    print("\n| Run | Index |\n|---|---:|")
    for key in ("scenario-a", "scenario-b", "none"):
        print(f"| {key} (seed 1, ticks 8-47) | {result[key]:.1f} |")
    for seed, m in result["stage3"].items():
        print(f"| stage3 seed {seed} (ticks 8-119) | {m['index']:.1f} |")
    print(f"| stage3 mean (ticks 8-119) | {mean['index']:.1f} |")
    shares = (f"{k} {mean[k]:.1%}" for k in WINDOWS)
    print(f"stage3 late shares (mean of seeds): {', '.join(shares)}")
    ordered = result["scenario-a"] > result["scenario-b"] > result["none"]
    print(f"order A > B > none: {'held' if ordered else 'DID NOT HOLD'}")
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    data["scenarios"] = result
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=2) + "\n")
    return 0 if ordered else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("tune", "scenarios"))
    args = parser.parse_args(argv)
    return tune() if args.command == "tune" else scenarios()


if __name__ == "__main__":
    sys.exit(main())
