import pytest

from sandbox.domain.persona import decode
from sandbox.domain.survey import (
    SurveyError,
    age_level,
    build_respondents,
    employment_level,
    household_level,
    media_level,
    scale_level,
    tenure_level,
    years_level,
    zone_of,
)
from sandbox.domain.synthetic import synthetic_respondents
from sandbox.tables import REAL_PATH, SYNTHETIC_PATH, load_respondents


def row(area="Puchong", channels="News outlets", **overrides):
    answers = {
        "B0. Which area do you live in?": area,
        "B1. What is your age group?": "25�34",
        "B2.  Which best describes your household?": "I live with family",
        "B3. Which best describes your current employment?": "Employed \\ Self-employed",
        "B4. How long have you lived in your current area?": "1�3 years",
        "B5. Do you own or rent your current home?": "I rent my home",
        "B6. How do you mainly hear about news in your neighbourhood?": channels,
        "B7. How do you feel about your neighbourhood's future?": "4",
        "B8. How do you feel when your area changes?": "3",
        "B9. How involved are you in community activities?": "2",
        "B10. When a disruption affects your daily routine, how do you react?": "1",
        "B11. How much do you trust your local council?": "5",
    }
    answers.update(overrides)
    return answers


@pytest.mark.parametrize(
    "area, zone",
    [
        ("Kuala Lumpur City Centre (Bukit Bintang)", 0),
        ("Bangsar / Bangsar South", 0),
        ("Mont Kiara / Sri Hartamas / Damansara", 0),
        ("Petaling Jaya (PJ)", 1),
        ("Subang Jaya / USJ", 1),
        ("Bukit Jalil / Sri Petaling", 1),
        ("Ampang / Ampang Jaya", 1),
        ("Puchong", 2),
        ("Cheras", 2),
        ("Shah Alam", 2),
        ("Kajang", 2),
        ("Other Klang Valley area", None),
    ],
)
@pytest.mark.expected("zone")
def test_area_maps_to_zone(area, zone):
    """Each survey B0 area falls in its zone; "Other Klang Valley" is in none."""
    assert zone_of(area) == zone


@pytest.mark.parametrize(
    "answer, level",
    [("18�24", 0), ("25�34", 1), ("35�44", 2), ("45�54", 3),
     ("55�64", 4), ("65+", 5), ("18-24", 0)],
)  # fmt: skip
@pytest.mark.expected("level")
def test_age_levels(answer, level):
    """Age bands map to 0-5, whatever dash the export used."""
    assert age_level(answer) == level


@pytest.mark.parametrize(
    "answer, level",
    [("Less than 1 year", 0), ("1�3 years", 1), ("3�5 years", 2),
     ("5�10 years", 3), ("10�20 years", 4), ("More than 20 years", 5)],
)  # fmt: skip
@pytest.mark.expected("level")
def test_years_levels(answer, level):
    """Years in the area map to 0-5."""
    assert years_level(answer) == level


@pytest.mark.parametrize(
    "answer, level",
    [
        ("Employed \\ Self-employed", 0),
        ("Unemployed \\ Student", 1),
        ("Student", 1),
        ("Government Servant", 2),
        ("Retired", 3),
    ],
)
@pytest.mark.expected("level")
def test_employment_merges_student_options(answer, level):
    """ "Unemployed \\ Student" and "Student" share level 1, as the spec merges them."""
    assert employment_level(answer) == level


@pytest.mark.parametrize(
    "answer, level",
    [("I live alone", 0), ("I live with family", 1), ("I live with others (No dependents)", 2)],
)
@pytest.mark.expected("level")
def test_household_levels(answer, level):
    """Household answers map to 0-2."""
    assert household_level(answer) == level


@pytest.mark.parametrize(
    "answer, level",
    [
        ("I rent my home", 0),
        ("I live in a family-owned home (I don't pay rent)", 1),
        ("I own my home (still paying a housing loan)", 2),
        ("I own my home outright", 3),
    ],
)
@pytest.mark.expected("level")
def test_tenure_levels(answer, level):
    """Tenure answers map to 0-3."""
    assert tenure_level(answer) == level


