"""The E2 behaviour patterns P1-P7, read from stored runs (pre-registered in
docs/e2-patterns-preregistration.md, with its addendum).

Every pattern is measured on what the model produced: its raw `upset` and its chosen action,
never burden or clamped values, which carry the engine's own rules. P1, P5, P6 and P7 are
tests of the model; P2, P3 and P4 are persona fidelity, because the persona text states the
trait. Outcomes are reproduced, contradicted or inconclusive, and a cell under MIN_CELL
decisions makes its pattern untestable (reported as inconclusive with the counts).
"""

import json
import random
import sqlite3
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sandbox.domain import burden, persona
from sandbox.domain.burden import Band
from sandbox.runner.analysis import (
    BOOT_SEED,
    MIN_CELL,
    Cluster,
    difference_bootstrap,
    later_disruption_difference,
)
from sandbox.runner.run import _disruption_json
from sandbox.runner.scenarios import scenario

PERMUTATIONS = 10_000
LEVEL = 0.95
BURDEN_TRIGGERS = ("onset", "change")
SOCIAL_TRIGGERS = ("conversation", "news")
LOW_TRAIT = (0, 1)
HIGH_TRAIT = (3, 4)
NO_FLOOR_SEVERITY = burden.REACTIVE_SEVERITY  # P3: at or under this, no reactive floor applies
E2_SCENARIO = "stage3"
E2_SEEDS = frozenset({1, 2, 3, 4, 5})
E2_AGENTS = 40
E2_TRAFFIC = 30
E2_LAYOUT = "town2"

KINDS = {
    "P1": "model",
    "P2": "persona",
    "P3": "persona",
    "P4": "persona",
    "P5": "model",
    "P6": "model",
    "P7": "model",
}


@dataclass(frozen=True)
class Call:
    """The applied attempt of one decide call, with what the patterns need to know."""

    seed: int
    agent: int
    tick: int
    origin_tick: int
    trigger: str
    raw: float
    action: str
    band: str | None = None  # the stimulus's distance band; onset and change only
    severity: float | None = None
    tru: int = 2
    eng: int = 2
    reactivity: Band = Band.MIDDLE
    talk_listed: bool = False  # the prompt listed at least one talk or news target
    speaker: int | None = None  # who started it, on a conversation or news trigger


Spoke = Mapping[tuple[int, int, int], frozenset[int]]  # (seed, listener, tick) -> speakers


# --- Reading runs ------------------------------------------------------------------------


