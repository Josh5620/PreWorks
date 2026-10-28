import json

import pytest

from sandbox.domain.actions import Action
from sandbox.domain.decision import (
    DECISION_SCHEMA,
    REFLECTION_SCHEMA,
    CallKind,
    CallRequest,
    FailureReason,
    Trigger,
    TriggerKind,
    ValidatedDecision,
    ValidatedReflection,
    ValidTargets,
)
from sandbox.domain.validation import (
    LOCAL_WORDS,
    check_decision,
    check_reflection,
    garble_issues,
    language_warnings,
    normalise_target,
)
from sandbox.providers.schema import DecisionReply, ReflectionReply, check_reply

TARGETS = ValidTargets(talk_to=(3, 12), share_news=(3, 12, 20), move_to=(301, 305), avoid=(305,))
RATIONALE = "The road near my home is closed, so I want to check on my neighbour."
UTTERANCE = "Did you see the road is closed again today?"
DROP = object()  # marks a field to leave out of a reply


def request(call_kind=CallKind.DECIDE, trigger_kind=TriggerKind.ONSET, targets=TARGETS):
    trigger = Trigger(agent_id=7, kind=trigger_kind, origin_tick=10) if trigger_kind else None
    return CallRequest(
        agent_id=7,
        tick=10,
        call_kind=call_kind,
        attempt=1,
        messages=(),
        prompt_hash="hash",
        prompt_version="test",
        trigger=trigger,
        targets=targets,
    )


def reply(**fields):
    obj = {
        "action": "do_nothing",
        "target": None,
        "utterance": None,
        "upset": 0.4,
        "rationale": RATIONALE,
    }
    obj.update(fields)
    return json.dumps({k: v for k, v in obj.items() if v is not DROP})


def words(n):
    """n words of plain English that never repeat a 3-word run."""
    base = (
        "the people who live along this street have been waiting for the buses since "
        "early morning and many of them are worried about getting to work on time while "
        "the shops near the junction keep their doors open for anyone who needs a seat "
    ).split()
    return " ".join(f"{base[i % len(base)]}{i // len(base) or ''}" for i in range(n))


def check(text, **kw):
    return check_reply(request(**kw), text)


# --- One case per failure reason ---------------------------------------------------------


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "text, expected",
    [
        (None, FailureReason.PARSE_ERROR),
        ("", FailureReason.PARSE_ERROR),
        ("I would rather stay home today.", FailureReason.PARSE_ERROR),
        ('{"action": "do_nothing", "upset": 0.4', FailureReason.PARSE_ERROR),
        ("[1, 2, 3]", FailureReason.SCHEMA_VIOLATION),
        (reply(action="visit"), FailureReason.SCHEMA_VIOLATION),
        (reply(rationale=DROP), FailureReason.SCHEMA_VIOLATION),
        (reply(upset=True), FailureReason.SCHEMA_VIOLATION),
        (reply(upset="very upset"), FailureReason.SCHEMA_VIOLATION),
        (reply(action=3), FailureReason.SCHEMA_VIOLATION),
        (reply(utterance=5), FailureReason.SCHEMA_VIOLATION),
        (reply(upset=float("nan")), FailureReason.SCHEMA_VIOLATION),
        (reply(action="talk_to", target="A99", utterance=UTTERANCE), FailureReason.INVALID_TARGET),
        (reply(rationale="Too short to count."), FailureReason.EMPTY_RATIONALE),
        (reply(target="A3"), FailureReason.INCONSISTENT_FIELDS),
    ],
    ids=[
        "none", "empty", "prose", "truncated", "array", "unknown-action", "no-rationale",
        "bool-upset", "word-upset", "number-action", "number-utterance", "nan-upset",
        "unlisted-target", "short-rationale", "target-on-do-nothing",
    ],
)  # fmt: skip
def test_each_failure_reason(text, expected):
    """Each malformed reply fails with its D13 reason and no result."""
    validation = check(text)
    assert validation.failure == expected
    assert validation.result is None and not validation.ok


