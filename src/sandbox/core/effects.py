"""What the active disruptions do at one tick: to the roads, and to each agent's burden.

The roads: roadblocks and road closures make their tiles impassable; construction closes
its building and slows the road tiles around it (decision D3). A place whose every entrance
is impassable is closed too. Traffic re-routes trips bound for a closed place.

The distance rule (Stage 2 decisions, D16 reworded): an agent's distance to a disruption is
the Manhattan distance from the nearer of its home or work building to the disruption's
nearest tile (a construction site's building tile). Disruptions within their stimulus
radius reach the agent as one stimulus led by the most severe, then nearer, then lower id.
When the leader changes the agent pays only the excess of the new leader's increase over
what it has already been charged; once nothing reaches the agent the record resets to 0.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sandbox.core.traffic import Roads
from sandbox.domain import burden
from sandbox.domain.citymap import CityMap
from sandbox.domain.disruptions import Disruption, DisruptionType, slow_zone_tiles
from sandbox.domain.persona import Persona

# Names of the distance bands, in DECAY order.
DISTANCE_BANDS = ("street", "nearby", "area")

StimulusKind = Literal["onset", "change", "ended"]


@dataclass(frozen=True)
class World:
    """The map's state at one tick: the active disruptions, by id, and the roads."""

    tick: int
    active: tuple[Disruption, ...]
    roads: Roads


@dataclass(frozen=True)
class StimulusRecord:
    """One row of the `stimuli` table. delta_raw is the distance rule's increase before the
    band clamp and cap; delta_applied is the burden actually charged."""

    agent_id: int
    disruption_id: int
    kind: StimulusKind
    distance: int
    band: str
    delta_raw: float
    delta_applied: float


@dataclass(frozen=True)
class Charge:
    """The distance rule's result for one agent at one tick."""

    delta: float
    charged: float
    leader: int | None
    record: StimulusRecord | None = None


def active_at(disruptions: Sequence[Disruption], tick: int) -> tuple[Disruption, ...]:
    return tuple(
        sorted((d for d in disruptions if d.active_at(tick)), key=lambda d: d.disruption_id)
    )


def world_at(city: CityMap, disruptions: Sequence[Disruption], tick: int) -> World:
    active = active_at(disruptions, tick)
    blocked = frozenset(t for d in active for t in d.impassable_tiles())
    slow = frozenset(t for d in active for t in slow_zone_tiles(city, d))
    building_sites = {d.place_id for d in active if d.kind == DisruptionType.CONSTRUCTION}
    cut_off = {p.place_id for p in city.cut_off_places(blocked)}
    closed = frozenset(building_sites | cut_off)
    return World(tick, active, Roads(blocked=blocked, slow=slow, closed=closed))


def disruption_tiles(city: CityMap, disruption: Disruption) -> tuple[int, ...]:
    """The tiles distance is measured to: road tiles, or a construction site's building."""
    if disruption.kind == DisruptionType.CONSTRUCTION:
        return (city.places[disruption.place_id].building,)
    return disruption.tiles


def anchor_distance(city: CityMap, anchors: Sequence[int], disruption: Disruption) -> int:
    """Manhattan distance from the nearest anchor tile to the disruption's nearest tile."""
    points = [city.xy(t) for t in disruption_tiles(city, disruption)]
    return min(
        abs(ax - x) + abs(ay - y) for ax, ay in (city.xy(a) for a in anchors) for x, y in points
    )


def _record(
    agent_id: int,
    kind: StimulusKind,
    stimulus: burden.Stimulus,
    persona: Persona | None,
    applied: float,
) -> StimulusRecord:
    dband = burden.distance_band(stimulus.distance, stimulus.severity)
    raw = (
        0.0
        if persona is None
        else burden.raw_increase(persona, stimulus.severity, stimulus.distance)
    )
    return StimulusRecord(
        agent_id=agent_id,
        disruption_id=stimulus.disruption_id,
        kind=kind,
        distance=stimulus.distance,
        band=DISTANCE_BANDS[dband] if dband is not None else DISTANCE_BANDS[-1],
        delta_raw=raw,
        delta_applied=applied,
    )


def distance_charge(
    city: CityMap,
    agent_id: int,
    persona: Persona,
    anchors: Sequence[int],
    disruptions: Sequence[Disruption],
    tick: int,
    leader: int | None,
    charged: float,
) -> Charge:
    """Apply the distance rule for one agent at `tick`.

    `leader` and `charged` are the agent's leading disruption and charged record after the
    previous tick. Emits an onset record when something first reaches the agent, a change
    record when the leader changes, and an ended record (on the old leader) when nothing
    reaches it any more.
    """
    reaching = []
    for d in active_at(disruptions, tick):
        s = burden.Stimulus(d.disruption_id, d.severity, anchor_distance(city, anchors, d))
        if burden.distance_band(s.distance, s.severity) is not None:
            reaching.append(s)
    lead = burden.leader(reaching)
    new_id = lead.disruption_id if lead is not None else None
    if new_id == leader:
        return Charge(0.0, charged if lead is not None else 0.0, leader)

    if lead is None:
        old = next((d for d in disruptions if d.disruption_id == leader), None)
        if old is None:
            raise ValueError(f"agent {agent_id} leader {leader} is not a disruption in this run")
        stimulus = burden.Stimulus(leader, old.severity, anchor_distance(city, anchors, old))
        return Charge(0.0, 0.0, None, _record(agent_id, "ended", stimulus, None, 0.0))

    increase = burden.onset_increase(persona, lead.severity, lead.distance)
    delta, new_charged = burden.charge(charged, increase)
    kind: StimulusKind = "onset" if leader is None else "change"
    return Charge(delta, new_charged, new_id, _record(agent_id, kind, lead, persona, delta))
