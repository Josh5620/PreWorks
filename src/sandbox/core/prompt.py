"""The prompt builder: a served trigger's context becomes the messages a model reads.

Decision prompts are a system message (static per agent, first, so providers can cache it)
and a user message (this tick). The system message holds the persona facts and cues, what
each action does, one neutral anchor scale for `upset`, and the output rules carried over
from the v8 harness prompt. The user message holds the time, place, routine, what just
happened, recent perceptions, ranked memories, people, places and the CHECK BEFORE
ANSWERING list of valid targets (D8).

The council verdict (2026-10-28) fixes what never enters a prompt: burden, any clamp or
band number, any distance-scaled number for upset, and any line that tells the model how
upset this persona should be. This module never imports `sandbox.domain.burden`, directly
or through another module (tested).

What the engine writes is shown as written: a trigger's `detail` is the engine's full line
for what happened (shown verbatim for news, conversation and delay, and for events whose
disruption the situation does not describe), and memory contents keep their own
"Day N, phase:" stamp; a line without one is stamped from its tick. The day is worked out
from the tick, never read from the context.

Budgets: the caller trims ranked memories with `fit_memories` and a reflection's memories
with `fit_reflection_memories`, so what is logged is what is shown. Recent perceptions carry
no ids, so the builder trims them itself (oldest first) to keep a decision request,
schema included, within DECISION_BUDGET_TOKENS.

Text is deterministic: no set iteration, no float formatting, whitespace in engine and
model text collapsed. Any change to the wording bumps PROMPT_VERSION and the snapshots.
"""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from sandbox.domain.actions import ACTION_RULES, Action, TargetKind
from sandbox.domain.decision import (
    DECISION_SCHEMA,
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
    agent_ref,
    place_ref,
)
from sandbox.domain.persona import TRAIT_BY_KEY, Persona, decode
from sandbox.domain.persona_text import persona_cues, persona_profile
from sandbox.domain.routine import TICKS_PER_DAY, phase_of

PROMPT_VERSION = "s3-1"

DECISION_BUDGET_TOKENS = 1800  # the whole request: messages plus the reply schema
REFLECTION_BUDGET_TOKENS = 1200
MEMORY_BUDGET_TOKENS = 400  # ranked layer-2 memories in a decision prompt
REFLECTION_MEMORY_BUDGET_TOKENS = 800  # the memories a reflection shows

# A memory or detail line that already carries the engine's time stamp.
STAMP = re.compile(r"Day \d+, (?:morning|midday|evening|night): ")

PLACE_NAME = "a Kuala Lumpur neighbourhood"  # U5: the place stays unnamed

# Indexed by DisruptionView.band: the survey's distance bands, in words only.
BAND_WORDS = ("on your street", "a few streets away", "elsewhere in your area")

MINOR_BELOW = 0.4
MODERATE_BELOW = 0.7

# The one neutral anchor scale for upset. No persona or distance numbers anywhere else.
UPSET_SCALE = (
    "upset: how much this situation bothers you right now, from 0 to 1 (0 not at all, "
    "0.25 a minor annoyance, 0.5 genuinely upsetting, 0.75 very upsetting, 1 the worst you "
    "can imagine)."
)

TRUSTED_FROM = 0.6  # trust at or above this reads "you trust them"; below, "you know them"
REPLY_TRUNCATE_CHARS = 600

ZONE_NAMES: tuple[str, ...] = TRAIT_BY_KEY["zone"].levels

PHASE_WORDS: dict[str, str] = {
    "morning": "in the morning",
    "midday": "at midday",
    "evening": "in the evening",
    "night": "at night",
}

ROLE_PHRASES: dict[str, str] = {
    "home": "your home",
    "work": "your workplace",
    "shop": "a shop you use",
    "park": "a park",
    "civic": "a civic building",
}

# (indefinite, definite) for each disruption kind.
KIND_PHRASES: dict[str, tuple[str, str]] = {
    "roadblock": ("a roadblock", "the roadblock"),
    "road_closure": ("a road closure", "the road closure"),
    "construction": ("construction work", "the construction work"),
}

INTRO = (
    f"You are a resident of {PLACE_NAME}, in a simulation of how residents react to "
    "roadblocks, road closures and construction work."
)

STAY_IN_CHARACTER = "Stay in character: let who you are shape what you notice, feel, say and do."

