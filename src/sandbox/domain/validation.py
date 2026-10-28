"""D13 content checks on a parsed model reply (decision D13; vault note `stage-3-plan` §4).

`sandbox.providers.schema.check_reply` parses the reply, strips unknown fields, coerces
types and validates them with Pydantic; it then calls `check_decision` or
`check_reflection` here with an object whose fields have the right types. These functions
decide whether the content can be used.

Hard checks fail the reply with a D13 reason; the runner's D7 loop repairs or re-queues it.
Soft checks only add a warning. Every check is plain string work on the text, so the
result is the same on every machine.

Checks on a decision, in this order; the first failure wins:

1. schema_violation: the action is not one of the five, or upset is NaN or infinite.
2. inconsistent_fields: do_nothing names a target; talk_to or share_news lacks a target or
   an utterance of at least 3 words; do_nothing, move_to or avoid carries an utterance;
   move_to or avoid lacks a target.
3. invalid_target: the target names no single agent or place, names the wrong kind for
   the action, or is not among the targets the prompt listed (D8).
4. empty_rationale: the rationale is empty or shorter than 8 words.
5. garbled_content: the rationale is over 100 words, the utterance is over 80, or either
   text fails `garble_issues` (character set, a repeated word, a repeated 3-word run).

Then, never failing: upset outside [0, 1] is clamped and flagged `out_of_range` (the
decision stands); upset exactly 0 on the agent's own onset or change call warns
`zero_upset_on_event` (D13 check 5); an English function-word share under 10% warns
(`language:<field>`). Warnings that explain a failure name the problem and the field,
for example `unlisted:target` or `garbled:utterance:repeated_trigram`.
"""

import math
import re
import string
import unicodedata
from collections import Counter
from collections.abc import Mapping
from typing import Any

from sandbox.domain.actions import ACTION_RULES, Action, TargetKind
from sandbox.domain.decision import (
    BURDEN_TRIGGERS,
    FailureReason,
    ValidatedDecision,
    ValidatedReflection,
    ValidTargets,
    agent_ref,
    parse_ref,
    place_ref,
)

# --- Limits (D13; stage-3-plan §4) ------------------------------------------------------

RATIONALE_MIN_WORDS = 8
RATIONALE_MAX_WORDS = 100
UTTERANCE_MIN_WORDS = 3
UTTERANCE_MAX_WORDS = 80
REFLECTION_MIN_WORDS = 15
REFLECTION_MAX_WORDS = 80

# Calibration (2026-10-28, scripts/calibrate_garble.py on the v8 T9 logs, 9 garbled of 360):
# the plan's bar for a hard check was at least 7 of 9 caught with about 0 false positives.
# The character and repetition checks catch 0 of 9 with 0 false positives, so they stay
# hard (they cost the live gate nothing). The length limits catch 3 of 9 with 1 false
# positive and the function-word share at 10% catches 3 of 9: neither clears the bar, so
# both are warnings only, counted per run (the plan's rule: below the bar, warn).
NON_LATIN_MAX_SHARE = 0.02  # above this share of characters, the text is garbled
REPEAT_WORD_RUN = 4  # the same word this many times in a row is garbled
REPEAT_TRIGRAM = 3  # any 3-word run occurring this many times is garbled
FUNCTION_WORD_MIN_SHARE = 0.10  # below this, a language warning (never a failure)
FUNCTION_WORD_MIN_WORDS = 12  # the language check needs at least this many counted words

# Issue codes from garble_issues and language_warnings.
NON_LATIN = "non_latin"
REPEATED_WORD = "repeated_word"
REPEATED_TRIGRAM = "repeated_trigram"
LOW_FUNCTION_WORDS = "low_function_words"

# Warning codes check_decision adds to a decision that stands.
OUT_OF_RANGE_WARNING = "out_of_range"
ZERO_UPSET_WARNING = "zero_upset_on_event"

# --- Words ------------------------------------------------------------------------------

# A word: letters or digits, with inner apostrophes ("I'm", "don’t"). Hyphens split words.
_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
# An agent or place id as the prompt writes it: "A12", "P301".
_ID_RE = re.compile(r"[ap][0-9]+", re.IGNORECASE)

