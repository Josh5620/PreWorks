import random
import struct
import zlib
from collections import deque

import pytest

from sandbox.domain.citymap import CityMap, PlaceKind, generate_map
from sandbox.runner.frames import (
    MAX_ID,
    FrameError,
    InPlace,
    OnRoad,
    decode_frames,
    encode_frames,
)

STEPS, AGENTS = 60, 40
RAW_BYTES = 2 * STEPS * AGENTS


def random_positions(rng, n_steps, n_agents):
    return [
        [
            OnRoad(rng.randrange(MAX_ID + 1))
            if rng.random() < 0.5
            else InPlace(rng.randrange(MAX_ID + 1))
            for _ in range(n_agents)
        ]
        for _ in range(n_steps)
    ]


def road_path(city: CityMap, start: int, goal: int) -> list[int]:
    previous = {start: start}
    queue = deque([start])
    while queue:
        tile = queue.popleft()
        if tile == goal:
            break
        for n in city.road_neighbours(tile):
            if n not in previous:
                previous[n] = tile
                queue.append(n)
    path = [goal]
    while path[-1] != start:
        path.append(previous[path[-1]])
    return path[::-1]


def commute_frames(seed: int) -> list[list]:
    """A morning tick on the real map: each agent leaves home in steps 0-9, walks a shortest
    road path (sometimes waiting a step) and stays at work once it arrives."""
    rng = random.Random(seed)
    city = generate_map(seed)
    homes, works = city.places_of(PlaceKind.HOME), city.places_of(PlaceKind.WORK)
    tracks = []
    for _ in range(AGENTS):
        home, work = rng.choice(homes), rng.choice(works)
        track = [InPlace(home.place_id)] * rng.randrange(10)
        for tile in road_path(city, home.entrance, work.entrance):
            track += [OnRoad(tile)] * (2 if rng.random() < 0.1 else 1)
        track = (track + [InPlace(work.place_id)] * STEPS)[:STEPS]
        tracks.append(track)
    return [[tracks[a][s] for a in range(AGENTS)] for s in range(STEPS)]


@pytest.mark.parametrize("seed", range(5))
def test_random_positions_round_trip(seed):
    """Any grid of road and place positions decodes to exactly what was encoded."""
    rng = random.Random(seed)
    positions = random_positions(rng, rng.randint(1, STEPS), rng.randint(1, AGENTS))
    assert decode_frames(encode_frames(positions)) == positions


def test_extreme_ids_and_sizes_round_trip():
    """Ids 0 and 0x7FFF on both kinds, and the largest step count, survive the round trip."""
    row = [OnRoad(0), OnRoad(MAX_ID), InPlace(0), InPlace(MAX_ID)]
    positions = [row] * 255
    assert decode_frames(encode_frames(positions)) == positions


def test_no_steps_round_trip():
    """An empty frame set encodes and decodes to an empty list."""
    assert decode_frames(encode_frames([])) == []


def test_header_and_body_layout():
    """The decompressed blob is FRM1, version 1, agent and step counts, then little-endian
    u16 codes with the top bit set for places."""
    raw = zlib.decompress(encode_frames([[OnRoad(513), InPlace(7)]]))
    assert raw[:8] == b"FRM1" + bytes([1]) + struct.pack("<H", 2) + bytes([1])
    assert struct.unpack("<2H", raw[8:]) == (513, 0x8000 | 7)


def test_road_and_place_with_same_id_differ():
    """A road tile and a place with the same number are different positions."""
    assert OnRoad(5) != InPlace(5)
    assert decode_frames(encode_frames([[OnRoad(5), InPlace(5)]])) == [[OnRoad(5), InPlace(5)]]


@pytest.mark.parametrize("seed", range(3))
def test_commute_tick_compresses_well(seed):
    """A realistic 60-step, 40-agent morning tick on the real map round-trips and compresses
    to under 60% of its 4,800 raw bytes (measured: about 2.2 KB, with 46% of agent-steps
    on the road)."""
    positions = commute_frames(seed)
    blob = encode_frames(positions)
    assert decode_frames(blob) == positions
    assert len(blob) < 0.6 * RAW_BYTES


@pytest.mark.parametrize(
    "position",
    [OnRoad(-1), OnRoad(MAX_ID + 1), InPlace(-1), InPlace(MAX_ID + 1), OnRoad(1.5), "road"],
    ids=repr,
)
def test_invalid_ids_raise(position):
    """Negative ids, ids of 0x8000 or more, non-integer ids and non-positions are rejected."""
    with pytest.raises(FrameError):
        encode_frames([[position]])


def test_ragged_steps_raise():
    """Every step must list the same number of agents."""
    with pytest.raises(FrameError):
        encode_frames([[OnRoad(1), OnRoad(2)], [OnRoad(1)]])


def test_too_many_steps_raise():
    """More than 255 steps do not fit the u8 step count."""
    with pytest.raises(FrameError):
        encode_frames([[OnRoad(1)]] * 256)


def _raw(magic=b"FRM1", version=1, n_agents=1, n_steps=1, body=b"\x01\x00"):
    return zlib.compress(struct.pack("<4sBHB", magic, version, n_agents, n_steps) + body)


@pytest.mark.parametrize(
    "blob",
    [
        pytest.param(encode_frames(commute_frames(0))[:-6], id="truncated-stream"),
        pytest.param(b"", id="empty"),
        pytest.param(b"FRM1 not compressed", id="not-zlib"),
        pytest.param(zlib.compress(b"FRM"), id="short-header"),
        pytest.param(_raw(magic=b"FRM2"), id="wrong-magic"),
        pytest.param(_raw(magic=b"PNG\x00"), id="other-magic"),
        pytest.param(_raw(version=2), id="unknown-version"),
        pytest.param(_raw(n_agents=2), id="body-too-short"),
        pytest.param(_raw(body=b"\x01\x00\x02\x00"), id="body-too-long"),
    ],
)
def test_bad_blobs_raise(blob):
    """Truncated, uncompressed, wrong-magic, wrong-version and wrong-length blobs raise
    FrameError rather than decoding to something wrong."""
    with pytest.raises(FrameError):
        decode_frames(blob)
