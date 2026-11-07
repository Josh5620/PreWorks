import pytest

from sandbox.domain.citymap import TOWN_BLOCK, TOWN_HEIGHT, TOWN_WIDTH, generate_map
from sandbox.domain.disruptions import DisruptionType
from sandbox.runner.run import validate_placements
from sandbox.runner.scenarios import (
    CLOSURE_TILES,
    CONSTRUCTION_PLACE,
    MAP_SEED,
    ROADBLOCK_TILE,
    SCENARIOS,
    scenario,
)

CITY = generate_map(MAP_SEED, TOWN_WIDTH, TOWN_HEIGHT, TOWN_BLOCK)


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_pinned_scenarios_place_validly_on_map_seed_1(name):
    """Every pinned scenario passes the placement rules on map seed 1 and ends within its
    run; expected: no PlacementError, last end tick <= ticks."""
    ticks, disruptions = scenario(name)
    validate_placements(CITY, disruptions)
    assert max(d.end_tick for d in disruptions) <= ticks


def test_pinned_placements_are_the_documented_ones():
    """The roadblock is at the centre (15, 10), the construction closes the workplace at
    (9, 9) and the closure is a three-tile run at x = 20; expected: as documented in the
    module."""
    assert CITY.xy(ROADBLOCK_TILE) == (15, 10)
    site = CITY.places[CONSTRUCTION_PLACE]
    assert (site.kind.value, CITY.xy(site.building)) == ("work", (9, 9))
    assert [CITY.xy(t) for t in CLOSURE_TILES] == [(20, 7), (20, 8), (20, 9)]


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