# Characters that never count against the character-set check, besides Latin letters
# (accented ones included), ASCII digits and whitespace.
_ALLOWED_PUNCTUATION = frozenset(string.punctuation) | frozenset("’‘“”—–…")
_ASCII_DIGITS = frozenset("0123456789")

# Malay and Kuala Lumpur words a resident may use. They are left out of the function-word
# share so that local wording never reads as "not English". Lower case.
LOCAL_WORDS = frozenset(
    {
        # particles and interjections
        "lah", "leh", "lor", "meh", "mah", "ah", "aiyo", "aiyoh", "aiya", "aiyah", "alamak",
        "wah", "walao", "adoi", "kan", "je", "jer", "pun", "ni", "tu", "eh",
        # common Malay words
        "tak", "tidak", "nak", "dah", "sudah", "belum", "ada", "ini", "itu", "yang", "dan",
        "di", "ke", "dari", "untuk", "dengan", "saya", "aku", "kita", "kami", "awak", "dia",
        "mereka", "sana", "sini", "macam", "mana", "apa", "kenapa", "boleh", "jangan",
        "lagi", "saja", "sikit", "banyak", "teruk", "sesak", "jem", "kerja", "balik",
        "pergi", "hari", "esok", "semalam", "makan", "minum", "rumah", "pejabat", "sekolah",
        "kawan", "jiran", "abang", "kakak", "adik", "pakcik", "makcik", "encik", "puan",
        "cik", "bos", "tolong", "terima", "kasih", "selamat", "betul", "susah", "senang",
        # places and the city
        "jalan", "lorong", "lebuh", "lebuhraya", "persiaran", "simpang", "jambatan", "taman",
        "kampung", "kampong", "bandar", "pasar", "malam", "pagi", "mamak", "kopitiam",
        "kedai", "gerai", "warung", "surau", "masjid", "kuil", "tokong", "balai", "dewan",
        "padang", "bukit", "sungai", "medan", "plaza", "pusat", "stesen", "tol", "majlis",
        "dbkl", "kl", "klcc", "lrt", "mrt", "ktm", "brt", "monorail", "rapidkl", "mykad",
        "grab", "ringgit", "rm", "ampang", "cheras", "bangsar", "kepong", "setapak",
        "sentul", "pudu", "bintang", "brickfields", "petaling", "jaya", "kajang",
        # food and drink
        "nasi", "lemak", "roti", "canai", "teh", "tarik", "kopi", "mee", "goreng", "laksa",
    }
)  # fmt: skip

# English function words (closed-class: articles, pronouns, prepositions, conjunctions,
# auxiliaries, determiners and a few adverbs). Lower case, straight apostrophes.
FUNCTION_WORDS = frozenset(
    {
        "a", "an", "the",
        "i", "me", "my", "mine", "myself", "you", "your", "yours", "yourself", "he", "him",
        "his", "himself", "she", "her", "hers", "herself", "it", "its", "itself", "we", "us",
        "our", "ours", "ourselves", "they", "them", "their", "theirs", "themselves",
        "this", "that", "these", "those", "who", "whom", "whose", "which", "what",
        "someone", "somebody", "something", "anyone", "anybody", "anything", "everyone",
        "everybody", "everything", "nobody", "nothing", "one",
        "about", "above", "across", "after", "against", "along", "among", "around", "at",
        "before", "behind", "below", "beneath", "beside", "between", "beyond", "by", "down",
        "during", "except", "for", "from", "in", "inside", "into", "near", "of", "off", "on",
        "onto", "out", "outside", "over", "past", "since", "through", "throughout", "till",
        "to", "toward", "towards", "under", "until", "up", "upon", "with", "within",
        "without",
        "and", "but", "or", "nor", "so", "yet", "if", "because", "although", "though",
        "while", "whereas", "unless", "than", "as", "whether", "once",
        "am", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
        "having", "do", "does", "did", "doing", "will", "would", "shall", "should", "can",
        "could", "may", "might", "must",
        "i'm", "i've", "i'll", "i'd", "you're", "you've", "you'll", "you'd", "he's", "he'll",
        "he'd", "she's", "she'll", "she'd", "it's", "it'll", "we're", "we've", "we'll",
        "we'd", "they're", "they've", "they'll", "they'd", "that's", "there's", "here's",
        "what's", "who's", "let's", "isn't", "aren't", "wasn't", "weren't", "don't",
        "doesn't", "didn't", "haven't", "hasn't", "hadn't", "won't", "wouldn't", "can't",
        "couldn't", "shouldn't", "mustn't", "ain't",
        "all", "any", "both", "each", "either", "every", "few", "many", "more", "most",
        "much", "neither", "no", "none", "not", "some", "such", "other", "another", "own",
        "same", "here", "there", "then", "now", "when", "where", "why", "how", "just",
        "also", "too", "very", "only", "again", "ever", "never", "still", "even",
    }
)  # fmt: skip


