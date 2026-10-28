"""Statistics for the Stage 3 comparisons (pre-registrations in docs/): the (seed, agent)
cluster bootstrap and the D18 and memory-off measures, read from stored runs.

The bootstrap resamples agents with replacement within each seed (seed is a stratum), as
the council required: clustering on 3-5 seeds alone has 10-126 distinct resamples and
under-covers. 10,000 resamples, generator seed 2026, percentile intervals.
"""

import random
import sqlite3
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

RESAMPLES = 10_000
BOOT_SEED = 2026
MIN_CELL = 20  # fewer matched decisions than this: untestable (pre-registered)

Cluster = tuple[int, int]  # (seed, agent)


def cluster_bootstrap(
    values: Mapping[Cluster, Sequence[float]],
    level: float,
    *,
    resamples: int = RESAMPLES,
    seed: int = BOOT_SEED,
) -> tuple[float, float, float]:
    """(mean, low, high): the mean of all values and its percentile interval at `level`,
    resampling agents within each seed."""
    pooled = [v for vs in values.values() for v in vs]
    if not pooled:
        raise ValueError("no values to bootstrap")
    by_seed: dict[int, list[Cluster]] = defaultdict(list)
    for key in sorted(values):
        by_seed[key[0]].append(key)
    rng = random.Random(seed)
    stats = []
    for _ in range(resamples):
        total, count = 0.0, 0
        for clusters in by_seed.values():
            for _ in clusters:
                vs = values[clusters[rng.randrange(len(clusters))]]
                total += sum(vs)
                count += len(vs)
        stats.append(total / count if count else 0.0)
    stats.sort()
    tail = (1 - level) / 2
    low = stats[int(tail * resamples)]
    high = stats[min(resamples - 1, int((1 - tail) * resamples))]
    return sum(pooled) / len(pooled), low, high


def equivalence(low: float, high: float, margin: float) -> str:
    """Two one-sided tests by interval: "equivalent" inside +/-margin, "not equivalent"
    entirely outside it, "inconclusive" otherwise."""
    if -margin < low and high < margin:
        return "equivalent"
    if high < -margin or low > margin:
        return "not equivalent"
    return "inconclusive"