def test_a_clean_decision_stands_with_its_fields():
    """A clean talk_to reply validates to the listed agent id, its utterance, its upset and
    its rationale, with no warnings and a canonical parsed_json."""
    validation = check(reply(action="talk_to", target="A12", utterance=UTTERANCE, upset=0.35))
    assert validation.failure is None and validation.warnings == ()
    assert validation.result == ValidatedDecision(
        action=Action.TALK_TO,
        target=12,
        utterance=UTTERANCE,
        upset=0.35,
        rationale=RATIONALE,
        raw_upset=0.35,
    )
    text = reply(action="talk_to", target="A12", utterance=UTTERANCE, upset=0.35)
    assert validation.parsed_json == json.dumps(
        json.loads(text), sort_keys=True, separators=(",", ":")
    )


@pytest.mark.expected("upset", "warned")
@pytest.mark.parametrize(
    "raw, upset, warned",
    [(-0.3, 0.0, True), (1.7, 1.0, True), (-0.0, 0.0, False), (1.0, 1.0, False), (0.0, 0.0, False)],
)  # fmt: skip
def test_out_of_range_upset_is_clamped_and_the_decision_stands(raw, upset, warned):
    """Upset below 0 or above 1 is clamped into [0, 1], flagged out_of_range with a warning,
    and the decision stands with raw_upset keeping the model's number; -0.0 becomes 0.0."""
    validation = check(reply(upset=raw), trigger_kind=TriggerKind.NEWS)
    assert validation.ok and validation.failure is None
    assert validation.result.upset == upset and str(validation.result.upset) == str(upset)
    assert validation.result.raw_upset == raw
    assert validation.result.out_of_range is warned
    assert ("out_of_range" in validation.warnings) is warned


# --- The schema stage: fences, stripping, missing fields, coercion -----------------------


@pytest.mark.parametrize("fence", ["```json\n{}\n```", "```\n{}\n```", "  ```JSON {} ```  "])
def test_fenced_json_is_unwrapped_with_a_warning(fence):
    """A reply wrapped in a Markdown code fence parses, with the warning "fenced"."""
    validation = check(fence.replace("{}", reply()))
    assert validation.ok
    assert validation.warnings == ("fenced",)


def test_unknown_fields_are_stripped_and_logged():
    """Fields the schema does not name are dropped from the result and parsed_json and
    logged as stripped:<name>, sorted; the decision stands."""
    text = json.dumps({**json.loads(reply()), "mood": "tired", "confidence": 0.9})
    validation = check(text)
    assert validation.ok
    assert validation.warnings == ("stripped:confidence", "stripped:mood")
    assert set(json.loads(validation.parsed_json)) == set(DECISION_SCHEMA["properties"])


def test_missing_target_and_utterance_are_tolerated():
    """A do_nothing reply that leaves out target and utterance stands; each missing field
    becomes null with a missing:<field> warning."""
    validation = check(reply(target=DROP, utterance=DROP))
    assert validation.ok
    assert validation.warnings == ("missing:target", "missing:utterance")
    assert json.loads(validation.parsed_json)["target"] is None


@pytest.mark.parametrize("field", ["action", "upset", "rationale"])
def test_missing_required_fields_are_schema_violations(field):
    """Leaving out action, upset or rationale is a schema_violation."""
    assert check(reply(**{field: DROP})).failure == FailureReason.SCHEMA_VIOLATION


@pytest.mark.expected("upset")
@pytest.mark.parametrize("raw, upset", [("0.4", 0.4), (" 1 ", 1.0), ("2.5e-1", 0.25)])
def test_numeric_string_upset_is_coerced_with_a_warning(raw, upset):
    """Upset sent as a numeric string becomes that number, logged coerced:upset."""
    validation = check(reply(upset=raw))
    assert validation.ok and validation.result.upset == upset
    assert validation.warnings == ("coerced:upset",)
    assert json.loads(validation.parsed_json)["upset"] == upset


@pytest.mark.expected("ref", "target_id")
@pytest.mark.parametrize(
    "action, raw, ref, target_id",
    [("talk_to", 12, "A12", 12), ("share_news", 20, "A20", 20), ("move_to", 301, "P301", 301),
     ("avoid", 305, "P305", 305)],
)  # fmt: skip
def test_bare_integer_target_is_coerced_to_the_kind_the_action_needs(action, raw, ref, target_id):
    """A bare integer target becomes the agent or place id the action needs, logged
    coerced:target, and validates to that id."""
    utterance = UTTERANCE if action in ("talk_to", "share_news") else None
    validation = check(reply(action=action, target=raw, utterance=utterance))
    assert validation.ok and validation.result.target == target_id
    assert validation.warnings == ("coerced:target",)
    assert json.loads(validation.parsed_json)["target"] == ref


