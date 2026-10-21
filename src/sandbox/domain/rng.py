"""Named random streams split from one root seed.

Each part of the simulation draws from its own stream, so adding a draw in one place never
shifts the numbers another place sees.
"""

import hashlib
import random


def derive_seed(root_seed: int, name: str) -> int:
    digest = hashlib.sha256(f"{root_seed}:{name}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def stream(root_seed: int, name: str) -> random.Random:
    return random.Random(derive_seed(root_seed, name))
