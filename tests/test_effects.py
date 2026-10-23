import pytest

from sandbox.core.effects import (
    anchor_distance,
    distance_charge,
    world_at,
)
from sandbox.core.state import WorldConfig, initial_state
from sandbox.core.step import step
from sandbox.domain import burden
from sandbox.domain.citymap import PlaceKind, generate_map
from sandbox.domain.disruptions import Disruption, DisruptionType, slow_zone_tiles
from sandbox.domain.persona import decode
from sandbox.domain.population import AgentSpec
from sandbox.domain.routine import assign_destinations

CITY = generate_map(1)
MIDDLE = decode("000000022222")  # R = 0.5, TRU 2: raw = 0.6 x severity
ANCHORS = (CITY.tile(0, 0),)


def roadblock(did, x, y, severity=0.5, start=0, duration=10):
    return Disruption(did, DisruptionType.ROADBLOCK, severity, start, duration, (CITY.tile(x, y),))


def test_world_sets_per_tick():
    """Roadblock and closure tiles are impassable, a construction site is closed and its
    slow zone is slow, each only while active (start inclusive, end exclusive)."""
    block = roadblock(0, 5, 3, start=2, duration=3)
    closure_tiles = (CITY.tile(10, 7), CITY.tile(10, 8))
    closure = Disruption(1, DisruptionType.ROAD_CLOSURE, 0.6, 4, 2, closure_tiles)
    site = CITY.places_of(PlaceKind.WORK)[0].place_id
    works = Disruption(2, DisruptionType.CONSTRUCTION, 0.4, 0, 3, place_id=site)
    plan = [works, closure, block]
    expected = {
        0: (set(), True),
        1: (set(), True),
        2: ({CITY.tile(5, 3)}, True),
        3: ({CITY.tile(5, 3)}, False),
        4: ({CITY.tile(5, 3), *closure_tiles}, False),
        5: (set(closure_tiles), False),
        6: (set(), False),
    }
    for tick, (blocked, building) in expected.items():
        world = world_at(CITY, plan, tick)
        assert world.roads.blocked == blocked, tick
        assert (site in world.roads.closed) is building, tick
        assert world.roads.slow == (slow_zone_tiles(CITY, works) if building else set()), tick
        assert [d.disruption_id for d in world.active] == sorted(
            d.disruption_id for d in world.active
        )


def test_place_with_every_entrance_blocked_is_closed():
    """A place whose only entrance is impassable is closed; others stay open."""
    place = next(p for p in CITY.places if len(p.entrances) == 1)
    x, y = CITY.xy(place.entrance)
    world = world_at(CITY, [roadblock(0, x, y)], 0)
    assert place.place_id in world.roads.closed
    assert all(len(CITY.places[p].entrances) == 1 for p in world.roads.closed)


def test_anchor_distance_uses_nearer_anchor_and_site_building():
    """Distance is from the nearer anchor to the nearest disruption tile; construction is
    measured to its building tile."""
    assert anchor_distance(CITY, (CITY.tile(0, 0), CITY.tile(20, 0)), roadblock(0, 15, 0)) == 5
    site = CITY.places[0]
    works = Disruption(0, DisruptionType.CONSTRUCTION, 0.5, 0, 1, place_id=site.place_id)
    assert anchor_distance(CITY, (site.building,), works) == 0


@pytest.mark.expected("leader")
@pytest.mark.parametrize(
    ("first", "second", "leader"),
    [
        pytest.param((0.5, 3), (0.8, 8), 1, id="more-severe-wins"),
        pytest.param((0.8, 8), (0.8, 3), 1, id="tie-nearer-wins"),
        pytest.param((0.8, 3), (0.8, 3), 0, id="tie-lower-id-wins"),
    ],
)
def test_leader_choice(first, second, leader):
    """The leader is the most severe disruption reaching the agent, then the nearer, then
    the lower id."""
    plan = [roadblock(0, first[1], 0, first[0]), roadblock(1, second[1], 0, second[0])]
    charge = distance_charge(CITY, 0, MIDDLE, ANCHORS, plan, 0, None, 0.0)
    assert charge.leader == leader
    assert charge.record.kind == "onset" and charge.record.disruption_id == leader


