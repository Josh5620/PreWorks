"""Movement frames for one day tick: where every agent is at every movement step.

Format (version 1), the whole blob zlib-compressed:

    header  b"FRM1", version u8, n_agents u16, n_steps u8      (little-endian, 8 bytes)
    body    one u16 per (step, agent), step-major, little-endian:
            a road tile's grid index (tile = y * width + x) when the top bit is 0,
            0x8000 | place_id when the agent is inside a place.

Tile and place ids must be below 0x8000. A 60-step tick for 40 agents is 4,808 bytes
before compression.
"""

import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass

MAGIC = b"FRM1"
VERSION = 1
PLACE_BIT = 0x8000
MAX_ID = PLACE_BIT - 1
MAX_AGENTS = 0xFFFF
MAX_STEPS = 0xFF
_HEADER = struct.Struct("<4sBHB")


class FrameError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class OnRoad:
    tile: int


@dataclass(frozen=True, slots=True)
class InPlace:
    place_id: int


Position = OnRoad | InPlace


def _code(position: Position) -> int:
    match position:
        case OnRoad(tile=tile):
            value, flag = tile, 0
        case InPlace(place_id=place_id):
            value, flag = place_id, PLACE_BIT
        case _:
            raise FrameError(f"not a position: {position!r}")
    if not isinstance(value, int) or not 0 <= value <= MAX_ID:
        raise FrameError(f"{position!r} is out of range (0..{MAX_ID})")
    return flag | value


def encode_frames(positions: Sequence[Sequence[Position]]) -> bytes:
    """Encode `positions[step][agent]`. Every step must list the same agents."""
    n_steps = len(positions)
    n_agents = len(positions[0]) if n_steps else 0
    if n_steps > MAX_STEPS:
        raise FrameError(f"{n_steps} steps; at most {MAX_STEPS}")
    if n_agents > MAX_AGENTS:
        raise FrameError(f"{n_agents} agents; at most {MAX_AGENTS}")
    codes: list[int] = []
    for step, row in enumerate(positions):
        if len(row) != n_agents:
            raise FrameError(f"step {step} has {len(row)} agents, step 0 has {n_agents}")
        codes.extend(_code(p) for p in row)
    header = _HEADER.pack(MAGIC, VERSION, n_agents, n_steps)
    return zlib.compress(header + struct.pack(f"<{len(codes)}H", *codes), 9)


def decode_frames(blob: bytes) -> list[list[Position]]:
    """Decode a blob from `encode_frames` back to `positions[step][agent]`."""
    try:
        raw = zlib.decompress(blob)
    except zlib.error as e:
        raise FrameError(f"not a frame blob: {e}") from e
    if len(raw) < _HEADER.size:
        raise FrameError("frame blob is shorter than its header")
    magic, version, n_agents, n_steps = _HEADER.unpack_from(raw)
    if magic != MAGIC:
        raise FrameError(f"bad magic {magic!r}")
    if version != VERSION:
        raise FrameError(f"unsupported frame version {version}")
    count = n_agents * n_steps
    if len(raw) != _HEADER.size + 2 * count:
        raise FrameError(f"body is {len(raw) - _HEADER.size} bytes, expected {2 * count}")
    codes = struct.unpack_from(f"<{count}H", raw, _HEADER.size)
    positions: list[Position] = [InPlace(c & MAX_ID) if c & PLACE_BIT else OnRoad(c) for c in codes]
    return [positions[s * n_agents : (s + 1) * n_agents] for s in range(n_steps)]
