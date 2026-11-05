import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from sandbox.core import prompt
from sandbox.core.prompt import (
    DECISION_BUDGET_TOKENS,
    MEMORY_BUDGET_TOKENS,
    PLACE_NAME,
    PROMPT_VERSION,
    REFLECTION_BUDGET_TOKENS,
    REFLECTION_MEMORY_BUDGET_TOKENS,
    REPAIR_LINES,
    UPSET_SCALE,
    check_block,
    decision_messages,
    estimate_tokens,
    fit_memories,
    fit_reflection_memories,
    memory_line,
    messages_tokens,
    prompt_hash,
    reflection_messages,
    repair_messages,
    schema_tokens,
)
from sandbox.domain import burden
from sandbox.domain.actions import Action
from sandbox.domain.decision import (
    DECISION_SCHEMA,
    REFLECTION_SCHEMA,
    DisruptionView,
    FailureReason,
    MemoryView,
    Message,
    Neighbour,
    PlaceOption,
    PromptContext,
    ReflectionContext,
    SituationView,
    Trigger,
    TriggerKind,
    ValidTargets,
)
from sandbox.domain.persona import TRAIT_BY_KEY, TRAITS, Persona, decode, encode
from sandbox.domain.persona_text import CUE_TRAITS, CUES, persona_cues, persona_profile
from sandbox.domain.rng import stream

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = Path(__file__).resolve().parent / "snapshots" / "prompt"
UPDATE = os.environ.get("UPDATE_SNAPSHOTS") == "1"
FORBIDDEN = ("burden", "millbrook", "voice", "calm", "reactive", "clamp", "band", "sentiment")

K = TriggerKind


def situation(tick, phase, place_id, place_role, routine=None, disruption=None, lost=0):
    routine_id, routine_role = routine if routine else (None, None)
    return SituationView(
        tick=tick,
        day=tick // 4 + 1,
        phase=phase,
        place_id=place_id,
        place_role=place_role,
        routine_place_id=routine_id,
        routine_role=routine_role,
        disruption=disruption,
        lost_steps_last_tick=lost,
    )


def context(agent_id, code, sit, trigger, **parts):
    return PromptContext(
        agent_id=agent_id,
        persona_code=code,
        situation=sit,
        trigger=trigger,
        recent=parts.get("recent", ()),
        memories=parts.get("memories", ()),
        neighbours=parts.get("neighbours", ()),
        contacts=parts.get("contacts", ()),
        places=parts.get("places", ()),
        targets=parts.get("targets", ValidTargets()),
    )


# The snapshot cases use the engine's own line shapes: memory and perception contents carry
# a "Day N, phase:" stamp, and a trigger's detail is the full line the listener perceived.

ONSET_LINE = (
    "Day 3, midday: a severe roadblock began on your street, 2 streets from your home or work."
)
ONSET = context(
    7,
    "310213212211",
    situation(
        9,
        "midday",
        40,
        "work",
        routine=(55, "shop"),
        disruption=DisruptionView(1, "roadblock", band=0, tiles=2, severity=0.8, ticks_left=10),
    ),
    Trigger(7, K.ONSET, origin_tick=9, disruption_id=1, detail=ONSET_LINE),
    recent=(
        MemoryView(
            -1, 8, "observation", "Day 3, morning: you walked to work; the roads were clear."
        ),
        MemoryView(-1, 9, "observation", "A3 is at the next block, near the hawker centre."),
        MemoryView(-1, 9, "event", ONSET_LINE),
    ),
    memories=(
        MemoryView(
            12,
            4,
            "conversation",
            'Day 2, morning: A3 said to you: "The council never asks before closing roads."',
        ),
        MemoryView(20, 7, "reflection", "The last two days were quiet and I got everything done."),
    ),
    neighbours=(Neighbour(3, 2, 0.65), Neighbour(9, 4, None)),
    contacts=(Neighbour(12, 20, 0.5),),
    places=(
        PlaceOption(12, "home", 14),
        PlaceOption(40, "work", 0),
        PlaceOption(55, "shop", 6),
        PlaceOption(61, "park", -1),
    ),
    targets=ValidTargets(talk_to=(3, 9), share_news=(3, 9, 12), move_to=(12, 55), avoid=(55, 61)),
)

