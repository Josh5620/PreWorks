"""Synthetic respondents: a stand-in for the real survey table until it is cleared for use.

They have the real table's shape (45 respondents, 11 / 13 / 21 across the zones) but every
trait is drawn independently from a made-up distribution, so they say nothing about real
residents. Nothing here is read from the survey.
"""

from collections.abc import Sequence

from sandbox.domain.persona import TRAITS, Persona, encode
from sandbox.domain.rng import stream
from sandbox.domain.survey import Respondent

SYNTHETIC_ZONE_COUNTS = (11, 13, 21)


def _weights(levels: int) -> list[float]:
    """Highest in the middle, lowest at the ends: 1, 2, 3, 2, 1 for five levels."""
    middle = (levels - 1) / 2
    return [1 + middle - abs(level - middle) for level in range(levels)]


def synthetic_respondents(
    seed: int = 0, zone_counts: Sequence[int] = SYNTHETIC_ZONE_COUNTS
) -> list[Respondent]:
    rng = stream(seed, "synthetic_respondents")
    respondents = []
    for zone, count in enumerate(zone_counts):
        for _ in range(count):
            digits = {
                trait.key: rng.choices(range(len(trait.levels)), _weights(len(trait.levels)))[0]
                for trait in TRAITS
            }
            digits["zone"] = zone
            respondent_id = f"S{len(respondents) + 1:02d}"
            respondents.append(Respondent(respondent_id, encode(Persona(**digits)), zone))
    return respondents