def words(text: str) -> list[str]:
    """The words of a text, as written. "I'm" is one word; "six-month" is two."""
    return _WORD_RE.findall(text)


def word_count(text: str) -> int:
    return len(words(text))


# --- Targets ----------------------------------------------------------------------------

# "A12", "a12", "P301": a prefix letter and digits, standing alone.
_REF_RE = re.compile(r"(?<![^\W_])([ap])([0-9]+)(?![^\W_])", re.IGNORECASE)
# "agent 12", "Agent A12", "place #301", "place P301": a kind word, then an id.
_WORD_REF_RE = re.compile(
    r"(?<![^\W_])(agent|place)\s*#?\s*([ap])?([0-9]+)(?![^\W_])", re.IGNORECASE
)


def normalise_target(raw: str) -> str | None:
    """The one agent or place id a target string names, as "A12" or "P301".

    Accepts the forms models write: "A12", "a12", " A12 ", "A12 (Aisha)", "agent 12",
    "Agent A12", "P301", "P301 (your workplace)", "place 301". None when the string names
    no id, or more than one distinct id. A bare number ("12") names no kind, so None.
    """
    refs: set[str] = set()
    for letter, digits in _REF_RE.findall(raw):
        refs.add(_ref(letter, digits))
    for word, letter, digits in _WORD_REF_RE.findall(raw):
        refs.add(_ref(letter or word[0], digits))
    if len(refs) != 1:
        return None
    return refs.pop()


def _ref(letter: str, digits: str) -> str:
    number = int(digits)
    return agent_ref(number) if letter.upper() == "A" else place_ref(number)


# --- Garble (hard) and language (soft) checks -------------------------------------------


def _is_allowed_char(ch: str) -> bool:
    if ch.isspace() or ch in _ALLOWED_PUNCTUATION or ch in _ASCII_DIGITS:
        return True
    return ch.isalpha() and unicodedata.name(ch, "").startswith("LATIN ")


def non_latin_share(text: str) -> float:
    """Share of the characters (after NFC) that are not Latin letters, ASCII digits, ASCII
    or common typographic punctuation, or whitespace. 0.0 for an empty text."""
    normal = unicodedata.normalize("NFC", text)
    if not normal:
        return 0.0
    return sum(1 for ch in normal if not _is_allowed_char(ch)) / len(normal)


def longest_word_run(text: str) -> int:
    """The most times one word appears in a row, ignoring case and punctuation."""
    tokens = [w.lower() for w in words(text)]
    best = run = 0
    previous = None
    for token in tokens:
        run = run + 1 if token == previous else 1
        best = max(best, run)
        previous = token
    return best


def most_repeated_trigram(text: str) -> int:
    """How often the most frequent 3-word run occurs, ignoring case and punctuation."""
    tokens = [w.lower() for w in words(text)]
    counts = Counter(zip(tokens, tokens[1:], tokens[2:], strict=False))
    return max(counts.values(), default=0)


