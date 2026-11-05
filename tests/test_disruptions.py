import pytest

from sandbox.domain.citymap import PlaceKind, generate_map
from sandbox.domain.disruptions import (
    SLOW_ZONE_MAX_RADIUS,
    SLOW_ZONE_MIN_RADIUS,
    Disruption,
    DisruptionType,
    PlacementError,
    slow_zone_radius,
    slow_zone_tiles,
    validate_placement,
)

CITY = generate_map(1)
T = CITY.tile


def roadblock(tile, start=0, duration=4, disruption_id=1):
    return Disruption(disruption_id, DisruptionType.ROADBLOCK, 0.5, start, duration, (tile,))


def test_catalogue_has_three_types():
    """The catalogue is roadblock, road closure and construction."""
    assert {d.value for d in DisruptionType} == {"roadblock", "road_closure", "construction"}


def test_valid_roadblock_passes():
    """A roadblock on one tile of a through road is accepted."""
    validate_placement(CITY, roadblock(T(12, 5)))


def test_valid_road_closure_passes():
    """A straight closure of three tiles on a through road is accepted."""
    closure = Disruption(
        2, DisruptionType.ROAD_CLOSURE, 0.7, 0, 8, (T(11, 10), T(12, 10), T(13, 10))
    )
    validate_placement(CITY, closure)


def test_valid_construction_passes_and_blocks_no_road():
    """Construction on a building is accepted and makes no road impassable."""
    site = Disruption(3, DisruptionType.CONSTRUCTION, 0.5, 0, 12, place_id=0)
    validate_placement(CITY, site)
    assert site.impassable_tiles() == ()


@pytest.mark.parametrize(
    "tiles, reason",
    [
        ((T(1, 1),), "not a road"),
        ((T(12, 5), T(13, 5)), "two tiles for a roadblock"),
    ],
)
def test_bad_roadblocks_rejected(tiles, reason):
    """A roadblock off a road or on more than one tile is rejected."""
    with pytest.raises(PlacementError):
        validate_placement(CITY, Disruption(1, DisruptionType.ROADBLOCK, 0.5, 0, 4, tiles))


@pytest.mark.parametrize(
    "tiles",
    [
        (T(12, 10),),
        (T(11, 10), T(13, 10)),
        (T(9, 10), T(10, 10), T(10, 11)),
        (T(10, 9), T(11, 10)),
    ],
)
def test_closure_must_be_a_straight_run(tiles):
    """A closure of one tile, with a gap, round a corner or diagonal is rejected."""
    with pytest.raises(PlacementError):
        validate_placement(CITY, Disruption(2, DisruptionType.ROAD_CLOSURE, 0.5, 0, 4, tiles))


def test_overlapping_roadblocks_that_together_split_are_rejected():
    """Roadblocks active together that seal off an intersection: the last one is rejected."""
    left, right = roadblock(T(14, 5), disruption_id=3), roadblock(T(16, 5), disruption_id=4)
    validate_placement(CITY, left)
    validate_placement(CITY, right, others=[left])
    up, down = roadblock(T(15, 4), disruption_id=5), roadblock(T(15, 6), disruption_id=6)
    validate_placement(CITY, up, others=[left, right])
    with pytest.raises(PlacementError):
        validate_placement(CITY, down, others=[left, right, up])


def test_construction_on_a_park_is_rejected():
    """A park can't be closed for construction; another building can."""
    park = next(p for p in CITY.places if p.kind == PlaceKind.PARK)
    site = Disruption(1, DisruptionType.CONSTRUCTION, 0.5, 0, 4, place_id=park.place_id)
    with pytest.raises(PlacementError, match="park"):
        validate_placement(CITY, site)


def test_two_disruptions_cannot_share_a_tile_even_at_different_times():
    """A closure over a roadblock's tile is rejected, however far apart their times; so is a
    second construction on the same building."""
    early = roadblock(T(12, 10), start=0, duration=2, disruption_id=1)
    late = Disruption(2, DisruptionType.ROAD_CLOSURE, 0.5, 20, 4, (T(11, 10), T(12, 10), T(13, 10)))
    with pytest.raises(PlacementError, match="share a tile"):
        validate_placement(CITY, late, others=[early])
    site = next(p for p in CITY.places if p.kind != PlaceKind.PARK)
    first = Disruption(3, DisruptionType.CONSTRUCTION, 0.5, 0, 4, place_id=site.place_id)
    second = Disruption(4, DisruptionType.CONSTRUCTION, 0.5, 10, 4, place_id=site.place_id)
    with pytest.raises(PlacementError, match="share a tile"):
        validate_placement(CITY, second, others=[first])


def test_disruptions_at_different_times_do_not_combine():
    """A roadblock that has ended does not count against a later one."""
    left = roadblock(T(14, 5), start=0, duration=2, disruption_id=1)
    right = roadblock(T(16, 5), start=0, duration=2, disruption_id=2)
    up = roadblock(T(15, 4), start=0, duration=2, disruption_id=3)
    late = roadblock(T(15, 6), start=10, duration=2, disruption_id=4)
    validate_placement(CITY, late, others=[left, right, up])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"severity": 1.5},
        {"severity": -0.1},
        {"start_tick": -1},
        {"duration": 0},
    ],
)
def test_bad_fields_rejected(kwargs):
    """Severity outside 0-1, a negative start or a zero duration raises PlacementError."""
    fields = {"severity": 0.5, "start_tick": 0, "duration": 2, **kwargs}
    with pytest.raises(PlacementError):
        Disruption(1, DisruptionType.ROADBLOCK, tiles=(T(12, 5),), **fields)


def test_construction_needs_a_place_and_road_types_need_tiles():
    """Construction must name a place and no tiles; road types must name tiles and no place."""
    with pytest.raises(PlacementError):
        Disruption(1, DisruptionType.CONSTRUCTION, 0.5, 0, 2, tiles=(T(12, 5),))
    with pytest.raises(PlacementError):
        Disruption(1, DisruptionType.ROADBLOCK, 0.5, 0, 2, place_id=0)


def test_construction_on_missing_place_rejected():
    """Construction on a place id the map does not have is rejected."""
    with pytest.raises(PlacementError):
        validate_placement(CITY, Disruption(1, DisruptionType.CONSTRUCTION, 0.5, 0, 2, place_id=-1))


def test_active_window():
    """A disruption is active from its start tick up to, not including, start plus duration."""
    d = roadblock(T(12, 5), start=3, duration=2)
    assert [d.active_at(t) for t in range(2, 6)] == [False, True, True, False]


@pytest.mark.parametrize(
    "severity, radius",
    [(0.0, SLOW_ZONE_MIN_RADIUS), (1.0, SLOW_ZONE_MAX_RADIUS), (0.5, 3)],
)
@pytest.mark.expected("radius")
def test_slow_zone_radius_scales_with_severity(severity, radius):
    """The slow zone reaches further as severity rises."""
    assert slow_zone_radius(severity) == radius


def test_slow_zone_covers_only_nearby_roads():
    """Slow-zone tiles are road tiles within the radius of the site."""
    site = Disruption(1, DisruptionType.CONSTRUCTION, 1.0, 0, 5, place_id=0)
    sx, sy = CITY.xy(CITY.places[0].building)
    tiles = slow_zone_tiles(CITY, site)
    assert tiles
    for tile in tiles:
        x, y = CITY.xy(tile)
        assert tile in CITY.roads and abs(x - sx) + abs(y - sy) <= SLOW_ZONE_MAX_RADIUS
    assert slow_zone_tiles(CITY, roadblock(T(12, 5))) == frozenset()