ACTIONS_TEXT = "\n".join(
    (
        "Choose one action:",
        "- do_nothing: carry on as you are.",
        "- talk_to: say something to one person near you (an A ID).",
        "- share_news: pass on news to someone near you or someone you know (an A ID).",
        "- move_to: go somewhere else on your next trip instead of your routine (a P ID).",
        "- avoid: stay away from a place for the next two days (a P ID).",
    )
)

# Carried from the v8 prompt: bare-ID targets, the rationale sentence, the utterance limit,
# plain English. Dropped: social-tendency action lists, the signed calibration guide.
RULES_TEXT = "\n".join(
    (
        "Rules:",
        "- target: one bare ID copied from CHECK BEFORE ANSWERING (for example A12 or P301), "
        "or null for do_nothing. Never a name.",
        "- utterance: what you say when you talk_to or share_news, at most 60 words; "
        "otherwise null.",
        "- rationale: required, one complete sentence of at least 8 words on why this fits "
        "you and the situation.",
        "- Plain English only. No placeholder text.",
    )
)

DECISION_REPLY = (
    "Reply with one JSON object only, fields in this order: action, target, utterance, "
    "upset, rationale."
)

REFLECTION_REPLY = 'Reply with one JSON object and nothing else: {"reflection": "..."}'

REFLECTION_QUESTION = (
    "What have the last two days meant to you? Answer in 2 to 3 sentences, first person, "
    "plain English, 15 to 80 words."
)

REPAIR_LINES: dict[FailureReason, str] = {
    FailureReason.PARSE_ERROR: "Your last reply could not be read as a JSON object.",
    FailureReason.SCHEMA_VIOLATION: (
        "Your last reply did not have exactly the required fields with the right types."
    ),
    FailureReason.INVALID_TARGET: (
        "Your target was not one of the IDs listed for that action under CHECK BEFORE ANSWERING."
    ),
    FailureReason.OUT_OF_RANGE: "Your upset was not a number from 0 to 1.",
    FailureReason.EMPTY_RATIONALE: (
        "A required text was missing or too short: a rationale is one complete sentence of "
        "at least 8 words, a reflection is 15 to 80 words."
    ),
    FailureReason.GARBLED_CONTENT: (
        "Your text looked garbled: it repeated words or used characters that are not plain English."
    ),
    FailureReason.INCONSISTENT_FIELDS: (
        "Your fields did not fit together: do_nothing takes no target, talk_to and "
        "share_news need a person and words to say, move_to and avoid need a place."
    ),
    FailureReason.PROVIDER_ERROR: "The last request failed before any reply arrived.",
    FailureReason.TIMEOUT: "The last request timed out before any reply arrived.",
}
REPAIR_CLOSING = "Reply again with one valid JSON object only, in the format asked for above."

# --- Token estimates ----------------------------------------------------------------------


def estimate_tokens(text: str) -> int:
    """ceil(characters / 4): the budget's rough token count."""
    return (len(text) + 3) // 4


def messages_tokens(messages: Sequence[Message]) -> int:
    return sum(estimate_tokens(m.content) for m in messages)


def schema_tokens(schema: Mapping[str, Any]) -> int:
    """The estimate for a reply schema sent as response_format, which counts as input."""
    return estimate_tokens(json.dumps(schema, sort_keys=True, separators=(",", ":")))


# --- Small renderers ----------------------------------------------------------------------


def _clean(text: str) -> str:
    """Collapse all whitespace, so engine or model text can never add lines or sections."""
    return " ".join(text.split())


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def severity_word(severity: float) -> str:
    if severity < MINOR_BELOW:
        return "minor"
    if severity < MODERATE_BELOW:
        return "moderate"
    return "severe"


def trust_word(trust: float | None, *, met: bool = False) -> str:
    """ "you trust them", "you know them", or "you have not met" for None (a contact has
    met by definition, so None reads "you know them" there)."""
    if trust is None:
        return "you know them" if met else "you have not met"
    return "you trust them" if trust >= TRUSTED_FROM else "you know them"


def role_phrase(role: str | None) -> str:
    if role is None:
        return "a place"
    return ROLE_PHRASES.get(role, f"a {role}")


def zone_name(zone: int) -> str:
    if not 0 <= zone < len(ZONE_NAMES):
        raise ValueError(f"zone is 0-{len(ZONE_NAMES) - 1}, got {zone}")
    return ZONE_NAMES[zone]


