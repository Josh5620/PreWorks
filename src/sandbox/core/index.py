"""The burden index for one tick (decision D4 revised): 100 x mean burden, higher is worse,
for the whole town. The town has no zones (removed 2026-11-04), so "all" is the one scope."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sandbox.domain import burden

Scope = Literal["all"]


@dataclass(frozen=True)
class IndexValue:
    """One row of the `index_series` table."""

    scope: Scope
    value: float


def tick_index(agents: Sequence[tuple[int, float]]) -> tuple[IndexValue, ...]:
    """The index from (agent_id, burden) pairs, summed in agent-id order."""
    burdens = [b for _, b in sorted(agents)]
    return (IndexValue("all", burden.burden_index(burdens)),)
