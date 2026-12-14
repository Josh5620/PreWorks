"""The Stage 2 traffic experiment, exactly as pre-registered in
docs/research/stage2-traffic-preregistration.md (2026-10-21). Change nothing here without changing
that document first, and say so in the results.

Map seed 1; seeds 1-10; 40 synthetic agents; 120 ticks through core.step. Arms paired by
seed: control; a severity-0.8 roadblock on the seed's busiest control-run intersection,
active ticks 8-80, with the distance rule off (traffic only); the same with the rule on.

H1: lost steps per trip (day ticks 8-80), roadblock minus control, paired by seed.
H2: per agent, mean burden over ticks 20-80, rule-off minus control, in four anchor-distance
bins pooled across seeds; falls with distance? H3: the same for rule-on (descriptive).

Usage:
  python scripts/traffic_experiment.py           the full run -> docs/stage2-traffic-results.*
  python scripts/traffic_experiment.py --smoke   seeds 1-2, 24 ticks -> reports/ (not a result)

The results record the model constants, code version, Python version and git commit. The
full run refuses unless FROZEN_PATHS are unmodified at that commit; --smoke does not.
"""

import argparse
import json
import math
import platform
import random
import statistics
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from sandbox.core.effects import anchor_distance
from sandbox.core.state import WorldConfig, initial_state, model_constants
from sandbox.core.step import TickOutput, step
from sandbox.domain.citymap import CityMap, generate_map
from sandbox.domain.disruptions import (
    Disruption,
    DisruptionType,
    PlacementError,
    validate_placement,
)
from sandbox.domain.population import sample_population
from sandbox.domain.routine import assign_destinations
from sandbox.runner.run import CODE_VERSION
from sandbox.tables import load_respondents

ROOT = Path(__file__).resolve().parents[2]
# A full run refuses unless these match the commit (pre-registration, Design).
FROZEN_PATHS = ("src", "scripts", "docs/research/stage2-traffic-preregistration.md")
FULL_OUT = (
    ROOT / "docs" / "research" / "stage2-traffic-results.json",
    ROOT / "docs" / "research" / "stage2-traffic-results.md",
)
SMOKE_OUT = (
    ROOT / "reports" / "stage2-traffic-smoke.json",
    ROOT / "reports" / "stage2-traffic-smoke.md",
)

# --- Pre-registered design ------------------------------------------------------------
MAP_SEED = 1
SEEDS = tuple(range(1, 11))
AGENTS = 40
TICKS = 120
SEVERITY = 0.8
BLOCK_START, BLOCK_LAST = 8, 80  # active ticks, inclusive
H1_WINDOW = (8, 80)  # day ticks whose trips count, inclusive
H2_WINDOW = (20, 80)  # ticks whose burden is averaged, inclusive
BINS = (("street", 0, 4), ("near", 5, 10), ("mid", 11, 19), ("far", 20, None))
MIN_BIN_PAIRS = 10
RESAMPLES = 10_000
BOOT_SEED = 2026
ARMS = ("control", "rule_off", "rule_on")

SMOKE_SEEDS = (1, 2)
SMOKE_TICKS = 24

# Two-sided 95% t critical values by degrees of freedom.
T975 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306,
    9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120,
    17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064,
    25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}  # fmt: skip


# --- Statistics -----------------------------------------------------------------------


def t_interval(values: Sequence[float]) -> list[float] | None:
    """95% t interval for the mean; None with fewer than two values."""
    n = len(values)
    if n < 2:
        return None
    mean = statistics.fmean(values)
    half = T975.get(n - 1, 1.96) * statistics.stdev(values) / math.sqrt(n)
    return [mean - half, mean + half]


