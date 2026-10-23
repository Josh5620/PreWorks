"""Measure how often agents block each other on the real map, before the D2 go/no-go.

For seeds 1-10 on generate_map(1): 40 synthetic agents on their routine for 10 days (30 day
ticks), in six arms: no disruption, a roadblock on the seed's busiest road tile, a 3-tile
road closure through that tile, construction on the busiest workplace, no departure
stagger, and 80 agents. Prints a table and writes reports/measure_blocking.md.

Usage: python scripts/measure_blocking.py [--seeds N]
"""

import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from sandbox.core.routing import Router
from sandbox.core.traffic import Roads, Trip, TripResult, run_movement
from sandbox.domain.burden import traffic_cost
from sandbox.domain.citymap import CityMap, generate_map
from sandbox.domain.disruptions import (
    Disruption,
    DisruptionType,
    PlacementError,
    slow_zone_tiles,
    validate_placement,
)
from sandbox.domain.persona import decode
from sandbox.domain.population import AgentSpec, sample_population
from sandbox.domain.routine import Destinations, Phase, assign_destinations, destination_for
from sandbox.tables import load_respondents

DAYS = 10
DAY_PHASES = (Phase.MORNING, Phase.MIDDAY, Phase.EVENING)
SEVERITY = 0.8
REPORT = Path(__file__).resolve().parents[1] / "reports" / "measure_blocking.md"
ARMS = ("none", "roadblock", "road closure", "construction", "no stagger", "80 agents")


@dataclass
class Run:
    agents: int
    trips: list[tuple[TripResult, int]]
    occupancy: Counter
    setup: str = ""


def simulate(
    city: CityMap,
    specs: list[AgentSpec],
    dests: list[Destinations],
    seed: int,
    roads: Roads = Roads(),  # noqa: B008
    stagger: bool = True,
) -> Run:
    router = Router(city)
    pat = {s.agent_id: decode(s.code).pat for s in specs}
    location = {s.agent_id: d.home for s, d in zip(specs, dests, strict=True)}
    run = Run(len(specs), [], Counter())
    for day in range(DAYS):
        for phase in DAY_PHASES:
            tick = 4 * day + phase
            trips = []
            for s, d in zip(specs, dests, strict=True):
                target = destination_for(d, s.agent_id, seed, tick)
                if target != location[s.agent_id]:
                    trips.append(Trip(s.agent_id, location[s.agent_id], target))
            movement = run_movement(city, trips, seed, tick, roads, router, stagger)
            for t in movement.trips:
                location[t.agent_id] = t.place
                run.trips.append((t, pat[t.agent_id]))
            for row in movement.positions:
                run.occupancy.update(p for p in row if p >= 0)
    return run


def closure_through(city: CityMap, tile: int) -> tuple[int, ...] | None:
    x, y = city.xy(tile)
    for offset in (-1, -2, 0):
        for dx, dy in ((1, 0), (0, 1)):
            run = []
            for k in range(3):
                nx, ny = x + (offset + k) * dx, y + (offset + k) * dy
                if 0 <= nx < city.width and 0 <= ny < city.height:
                    run.append(city.tile(nx, ny))
            if len(run) != 3:
                continue
            try:
                validate_placement(
                    city, Disruption(2, DisruptionType.ROAD_CLOSURE, SEVERITY, 0, 40, tuple(run))
                )
            except PlacementError:
                continue
            return tuple(run)
    return None


def seed_runs(city: CityMap, respondents, seed: int) -> dict[str, Run]:
    specs = sample_population(respondents, 40, seed)
    dests = assign_destinations(city, specs, seed)
    runs = {"none": simulate(city, specs, dests, seed)}
    busiest = min(runs["none"].occupancy, key=lambda t: (-runs["none"].occupancy[t], t))
    block = Disruption(1, DisruptionType.ROADBLOCK, SEVERITY, 0, 40, (busiest,))
    validate_placement(city, block)
    runs["roadblock"] = simulate(city, specs, dests, seed, Roads(blocked=frozenset({busiest})))
    runs["roadblock"].setup = f"tile {city.xy(busiest)}"

    closure = closure_through(city, busiest)
    if closure is not None:
        runs["road closure"] = simulate(city, specs, dests, seed, Roads(blocked=frozenset(closure)))
        runs["road closure"].setup = f"tiles {[city.xy(t) for t in closure]}"

    workers = Counter(d.work for d in dests)
    site = min(workers, key=lambda p: (-workers[p], p))
    works = Disruption(3, DisruptionType.CONSTRUCTION, SEVERITY, 0, 40, place_id=site)
    slow = slow_zone_tiles(city, works)
    roads = Roads(slow=slow, closed=frozenset({site}))
    runs["construction"] = simulate(city, specs, dests, seed, roads)
    runs["construction"].setup = f"place {site} ({workers[site]} workers, {len(slow)} slow tiles)"

    runs["no stagger"] = simulate(city, specs, dests, seed, stagger=False)
    big = sample_population(respondents, 80, seed)
    runs["80 agents"] = simulate(city, big, assign_destinations(city, big, seed), seed)
    return runs