def test_out_of_radius_disruption_does_not_reach():
    """A disruption beyond its stimulus radius charges nothing and records nothing."""
    far = roadblock(0, 40, 30, severity=0.0)  # radius 12, distance 70
    charge = distance_charge(CITY, 0, MIDDLE, ANCHORS, [far], 0, None, 0.0)
    assert charge == type(charge)(0.0, 0.0, None)


def test_charging_sequence_and_reset_after_end():
    """Onset charges the full increase; a stronger leader charges only the excess; a weaker
    leader after it charges nothing; when nothing reaches the agent the record resets and an
    ended stimulus fires; a later onset charges in full again."""
    weak = roadblock(0, 3, 0, severity=0.5, start=0, duration=6)  # 0.3 on the street
    strong = roadblock(1, 3, 0, severity=0.8, start=2, duration=2)  # 0.48 on the street
    late = roadblock(2, 3, 0, severity=0.5, start=8, duration=1)
    plan = [weak, strong, late]
    leader, charged, seen = None, 0.0, []
    for tick in range(10):
        c = distance_charge(CITY, 7, MIDDLE, ANCHORS, plan, tick, leader, charged)
        leader, charged = c.leader, c.charged
        record = c.record and (c.record.kind, c.record.disruption_id)
        seen.append((tick, round(c.delta, 12), round(charged, 12), leader, record))
    assert seen == [
        (0, 0.3, 0.3, 0, ("onset", 0)),
        (1, 0.0, 0.3, 0, None),
        (2, 0.18, 0.48, 1, ("change", 1)),
        (3, 0.0, 0.48, 1, None),
        (4, 0.0, 0.48, 0, ("change", 0)),
        (5, 0.0, 0.48, 0, None),
        (6, 0.0, 0.0, None, ("ended", 0)),
        (7, 0.0, 0.0, None, None),
        (8, 0.3, 0.3, 2, ("onset", 2)),
        (9, 0.0, 0.0, None, ("ended", 2)),
    ]


def test_stimulus_record_fields():
    """A record carries the distance, the distance band's name, the increase before the
    band clamp and the burden charged."""
    calm = decode("000000044440")  # R = 0, TRU 0: calm, raw 0.36 clamped to 0.25
    c = distance_charge(CITY, 3, calm, ANCHORS, [roadblock(0, 7, 0, severity=1.0)], 0, None, 0.0)
    r = c.record
    assert (r.agent_id, r.distance, r.band) == (3, 7, "nearby")
    assert r.delta_raw == pytest.approx(burden.raw_increase(calm, 1.0, 7))
    assert r.delta_raw == pytest.approx(0.6 * 1.0 * 1.2 * 0.5 * burden.DECAY[1])
    assert r.delta_applied == pytest.approx(burden.CALM_ONSET_MAX * burden.DECAY[1])
    assert r.delta_applied == c.delta


def test_closed_destination_is_handled_by_traffic():
    """Construction on an agent's workplace sends its morning trip to another workplace."""
    spec = AgentSpec(0, "S01", "000000022222", 0)
    dest = assign_destinations(CITY, [spec], 1)[0]
    works = Disruption(0, DisruptionType.CONSTRUCTION, 0.5, 0, 4, place_id=dest.work)
    cfg = WorldConfig(CITY, (spec,), (dest,), (works,), seed=1, n_ticks=4)
    _, out = step(cfg, initial_state(cfg))
    place = out.agents[0].place_id
    assert place != dest.work and CITY.places[place].kind == PlaceKind.WORK
    assert out.agents[0].d_distance > 0
