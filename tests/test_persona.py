import random

import pytest

from sandbox.domain.persona import CODE_LENGTH, TRAITS, CodeError, Persona, decode, encode


def test_code_has_twelve_digits_in_spec_order():
    """The code is 12 digits: AGE HHD EMP ZONE YRS TEN MED OPT CHG ENG PAT TRU."""
    assert CODE_LENGTH == 12
    assert [t.key for t in TRAITS] == [
        "age", "hhd", "emp", "zone", "yrs", "ten", "med", "opt", "chg", "eng", "pat", "tru",
    ]  # fmt: skip


def test_level_counts_match_spec():
    """Each trait has the number of levels the spec gives it."""
    assert [len(t.levels) for t in TRAITS] == [6, 3, 4, 3, 6, 4, 3, 5, 5, 5, 5, 5]


def test_canonical_example_decodes():
    """The vault's canonical code 310213212211 decodes to its documented profile."""
    p = decode("310213212211")
    assert p.label("age") == "45-54"
    assert p.label("hhd") == "lives with family"
    assert p.label("emp") == "employed or self-employed"
    assert p.label("ten") == "owns outright"
    assert p.label("med") == "news outlets"
    assert (p.opt, p.pat, p.tru) == (1, 1, 1)


def test_every_valid_code_round_trips():
    """Encoding a decoded code gives back the same code, for 5,000 random valid codes."""
    rng = random.Random(0)
    for _ in range(5000):
        code = "".join(str(rng.randrange(len(t.levels))) for t in TRAITS)
        assert encode(decode(code)) == code


@pytest.mark.parametrize(
    "code",
    ["", "31021321221", "3102132122111", "31021321221x", "610213212211", "330213212211",
     "310313212211", "310213212215", 310213212211],
)  # fmt: skip
def test_invalid_codes_are_rejected(code):
    """Wrong length, a non-digit, a non-string or any digit out of range raises CodeError."""
    with pytest.raises(CodeError):
        decode(code)


def test_persona_rejects_out_of_range_field():
    """Building a Persona with a level outside its trait's range raises CodeError."""
    with pytest.raises(CodeError):
        Persona(0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0)