def summarise(runs: list[Run]) -> dict[str, float]:
    trips = [t for r in runs for t, _ in r.trips]
    day_ticks = DAYS * len(DAY_PHASES) * len(runs)
    agent_ticks = sum(r.agents for r in runs) * DAYS * len(DAY_PHASES)
    delayed_agents = sum(len({t.agent_id for t, _ in r.trips if t.lost > 0}) for r in runs)
    return {
        "blocked moves / day tick": sum(t.waits for t in trips) / day_ticks,
        "re-plans / day tick": sum(t.replans for t in trips) / day_ticks,
        "trips delayed %": 100 * sum(t.lost > 0 for t in trips) / len(trips),
        "agents ever delayed %": 100 * delayed_agents / sum(r.agents for r in runs),
        "lost / trip": sum(t.lost for t in trips) / len(trips),
        "detour / trip": sum(t.detour for t in trips) / len(trips),
        "late trips": sum(t.late for t in trips),
        "stranded trips": sum(t.stranded for t in trips),
        "cost / agent / day tick": sum(traffic_cost(t.lost, p) for r in runs for t, p in r.trips)
        / agent_ticks,
    }


def table(rows: dict[str, dict[str, float]]) -> str:
    columns = list(next(iter(rows.values())))
    lines = [
        "| arm | " + " | ".join(columns) + " |",
        "|---|" + "---:|" * len(columns),
    ]
    for arm, stats in rows.items():
        cells = [f"{v:.0f}" if k in ("late trips", "stranded trips") else f"{v:.4f}"
                 if k.startswith("cost") else f"{v:.2f}" for k, v in stats.items()]  # fmt: skip
        lines.append(f"| {arm} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", type=int, default=10)
    args = parser.parse_args()
    city = generate_map(1)
    respondents = load_respondents()
    by_arm: dict[str, list[Run]] = {arm: [] for arm in ARMS}
    paired = []
    setups = []
    for seed in range(1, args.seeds + 1):
        runs = seed_runs(city, respondents, seed)
        for arm, run in runs.items():
            by_arm[arm].append(run)
        control, block = summarise([runs["none"]]), summarise([runs["roadblock"]])
        paired.append(
            f"| {seed} | {runs['roadblock'].setup} | {control['lost / trip']:.2f} | "
            f"{block['lost / trip']:.2f} | {control['cost / agent / day tick']:.4f} | "
            f"{block['cost / agent / day tick']:.4f} |"
        )
        closure = runs["road closure"].setup if "road closure" in runs else "not placed"
        setups.append(
            f"- seed {seed}: closure {closure}; construction {runs['construction'].setup}"
        )
        print(f"seed {seed} done", flush=True)
    rows = {arm: summarise(runs) for arm, runs in by_arm.items() if runs}
    counts = ", ".join(f"{arm} {len(runs)}" for arm, runs in by_arm.items())
    report = "\n".join(
        [
            "# Blocking on the real map",
            "",
            f"generate_map(1); synthetic respondents; seeds 1-{args.seeds}; {DAYS} days "
            f"({DAYS * len(DAY_PHASES)} day ticks) per run; severity {SEVERITY}. Runs per arm: "
            f"{counts}. Cost = min(0.03, 0.005 x lost x (1.5 - 0.25 PAT)), averaged over "
            "agent-day-ticks.",
            "",
            table(rows),
            "",
            "## Roadblock vs control, per seed",
            "",
            "| seed | roadblock | lost/trip none | lost/trip roadblock | cost none | "
            "cost roadblock |",
            "|---|---|---:|---:|---:|---:|",
            *paired,
            "",
            "## Placements",
            "",
            *setups,
            "",
        ]
    )
    print(report)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