def load_calls(conn: sqlite3.Connection, run_id: str) -> list[Call]:
    """A run's applied decide calls in tick and agent order."""
    seed = conn.execute("SELECT seed FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
    calls = []
    for row in conn.execute(
        """
        SELECT d.agent_id, d.tick, d.origin_tick, d.trigger_kind, d.delta_raw, d.action,
               d.targets_json, s.band, x.severity, a.code, t.source_agent
        FROM decisions d
        JOIN agents a ON a.run_id = d.run_id AND a.agent_id = d.agent_id
        LEFT JOIN stimuli s ON s.run_id = d.run_id AND s.tick = d.origin_tick
            AND s.agent_id = d.agent_id AND s.disruption_id = d.disruption_id
            AND s.kind = d.trigger_kind
        LEFT JOIN disruptions x ON x.run_id = d.run_id AND x.disruption_id = d.disruption_id
        LEFT JOIN triggers t ON t.run_id = d.run_id AND t.tick = d.tick
            AND t.agent_id = d.agent_id AND t.kind = d.trigger_kind
            AND t.origin_tick = d.origin_tick AND t.outcome = 'served'
        WHERE d.run_id = ? AND d.call_kind = 'decide' AND d.action IS NOT NULL
          AND (d.failure_reason IS NULL OR d.failure_reason = 'out_of_range')
        ORDER BY d.tick, d.agent_id
        """,
        (run_id,),
    ):
        agent, tick, origin, trigger, raw, action, targets, band, severity, code, speaker = row
        p = persona.decode(code)
        listed = json.loads(targets) if targets else {}
        calls.append(
            Call(
                seed=seed,
                agent=agent,
                tick=tick,
                origin_tick=origin,
                trigger=trigger,
                raw=raw,
                action=action,
                band=band,
                severity=severity,
                tru=p.tru,
                eng=p.eng,
                reactivity=burden.band(burden.reactivity(p)),
                talk_listed=bool(listed.get("talk_to") or listed.get("share_news")),
                speaker=speaker,
            )
        )
    return calls


def load_spoke(conn: sqlite3.Connection, run_id: str) -> dict[tuple[int, int, int], frozenset[int]]:
    """Everyone who spoke to each listener at each tick, whether or not it got a call."""
    seed = conn.execute("SELECT seed FROM runs WHERE run_id = ?", (run_id,)).fetchone()[0]
    spoke: dict[tuple[int, int, int], set[int]] = defaultdict(set)
    for listener, tick, speaker in conn.execute(
        "SELECT agent_id, origin_tick, source_agent FROM triggers WHERE run_id = ?"
        " AND kind IN ('conversation', 'news') AND source_agent IS NOT NULL",
        (run_id,),
    ):
        spoke[(seed, listener, tick)].add(speaker)
    return {k: frozenset(v) for k, v in spoke.items()}


# --- Shared pieces -----------------------------------------------------------------------


def _cell(
    calls: Iterable[Call], keep: Callable[[Call], bool], value: Callable[[Call], float]
) -> dict[Cluster, list[float]]:
    cell: dict[Cluster, list[float]] = defaultdict(list)
    for c in calls:
        if keep(c):
            cell[(c.seed, c.agent)].append(value(c))
    return dict(cell)


def _size(cell: Mapping[Cluster, Sequence[float]]) -> int:
    return sum(len(v) for v in cell.values())


def _counts(cell: Mapping[Cluster, Sequence[float]]) -> dict[str, Any]:
    per_seed: Counter[int] = Counter()
    for (seed, _), values in cell.items():
        per_seed[seed] += len(values)
    return {
        "decisions": _size(cell),
        "agents": len(cell),
        "per_seed": {str(k): per_seed[k] for k in sorted(per_seed)},
    }


def _mean(cell: Mapping[Cluster, Sequence[float]]) -> float | None:
    n = _size(cell)
    return sum(sum(v) for v in cell.values()) / n if n else None


def _difference(
    a: Mapping[Cluster, Sequence[float]], b: Mapping[Cluster, Sequence[float]]
) -> dict[str, Any]:
    """The difference a - b and its interval, or "untestable" when a cell is thin."""
    if _size(a) < MIN_CELL or _size(b) < MIN_CELL:
        return {"untestable": True}
    diff, low, high, empty = difference_bootstrap(a, b, LEVEL)
    return {"difference": diff, "low": low, "high": high, "empty_resamples": empty}


def _above_zero(result: Mapping[str, Any]) -> str:
    """P2, P3, P4, P5: reproduced if the interval lies above 0, contradicted if below."""
    if result.get("untestable"):
        return "inconclusive"
    if result["low"] > 0:
        return "reproduced"
    if result["high"] < 0:
        return "contradicted"
    return "inconclusive"


def _two_cells(
    pattern: str,
    calls: Iterable[Call],
    a: tuple[str, Callable[[Call], bool]],
    b: tuple[str, Callable[[Call], bool]],
    value: Callable[[Call], float],
) -> dict[str, Any]:
    calls = list(calls)
    cell_a, cell_b = _cell(calls, a[1], value), _cell(calls, b[1], value)
    result = _difference(cell_a, cell_b)
    return {
        "id": pattern,
        "kind": KINDS[pattern],
        "outcome": _above_zero(result),
        "means": {a[0]: _mean(cell_a), b[0]: _mean(cell_b)},
        "counts": {a[0]: _counts(cell_a), b[0]: _counts(cell_b)},
        **result,
    }


def _raw(c: Call) -> float:
    return c.raw


def _burden_calls(calls: Iterable[Call]) -> list[Call]:
    return [c for c in calls if c.trigger in BURDEN_TRIGGERS]


# --- The patterns ------------------------------------------------------------------------


def p1(calls: Iterable[Call]) -> dict[str, Any]:
    """Distance: raw upset falls from street to nearby to area."""
    calls = _burden_calls(calls)
    cells = {
        b: _cell(calls, lambda c, b=b: c.band == b, _raw) for b in ("street", "nearby", "area")
    }
    means = {b: _mean(cell) for b, cell in cells.items()}
    result = _difference(cells["street"], cells["area"])
    if result.get("untestable") or _size(cells["nearby"]) < MIN_CELL:
        result = {"untestable": True}
        outcome = "inconclusive"
    elif result["high"] < 0:
        outcome = "contradicted"
    elif means["street"] > means["nearby"] > means["area"] and result["low"] > 0:
        outcome = "reproduced"
    else:
        outcome = "inconclusive"
    street = means["street"]
    return {
        "id": "P1",
        "kind": KINDS["P1"],
        "outcome": outcome,
        "means": means,
        "counts": {b: _counts(cell) for b, cell in cells.items()},
        "ratios": {
            "nearby_street": means["nearby"] / street if street and means["nearby"] else None,
            "area_street": means["area"] / street if street and means["area"] else None,
        },
        "survey_ratios": {"nearby_street": burden.DECAY[1], "area_street": burden.DECAY[2]},
        "no_stimulus_row": sum(c.band is None for c in calls),
        **result,
    }


def p2(calls: Iterable[Call]) -> dict[str, Any]:
    """Low trust in authority gives more upset."""
    return _two_cells(
        "P2",
        _burden_calls(calls),
        ("tru_low", lambda c: c.tru in LOW_TRAIT),
        ("tru_high", lambda c: c.tru in HIGH_TRAIT),
        _raw,
    )


def p3(calls: Iterable[Call]) -> dict[str, Any]:
    """Reactive agents are more upset than calm ones, also where no floor applies. Both
    comparisons are part of the pattern (addendum)."""
    calls = _burden_calls(calls)
    reactive = ("reactive", lambda c: c.reactivity == Band.REACTIVE)
    calm = ("calm", lambda c: c.reactivity == Band.CALM)
    everywhere = _two_cells("P3", calls, reactive, calm, _raw)
    no_floor = _two_cells(
        "P3",
        [c for c in calls if c.severity is not None and c.severity <= NO_FLOOR_SEVERITY],
        reactive,
        calm,
        _raw,
    )
    outcomes = {everywhere["outcome"], no_floor["outcome"]}
    thin = everywhere.get("untestable") or no_floor.get("untestable")
    if thin:
        outcome = "inconclusive"
    elif outcomes == {"reproduced"}:
        outcome = "reproduced"
    elif "contradicted" in outcomes:
        outcome = "contradicted"
    else:
        outcome = "inconclusive"
    drop = ("id", "kind", "outcome")
    result = {
        "id": "P3",
        "kind": KINDS["P3"],
        "outcome": outcome,
        "all_decisions": {k: v for k, v in everywhere.items() if k not in drop},
        "severity_0_7_or_less": {k: v for k, v in no_floor.items() if k not in drop},
    }
    if thin:
        result["untestable"] = True
    return result


def p4(calls: Iterable[Call]) -> dict[str, Any]:
    """Engaged agents talk and share more, among calls that could."""
    return _two_cells(
        "P4",
        [c for c in calls if c.talk_listed],
        ("eng_high", lambda c: c.eng in HIGH_TRAIT),
        ("eng_low", lambda c: c.eng in LOW_TRAIT),
        lambda c: 1.0 if c.action in ("talk_to", "share_news") else 0.0,
    )


def p5(calls: Iterable[Call]) -> dict[str, Any]:
    """Agents nearer a disruption change their movement more."""
    return _two_cells(
        "P5",
        _burden_calls(calls),
        ("street", lambda c: c.band == "street"),
        ("area", lambda c: c.band == "area"),
        lambda c: 1.0 if c.action in ("move_to", "avoid") else 0.0,
    )


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def _last(history: tuple[list[int], list[float]], tick: int) -> float | None:
    """The agent's last raw upset at or before `tick`."""
    ticks, raws = history
    i = bisect_right(ticks, tick)
    return raws[i - 1] if i else None


def p6(
    calls: Iterable[Call],
    spoke: Spoke,
    *,
    permutations: int = PERMUTATIONS,
    seed: int = BOOT_SEED,
) -> dict[str, Any]:
    """Conversation pulls a listener's upset toward the speaker's, against a null of random
    other agents who did not speak to the listener that tick."""
    histories: dict[int, dict[int, tuple[list[int], list[float]]]] = defaultdict(dict)
    calls = list(calls)
    for c in sorted(calls, key=lambda c: (c.seed, c.agent, c.tick)):
        ticks, raws = histories[c.seed].setdefault(c.agent, ([], []))
        ticks.append(c.tick)
        raws.append(c.raw)

    # Per decision: the change in upset, the speaker's direction, and each stand-in's.
    items: list[tuple[float, int, tuple[int, ...]]] = []
    per_seed: Counter[int] = Counter()
    left_out = 0
    for c in calls:
        if c.trigger not in SOCIAL_TRIGGERS or c.speaker is None:
            continue
        agents = histories[c.seed]
        previous = _last(agents[c.agent], c.tick - 1)
        said = _last(agents[c.speaker], c.origin_tick) if c.speaker in agents else None
        if previous is None or said is None:
            left_out += 1
            continue
        barred = spoke.get((c.seed, c.agent, c.origin_tick), frozenset()) | {c.agent, c.speaker}
        others = [_last(h, c.origin_tick) for a, h in sorted(agents.items()) if a not in barred]
        signs = tuple(_sign(o - previous) for o in others if o is not None)
        if not signs:
            left_out += 1
            continue
        items.append((c.raw - previous, _sign(said - previous), signs))
        per_seed[c.seed] += 1

    result: dict[str, Any] = {
        "id": "P6",
        "kind": KINDS["P6"],
        "counts": {
            "decisions": len(items),
            "per_seed": {str(k): per_seed[k] for k in sorted(per_seed)},
            "left_out": left_out,
        },
    }
    if len(items) < MIN_CELL:
        return {**result, "outcome": "inconclusive", "untestable": True}

    observed = sum(change * sign for change, sign, _ in items) / len(items)
    rng = random.Random(seed)
    null = []
    null_shares = []
    for _ in range(permutations):
        total, agree, eligible = 0.0, 0, 0
        for change, _, signs in items:
            sign = signs[rng.randrange(len(signs))]
            total += change * sign
            if change and sign:
                eligible += 1
                agree += _sign(change) == sign
        null.append(total / len(items))
        if eligible:
            null_shares.append(agree / eligible)
    null.sort()
    p95 = null[int(0.95 * permutations)]
    p5_null = null[int(0.05 * permutations)]
    eligible = [(change, sign) for change, sign, _ in items if change and sign]
    if observed > p95:
        outcome = "reproduced"
    elif observed < p5_null:
        outcome = "contradicted"
    else:
        outcome = "inconclusive"
    return {
        **result,
        "outcome": outcome,
        "mean_s": observed,
        "null_p5": p5_null,
        "null_p95": p95,
        "p_one_sided": (1 + sum(n >= observed for n in null)) / (permutations + 1),
        "sign_agreement": (
            sum(_sign(change) == sign for change, sign in eligible) / len(eligible)
            if eligible
            else None
        ),
        "null_sign_agreement": sum(null_shares) / len(null_shares) if null_shares else None,
    }


def p7(conn: sqlite3.Connection, pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """Memory changes reactions to later disruptions; `pairs` are (memory-off, memory-on).
    Reproduced if the interval excludes 0 in either direction, so it cannot be contradicted."""
    result = later_disruption_difference(conn, pairs)
    untestable = result.pop("outcome", None) == "untestable"
    if untestable:
        return {
            "id": "P7",
            "kind": KINDS["P7"],
            "outcome": "inconclusive",
            "untestable": True,
            **result,
        }
    reproduced = result["low"] > 0 or result["high"] < 0
    return {
        "id": "P7",
        "kind": KINDS["P7"],
        "outcome": "reproduced" if reproduced else "inconclusive",
        "direction": "on > off" if result["mean"] > 0 else "on < off",
        **result,
    }


def patterns(calls: Sequence[Call], spoke: Spoke) -> list[dict[str, Any]]:
    """P1-P6 on one set of calls."""
    return [p1(calls), p2(calls), p3(calls), p4(calls), p5(calls), p6(calls, spoke)]


def load_patterns(conn: sqlite3.Connection, run_ids: Sequence[str]) -> list[dict[str, Any]]:
    """P1-P6 over these runs, which must have different seeds (an agent is (seed, agent))."""
    seeds = [
        conn.execute("SELECT seed FROM runs WHERE run_id = ?", (r,)).fetchone()[0] for r in run_ids
    ]
    if len(set(seeds)) != len(seeds):
        raise ValueError(f"these runs repeat a seed: {seeds}; use one run a seed")
    calls: list[Call] = []
    spoke: dict[tuple[int, int, int], frozenset[int]] = {}
    for run_id in run_ids:
        calls += load_calls(conn, run_id)
        spoke.update(load_spoke(conn, run_id))
    return patterns(calls, spoke)


def data_problems(conn: sqlite3.Connection, run_ids: Sequence[str]) -> list[str]:
    """Why these runs are not the pre-registered E2 data (empty if they are)."""
    problems: list[str] = []
    ticks, disruptions = scenario(E2_SCENARIO)
    pinned = [_disruption_json(d) for d in disruptions]
    records = []
    for run_id in run_ids:
        row = conn.execute(
            "SELECT status, config_json, flags_json, seed FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            problems.append(f"{run_id}: not in this database")
            continue
        status, config, flags, seed = row
        record = json.loads(config)
        records.append(record)
        decision = record.get("decision") or {}
        if status != "complete":
            problems.append(f"{run_id}: {status}, not complete")
        if flags and json.loads(flags).get("invalid"):
            problems.append(f"{run_id}: invalid, lost too many decisions (D7)")
        if record["disruptions"] != pinned or record["n_ticks"] != ticks:
            problems.append(f"{run_id}: not the pinned {E2_SCENARIO} scenario")
        if record["n_agents"] != E2_AGENTS:
            problems.append(f"{run_id}: {record['n_agents']} agents, not {E2_AGENTS}")
        if record.get("n_traffic", 0) != E2_TRAFFIC:
            n_traffic = record.get("n_traffic", 0)
            problems.append(f"{run_id}: {n_traffic} traffic-only, not {E2_TRAFFIC}")
        if (layout := record["map"].get("layout", "grid")) != E2_LAYOUT:
            problems.append(f"{run_id}: on the {layout} town, not {E2_LAYOUT}")
        if record["map"]["seed"] != 1:
            problems.append(f"{run_id}: map seed {record['map']['seed']}, not 1")
        if record["respondents"]["name"] != "respondents.csv":
            problems.append(f"{run_id}: not the real respondents")
        if not decision.get("model"):
            problems.append(f"{run_id}: no model behind it")
        if decision.get("activation") != "gated":
            problems.append(f"{run_id}: activation is {decision.get('activation')}, not gated")
        if not decision.get("memory"):
            problems.append(f"{run_id}: memory is off")
        if seed not in E2_SEEDS:
            problems.append(f"{run_id}: seed {seed} is outside {sorted(E2_SEEDS)}")
    for key in ("model", "prompt_version"):
        values = {(r.get("decision") or {}).get(key) for r in records}
        if len(values) > 1:
            problems.append(f"these runs differ in {key}: {sorted(map(str, values))}")
    seeds = {r["seed"] for r in records}
    if len(records) == len(run_ids) and seeds != E2_SEEDS:
        problems.append(f"seeds {sorted(seeds)}, not {sorted(E2_SEEDS)}")
    return problems