CHANGE_LINE = (
    "Day 5, morning: the disruption that matters most to you is now a moderate construction "
    "site closing your shop (P33) a few streets away, 7 streets from your home or work."
)
CHANGE = context(
    4,
    "513253043432",
    situation(
        16,
        "morning",
        8,
        "home",
        routine=(70, "civic"),
        disruption=DisruptionView(
            3, "construction", band=1, tiles=7, severity=0.55, ticks_left=13, site_role="shop"
        ),
    ),
    Trigger(4, K.CHANGE, origin_tick=16, disruption_id=3, detail=CHANGE_LINE),
    recent=(
        MemoryView(
            -1,
            15,
            "event",
            "Day 4, night: the roadblock on your street, 2 streets from your home or work has "
            "been cleared.",
        ),
        MemoryView(-1, 16, "event", CHANGE_LINE),
    ),
    memories=(
        MemoryView(
            41,
            9,
            "event",
            "Day 3, midday: a severe roadblock began on your street, 2 streets from your home "
            "or work.",
        ),
    ),
    neighbours=(Neighbour(6, 3, 0.55),),
    contacts=(Neighbour(6, 3, 0.55), Neighbour(19, 25, 0.62)),
    places=(
        PlaceOption(8, "home", 0),
        PlaceOption(70, "civic", 9),
        PlaceOption(33, "shop", 7),
    ),
    targets=ValidTargets(talk_to=(6,), share_news=(6, 19), move_to=(70,), avoid=(33, 70)),
)

# In the engine an "ended" trigger fires when nothing leads any more, so the situation has
# no disruption view and the trigger's detail line says what was cleared.
ENDED_LINE = (
    "Day 6, evening: the road closure elsewhere in your area, 15 streets from your home or "
    "work has been cleared."
)
ENDED = context(
    11,
    "021052104040",
    situation(22, "evening", 33, "shop", routine=(5, "home")),
    Trigger(11, K.ENDED, origin_tick=22, disruption_id=2, detail=ENDED_LINE),
    recent=(MemoryView(-1, 22, "event", ENDED_LINE),),
    memories=(
        MemoryView(
            60,
            13,
            "event",
            "Day 4, midday: a minor road closure began elsewhere in your area, 15 streets "
            "from your home or work.",
        ),
    ),
    neighbours=(Neighbour(14, 1, None), Neighbour(30, 5, 0.5)),
    places=(PlaceOption(5, "home", 11), PlaceOption(33, "shop", 0)),
    targets=ValidTargets(talk_to=(14, 30), share_news=(14, 30), move_to=(5,), avoid=(33,)),
)

NEWS_LINE = (
    "Day 6, night: A5 shared news: a moderate road closure, 9 streets from your home or work. "
    'They said: "The whole of Jalan Ipoh is shut until the weekend, take the back lane past '
    'the market."'
)
NEWS = context(
    21,
    "220111131323",
    situation(
        24,
        "morning",
        17,
        "home",
        routine=(44, "work"),
        disruption=DisruptionView(2, "road_closure", band=1, tiles=9, severity=0.65, ticks_left=6),
    ),
    Trigger(21, K.NEWS, origin_tick=23, disruption_id=2, source_agent=5, detail=NEWS_LINE),
    recent=(MemoryView(-1, 23, "news", NEWS_LINE),),
    contacts=(Neighbour(5, 12, 0.53),),
    places=(PlaceOption(17, "home", 0), PlaceOption(44, "work", 18)),
    targets=ValidTargets(share_news=(5,), move_to=(44,), avoid=(44,)),
)

CONVERSATION = context(
    2,
    "100240220104",
    situation(25, "midday", 90, "shop", routine=(3, "home")),
    Trigger(
        2,
        K.CONVERSATION,
        origin_tick=24,
        source_agent=21,
        detail='Day 7, morning: A21 said to you: "Did you hear?\nThe works by the school are '
        'now two weeks late."',
    ),
    neighbours=(Neighbour(21, 0, 0.55),),
    places=(PlaceOption(3, "home", 4), PlaceOption(90, "shop", 0)),
    targets=ValidTargets(talk_to=(21,), share_news=(21,), move_to=(3,), avoid=(90,)),
)

DELAY_LINE = "Day 8, midday: your trip lost 6 steps in traffic."
DELAY = context(
    15,
    "412121232224",
    situation(30, "evening", 26, "home", lost=6),
    Trigger(15, K.DELAY, origin_tick=30, detail=DELAY_LINE),
    recent=(MemoryView(-1, 30, "observation", DELAY_LINE),),
    places=(PlaceOption(26, "home", 0), PlaceOption(48, "work", 21)),
    targets=ValidTargets(move_to=(48,), avoid=(48,)),
)