def percentile(sorted_values: Sequence[float], q: float) -> float:
    pos = q * (len(sorted_values) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def cluster_bootstrap(
    seeds: Sequence[int], statistic: Callable[[list[int]], float | None]
) -> dict | None:
    """95% percentile interval of `statistic` over resamples of whole seeds (with
    replacement, RESAMPLES times, generator seeded BOOT_SEED). Resamples where the statistic
    is undefined (None) are dropped and counted."""
    rng = random.Random(BOOT_SEED)
    values, dropped = [], 0
    for _ in range(RESAMPLES):
        sample = [seeds[rng.randrange(len(seeds))] for _ in seeds]
        v = statistic(sample)
        if v is None:
            dropped += 1
        else:
            values.append(v)
    if not values:
        return None
    values.sort()
    return {"interval": [percentile(values, 0.025), percentile(values, 0.975)], "dropped": dropped}


def above(ci: Sequence[float] | None) -> bool:
    return ci is not None and ci[0] > 0


def below(ci: Sequence[float] | None) -> bool:
    return ci is not None and ci[1] < 0


# --- Simulation -----------------------------------------------------------------------


def bin_of(distance: int) -> str:
    for name, lo, hi in BINS:
        if distance >= lo and (hi is None or distance <= hi):
            return name
    raise ValueError(f"no bin for distance {distance}")


def run(cfg: WorldConfig) -> list[TickOutput]:
    """All tick outputs. Each agent row's `travelled` says whether it made a trip."""
    state = initial_state(cfg)
    outputs = []
    for _ in range(cfg.n_ticks):
        state, out = step(cfg, state)
        outputs.append(out)
    return outputs


def is_intersection(city: CityMap, tile: int) -> bool:
    return len(city.road_neighbours(tile)) >= 3


def busiest_intersection(
    city: CityMap, outputs: Sequence[TickOutput], block: Callable[[int], Disruption]
) -> tuple[int, int]:
    """The intersection with the most agent-steps over the control day ticks (ties: lowest
    tile) that passes validate_placement. Returns (tile, rank), rank 0 being the busiest."""
    crossings = {t for t in city.roads if is_intersection(city, t)}
    occupancy: Counter = Counter()
    for out in outputs:
        for row in out.positions or ():
            occupancy.update(p for p in row if p in crossings)
    ranked = sorted(occupancy, key=lambda t: (-occupancy[t], t))
    for rank, tile in enumerate(ranked):
        try:
            validate_placement(city, block(tile))
        except PlacementError:
            continue
        return tile, rank
    raise RuntimeError("no intersection could take the roadblock")


def window(lo_hi: tuple[int, int], n_ticks: int) -> range:
    lo, hi = lo_hi[0], min(lo_hi[1], n_ticks - 1)
    if lo > hi:
        raise ValueError(f"window {lo_hi} is outside a {n_ticks}-tick run")
    return range(lo, hi + 1)


def trip_stats(outputs, ticks: range) -> dict:
    lost = detour = late = n = 0
    for t in ticks:
        for row in outputs[t].agents:
            if row.travelled:
                n += 1
                lost += row.lost
                detour += row.detour
                late += row.late
    if n == 0:
        raise ValueError("no trips in the H1 window")
    return {"trips": n, "lost_per_trip": lost / n, "detour_per_trip": detour / n, "late": late}


def mean_burdens(outputs, ticks: range) -> list[float]:
    n_agents = len(outputs[0].agents)
    return [statistics.fmean(outputs[t].agents[i].burden for t in ticks) for i in range(n_agents)]


def share_at_limit(outputs, ticks: range) -> float:
    rows = [r for t in ticks for r in outputs[t].agents]
    return sum(r.burden >= 1.0 for r in rows) / len(rows)


def run_seed(city: CityMap, respondents, seed: int, n_ticks: int) -> dict:
    specs = sample_population(respondents, AGENTS, seed)
    dests = assign_destinations(city, specs, seed)
    control = WorldConfig(city, specs, dests, (), seed=seed, n_ticks=n_ticks)
    out_c = run(control)

    def block(tile: int) -> Disruption:
        duration = BLOCK_LAST - BLOCK_START + 1
        return Disruption(1, DisruptionType.ROADBLOCK, SEVERITY, BLOCK_START, duration, (tile,))

    tile, rank = busiest_intersection(city, out_c, block)
    roadblock = block(tile)
    rule_off = replace(control, disruptions=(roadblock,), distance_rule=False)
    rule_on = replace(control, disruptions=(roadblock,), distance_rule=True)
    out_off = run(rule_off)
    out_on = run(rule_on)

    h1_ticks = window(H1_WINDOW, n_ticks)
    h2_ticks = window(H2_WINDOW, n_ticks)
    arms = {"control": out_c, "rule_off": out_off, "rule_on": out_on}
    burdens = {arm: mean_burdens(out, h2_ticks) for arm, out in arms.items()}
    agents = []
    for i, s in enumerate(specs):
        d = anchor_distance(city, control.anchors(i), roadblock)
        agents.append(
            {
                "agent_id": s.agent_id,
                "distance": d,
                "bin": bin_of(d),
                "diff_off": burdens["rule_off"][i] - burdens["control"][i],
                "diff_on": burdens["rule_on"][i] - burdens["control"][i],
            }
        )
    return {
        "seed": seed,
        "roadblock_tile": tile,
        "roadblock_xy": list(city.xy(tile)),
        "roadblock_rank": rank,
        "trips_identical_off_on": [o.positions for o in out_off] == [o.positions for o in out_on],
        "trips": {arm: trip_stats(out, h1_ticks) for arm, out in arms.items()},
        "share_at_burden_1": {arm: share_at_limit(out, h2_ticks) for arm, out in arms.items()},
        "agents": agents,
    }


# --- Analysis -------------------------------------------------------------------------


def analyse_h1(per_seed: list[dict]) -> dict:
    diffs = {
        r["seed"]: r["trips"]["rule_off"]["lost_per_trip"] - r["trips"]["control"]["lost_per_trip"]
        for r in per_seed
    }
    seeds = sorted(diffs)
    t_ci = t_interval([diffs[s] for s in seeds])
    boot = cluster_bootstrap(seeds, lambda sample: statistics.fmean(diffs[s] for s in sample))
    boot_ci = boot["interval"] if boot else None
    if above(t_ci) and above(boot_ci):
        verdict = "supported"
    elif below(t_ci) and below(boot_ci):
        verdict = "not supported"
    else:
        verdict = "null"
    return {
        "paired_differences": {str(s): diffs[s] for s in seeds},
        "mean": statistics.fmean(diffs.values()),
        "t_interval": t_ci,
        "bootstrap_interval": boot_ci,
        "verdict": verdict,
    }


def bin_table(per_seed: list[dict], key: str) -> dict:
    """Per bin: pooled mean of agent differences, per-seed means with a t interval, and a
    cluster bootstrap interval; plus street minus far."""
    by_seed: dict[int, dict[str, list[float]]] = {
        r["seed"]: {name: [a[key] for a in r["agents"] if a["bin"] == name] for name, *_ in BINS}
        for r in per_seed
    }
    seeds = sorted(by_seed)

    def pooled(sample: list[int], name: str) -> float | None:
        values = [v for s in sample for v in by_seed[s][name]]
        return statistics.fmean(values) if values else None

    bins = {}
    for name, lo, hi in BINS:
        seed_means = [statistics.fmean(by_seed[s][name]) for s in seeds if by_seed[s][name]]
        boot = cluster_bootstrap(seeds, lambda sample, n=name: pooled(sample, n))
        bins[name] = {
            "range": [lo, hi],
            "pairs": sum(len(by_seed[s][name]) for s in seeds),
            "pairs_per_seed": {str(s): len(by_seed[s][name]) for s in seeds},
            "mean": pooled(seeds, name),
            "t_interval": t_interval(seed_means),
            "bootstrap_interval": boot["interval"] if boot else None,
            "bootstrap_dropped": boot["dropped"] if boot else RESAMPLES,
        }

    def street_minus_far(sample: list[int]) -> float | None:
        street, far = pooled(sample, "street"), pooled(sample, "far")
        return None if street is None or far is None else street - far

    gap = cluster_bootstrap(seeds, street_minus_far)
    return {
        "bins": bins,
        "street_minus_far": {
            "mean": street_minus_far(seeds),
            "bootstrap_interval": gap["interval"] if gap else None,
            "bootstrap_dropped": gap["dropped"] if gap else RESAMPLES,
        },
    }


def h2_verdict(table: dict) -> dict:
    """The pre-registered H2 rule. The 10-pair rule decides only which bins enter the trend
    check (c) and whether H2 is untestable; the null test looks at every bin's bootstrap
    interval, small bins included."""
    bins = table["bins"]
    eligible = [name for name, *_ in BINS if bins[name]["pairs"] >= MIN_BIN_PAIRS]
    if "street" not in eligible or "far" not in eligible:
        return {"eligible_bins": eligible, "verdict": "null (untestable)"}
    a = above(bins["street"]["bootstrap_interval"])
    b = above(table["street_minus_far"]["bootstrap_interval"])
    means = [bins[name]["mean"] for name in eligible]
    c = all(x >= y for x, y in zip(means, means[1:], strict=False))
    any_signal = any(
        above(bins[n]["bootstrap_interval"]) or below(bins[n]["bootstrap_interval"])
        for n, *_ in BINS
    )
    if a and b and c:
        verdict = "supported"
    elif not any_signal:
        verdict = "null"
    else:
        verdict = "not supported"
    return {
        "eligible_bins": eligible,
        "a_street_above_zero": a,
        "b_street_minus_far_above_zero": b,
        "c_means_non_increasing": c,
        "any_bin_excludes_zero": any_signal,
        "verdict": verdict,
    }


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout


def code_state() -> dict:
    """The commit the code runs from and whether the frozen paths (FROZEN_PATHS) match it."""
    commit = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain", "--", *FROZEN_PATHS)
    return {
        "git_commit": commit.strip() if commit else None,
        "tree_clean": status is not None and status.strip() == "",
        "frozen_paths": list(FROZEN_PATHS),
    }


class DirtyTreeError(RuntimeError):
    """A full run was asked for on code that differs from its commit."""


def run_experiment(
    seeds: Sequence[int] = SEEDS, n_ticks: int = TICKS, log=print, require_clean: bool = False
) -> dict:
    """Run every seed and analyse. With `require_clean` (the full run) refuse before any
    simulation unless the frozen paths are unmodified at a known commit."""
    code = code_state()
    if require_clean and not (code["git_commit"] and code["tree_clean"]):
        raise DirtyTreeError(
            "the full run needs an unmodified tree: `git status --porcelain -- "
            + " ".join(FROZEN_PATHS)
            + "` must be empty (commit first; --smoke runs on a dirty tree)"
        )
    city = generate_map(MAP_SEED)
    respondents = load_respondents()
    per_seed = []
    for seed in seeds:
        per_seed.append(run_seed(city, respondents, seed, n_ticks))
        log(f"seed {seed} done")
    h2 = bin_table(per_seed, "diff_off")
    h2["decision"] = h2_verdict(h2)
    return {
        "preregistration": "docs/research/stage2-traffic-preregistration.md (2026-10-21)",
        "design": {
            "map_seed": MAP_SEED,
            "seeds": list(seeds),
            "agents": AGENTS,
            "ticks": n_ticks,
            "severity": SEVERITY,
            "roadblock_ticks": [BLOCK_START, BLOCK_LAST],
            "h1_window": [window(H1_WINDOW, n_ticks)[0], window(H1_WINDOW, n_ticks)[-1]],
            "h2_window": [window(H2_WINDOW, n_ticks)[0], window(H2_WINDOW, n_ticks)[-1]],
            "bins": [[n, lo, hi] for n, lo, hi in BINS],
            "min_bin_pairs": MIN_BIN_PAIRS,
            "resamples": RESAMPLES,
            "bootstrap_seed": BOOT_SEED,
            "model_constants": dict(model_constants()),
            "code_version": CODE_VERSION,
            "python": platform.python_version(),
            **code,
        },
        "h1": analyse_h1(per_seed),
        "h2_rule_off": h2,
        "h3_rule_on": bin_table(per_seed, "diff_on"),
        "per_seed": per_seed,
    }


# --- Output ---------------------------------------------------------------------------


def fmt(x, digits: int = 4) -> str:
    if x is None:
        return "-"
    if isinstance(x, list):
        return "[" + ", ".join(fmt(v, digits) for v in x) + "]"
    return f"{x:.{digits}f}"


def bins_md(table: dict) -> list[str]:
    lines = [
        "| bin | tiles | pairs | mean | t 95% | bootstrap 95% |",
        "|---|---|---:|---:|---|---|",
    ]
    for name, b in table["bins"].items():
        lo, hi = b["range"]
        span = f"{lo}-{hi}" if hi is not None else f">= {lo}"
        lines.append(
            f"| {name} | {span} | {b['pairs']} | {fmt(b['mean'])} | {fmt(b['t_interval'])} | "
            f"{fmt(b['bootstrap_interval'])} |"
        )
    g = table["street_minus_far"]
    lines += ["", f"Street minus far: {fmt(g['mean'])}, bootstrap {fmt(g['bootstrap_interval'])}."]
    return lines


def markdown(result: dict, smoke: bool) -> str:
    d, h1, h2 = result["design"], result["h1"], result["h2_rule_off"]
    title = "# Stage 2 traffic experiment: " + ("SMOKE TEST, not a result" if smoke else "results")
    lines = [
        title,
        "",
        f"Pre-registered in {result['preregistration']}. Map seed {d['map_seed']}; seeds "
        f"{d['seeds']}; {d['agents']} agents; {d['ticks']} ticks; roadblock severity "
        f"{d['severity']}, ticks {d['roadblock_ticks']}; H1 window {d['h1_window']}; "
        f"H2 window {d['h2_window']}.",
        "",
        f"Code: commit {d['git_commit']} (frozen paths unmodified: {d['tree_clean']}); "
        f"code version {d['code_version']}; Python {d['python']}.",
        "",
        "## H1: lost steps per trip, roadblock minus control",
        "",
        f"Mean {fmt(h1['mean'])}; t 95% {fmt(h1['t_interval'])}; bootstrap 95% "
        f"{fmt(h1['bootstrap_interval'])}. **Verdict: {h1['verdict']}.**",
        "",
        "## H2: burden increase over control by distance, rule off",
        "",
        *bins_md(h2),
        "",
        f"Decision: {json.dumps(h2['decision'])}. **Verdict: {h2['decision']['verdict']}.**",
        "",
        "## H3 (descriptive): rule on",
        "",
        *bins_md(result["h3_rule_on"]),
        "",
        "## Per seed",
        "",
        "| seed | roadblock (x, y) | rank | lost/trip control | rule off | detour/trip rule off | "
        "late (c/off/on) | at burden 1 (off/on) | trips identical |",
        "|---|---|---:|---:|---:|---:|---|---|---|",
    ]
    for r in result["per_seed"]:
        t, s = r["trips"], r["share_at_burden_1"]
        lines.append(
            f"| {r['seed']} | {tuple(r['roadblock_xy'])} | {r['roadblock_rank']} | "
            f"{fmt(t['control']['lost_per_trip'], 3)} | {fmt(t['rule_off']['lost_per_trip'], 3)} | "
            f"{fmt(t['rule_off']['detour_per_trip'], 3)} | {t['control']['late']}/"
            f"{t['rule_off']['late']}/{t['rule_on']['late']} | {fmt(s['rule_off'], 3)}/"
            f"{fmt(s['rule_on'], 3)} | {r['trips_identical_off_on']} |"
        )
    return "\n".join(lines) + "\n"


def write(result: dict, json_path: Path, md_path: Path, smoke: bool) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md_path.write_text(markdown(result, smoke), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--smoke", action="store_true", help="seeds 1-2, 24 ticks, to reports/")
    args = parser.parse_args()
    try:
        if args.smoke:
            result = run_experiment(SMOKE_SEEDS, SMOKE_TICKS)
            paths = SMOKE_OUT
        else:
            result = run_experiment(require_clean=True)
            paths = FULL_OUT
    except DirtyTreeError as e:
        sys.exit(f"refused: {e}")
    write(result, *paths, smoke=args.smoke)
    print(markdown(result, args.smoke))
    print(f"wrote {paths[0]} and {paths[1]}")


if __name__ == "__main__":
    main()