def test_integer_upset_is_a_number_not_a_coercion():
    """An integer upset (JSON number 1) is read as 1.0 with no coercion warning."""
    validation = check(reply(upset=1))
    assert validation.ok and validation.result.upset == 1.0 and validation.warnings == ()


# --- Targets ------------------------------------------------------------------------------


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("A12", "A12"), ("a12", "A12"), (" A12 ", "A12"), ("A12 (Aisha)", "A12"),
        ("agent 12", "A12"), ("Agent A12", "A12"), ("Aisha (A12)", "A12"), ("A012", "A12"),
        ("P301", "P301"), ("p301", "P301"), ("P301 (your workplace)", "P301"),
        ("place 301", "P301"), ("Place P301", "P301"), ("A12, A12", "A12"),
        ("Aisha", None), ("12", None), ("", None), ("agent", None), ("A12 and A13", None),
        ("A12 at P301", None), ("AP12", None), ("A12b", None),
    ],
)  # fmt: skip
def test_target_normalisation(raw, expected):
    """The looser forms models write normalise to one canonical id; strings that name no
    id, a bare number, or two different ids give None."""
    assert normalise_target(raw) == expected


@pytest.mark.parametrize(
    "action, target",
    [("talk_to", "P301"), ("share_news", "P305"), ("move_to", "A3"), ("avoid", "A12")],
)
def test_wrong_target_kind_is_invalid(action, target):
    """An agent id where the action needs a place, or the reverse, is invalid_target."""
    utterance = UTTERANCE if action in ("talk_to", "share_news") else None
    validation = check(reply(action=action, target=target, utterance=utterance))
    assert validation.failure == FailureReason.INVALID_TARGET
    assert "wrong_kind:target" in validation.warnings


@pytest.mark.parametrize(
    "action, target",
    [("talk_to", "A20"), ("share_news", "A99"), ("move_to", "P999"), ("avoid", "P301")],
)
def test_unlisted_target_is_invalid(action, target):
    """A well-formed id the prompt did not list for that action is invalid_target (A20 is
    listed for share_news only; P301 for move_to only)."""
    utterance = UTTERANCE if action in ("talk_to", "share_news") else None
    validation = check(reply(action=action, target=target, utterance=utterance))
    assert validation.failure == FailureReason.INVALID_TARGET
    assert "unlisted:target" in validation.warnings


def test_unrecognised_target_is_invalid():
    """A target naming no id (a name only) is invalid_target."""
    validation = check(reply(action="talk_to", target="Aisha", utterance=UTTERANCE))
    assert validation.failure == FailureReason.INVALID_TARGET
    assert "unrecognised:target" in validation.warnings


def test_named_target_form_validates_to_the_id():
    """The target "A12 (Aisha)" validates to agent 12, and "place 301" to place 301."""
    talk = check(reply(action="talk_to", target="A12 (Aisha)", utterance=UTTERANCE))
    move = check(reply(action="move_to", target="place 301"))
    assert talk.result.target == 12 and move.result.target == 301


# --- Cross-field rules -------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields, detail",
    [
        ({"target": "A3"}, "unexpected:target"),
        ({"action": "talk_to", "target": "A3"}, "required:utterance"),
        ({"action": "talk_to", "target": "A3", "utterance": "Hi there"}, "short:utterance"),
        ({"action": "share_news", "utterance": UTTERANCE}, "required:target"),
        ({"action": "move_to"}, "required:target"),
        ({"action": "avoid", "target": " "}, "required:target"),
        ({"action": "move_to", "target": "P301", "utterance": UTTERANCE}, "unexpected:utterance"),
        ({"utterance": UTTERANCE}, "unexpected:utterance"),
        ({"action": "talk_to", "target": "A3", "utterance": "none"}, "required:utterance"),
    ],
)  # fmt: skip
def test_cross_field_rules(fields, detail):
    """Each broken D8 action rule is inconsistent_fields, with a warning naming it."""
    validation = check(reply(**fields))
    assert validation.failure == FailureReason.INCONSISTENT_FIELDS
    assert detail in validation.warnings


