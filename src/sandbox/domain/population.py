"""Build a population from copies of real survey respondents.

Each zone's agents copy that zone's respondents. For each seed the sampler builds a number
of candidate sets and keeps the one whose trait shares are closest to the respondent pool.
"""

import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sandbox.domain.persona import TRAITS
from sandbox.domain.rng import stream
from sandbox.domain.survey import Respondent

ZONE_COUNT = 3
DEFAULT_CANDIDATES = 200
MATCH_GATE = 0.06

_ZONE_INDEX = next(i for i, trait in enumerate(TRAITS) if trait.key == "zone")


class PopulationMatchError(ValueError):
    """No candidate set came within the gate of the survey's trait shares."""


@dataclass(frozen=True)
class AgentSpec:
    agent_id: int
    respondent_id: str
    code: str
    zone: int


def zone_sizes(respondents: Sequence[Respondent], n: int) -> tuple[int, ...]:
    """Split n agents across zones in proportion to the respondents in each zone.

    Largest-remainder rounding; ties go to the lower zone number.
    """
    counts = Counter(r.zone for r in respondents)
    total = sum(counts.values())
    shares = [n * counts[z] / total for z in range(ZONE_COUNT)]
    sizes = [int(share) for share in shares]
    by_remainder = sorted(range(ZONE_COUNT), key=lambda z: (-(shares[z] - sizes[z]), z))
    for z in by_remainder[: n - sum(sizes)]:
        sizes[z] += 1
    return tuple(sizes)


def trait_shares(codes: Sequence[str]) -> dict[tuple[int, int], float]:
    """Share of codes at each (digit position, level), ZONE excluded."""
    counts: Counter[tuple[int, int]] = Counter()
    for code in codes:
        for position, ch in enumerate(code):
            if position != _ZONE_INDEX:
                counts[(position, int(ch))] += 1
    return {key: count / len(codes) for key, count in counts.items()}


def max_deviation(codes: Sequence[str], reference: Sequence[str]) -> float:
    """Largest gap, over every trait level except ZONE, between two sets of codes."""
    ours, theirs = trait_shares(codes), trait_shares(reference)
    return max(abs(ours.get(key, 0.0) - theirs.get(key, 0.0)) for key in ours.keys() | theirs)


def _candidate(
    pools: Sequence[Sequence[Respondent]], sizes: Sequence[int], rng: random.Random
) -> list[Respondent]:
    chosen: list[Respondent] = []
    for pool, size in zip(pools, sizes, strict=True):
        full, rest = divmod(size, len(pool))
        chosen.extend(list(pool) * full)
        chosen.extend(rng.sample(list(pool), rest))
    return chosen


def sample_population(
    respondents: Sequence[Respondent],
    n: int,
    seed: int,
    sizes: Sequence[int] | None = None,
    candidates: int = DEFAULT_CANDIDATES,
    gate: float | None = MATCH_GATE,
) -> list[AgentSpec]:
    """n agents copied from respondents, the best-matching of `candidates` sets for this seed.

    When a zone needs more agents than it has respondents, every respondent is used once per
    full round and the remainder is drawn without replacement. Raises PopulationMatchError
    when even the best set is further than `gate` from the survey on some trait level; pass
    `gate=None` to accept any set (small populations cannot meet the gate).
    """
    if n < 1:
        raise ValueError("a population needs at least one agent")
    sizes = tuple(sizes) if sizes is not None else zone_sizes(respondents, n)
    if len(sizes) != ZONE_COUNT or sum(sizes) != n or min(sizes) < 0:
        raise ValueError(f"zone sizes {sizes} do not split {n} agents over {ZONE_COUNT} zones")
    pools = [[r for r in respondents if r.zone == z] for z in range(ZONE_COUNT)]
    for z, (pool, size) in enumerate(zip(pools, sizes, strict=True)):
        if size and not pool:
            raise ValueError(f"zone {z} has agents but no respondents")

    reference = [r.code for r in respondents]
    rng = stream(seed, "population")
    scored = (
        (max_deviation([r.code for r in chosen], reference), chosen)
        for chosen in (_candidate(pools, sizes, rng) for _ in range(candidates))
    )
    deviation, best = min(scored, key=lambda pair: pair[0])
    if gate is not None and deviation > gate:
        raise PopulationMatchError(
            f"best of {candidates} sets for {n} agents is {deviation:.1%} from the survey; "
            f"the gate is {gate:.0%}"
        )
    order = list(best)
    rng.shuffle(order)
    return [
        AgentSpec(agent_id=i, respondent_id=r.respondent_id, code=r.code, zone=r.zone)
        for i, r in enumerate(order)
    ]
