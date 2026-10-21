"""Turn resident survey answers into persona codes.

Only the derived table of codes is committed; raw responses never enter the repository.
The answer-to-level rules follow the vault note `personality-system`.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sandbox.domain.persona import Persona, encode
from sandbox.domain.rng import stream

ZONE_AREAS: tuple[tuple[str, ...], ...] = (
    ("Kuala Lumpur City Centre", "Bangsar", "Mont Kiara"),
    ("Petaling Jaya", "Subang Jaya", "Bukit Jalil", "Ampang"),
    ("Puchong", "Cheras", "Shah Alam", "Kajang"),
)

MED_CHANNELS = ("word of mouth", "social media", "news outlets")


class SurveyError(ValueError):
    pass


@dataclass(frozen=True)
class Respondent:
    respondent_id: str
    code: str
    zone: int


def zone_of(area: str) -> int | None:
    """Zone for a B0 answer, or None when the area is in no zone."""
    for zone, prefixes in enumerate(ZONE_AREAS):
        if any(area.strip().startswith(prefix) for prefix in prefixes):
            return zone
    return None


def _leading_number(answer: str) -> int | None:
    match = re.match(r"\s*(\d+)", answer)
    return int(match.group(1)) if match else None


def age_level(answer: str) -> int:
    level = {18: 0, 25: 1, 35: 2, 45: 3, 55: 4, 65: 5}.get(_leading_number(answer))
    if level is None:
        raise SurveyError(f"unknown age answer {answer!r}")
    return level


def household_level(answer: str) -> int:
    text = answer.lower()
    if "alone" in text:
        return 0
    if "family" in text:
        return 1
    if "others" in text:
        return 2
    raise SurveyError(f"unknown household answer {answer!r}")


def employment_level(answer: str) -> int:
    text = answer.lower()
    if text.startswith("employed"):
        return 0
    if "student" in text or "unemployed" in text:
        return 1
    if "government" in text:
        return 2
    if "retired" in text:
        return 3
    raise SurveyError(f"unknown employment answer {answer!r}")


def years_level(answer: str) -> int:
    text = answer.lower()
    if text.startswith("less than 1"):
        return 0
    if text.startswith("more than 20"):
        return 5
    level = {1: 1, 3: 2, 5: 3, 10: 4}.get(_leading_number(text))
    if level is None:
        raise SurveyError(f"unknown years answer {answer!r}")
    return level


def tenure_level(answer: str) -> int:
    text = answer.lower()
    if "rent my home" in text:
        return 0
    if "family-owned" in text:
        return 1
    if "loan" in text:
        return 2
    if "outright" in text:
        return 3
    raise SurveyError(f"unknown tenure answer {answer!r}")


def media_level(answer: str) -> int | None:
    """Most formal channel ticked, or None when only free-text "Other" answers were given."""
    ticked = {part.strip().lower() for part in answer.split(";")}
    levels = [level for level, channel in enumerate(MED_CHANNELS) if channel in ticked]
    return max(levels) if levels else None


def scale_level(answer: str) -> int:
    text = answer.strip()
    value = int(text[0]) if text[:1].isascii() and text[:1].isdigit() else 0
    if not 1 <= value <= 5:
        raise SurveyError(f"scale answers are 1-5, got {answer!r}")
    return value - 1


def _column(row: Mapping[str, str], question: str) -> str:
    for header, value in row.items():
        if header.startswith(f"{question}."):
            return value
    raise SurveyError(f"no column for question {question}")


def build_respondents(rows: Sequence[Mapping[str, str]], seed: int = 0) -> list[Respondent]:
    """One respondent per row placed in a zone.

    Ids are R01, R02 and so on in a seeded shuffled order, so they do not reveal the order
    in which people answered. A response that ticked only free-text "Other" channels gets a
    media level drawn from the levels of the other responses. The same rows and seed always
    give the same table.
    """
    placed = []
    for row in rows:
        zone = zone_of(_column(row, "B0"))
        if zone is not None:
            placed.append((zone, row))
    ids = [f"R{i:02d}" for i in range(1, len(placed) + 1)]
    stream(seed, "survey_ids").shuffle(ids)
    placed = [
        (respondent_id, zone, row) for respondent_id, (zone, row) in zip(ids, placed, strict=True)
    ]

    known = [media_level(_column(row, "B6")) for _, _, row in placed]
    pool = [level for level in known if level is not None]
    rng = stream(seed, "survey_impute")

    respondents = []
    for (respondent_id, zone, row), med in zip(placed, known, strict=True):
        persona = Persona(
            age=age_level(_column(row, "B1")),
            hhd=household_level(_column(row, "B2")),
            emp=employment_level(_column(row, "B3")),
            zone=zone,
            yrs=years_level(_column(row, "B4")),
            ten=tenure_level(_column(row, "B5")),
            med=med if med is not None else rng.choice(pool),
            opt=scale_level(_column(row, "B7")),
            chg=scale_level(_column(row, "B8")),
            eng=scale_level(_column(row, "B9")),
            pat=scale_level(_column(row, "B10")),
            tru=scale_level(_column(row, "B11")),
        )
        respondents.append(Respondent(respondent_id, encode(persona), zone))
    return sorted(respondents, key=lambda r: r.respondent_id)