def garble_issues(text: str) -> tuple[str, ...]:
    """The hard content checks (D13 check 2). Empty when the text is clean.

    `non_latin`: over 2% of the characters are outside Latin letters, digits, ASCII and
    typographic punctuation and whitespace. `repeated_word`: a word 4 or more times in a
    row. `repeated_trigram`: a 3-word run occurring 3 or more times.
    """
    issues = []
    if non_latin_share(text) > NON_LATIN_MAX_SHARE:
        issues.append(NON_LATIN)
    if longest_word_run(text) >= REPEAT_WORD_RUN:
        issues.append(REPEATED_WORD)
    if most_repeated_trigram(text) >= REPEAT_TRIGRAM:
        issues.append(REPEATED_TRIGRAM)
    return tuple(issues)


def function_word_share(
    text: str, extra_vocabulary: frozenset[str] = frozenset()
) -> tuple[float, int]:
    """(share of English function words, words counted).

    Words in LOCAL_WORDS or `extra_vocabulary` (compared in lower case) and agent or place
    ids are not counted. The share is 0.0 when no word is counted.
    """
    extra = {w.lower() for w in extra_vocabulary}
    counted = 0
    function = 0
    for word in words(text):
        token = word.lower().replace("’", "'")
        if token in LOCAL_WORDS or token in extra or _ID_RE.fullmatch(token):
            continue
        counted += 1
        if token in FUNCTION_WORDS:
            function += 1
    return (function / counted if counted else 0.0), counted


def language_warnings(text: str, extra_vocabulary: frozenset[str] = frozenset()) -> tuple[str, ...]:
    """The soft language check: `low_function_words` when at least 12 words are counted
    and under 10% of them are English function words. A warning only, never a failure."""
    share, counted = function_word_share(text, extra_vocabulary)
    if counted >= FUNCTION_WORD_MIN_WORDS and share < FUNCTION_WORD_MIN_SHARE:
        return (LOW_FUNCTION_WORDS,)
    return ()


# --- Decisions --------------------------------------------------------------------------

# Strings models write for "nothing"; a target or utterance equal to one counts as absent.
NULL_TEXTS = frozenset({"none", "null", "nil", "n/a"})

CheckResult = tuple[ValidatedDecision | None, FailureReason | None, tuple[str, ...]]


def _text_field(obj: Mapping[str, Any], name: str, warnings: list[str]) -> str | None:
    """The field's text, stripped; None when it is null, blank or a null word."""
    value = obj.get(name)
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.lower() in NULL_TEXTS:
        warnings.append(f"null_text:{name}")
        return None
    return text


def _listed_refs(targets: ValidTargets) -> frozenset[str]:
    agents = {agent_ref(i) for i in targets.talk_to + targets.share_news}
    places = {place_ref(i) for i in targets.move_to + targets.avoid}
    return frozenset(agents | places)


