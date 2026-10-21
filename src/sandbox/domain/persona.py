"""The 12-digit persona code.

Digit order: AGE HHD EMP ZONE YRS TEN MED OPT CHG ENG PAT TRU. Every digit comes from the
resident survey; the spec is the vault note `personality-system`.
"""

from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Trait:
    key: str
    name: str
    levels: tuple[str, ...]


TRAITS: tuple[Trait, ...] = (
    Trait("age", "Age", ("18-24", "25-34", "35-44", "45-54", "55-64", "65+")),
    Trait(
        "hhd",
        "Household",
        ("lives alone", "lives with family", "lives with others, no dependents"),
    ),
    Trait(
        "emp",
        "Employment",
        (
            "employed or self-employed",
            "unemployed or student",
            "government servant",
            "retired",
        ),
    ),
    Trait("zone", "Zone", ("inner city", "established suburbs", "outer suburbs")),
    Trait(
        "yrs",
        "Years in area",
        ("under 1", "1-3", "3-5", "5-10", "10-20", "over 20"),
    ),
    Trait(
        "ten",
        "Housing tenure",
        (
            "renting",
            "family-owned home",
            "owns with a housing loan",
            "owns outright",
        ),
    ),
    Trait("med", "Main news channel", ("word of mouth", "social media", "news outlets")),
    Trait(
        "opt",
        "Optimism",
        ("very pessimistic", "pessimistic", "neutral", "optimistic", "very optimistic"),
    ),
    Trait(
        "chg",
        "Change tolerance",
        ("hates change", "dislikes change", "neutral", "accepts change", "welcomes change"),
    ),
    Trait(
        "eng",
        "Community engagement",
        ("disengaged", "rarely takes part", "occasionally takes part", "active", "leader"),
    ),
    Trait(
        "pat",
        "Patience",
        ("very short fuse", "short fuse", "average", "patient", "very patient"),
    ),
    Trait(
        "tru",
        "Trust in local authority",
        (
            "does not trust at all",
            "distrusts",
            "neutral",
            "trusts",
            "trusts completely",
        ),
    ),
)

TRAIT_BY_KEY = {trait.key: trait for trait in TRAITS}
CODE_LENGTH = len(TRAITS)


class CodeError(ValueError):
    pass


@dataclass(frozen=True)
class Persona:
    age: int
    hhd: int
    emp: int
    zone: int
    yrs: int
    ten: int
    med: int
    opt: int
    chg: int
    eng: int
    pat: int
    tru: int

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            levels = len(TRAIT_BY_KEY[f.name].levels)
            if not isinstance(value, int) or isinstance(value, bool):
                raise CodeError(f"{f.name} must be an int, got {value!r}")
            if not 0 <= value < levels:
                raise CodeError(f"{f.name} must be 0-{levels - 1}, got {value}")

    def digits(self) -> tuple[int, ...]:
        return tuple(getattr(self, trait.key) for trait in TRAITS)

    def label(self, key: str) -> str:
        return TRAIT_BY_KEY[key].levels[getattr(self, key)]


def encode(persona: Persona) -> str:
    return "".join(str(d) for d in persona.digits())


def decode(code: str) -> Persona:
    if (
        not isinstance(code, str)
        or len(code) != CODE_LENGTH
        or not (code.isascii() and code.isdigit())
    ):
        raise CodeError(f"a persona code is {CODE_LENGTH} digits, got {code!r}")
    return Persona(**{trait.key: int(ch) for trait, ch in zip(TRAITS, code, strict=True)})