ROUTINE = context(
    30,
    "513253043432",
    situation(35, "night", 64, "home"),
    Trigger(30, K.ROUTINE, origin_tick=35),
    places=(PlaceOption(64, "home", 0), PlaceOption(71, "shop", 3)),
    targets=ValidTargets(move_to=(71,), avoid=(71,)),
)

REFLECTION = ReflectionContext(
    agent_id=7,
    persona_code="310213212211",
    tick=31,
    day=8,
    memories=(
        MemoryView(90, 24, "event", ONSET_LINE.replace("Day 3, midday", "Day 7, morning")),
        MemoryView(91, 25, "conversation", 'Day 7, midday: A3 said to you: "I was late twice."'),
        MemoryView(92, 26, "observation", "Day 7, evening: your trip lost 5 steps in traffic."),
        MemoryView(93, 30, "event", "Day 8, evening: the roadblock on your street was cleared."),
    ),
)

DECISIONS = {
    "onset": ONSET,
    "change": CHANGE,
    "ended": ENDED,
    "news": NEWS,
    "conversation": CONVERSATION,
    "delay": DELAY,
    "routine": ROUTINE,
}

BAD_REPLY = '{"action": "talk_to", "target": "Mei Ling", "utterance": "Hi", "upset": 0.4}'


def all_cases():
    cases = {name: decision_messages(ctx) for name, ctx in DECISIONS.items()}
    cases["reflection"] = reflection_messages(REFLECTION)
    cases["repair"] = repair_messages(cases["onset"], FailureReason.INVALID_TARGET, BAD_REPLY)
    return cases


def render(messages):
    return "\n".join(f"=== {m.role} ===\n{m.content}" for m in messages) + "\n"


def user_text(ctx):
    return decision_messages(ctx)[1].content


@pytest.mark.parametrize("name", sorted(all_cases()))
def test_prompt_matches_snapshot(name):
    """The rendered messages for each case equal tests/snapshots/prompt/<case>.txt exactly.
    Run with UPDATE_SNAPSHOTS=1 to rewrite them after a deliberate wording change (and bump
    PROMPT_VERSION)."""
    text = render(all_cases()[name])
    path = SNAPSHOTS / f"{name}.txt"
    if UPDATE:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot {path.name}; run with UPDATE_SNAPSHOTS=1"
    assert text == path.read_text(encoding="utf-8")


def test_prompt_version_is_set():
    """The prompt version stamped on every request; expected: "s3-2", the version without
    zone names."""
    assert PROMPT_VERSION == "s3-2"


@pytest.mark.parametrize("name", sorted(all_cases()))
def test_prompt_never_names_burden_or_bands(name):
    """No message contains burden, Millbrook, VOICE, calm, reactive, clamp, band or
    sentiment, in any case."""
    for message in all_cases()[name]:
        lowered = message.content.lower()
        for word in FORBIDDEN:
            assert word not in lowered, f"{name}/{message.role} contains {word!r}"


@pytest.mark.parametrize("name", sorted(all_cases()))
def test_only_numbers_with_a_decimal_point_are_the_upset_anchors(name):
    """Apart from the one neutral upset scale, no system or user message shows a decimal
    number: no severity, trust, burden or distance-scaled value."""
    for message in all_cases()[name]:
        if message.role == "assistant":
            continue  # a repair echoes the model's own bad reply
        text = message.content.replace(UPSET_SCALE, "")
        assert not re.search(r"\d\.\d", text), f"{name}/{message.role}"


def test_the_place_stays_unnamed():
    """Every system message names the place only as "a Kuala Lumpur neighbourhood" (U5)."""
    for name, messages in all_cases().items():
        assert PLACE_NAME in messages[0].content, name


def test_system_message_is_static_per_agent():
    """Two different ticks for the same persona give the same system message (so it can
    be cached) and different user messages."""
    other = context(
        7, ONSET.persona_code, situation(13, "midday", 40, "work"), Trigger(7, K.ROUTINE, 13)
    )
    assert decision_messages(other)[0] == decision_messages(ONSET)[0]
    assert decision_messages(other)[1] != decision_messages(ONSET)[1]


def test_same_context_gives_same_text_and_hash():
    """Building the same context twice, once from equal but separate objects, gives the
    same messages and the same hash."""
    rebuilt = PromptContext(**{f: getattr(ONSET, f) for f in ONSET.__dataclass_fields__})
    first, second = decision_messages(ONSET), decision_messages(rebuilt)
    assert first == second
    assert prompt_hash(first) == prompt_hash(second)