def check_decision(
    obj: Mapping[str, Any], targets: ValidTargets, trigger_kind: str | None = None
) -> CheckResult:
    """Check a decision object that already has the five fields with the right types.

    Returns (decision, None, warnings) when it stands and (None, reason, warnings) when
    it fails; the order of the checks is in the module docstring. `targets` are the ids
    the prompt listed; `trigger_kind` is the served trigger's kind (a TriggerKind value).
    """
    warnings: list[str] = []

    def fail(reason: FailureReason, *details: str) -> CheckResult:
        return None, reason, (*warnings, *details)

    # 1. Schema: the action enum and a finite number.
    try:
        action = Action(obj["action"])
    except ValueError:
        return fail(FailureReason.SCHEMA_VIOLATION, "unknown:action")
    raw = obj["upset"]
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return fail(FailureReason.SCHEMA_VIOLATION, "not_number:upset")
    raw_upset = float(raw)
    if not math.isfinite(raw_upset):
        return fail(FailureReason.SCHEMA_VIOLATION, "not_finite:upset")

    # 2. Cross-field rules (D8 action rules).
    rule = ACTION_RULES[action]
    target_text = _text_field(obj, "target", warnings)
    utterance = _text_field(obj, "utterance", warnings)
    if rule.target == TargetKind.NONE and target_text is not None:
        return fail(FailureReason.INCONSISTENT_FIELDS, "unexpected:target")
    if rule.target != TargetKind.NONE and target_text is None:
        return fail(FailureReason.INCONSISTENT_FIELDS, "required:target")
    if rule.needs_utterance:
        if utterance is None:
            return fail(FailureReason.INCONSISTENT_FIELDS, "required:utterance")
        if word_count(utterance) < UTTERANCE_MIN_WORDS:
            return fail(FailureReason.INCONSISTENT_FIELDS, "short:utterance")
    elif utterance is not None:
        return fail(FailureReason.INCONSISTENT_FIELDS, "unexpected:utterance")

    # 3. Target: one id, of the right kind, among those listed.
    target_id = None
    if target_text is not None:
        ref = normalise_target(target_text)
        parsed = parse_ref(ref) if ref is not None else None
        if parsed is None:
            return fail(FailureReason.INVALID_TARGET, "unrecognised:target")
        kind, target_id = parsed
        if kind != rule.target.value:
            return fail(FailureReason.INVALID_TARGET, "wrong_kind:target")
        if target_id not in targets.for_action(action):
            return fail(FailureReason.INVALID_TARGET, "unlisted:target")

    # 4. Rationale present and long enough.
    rationale = str(obj["rationale"]).strip()
    if not rationale:
        return fail(FailureReason.EMPTY_RATIONALE, "empty:rationale")
    if word_count(rationale) < RATIONALE_MIN_WORDS:
        return fail(FailureReason.EMPTY_RATIONALE, "short:rationale")

    # 5. Garbled content: the character and repetition checks fail a reply; over-long text
    # is a warning only (it did not clear the calibration bar, see the constants above).
    garbled = [f"garbled:rationale:{issue}" for issue in garble_issues(rationale)]
    if utterance is not None:
        garbled += [f"garbled:utterance:{issue}" for issue in garble_issues(utterance)]
    if garbled:
        return fail(FailureReason.GARBLED_CONTENT, *garbled)
    if word_count(rationale) > RATIONALE_MAX_WORDS:
        warnings.append("long:rationale")
    if utterance is not None and word_count(utterance) > UTTERANCE_MAX_WORDS:
        warnings.append("long:utterance")

    # The decision stands. Clamp upset into [0, 1] (D13: out_of_range is a flag).
    out_of_range = raw_upset < 0.0 or raw_upset > 1.0
    if out_of_range:
        upset = 0.0 if raw_upset < 0.0 else 1.0
        warnings.append(OUT_OF_RANGE_WARNING)
    else:
        upset = raw_upset + 0.0  # turns -0.0 into 0.0; every other value is unchanged
    if upset == 0.0 and trigger_kind in BURDEN_TRIGGERS:
        warnings.append(ZERO_UPSET_WARNING)
    vocabulary = _listed_refs(targets)
    for name, text in (("rationale", rationale), ("utterance", utterance)):
        if text is not None and language_warnings(text, vocabulary):
            warnings.append(f"language:{name}")

    decision = ValidatedDecision(
        action=action,
        target=target_id,
        utterance=utterance,
        upset=upset,
        rationale=rationale,
        raw_upset=raw_upset,
        out_of_range=out_of_range,
    )
    return decision, None, tuple(warnings)


# --- Reflections ------------------------------------------------------------------------

ReflectionResult = tuple[ValidatedReflection | None, FailureReason | None, tuple[str, ...]]


def check_reflection(obj: Mapping[str, Any]) -> ReflectionResult:
    """Check a reflection object {"reflection": str}: 15 to 80 words, not garbled.

    Empty or under 15 words is empty_rationale; a garble issue is garbled_content; over 80
    words and a low function-word share are warnings.
    """
    text = str(obj["reflection"]).strip()
    if not text:
        return None, FailureReason.EMPTY_RATIONALE, ("empty:reflection",)
    count = word_count(text)
    if count < REFLECTION_MIN_WORDS:
        return None, FailureReason.EMPTY_RATIONALE, ("short:reflection",)
    garbled = [f"garbled:reflection:{issue}" for issue in garble_issues(text)]
    if garbled:
        return None, FailureReason.GARBLED_CONTENT, tuple(garbled)
    warnings = ["long:reflection"] if count > REFLECTION_MAX_WORDS else []
    if language_warnings(text):
        warnings.append("language:reflection")
    return ValidatedReflection(text=text), None, tuple(warnings)