def day_of(tick: int) -> int:
    """The day number the prompt shows: 1 for ticks 0-3."""
    return tick // TICKS_PER_DAY + 1


def days_left(ticks_left: int) -> int:
    """Ticks left (this tick included) as whole days, rounded up."""
    return max(0, (ticks_left + TICKS_PER_DAY - 1) // TICKS_PER_DAY)


def _away(tiles: int) -> str:
    if tiles <= 0:
        return "here with you"
    return f"{_plural(tiles, 'street')} away"


def _place_distance(distance: int) -> str:
    if distance < 0:
        return "cannot be reached right now"
    if distance == 0:
        return "you are here"
    return f"{_plural(distance, 'street')} away"


def _kind_phrases(kind: str) -> tuple[str, str]:
    words = kind.replace("_", " ")
    return KIND_PHRASES.get(kind, (f"a {words}", f"the {words}"))


def _when(tick: int) -> str:
    return f"Day {day_of(tick)}, {phase_of(tick).name.lower()}"


def memory_line(memory: MemoryView) -> str:
    """One memory or perception as the prompt shows it, stamped once: with the engine's own
    "Day N, phase:" stamp if the content has one, else with the memory's tick. The fit
    functions budget these exact lines."""
    content = _clean(memory.content)
    stamp = STAMP.match(content)
    if stamp is None:
        head, body = f"{_when(memory.tick)}: ", content
    else:
        head, body = content[: stamp.end()], content[stamp.end() :]
    if memory.kind == "reflection":
        body = f"you reflected: {body}"
    return f"- {head}{body}"


def _lines(header: str, lines: Sequence[str], empty: str) -> str:
    return "\n".join((header, *(lines or (empty,))))


# --- The persona block --------------------------------------------------------------------


def persona_block(persona: Persona) -> str:
    """The intro, the facts, one cue per trait and the in-character line. Shared by the
    decision and reflection system messages."""
    cues = "\n".join(f"- {cue}" for cue in persona_cues(persona))
    return "\n\n".join(
        (
            INTRO,
            f"About you:\n{persona_profile(persona)}",
            f"Your character:\n{cues}",
            STAY_IN_CHARACTER,
        )
    )


# --- Decision prompts ---------------------------------------------------------------------


def fit_memories(
    memories: Sequence[MemoryView], budget: int = MEMORY_BUDGET_TOKENS
) -> tuple[MemoryView, ...]:
    """The longest prefix of the ranked memories whose rendered lines fit the budget.

    The caller trims with this before building the PromptContext, so the memories logged
    are exactly the memories shown.
    """
    kept: list[MemoryView] = []
    lines: list[str] = []
    for memory in memories:
        lines.append(memory_line(memory))
        if estimate_tokens("\n".join(lines)) > budget:
            break
        kept.append(memory)
    return tuple(kept)


def fit_reflection_memories(
    memories: Sequence[MemoryView], budget: int = REFLECTION_MEMORY_BUDGET_TOKENS
) -> tuple[MemoryView, ...]:
    """The longest suffix (the newest, for memories in time order) whose rendered lines fit
    the budget. The caller trims with this before building the ReflectionContext."""
    kept: list[MemoryView] = []
    for memory in reversed(memories):
        candidate = [memory, *kept]
        if estimate_tokens("\n".join(memory_line(m) for m in candidate)) > budget:
            break
        kept = candidate
    return tuple(kept)


def _disruption_phrase(view: DisruptionView) -> str:
    """ "a roadblock on your street (2 streets from your home or work)"."""
    where = (
        "at your home or work"
        if view.tiles <= 0
        else f"{_plural(view.tiles, 'street')} from your home or work"
    )
    return f"{_kind_phrases(view.kind)[0]} {BAND_WORDS[view.band]} ({where})"


def _disruption_facts(view: DisruptionView) -> str:
    """ "It is minor and expected to last about 3 more days." plus any closed place."""
    days = days_left(view.ticks_left)
    duration = (
        "expected to end very soon"
        if days == 0
        else f"expected to last about {_plural(days, 'more day')}"
    )
    text = f"It is {severity_word(view.severity)} and {duration}."
    if view.site_role is not None:
        text += f" It has closed {role_phrase(view.site_role)}."
    return text


EVENT_KINDS = (TriggerKind.ONSET, TriggerKind.CHANGE, TriggerKind.ENDED)


def _describes(trigger: Trigger, view: DisruptionView | None) -> bool:
    """Whether the trigger line is built from the situation's disruption view: an event
    trigger whose disruption is the one the view shows."""
    return (
        trigger.kind in EVENT_KINDS
        and view is not None
        and trigger.disruption_id is not None
        and view.disruption_id == trigger.disruption_id
    )


def _trigger_text(trigger: Trigger, situation: SituationView) -> str:
    """What just happened. Events the view describes are told from the view; otherwise the
    engine's `detail` line is shown as written, with a plain fallback when it is empty."""
    view = situation.disruption
    kind = trigger.kind
    if _describes(trigger, view):
        assert view is not None
        if kind == TriggerKind.ONSET:
            return f"New disruption: {_disruption_phrase(view)}. {_disruption_facts(view)}"
        if kind == TriggerKind.CHANGE:
            return (
                "The disruption that matters most to you has changed. It is now "
                f"{_disruption_phrase(view)}. {_disruption_facts(view)}"
            )
        noun = _kind_phrases(view.kind)[1]
        return f"{noun[0].upper()}{noun[1:]} {BAND_WORDS[view.band]} has been cleared."
    detail = _clean(trigger.detail)
    if detail and kind != TriggerKind.ROUTINE:
        return detail
    who = agent_ref(trigger.source_agent) if trigger.source_agent is not None else "Someone"
    fallback = {
        TriggerKind.ONSET: "A new disruption has started near you.",
        TriggerKind.CHANGE: "The disruption that matters most to you has changed.",
        TriggerKind.ENDED: "A disruption that affected you has been cleared.",
        TriggerKind.NEWS: f"{who} passed on some news to you.",
        TriggerKind.CONVERSATION: f"{who} spoke to you.",
        TriggerKind.DELAY: (
            f"Your last trip lost {_plural(situation.lost_steps_last_tick, 'step')} in traffic."
        ),
        TriggerKind.ROUTINE: "Nothing in particular has happened.",
    }
    return fallback[kind]


def _ongoing_text(trigger: Trigger, view: DisruptionView | None) -> str | None:
    """The leading disruption, when the trigger line has not already described it."""
    if view is None or _describes(trigger, view):
        return None
    return f"Still going on: {_disruption_phrase(view)}. {_disruption_facts(view)}"


def _situation_text(situation: SituationView) -> str:
    phase = PHASE_WORDS.get(situation.phase, situation.phase)
    here = (
        f"You are at {role_phrase(situation.place_role)} ({place_ref(situation.place_id)}) "
        f"in the {zone_name(situation.zone)}."
    )
    if situation.routine_place_id is None:
        routine = "Your routine has no trip for you right now."
    else:
        routine = (
            f"Your routine now takes you to {role_phrase(situation.routine_role)} "
            f"({place_ref(situation.routine_place_id)})."
        )
    return "\n".join((f"It is day {day_of(situation.tick)}, {phase}.", here, routine))


def _people_text(neighbours: Sequence[Neighbour], contacts: Sequence[Neighbour]) -> str:
    near = [
        f"- {agent_ref(n.agent_id)}: {_away(n.tiles)}, {trust_word(n.trust)}" for n in neighbours
    ]
    known = [f"- {agent_ref(c.agent_id)}: {trust_word(c.trust, met=True)}" for c in contacts]
    return "\n\n".join(
        (
            _lines("People near you:", near, "- nobody"),
            _lines("People you know:", known, "- nobody yet"),
        )
    )


def _places_text(places: Sequence[PlaceOption]) -> str:
    lines = [
        f"- {place_ref(p.place_id)}: {p.role}, {zone_name(p.zone)}, {_place_distance(p.distance)}"
        for p in places
    ]
    return _lines("Places:", lines, "- none")


def check_block(targets: ValidTargets) -> str:
    """CHECK BEFORE ANSWERING: exactly the valid target IDs for each action (D8)."""
    lines = ["CHECK BEFORE ANSWERING:"]
    for action in Action:
        kind = ACTION_RULES[action].target
        if kind == TargetKind.NONE:
            lines.append(f"- {action.value}: no target (null)")
            continue
        ref = agent_ref if kind == TargetKind.AGENT else place_ref
        ids = ", ".join(ref(i) for i in sorted(targets.for_action(action)))
        if not ids:
            ids = "nobody available" if kind == TargetKind.AGENT else "no place available"
        lines.append(f"- {action.value}: {ids}")
    lines.append("Use exactly one ID from your action's line. The rationale is required.")
    return "\n".join(lines)


def decision_system(persona: Persona) -> str:
    return "\n\n".join(
        (persona_block(persona), ACTIONS_TEXT, UPSET_SCALE, RULES_TEXT, DECISION_REPLY)
    )


def _decision_user(ctx: PromptContext, recent: Sequence[MemoryView]) -> str:
    situation = ctx.situation
    happened = f"What just happened: {_trigger_text(ctx.trigger, situation)}"
    ongoing = _ongoing_text(ctx.trigger, situation.disruption)
    if ongoing is not None:
        happened = f"{happened}\n{ongoing}"
    return "\n\n".join(
        (
            _situation_text(situation),
            happened,
            _lines("Things you noticed recently:", [memory_line(m) for m in recent], "- nothing"),
            _lines("What you remember:", [memory_line(m) for m in ctx.memories], "- nothing yet"),
            _people_text(ctx.neighbours, ctx.contacts),
            _places_text(ctx.places),
            check_block(ctx.targets),
        )
    )


def shown_recent(ctx: PromptContext, system: str) -> tuple[MemoryView, ...]:
    """The recent perceptions a decision prompt shows: those that do not repeat the
    trigger's own line, less the oldest ones while the request (system, user and reply
    schema) is over DECISION_BUDGET_TOKENS."""
    detail = _clean(ctx.trigger.detail)
    recent = [m for m in ctx.recent if not detail or _clean(m.content) != detail]
    fixed = estimate_tokens(system) + schema_tokens(DECISION_SCHEMA)
    keep = [True] * len(recent)
    for k in sorted(range(len(recent)), key=lambda i: (recent[i].tick, i)):  # oldest first
        shown = [m for m, kept in zip(recent, keep, strict=True) if kept]
        if fixed + estimate_tokens(_decision_user(ctx, shown)) <= DECISION_BUDGET_TOKENS:
            return tuple(shown)
        keep[k] = False
    return tuple(m for m, kept in zip(recent, keep, strict=True) if kept)


def decision_messages(ctx: PromptContext) -> tuple[Message, ...]:
    """The system and user messages for one decision call."""
    if ctx.trigger.agent_id != ctx.agent_id:
        raise ValueError(
            f"trigger is for agent {ctx.trigger.agent_id}, context for agent {ctx.agent_id}"
        )
    system = decision_system(decode(ctx.persona_code))
    user = _decision_user(ctx, shown_recent(ctx, system))
    return (Message("system", system), Message("user", user))


# --- Reflection prompts -------------------------------------------------------------------


def reflection_messages(ctx: ReflectionContext) -> tuple[Message, ...]:
    """The persona block, the memories since the last reflection and the question. The
    caller trims the memories with fit_reflection_memories first."""
    persona = decode(ctx.persona_code)
    phase = PHASE_WORDS[phase_of(ctx.tick).name.lower()]
    memories = [memory_line(m) for m in ctx.memories]
    user = "\n\n".join(
        (
            f"It is day {day_of(ctx.tick)}, {phase}.",
            _lines("What has happened since you last reflected:", memories, "- nothing new"),
            REFLECTION_QUESTION,
        )
    )
    return (
        Message("system", f"{persona_block(persona)}\n\n{REFLECTION_REPLY}"),
        Message("user", user),
    )


# --- Repairs and hashing ------------------------------------------------------------------


def repair_messages(
    original: Sequence[Message], failure: FailureReason, bad_reply: str | None
) -> tuple[Message, ...]:
    """The same-tick repair (D7): the original messages, the bad reply as the assistant's
    turn (cut to 600 characters; left out when it is None or empty, since some providers
    reject an empty assistant turn), then the problem in plain words and a request for
    valid JSON only."""
    messages = list(original)
    if bad_reply:
        messages.append(Message("assistant", bad_reply[:REPLY_TRUNCATE_CHARS]))
    messages.append(Message("user", f"{REPAIR_LINES[failure]} {REPAIR_CLOSING}"))
    return tuple(messages)


def prompt_hash(messages: Sequence[Message]) -> str:
    """sha256 hex of the canonical JSON of [[role, content], ...]."""
    canonical = json.dumps(
        [[m.role, m.content] for m in messages], ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