def _seed(conn: sqlite3.Connection, run_id: str) -> int:
    return conn.execute("SELECT seed FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]


def check_pairs(conn: sqlite3.Connection, pairs: Sequence[tuple[str, str]]) -> None:
    """Refuse arms paired across different seeds (they would not share a population)."""
    for a, b in pairs:
        if _seed(conn, a) != _seed(conn, b):
            raise ValueError(f"runs {a} and {b} have different seeds; pair them by seed")


def onset_change_upsets(
    conn: sqlite3.Connection, run_id: str
) -> dict[tuple[int, int, int, str], float]:
    """Applied onset and change decisions' raw upset, by (agent, origin tick, disruption,
    kind)."""
    return {
        (agent, origin, disruption, kind): raw
        for agent, origin, disruption, kind, raw in conn.execute(
            "SELECT agent_id, origin_tick, disruption_id, trigger_kind, delta_raw FROM decisions"
            " WHERE run_id = ? AND call_kind = 'decide' AND trigger_kind IN ('onset', 'change')"
            " AND (failure_reason IS NULL OR failure_reason = 'out_of_range')",
            (run_id,),
        )
    }


def matched_upset_difference(
    conn: sqlite3.Connection, pairs: Sequence[tuple[str, str]], level: float = 0.90
) -> dict[str, Any]:
    """D18 co-primary 1 (and P7's form): mean raw upset on onset and change decisions both
    arms made, arm B minus arm A, matched by (seed, agent, tick, disruption)."""
    values: dict[Cluster, list[float]] = defaultdict(list)
    matched = 0
    for a, b in pairs:
        seed = _seed(conn, a)
        ua, ub = onset_change_upsets(conn, a), onset_change_upsets(conn, b)
        for key in sorted(ua.keys() & ub.keys()):
            values[(seed, key[0])].append(ub[key] - ua[key])
            matched += 1
    return _summary(values, matched, level)


def _summary(
    values: Mapping[Cluster, Sequence[float]], matched: int, level: float
) -> dict[str, Any]:
    """The bootstrap summary, or "untestable" when fewer than MIN_CELL values match."""
    if matched < MIN_CELL:
        return {"matched": matched, "level": level, "outcome": "untestable"}
    mean, low, high = cluster_bootstrap(values, level)
    return {"matched": matched, "mean": mean, "low": low, "high": high, "level": level}


def later_disruption_difference(
    conn: sqlite3.Connection,
    pairs: Sequence[tuple[str, str]],
    first: int = 0,
    level: float = 0.95,
) -> dict[str, Any]:
    """E2 P7: raw upset on onset and change decisions about disruptions other than `first`,
    by agents `first` already reached, arm B minus arm A, paired by (seed, agent,
    disruption, kind)."""
    values: dict[Cluster, list[float]] = defaultdict(list)
    matched = 0
    for a, b in pairs:
        seed = _seed(conn, a)
        reached = {
            agent
            for (agent,) in conn.execute(
                "SELECT DISTINCT agent_id FROM stimuli WHERE run_id = ? AND disruption_id = ?"
                " AND kind = 'onset'",
                (a, first),
            )
        }
        ua, ub = onset_change_upsets(conn, a), onset_change_upsets(conn, b)
        for key in sorted(ua.keys() & ub.keys()):
            agent, _, disruption, _ = key
            if disruption != first and agent in reached:
                values[(seed, agent)].append(ub[key] - ua[key])
                matched += 1
    return _summary(values, matched, level)


def index_difference(
    conn: sqlite3.Connection,
    pairs: Sequence[tuple[str, str]],
    ticks: tuple[int, int] = (8, 119),
    level: float = 0.90,
) -> dict[str, Any]:
    """D18 co-primary 2: mean index over `ticks`, arm B minus arm A, as 100 x the paired
    difference of each agent's mean burden (the same population per seed)."""
    values: dict[Cluster, list[float]] = defaultdict(list)
    lo, hi = ticks

    def means(run_id: str) -> dict[int, float]:
        return dict(
            conn.execute(
                "SELECT agent_id, AVG(burden) FROM agent_ticks WHERE run_id = ?"
                " AND tick BETWEEN ? AND ? GROUP BY agent_id",
                (run_id, lo, hi),
            ).fetchall()
        )

    matched = 0
    for a, b in pairs:
        seed = _seed(conn, a)
        ma, mb = means(a), means(b)
        for agent in sorted(ma.keys() & mb.keys()):
            values[(seed, agent)].append(100.0 * (mb[agent] - ma[agent]))
            matched += 1
    return {**_summary(values, matched, level), "ticks": list(ticks)}


def mean_index(conn: sqlite3.Connection, run_id: str, ticks: tuple[int, int] = (8, 119)) -> float:
    return conn.execute(
        "SELECT AVG(value) FROM index_series WHERE run_id = ? AND scope = 'all'"
        " AND tick BETWEEN ? AND ?",
        (run_id, *ticks),
    ).fetchone()[0]


def action_tvd(conn: sqlite3.Connection, a: Sequence[str], b: Sequence[str]) -> float:
    """Total variation distance between two arms' action mixes on onset, change and delay
    decisions (applied)."""

    def mix(run_ids: Sequence[str]) -> dict[str, float]:
        counts: dict[str, int] = defaultdict(int)
        for run_id in run_ids:
            for action, n in conn.execute(
                "SELECT action, COUNT(*) FROM decisions WHERE run_id = ? AND call_kind = 'decide'"
                " AND trigger_kind IN ('onset', 'change', 'delay') AND action IS NOT NULL"
                " AND (failure_reason IS NULL OR failure_reason = 'out_of_range') GROUP BY 1",
                (run_id,),
            ):
                counts[action] += n
        total = sum(counts.values()) or 1
        return {k: v / total for k, v in counts.items()}

    ma, mb = mix(a), mix(b)
    return 0.5 * sum(abs(ma.get(k, 0.0) - mb.get(k, 0.0)) for k in ma.keys() | mb.keys())