def test_prompt_hash_is_sha256_of_canonical_json():
    """prompt_hash is the sha256 hex of the compact JSON [[role, content], ...]."""
    messages = (Message("system", "a"), Message("user", 'b "c"\nd'))
    canonical = json.dumps([["system", "a"], ["user", 'b "c"\nd']], separators=(",", ":"))
    assert prompt_hash(messages) == hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert prompt_hash(messages) != prompt_hash(messages[:1])


# --- No burden in the prompt (council requirement) ----------------------------------------


def test_hashes_unchanged_when_burden_constants_change(monkeypatch):
    """Changing the clamp and decay constants (CALM_ONSET_MAX, REACTIVE_ONSET_MIN,
    ONSET_CAP, DECAY) leaves every snapshot case's prompt hash unchanged. This guards the
    builder only: the contexts here are fixed, so the end-to-end check (engine-built
    contexts) belongs with the decision-loop tests."""
    before = {name: prompt_hash(m) for name, m in all_cases().items()}
    monkeypatch.setattr(burden, "CALM_ONSET_MAX", 0.1)
    monkeypatch.setattr(burden, "REACTIVE_ONSET_MIN", 0.8)
    monkeypatch.setattr(burden, "ONSET_CAP", 0.5)
    monkeypatch.setattr(burden, "DECAY", (0.9, 0.5, 0.2))
    after = {name: prompt_hash(m) for name, m in all_cases().items()}
    assert after == before


def test_importing_the_prompt_builder_never_loads_burden():
    """In a fresh interpreter, importing sandbox.core.prompt (and the persona text) loads
    no sandbox.domain.burden, so no burden value can reach a prompt through an import."""
    code = (
        "import sys, sandbox.core.prompt, sandbox.domain.persona_text; "
        "sys.exit(1 if 'sandbox.domain.burden' in sys.modules else 0)"
    )
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    assert subprocess.run([sys.executable, "-c", code], env=env, check=False).returncode == 0


def _module_path(module):
    base = ROOT / "src" / Path(*module.split("."))
    return base.with_suffix(".py") if base.with_suffix(".py").exists() else base / "__init__.py"