@pytest.mark.parametrize("empty", ["", "None", "null"])
def test_empty_or_null_word_utterance_counts_as_none(empty):
    """do_nothing with an empty utterance, or one that is just "None" or "null", stands."""
    validation = check(reply(utterance=empty, target=empty))
    assert validation.ok and validation.result.utterance is None


def test_the_first_failure_wins():
    """A reply that breaks a cross-field rule and is also garbled reports
    inconsistent_fields, the earlier check."""
    validation = check(reply(target="A3", rationale=words(150)))
    assert validation.failure == FailureReason.INCONSISTENT_FIELDS


# --- Garble (hard) and language (soft) checks --------------------------------------------


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Мы не можем больше ждать, дорога закрыта уже третий день", ("non_latin",)),
        ("The road is closed 我们不能再等了 道路已经关闭三天", ("non_latin",)),
        ("I keep thinking about the road road road road being closed", ("repeated_word",)),
        ("Stop the road, stop the road now, stop the road please", ("repeated_trigram",)),
        ("no no no no no", ("repeated_word", "repeated_trigram")),
    ],
)  # fmt: skip
def test_garble_positives(text, expected):
    """Another script over 2% of the characters, a word 4 times in a row, or a 3-word run
    3 times is garbled."""
    assert garble_issues(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Jalan Ampang jam teruk lah, I'll take the LRT to work instead today",
        "Kedai mamak dekat taman tu tutup, so I'll go to the kopitiam near the masjid.",
        "Grabbed a teh tarik at the café in Petaling Jaya before the MRT — it’s “fine”…",
        RATIONALE,
        "The road is closed; the road is closed again, and I am tired of it.",
        "",
    ],
)
def test_garble_negatives(text):
    """Malay and KL wording, accented Latin letters, typographic punctuation and a phrase
    repeated twice are not garbled."""
    assert garble_issues(text) == ()


def test_one_stray_character_stays_under_the_character_share():
    """A single non-Latin character in a long sentence stays under the 2% share."""
    text = "I heard the junction near the school is closed again until the evening rush ★"
    assert garble_issues(text) == ()


@pytest.mark.parametrize(
    "fields",
    [
        {"rationale": "Я не знаю что делать с этой дорогой сегодня утром вообще"},
        {"action": "talk_to", "target": "A3", "utterance": "go go go go to the station"},
    ],
)
def test_garbled_text_fails_the_decision(fields):
    """A rationale or utterance that fails the character or repetition check is
    garbled_content."""
    assert check(reply(**fields)).failure == FailureReason.GARBLED_CONTENT


@pytest.mark.expected("warning")
@pytest.mark.parametrize(
    "fields, warning",
    [
        ({"rationale": words(101)}, "long:rationale"),
        ({"action": "talk_to", "target": "A3", "utterance": words(81)}, "long:utterance"),
    ],
    ids=["long-rationale", "long-utterance"],
)
def test_over_long_text_is_a_warning_only(fields, warning):
    """Over-long text did not clear the garble calibration bar (3 of 9 caught, 1 false
    positive), so it stands with a warning; expected: no failure, the warning listed."""
    validation = check(reply(**fields))
    assert validation.ok and validation.failure is None
    assert warning in validation.warnings


def test_language_check_is_a_warning_only():
    """A long rationale with almost no English function words stands, with a language
    warning; local words do not trigger it."""
    salad = "catch main gain mobilization locals flake negotiated alongside contain divisible "
    salad += "faces question durable repeat distressed houses tire disruption"
    validation = check(reply(rationale=salad))
    assert validation.ok and "language:rationale" in validation.warnings
    assert language_warnings(salad) == ("low_function_words",)
    malay = "Jalan Ampang jam teruk lah, I'll take the LRT to work instead today"
    assert language_warnings(malay) == ()


def test_listed_ids_and_local_words_are_left_out_of_the_language_share():
    """Agent and place ids, LOCAL_WORDS and extra vocabulary are not counted, so a text
    made mostly of them is too short to judge."""
    text = "A3 P301 A12 jalan taman kampung mamak kopitiam lrt mrt surau masjid kedai pasar"
    assert {"jalan", "lah", "lrt", "mrt", "kopitiam"} <= LOCAL_WORDS
    assert language_warnings(text) == ()
    names = "Aisha Farid Mei Ling Siva Kumar Nurul Huda Aisha Farid Mei Ling"
    vocabulary = frozenset({"aisha", "farid", "mei", "ling", "siva", "kumar", "nurul", "huda"})
    assert language_warnings(names) == ("low_function_words",)
    assert language_warnings(names, vocabulary) == ()


