"""Free traffic check for the further street plans (2026-11-25): no model call, no key
(decider "none", the distance rule on, synthetic respondents, a temporary database).

For town2 and each plan in town_plans.PLANS: the stage3 scenario placed by the same rules
that pinned it on town2 (tests/town2_rules.py: roadblock nearest the centre, construction on
the nearest workplace at least 6 away, a 3-tile closure east of the centre), 30 traffic-only
residents, over four random building mixes (map seeds 2, 222, 3333, 44444) and seeds 1-2,
since New Run draws a random mix for every run and the mix moves the results a lot (town2
mix 1 is one of its busiest). Measured as in town2_checks.py: the share of resident trips 4
or more steps late before the disruptions (ticks 0-7), during the closure (ticks 60-89) and
over the day (ticks 8-119), and the mean index (ticks 8-119). town2 is the reference.

Usage: python scripts/research/plan_checks.py   (writes docs/research/town-plans-checks.json)
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from analysis import mean_index  # noqa: E402
from town2_checks import WINDOWS, late_shares  # noqa: E402

from sandbox.domain.citymap import build_map  # noqa: E402
from sandbox.domain.disruptions import Disruption, DisruptionType  # noqa: E402
from sandbox.domain.town_plans import PLANS  # noqa: E402
from sandbox.runner import readers  # noqa: E402
from sandbox.runner.run import RunConfig, start_run  # noqa: E402
from town2_rules import stage3_pins  # noqa: E402

OUT = ROOT / "docs" / "research" / "town-plans-checks.json"


MIXES = (2, 222, 3333, 44444)
SEEDS = (1, 2)


def stage3_on(layout: str, mix: int = 1) -> tuple[Disruption, ...]:
    roadblock, construction, closure = stage3_pins(build_map(layout, mix, 41, 31, None))
    return (
        Disruption(0, DisruptionType.ROADBLOCK, 0.8, 8, 40, (roadblock,)),
        Disruption(1, DisruptionType.CONSTRUCTION, 0.6, 30, 60, (), construction),
        Disruption(2, DisruptionType.ROAD_CLOSURE, 0.9, 60, 30, closure),
    )


def main() -> int:
    workdir = Path(tempfile.mkdtemp())
    path = workdir / "plans.db"
    out: dict = {}
    try:
        for layout in ("town2", *PLANS):
            runs = {}
            for mix in MIXES:
                for seed in SEEDS:
                    run_id = f"{layout}-{mix}-{seed}"
                    config = RunConfig(
                        seed=seed,
                        n_traffic=30,
                        n_ticks=120,
                        map_layout=layout,
                        map_seed=mix,
                        disruptions=stage3_on(layout, mix),
                    )
                    start_run(path, config, run_id=run_id)
                    with readers.open_reader(path) as conn:
                        runs[run_id] = {
                            **late_shares(conn, run_id),
                            "index": mean_index(conn, run_id, WINDOWS["day"]),
                        }
            keys = (*WINDOWS, "index")
            mean = {k: sum(r[k] for r in runs.values()) / len(runs) for k in keys}
            out[layout] = {"runs": runs, "mean": mean}
            print(f"  {layout}: {mean}", flush=True)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print("| Plan | Before | Closure | Day | Index |\n|---|---:|---:|---:|---:|")
    for layout, r in out.items():
        m = r["mean"]
        print(
            f"| {layout} | {m['before']:.1%} | {m['closure']:.1%} | {m['day']:.1%}"
            f" | {m['index']:.1f} |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