def _sandbox_imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name} uses a relative import"
            names = [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
        else:
            continue
        for name in names:
            if name.startswith("sandbox"):
                parts = name.split(".")
                for i in range(1, len(parts) + 1):  # the packages on the way load too
                    prefix = ".".join(parts[:i])
                    if _module_path(prefix).exists():
                        yield prefix


@pytest.mark.parametrize("module", ["sandbox.core.prompt", "sandbox.domain.persona_text"])
def test_prompt_modules_never_reach_burden(module):
    """Neither the prompt builder nor the persona text imports sandbox.domain.burden,
    directly or through any sandbox module or package it imports."""
    seen, todo = set(), [module]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        todo.extend(_sandbox_imports(_module_path(name)))
    assert "sandbox.domain.burden" not in seen


# --- The CHECK block ----------------------------------------------------------------------


def test_check_block_lists_exactly_the_valid_targets():
    """For 50 random target sets, each CHECK BEFORE ANSWERING line lists exactly that
    action's valid IDs, sorted, or says nobody / no place is available."""
    rng = stream(7, "test:check-block")
    for _ in range(50):
        targets = ValidTargets(
            **{
                a.value: tuple(sorted(rng.sample(range(1, 400), rng.randint(0, 9))))
                for a in Action
                if a != Action.DO_NOTHING
            }
        )
        lines = check_block(targets).splitlines()
        assert lines[0] == "CHECK BEFORE ANSWERING:"
        listed = dict(line[2:].split(": ", 1) for line in lines[1:6])
        assert listed["do_nothing"] == "no target (null)"
        for action, prefix, empty in (
            ("talk_to", "A", "nobody available"),
            ("share_news", "A", "nobody available"),
            ("move_to", "P", "no place available"),
            ("avoid", "P", "no place available"),
        ):
            ids = getattr(targets, action)
            assert listed[action] == (", ".join(f"{prefix}{i}" for i in ids) if ids else empty)


def test_check_block_in_every_decision_prompt_matches_its_targets():
    """Each snapshot decision prompt ends with the CHECK block for its own ValidTargets."""
    for name, ctx in DECISIONS.items():
        assert user_text(ctx).endswith(check_block(ctx.targets)), name


def test_trigger_must_belong_to_the_agent():
    """A context whose trigger is for another agent raises ValueError."""
    bad = context(8, ONSET.persona_code, ONSET.situation, ONSET.trigger)
    with pytest.raises(ValueError):
        decision_messages(bad)


# --- What the user message says -----------------------------------------------------------


def test_day_comes_from_the_tick_not_the_day_field():
    """The day shown is tick // 4 + 1 (day 3 at tick 9) whatever the context's day field
    holds, so 0- and 1-based callers render the same prompt."""
    shifted = replace(ONSET, situation=replace(ONSET.situation, day=99))
    assert user_text(shifted) == user_text(ONSET)
    assert user_text(ONSET).startswith("It is day 3, at midday.")
    shifted_reflection = replace(REFLECTION, day=0)
    assert reflection_messages(shifted_reflection) == reflection_messages(REFLECTION)


@pytest.mark.expected("line")
@pytest.mark.parametrize(
    "kind, tick, content, line",
    [
        ("event", 9, "a roadblock began.", "- Day 3, midday: a roadblock began."),
        ("event", 9, "Day 3, morning: a roadblock began.", "- Day 3, morning: a roadblock began."),
        ("reflection", 7, "It was quiet.", "- Day 2, night: you reflected: It was quiet."),
        (
            "reflection",
            7,
            "Day 2, night: It was quiet.",
            "- Day 2, night: you reflected: It was quiet.",
        ),
        ("news", 4, "two\nlines   here", "- Day 2, morning: two lines here"),
    ],
)
def test_memory_lines_carry_one_time_stamp(kind, tick, content, line):
    """A memory keeps the engine's own stamp if it has one, else is stamped from its tick;
    a stamp is never doubled, and whitespace is collapsed."""
    assert memory_line(MemoryView(1, tick, kind, content)) == line


@pytest.mark.parametrize("ctx", [NEWS, CONVERSATION, DELAY, ENDED], ids=lambda c: c.trigger.kind)
def test_detail_lines_are_shown_as_written_and_not_repeated(ctx):
    """News, conversation, delay and an ended trigger with no view show the engine's
    detail line once, as written (whitespace collapsed), right after "What just happened"."""
    text = user_text(ctx)
    detail = " ".join(ctx.trigger.detail.split())
    assert f"What just happened: {detail}" in text
    assert text.count(detail) == 1


def test_a_requeued_delay_shows_its_own_steps():
    """A re-queued delay shows the steps in its detail line, not this tick's lost steps."""
    requeued = replace(
        DELAY,
        trigger=replace(DELAY.trigger, attempt=3),
        situation=replace(DELAY.situation, lost_steps_last_tick=0),
    )
    assert "your trip lost 6 steps in traffic" in user_text(requeued)
    assert "0 steps" not in user_text(requeued)


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "kind, source, lost, expected",
    [
        (K.NEWS, 5, 0, "A5 passed on some news to you."),
        (K.CONVERSATION, None, 0, "Someone spoke to you."),
        (K.DELAY, None, 1, "Your last trip lost 1 step in traffic."),
        (K.ENDED, None, 0, "A disruption that affected you has been cleared."),
        (K.ONSET, None, 0, "A new disruption has started near you."),
        (K.ROUTINE, None, 0, "Nothing in particular has happened."),
    ],
)
def test_fallback_lines_when_there_is_no_detail(kind, source, lost, expected):
    """With an empty detail and no matching view, each trigger kind has a plain line."""
    ctx = replace(
        ROUTINE,
        trigger=Trigger(30, kind, 35, source_agent=source),
        situation=replace(ROUTINE.situation, lost_steps_last_tick=lost),
    )
    assert f"What just happened: {expected}" in user_text(ctx)


def test_ended_with_its_own_view_is_told_from_the_view():
    """An ended trigger whose disruption is the situation's view says that disruption has
    been cleared, by kind and distance band, with no "Still going on" line."""
    view = DisruptionView(2, "road_closure", band=2, tiles=15, severity=0.3, ticks_left=0)
    ctx = replace(ENDED, situation=replace(ENDED.situation, disruption=view))
    text = user_text(ctx)
    assert "What just happened: The road closure elsewhere in your area has been cleared." in text
    assert "Still going on" not in text


def test_an_event_about_another_disruption_uses_its_detail():
    """An onset whose disruption is not the one in view shows its detail line, and the
    disruption in view is described as still going on."""
    ctx = replace(ONSET, trigger=replace(ONSET.trigger, disruption_id=9))
    text = user_text(ctx)
    assert f"What just happened: {ONSET_LINE}" in text
    assert "Still going on: a roadblock on your street" in text


