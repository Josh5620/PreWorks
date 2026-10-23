"""The burden index for one tick (decision D4 revised): 100 x mean burden, higher is worse,
overall and per zone. Zones with no agents get no value."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sandbox.domain import burden

Scope = Literal["all", "inner", "established", "outer"]
ZONE_SCOPES: tuple[Scope, ...] = ("inner", "established", "outer")


@dataclass(frozen=True)
class IndexValue:
    """One row of the `index_series` table."""

    scope: Scope
    value: float


def tick_index(agents: Sequence[tuple[int, float, int]]) -> tuple[IndexValue, ...]:
    """The index from (agent_id, burden, zone) triples, summed in agent-id order."""
    ordered = sorted(agents)
    burdens = [b for _, b, _ in ordered]
    zones = [z for _, _, z in ordered]
    rows = [IndexValue("all", burden.burden_index(burdens))]
    for zone, value in burden.zone_indices(burdens, zones).items():
        rows.append(IndexValue(ZONE_SCOPES[zone], value))
    return tuple(rows)
