import pytest

from sandbox.domain.citymap import town2_map
from sandbox.domain.disruptions import DisruptionType
from sandbox.runner.run import validate_placements
from sandbox.runner.scenarios import (
    CLOSURE_TILES,
    CONSTRUCTION_PLACE,
    ROADBLOCK_TILE,
    SCENARIO_A_TILES,
    SCENARIO_B_TILES,
    SCENARIOS,
    scenario,
)
from town2_rules import scenario_a_tiles, scenario_b_tiles, stage3_pins

CITY = town2_map()


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pinned_scenarios_place_validly_on_map_seed_1(name):
    """Every pinned scenario passes the placement rules on map seed 1 and ends within its
    run; expected: no PlacementError, last end tick <= ticks."""
    ticks, disruptions = scenario(name)
    validate_placements(CITY, disruptions)
    assert max(d.end_tick for d in disruptions) <= ticks


def test_pinned_placements_follow_the_rules():
    """Every pinned placement is the one its rule picks on town2 (tests/town2_rules.py), and the
    roadblock is the road tile nearest the centre, (20, 15); expected: equal."""
    assert (ROADBLOCK_TILE, CONSTRUCTION_PLACE, CLOSURE_TILES) == stage3_pins(CITY)
    assert SCENARIO_A_TILES == scenario_a_tiles(CITY)
    assert SCENARIO_B_TILES == scenario_b_tiles(CITY)
    assert CITY.xy(ROADBLOCK_TILE) == (20, 15)


def test_the_dev_scenario_keeps_the_placements_and_order():
    """The dev scenario compresses the timing but keeps each disruption's kind, severity and
    place, and the same start order; expected: equal apart from start and duration."""
    _, full = scenario("stage3")
    ticks, dev = scenario("stage3-dev")
    assert ticks == 24
    for a, b in zip(full, dev, strict=True):
        assert (a.kind, a.severity, a.tiles, a.place_id) == (
            b.kind,
            b.severity,
            b.tiles,
            b.place_id,
        )
    assert [d.start_tick for d in dev] == sorted(d.start_tick for d in dev)
    assert dev[1].kind == DisruptionType.CONSTRUCTION


def test_an_unknown_scenario_is_refused():
    """scenario() names the known scenarios for an unknown name; expected: ValueError."""
    with pytest.raises(ValueError, match="stage3"):
        scenario("rush-hour")