def test_onset_states_distance_severity_duration_and_closure():
    """An onset told from the view gives the band word, the distance in streets, the
    severity word and the days left (rounded up); construction names the closed place."""
    assert (
        "New disruption: a roadblock on your street (2 streets from your home or work). "
        "It is severe and expected to last about 3 more days." in user_text(ONSET)
    )
    assert "It has closed a shop you use." in user_text(CHANGE)


def test_recent_items_do_not_repeat_the_trigger_line():
    """A recent perception equal to the trigger's detail is left out of the recent list."""
    text = user_text(ONSET)
    assert ONSET_LINE not in text  # the onset is told from the view instead
    assert "- Day 3, morning: you walked to work; the roads were clear." in text


def test_contacts_and_neighbours_read_trust_in_words():
    """A neighbour with no trust record reads "you have not met"; a contact with none reads
    "you know them"; trust 0.6 or more reads "you trust them"."""
    ctx = replace(ROUTINE, neighbours=(Neighbour(4, 3, None),), contacts=(Neighbour(5, 9, None),))
    text = user_text(ctx)
    assert "- A4: 3 streets away, you have not met" in text
    assert "- A5: you know them" in text
    assert "you trust them" in user_text(ONSET)


def test_prompts_never_name_a_zone():
    """Every snapshot case, whose personas carry all three survey areas in their ZONE digit;
    expected: no message names a zone ("inner city", "established suburbs", "outer suburbs"
    or a "Zone:" line), the situation line ends at the place reference, and each place line
    is "- P<id>: <role>, <distance>"."""
    for name, messages in all_cases().items():
        for message in messages:
            for words in (*TRAIT_BY_KEY["zone"].levels, "Zone:"):
                assert words not in message.content, f"{name}/{message.role}: {words!r}"
    text = user_text(ONSET)
    assert "\nYou are at your workplace (P40).\n" in text
    assert text.split("Places:\n", 1)[1].split("\n\n", 1)[0].splitlines() == [
        "- P12: home, 14 streets away",
        "- P40: work, you are here",
        "- P55: shop, 6 streets away",
        "- P61: park, cannot be reached right now",
    ]


# --- Budgets ------------------------------------------------------------------------------


def longest_persona():
    """The persona whose facts and cues are each the longest level of their trait."""
    digits = {}
    for trait in TRAITS:
        lengths = [len(level) for level in trait.levels]
        if trait.key in CUES:
            lengths = [n + len(cue) for n, cue in zip(lengths, CUES[trait.key], strict=True)]
        digits[trait.key] = max(range(len(lengths)), key=lambda i: (lengths[i], -i))
    return Persona(**digits)


def text_of(n_chars, seed):
    words = ("traffic", "jammed", "again", "near", "the", "market", "and", "school", "road")
    rng = stream(seed, "test:text")
    out = ""
    while len(out) < n_chars:
        out += rng.choice(words) + " "
    return out[:n_chars].strip() + "."


# Engine line lengths: a heard conversation or news line with an 80-word utterance is about
# 420-650 characters; an event or delay line about 100.
LONG_LINE = 450
DETAIL_CHARS = 650