@pytest.mark.parametrize(
    "answer, level",
    [
        ("Word of mouth", 0),
        ("Social media", 1),
        ("News outlets", 2),
        ("Word of mouth;Social media", 1),
        ("Social media;News outlets;Word of mouth", 2),
        ("Word of mouth;Community WhatsApp group", 0),
        ("whatsapp group chat", None),
        ("Never ", None),
    ],
)
@pytest.mark.expected("level")
def test_media_is_most_formal_channel(answer, level):
    """Media level is the most formal channel ticked; free-text "Other" never raises it."""
    assert media_level(answer) == level


@pytest.mark.parametrize("answer, level", [("1", 0), ("3", 2), ("5", 4)])
@pytest.mark.expected("level")
def test_scale_answers_shift_to_zero(answer, level):
    """1-5 scale answers become levels 0-4."""
    assert scale_level(answer) == level


def test_unknown_answers_raise():
    """An answer the rules do not know raises SurveyError instead of guessing."""
    with pytest.raises(SurveyError):
        household_level("I live on a boat")
    bad_answers = [
        (scale_level, "7"),
        (age_level, "teen"),
        (years_level, "ages"),
        (employment_level, "astronaut"),
        (tenure_level, "a tent"),
    ]
    for parse, answer in bad_answers:
        with pytest.raises(SurveyError):
            parse(answer)


def test_build_skips_unplaced_and_numbers_the_rest():
    """Respondents outside every zone are dropped; the rest get ids R01 upward."""
    rows = [row(), row(area="Other Klang Valley area"), row(area="Bangsar")]
    built = build_respondents(rows)
    assert [r.respondent_id for r in built] == ["R01", "R02"]
    assert sorted(r.zone for r in built) == [0, 2]


def test_ids_do_not_follow_answer_order():
    """Ids are shuffled by seed, so R01 is not always the first person who answered."""
    rows = [row(area=area) for area in ["Puchong", "Bangsar", "Cheras", "Ampang / Ampang Jaya"] * 5]
    first_zone_by_seed = {build_respondents(rows, seed=s)[0].zone for s in range(10)}
    assert len(first_zone_by_seed) > 1
    assert build_respondents(rows, seed=3) == build_respondents(rows, seed=3)


def test_build_produces_expected_code():
    """A known set of answers produces the expected 12-digit code."""
    (r,) = build_respondents([row()])
    assert r.code == "110210232104"
    assert decode(r.code).zone == r.zone == 2


def test_other_only_media_is_imputed_reproducibly():
    """An "Other"-only media answer gets a level drawn from the others, the same every time."""
    rows = [row(), row(channels="Social media"), row(channels="whatsapp group chat")]
    first = build_respondents(rows, seed=0)
    assert first == build_respondents(rows, seed=0)
    assert decode(first[2].code).med in {1, 2}


def check_table(respondents):
    assert len(respondents) == 45
    assert len({r.respondent_id for r in respondents}) == 45
    for r in respondents:
        assert decode(r.code).zone == r.zone
    assert [sum(r.zone == z for r in respondents) for z in range(3)] == [11, 13, 21]


def test_committed_synthetic_table_is_well_formed_and_regenerates():
    """The committed synthetic table has 45 valid codes split 11 / 13 / 21, and rebuilding
    it from its seed gives the same table."""
    respondents = load_respondents(SYNTHETIC_PATH)
    check_table(respondents)
    assert respondents == synthetic_respondents()


@pytest.mark.skipif(not REAL_PATH.exists(), reason="real survey table is local only")
def test_local_real_table_is_well_formed():
    """The real survey table, where built locally, has 45 valid codes split 11 / 13 / 21."""
    check_table(load_respondents(REAL_PATH))