# --- Suspicious values -------------------------------------------------------------------


@pytest.mark.expected("warned")
@pytest.mark.parametrize(
    "trigger_kind, upset, warned",
    [
        (TriggerKind.ONSET, 0.0, True), (TriggerKind.CHANGE, 0, True),
        (TriggerKind.ONSET, -0.2, True), (TriggerKind.ONSET, 0.2, False),
        (TriggerKind.NEWS, 0.0, False), (TriggerKind.DELAY, 0.0, False), (None, 0.0, False),
    ],
)  # fmt: skip
def test_zero_upset_on_a_burden_trigger_is_a_warning(trigger_kind, upset, warned):
    """Upset exactly 0 (after clamping) on the agent's own onset or change call warns
    zero_upset_on_event; the decision stands either way."""
    validation = check(reply(upset=upset), trigger_kind=trigger_kind)
    assert validation.ok
    assert ("zero_upset_on_event" in validation.warnings) is warned


def test_check_decision_takes_trigger_kind_values():
    """check_decision accepts the trigger kind as its plain string value."""
    obj = json.loads(reply(upset=0.0))
    decision, failure, warnings = check_decision(obj, TARGETS, "onset")
    assert decision is not None and failure is None
    assert warnings == ("zero_upset_on_event",)


# --- Reflections -------------------------------------------------------------------------


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "text, expected",
    [
        ("", FailureReason.EMPTY_RATIONALE),
        ("   ", FailureReason.EMPTY_RATIONALE),
        (words(14), FailureReason.EMPTY_RATIONALE),
        (words(15), None),
        (words(80), None),
        (words(81), None),
        ("These days the road road road road keeps me up and I worry about my job",
         FailureReason.GARBLED_CONTENT),
    ],
    ids=["empty", "blank", "14-words", "15-words", "80-words", "81-words", "repeated-word"],
)  # fmt: skip
def test_reflection_length_and_garble_rules(text, expected):
    """A reflection needs at least 15 words and no garble: shorter is empty_rationale,
    garbled is garbled_content; over 80 words stands with a warning."""
    validation = check(json.dumps({"reflection": text}), call_kind=CallKind.REFLECT)
    assert validation.failure == expected
    if expected is None:
        assert validation.result == ValidatedReflection(text=text)


def test_reflection_schema_rules():
    """A reflection reply strips unknown fields and needs a string `reflection`."""
    good = json.dumps({"reflection": words(20), "mood": "calm"})
    validation = check(good, call_kind=CallKind.REFLECT)
    assert validation.ok and validation.warnings == ("stripped:mood",)
    for bad in ('{"text": "hello"}', '{"reflection": 3}'):
        result = check(bad, call_kind=CallKind.REFLECT)
        assert result.failure == FailureReason.SCHEMA_VIOLATION
    _, failure, _ = check_reflection({"reflection": words(10)})
    assert failure == FailureReason.EMPTY_RATIONALE


def test_parse_failures_have_no_parsed_json():
    """A reply that never parsed has parsed_json None; one that parsed but failed later
    keeps its canonical JSON."""
    assert check("not json").parsed_json is None
    assert check(reply(action="visit")).parsed_json is not None


# --- The Pydantic models match the strict schemas ---------------------------------------


@pytest.mark.parametrize(
    "model, schema",
    [(DecisionReply, DECISION_SCHEMA), (ReflectionReply, REFLECTION_SCHEMA)],
    ids=["decision", "reflection"],
)
def test_reply_models_match_the_strict_schemas(model, schema):
    """Each Pydantic model has the schema's fields in the schema's order, and the schema
    is strict: every property required, in order, and no additional properties."""
    assert list(model.model_fields) == list(schema["properties"]) == schema["required"]
    assert schema["additionalProperties"] is False
    assert schema["type"] == "object"


def test_decision_schema_lists_the_five_actions_with_action_first():
    """DECISION_SCHEMA's action enum is the five D8 actions, and action is the first field
    (its token comes before the rationale)."""
    assert DECISION_SCHEMA["properties"]["action"]["enum"] == [a.value for a in Action]
    assert next(iter(DECISION_SCHEMA["properties"])) == "action"