def worst_case_context(recent_chars=LONG_LINE, detail_chars=DETAIL_CHARS):
    """A worst case: the longest persona, 8 ranked memories of about 200 characters
    (trimmed by fit_memories), 12 recent perceptions of `recent_chars` over 4 ticks,
    5 neighbours, 8 contacts, 9 places, every target list full and a news detail of
    `detail_chars` with a disruption still going on."""
    memories = tuple(MemoryView(100 + i, 40 - i, "conversation", text_of(200, i)) for i in range(8))
    recent = tuple(
        MemoryView(-1, 44 + i // 3, "conversation", text_of(recent_chars, 50 + i))
        for i in range(12)
    )
    return context(
        1,
        encode(longest_persona()),
        situation(
            47,
            "evening",
            300,
            "work",
            routine=(301, "home"),
            disruption=DisruptionView(
                4, "construction", band=1, tiles=10, severity=0.9, ticks_left=40, site_role="shop"
            ),
        ),
        Trigger(1, K.NEWS, 46, disruption_id=4, source_agent=388, detail=text_of(detail_chars, 99)),
        recent=recent,
        memories=fit_memories(memories),
        neighbours=tuple(Neighbour(380 + i, 5, 0.5) for i in range(5)),
        contacts=tuple(Neighbour(370 + i, 30, 0.7) for i in range(8)),
        places=tuple(PlaceOption(300 + i, "shop", 30 + i) for i in range(9)),
        targets=ValidTargets(
            talk_to=tuple(range(380, 385)),
            share_news=tuple(range(370, 378)) + tuple(range(380, 385)),
            move_to=tuple(range(300, 309)),
            avoid=tuple(range(300, 309)),
        ),
    )


def request_tokens(messages, schema=DECISION_SCHEMA):
    return messages_tokens(messages) + schema_tokens(schema)


def test_worst_case_decision_fits_the_budget():
    """With 12 recent perceptions of 450 characters, the decision request (messages plus
    reply schema) is at most 1,800 estimated tokens: memories are trimmed to 400 tokens and
    the oldest recent perceptions are dropped, the newest kept."""
    ctx = worst_case_context()
    assert len(ctx.memories) < 8
    lines = "\n".join(memory_line(m) for m in ctx.memories)
    assert estimate_tokens(lines) <= MEMORY_BUDGET_TOKENS
    messages = decision_messages(ctx)
    assert request_tokens(messages) <= DECISION_BUDGET_TOKENS
    shown = [m for m in ctx.recent if m.content in messages[1].content]
    assert 0 < len(shown) < 12
    assert shown == list(ctx.recent[-len(shown) :])


def test_recent_items_are_kept_whole_when_they_fit():
    """With 12 short recent perceptions (80 characters) and an event-sized detail (120
    characters), nothing is dropped and the request still fits the budget."""
    ctx = worst_case_context(recent_chars=80, detail_chars=120)
    messages = decision_messages(ctx)
    assert all(m.content in messages[1].content for m in ctx.recent)
    assert request_tokens(messages) <= DECISION_BUDGET_TOKENS


def test_fifteen_long_memory_reflection_fits_the_budget():
    """A reflection over 15 memories of 450 characters, trimmed with
    fit_reflection_memories, for the longest persona, plus the reply schema, is at most
    1,200 estimated tokens, and the newest memories are the ones kept."""
    memories = tuple(
        MemoryView(i, 16 + i, "conversation", text_of(LONG_LINE, i)) for i in range(15)
    )
    kept = fit_reflection_memories(memories)
    assert 0 < len(kept) < 15 and kept == memories[-len(kept) :]
    ctx = ReflectionContext(1, encode(longest_persona()), tick=31, day=8, memories=kept)
    assert request_tokens(reflection_messages(ctx), REFLECTION_SCHEMA) <= REFLECTION_BUDGET_TOKENS


def test_full_reflection_memory_budget_fits_the_reflection_budget():
    """Memories filling the whole reflection memory budget still keep the reflection
    request within 1,200 tokens for the longest persona."""
    memories = tuple(MemoryView(i, i, "event", text_of(150, i)) for i in range(40))
    kept = fit_reflection_memories(memories)
    lines = "\n".join(memory_line(m) for m in kept)
    assert REFLECTION_MEMORY_BUDGET_TOKENS - 60 < estimate_tokens(lines)
    assert estimate_tokens(lines) <= REFLECTION_MEMORY_BUDGET_TOKENS
    ctx = ReflectionContext(1, encode(longest_persona()), tick=47, day=12, memories=kept)
    assert request_tokens(reflection_messages(ctx), REFLECTION_SCHEMA) <= REFLECTION_BUDGET_TOKENS


@pytest.mark.expected("tokens")
@pytest.mark.parametrize("text, tokens", [("", 0), ("a", 1), ("abcd", 1), ("abcde", 2)])
def test_estimate_tokens_is_ceil_of_chars_over_four(text, tokens):
    """estimate_tokens rounds characters / 4 up."""
    assert estimate_tokens(text) == tokens


def test_fit_memories_keeps_the_longest_prefix():
    """With a budget that fits three of five lines, the first three memories are kept in
    their ranked order; a budget below the first line keeps none; a large one keeps all."""
    memories = tuple(MemoryView(i, 8, "event", "x" * 60) for i in range(5))
    three = estimate_tokens("\n".join(memory_line(m) for m in memories[:3]))
    assert fit_memories(memories, budget=three) == memories[:3]
    assert fit_memories(memories, budget=three - 1) == memories[:2]
    assert fit_memories(memories, budget=5) == ()
    assert fit_memories(memories, budget=10_000) == memories
    assert fit_memories(()) == ()


def test_fit_memories_stops_at_the_first_memory_that_does_not_fit():
    """A long memory in second place ends the prefix even if shorter ones follow."""
    short, long_ = "y" * 40, "z" * 2000
    memories = (
        MemoryView(1, 0, "event", short),
        MemoryView(2, 0, "event", long_),
        MemoryView(3, 0, "event", short),
    )
    assert fit_memories(memories) == memories[:1]


def test_fit_reflection_memories_keeps_the_newest_suffix():
    """fit_reflection_memories keeps the longest run of the newest memories that fits,
    stopping at the first older one that does not."""
    memories = tuple(MemoryView(i, i, "event", "x" * 60) for i in range(5))
    two = estimate_tokens("\n".join(memory_line(m) for m in memories[-2:]))
    assert fit_reflection_memories(memories, budget=two) == memories[-2:]
    assert fit_reflection_memories(memories, budget=10_000) == memories
    assert fit_reflection_memories(memories, budget=5) == ()


# --- Reflection and repair ----------------------------------------------------------------


def test_reflection_asks_the_two_day_question():
    """The reflection prompt shows each memory and asks for 2 to 3 sentences, 15 to 80
    words, as {"reflection": ...}."""
    system, user = reflection_messages(REFLECTION)
    assert '{"reflection": "..."}' in system.content
    assert "What have the last two days meant to you?" in user.content
    assert "15 to 80 words" in user.content
    for memory in REFLECTION.memories:
        assert memory.content in user.content


def test_repair_appends_the_bad_reply_and_names_the_failure():
    """A repair keeps the original messages, adds the bad reply as the assistant's turn and
    a user line naming the failure and asking for JSON only."""
    original = decision_messages(ONSET)
    repaired = repair_messages(original, FailureReason.PARSE_ERROR, "not json")
    assert repaired[:2] == original
    assert repaired[2] == Message("assistant", "not json")
    assert repaired[3].role == "user"
    assert REPAIR_LINES[FailureReason.PARSE_ERROR] in repaired[3].content
    assert "JSON" in repaired[3].content


def test_repair_truncates_and_omits_the_bad_reply():
    """The bad reply is cut to 600 characters, and left out when it is None or empty."""
    original = decision_messages(ONSET)
    long_reply = repair_messages(original, FailureReason.GARBLED_CONTENT, "w" * 900)
    assert long_reply[2].content == "w" * 600
    for missing in (None, ""):
        no_reply = repair_messages(original, FailureReason.PARSE_ERROR, missing)
        assert [m.role for m in no_reply] == ["system", "user", "user"]


def test_every_failure_reason_has_a_distinct_repair_line():
    """Each FailureReason has its own plain-English repair line."""
    assert set(REPAIR_LINES) == set(FailureReason)
    assert len(set(REPAIR_LINES.values())) == len(FailureReason)


# --- Persona text -------------------------------------------------------------------------


def test_cues_cover_the_fr03_traits():
    """Persona cues are one sentence per trait except AGE, YRS and ZONE (FR-03), in code
    order."""
    assert CUE_TRAITS == ("hhd", "emp", "ten", "med", "opt", "chg", "eng", "pat", "tru")
    persona = decode("310213212211")
    cues = persona_cues(persona)
    assert cues == tuple(CUES[key][getattr(persona, key)] for key in CUE_TRAITS)


def test_every_trait_level_has_its_own_cue():
    """Each cue table has one distinct sentence per level of its trait."""
    levels = {trait.key: len(trait.levels) for trait in TRAITS}
    for key, cues in CUES.items():
        assert len(cues) == levels[key], key
        assert len(set(cues)) == len(cues), key


def test_cues_hold_no_numbers_and_no_forbidden_words():
    """No cue sentence contains a digit, a forbidden word or a VOICE line, and each is a
    second-person sentence ending in a full stop."""
    for key, cues in CUES.items():
        for cue in cues:
            assert not re.search(r"\d", cue), cue
            assert not any(word in cue.lower() for word in FORBIDDEN), cue
            assert "you" in cue.lower() and cue.endswith("."), (key, cue)


def test_profile_states_the_plain_facts():
    """The profile of persona 310213212211; expected: one line for each of age, household,
    employment, years in the area, tenure and news channel, with the persona's labels, and
    no line for the survey area (ZONE digit 2) since the town has no zones."""
    persona = decode("310213212211")
    assert persona_profile(persona).splitlines() == [
        "Age: 45-54",
        "Household: lives with family",
        "Employment: employed or self-employed",
        "Years in area: 1-3",
        "Housing tenure: owns outright",
        "Main news channel: news outlets",
    ]


def test_prompt_module_holds_no_burden_reference():
    """The prompt module holds no reference to the burden module."""
    assert not any(
        getattr(v, "__name__", "") == "sandbox.domain.burden" for v in vars(prompt).values()
    )
