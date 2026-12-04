"""Stage 3 inside the tick: from stimuli to triggers and prompts, and from decisions to
their effects. Pure: the runner makes the model calls in between.

    perceive → observe → gate → contexts → (calls, D7) → apply_outcomes → resolve → settle

- `observe` writes what agents notice this tick into their minds (events, traffic delay)
  and collects candidate triggers: stimuli, delay, deliveries from the last tick, D7
  re-queues, and a routine trigger for everyone in full activation (D18).
- `decision_context` and `reflection_context` assemble what a prompt may show. Burden is
  never part of them (council verdict 2026-10-28).
- `apply_outcomes` applies decisions in agent-id order: the burden channel (U1: onset and
  change, D16 bounds x DECAY; from 2026-11-06 also delay, which raises burden to the reply's
  level), intentions (U7), deliveries (U6: talk within a block,
  news also to past contacts), trust, the agent's own memories, reflections and re-queues.
- `settle` records each agent's lost steps, which feed the next tick's delay trigger.

Sources: vault note `stage-3-plan` (sections 2 and 4), confirmed decisions U1–U7.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sandbox.core import gating, prompt
from sandbox.core import mind as mind_module
from sandbox.core.effects import anchor_distance
from sandbox.core.mind import MindState
from sandbox.core.state import WorldConfig, WorldState
from sandbox.core.step import Decided, Perceived, TickOutput, routine_target
from sandbox.core.traffic import Roads, is_closed, open_destination
from sandbox.domain import burden, memory, validation
from sandbox.domain.actions import AVOID_TICKS, MOVE_TO_TRIPS, Action
from sandbox.domain.citymap import PlaceKind
from sandbox.domain.decision import (
    BURDEN_TRIGGERS,
    SOCIAL_TRIGGERS,
    CallKind,
    CallOutcome,
    DisruptionView,
    MemoryView,
    Neighbour,
    PlaceOption,
    PromptContext,
    ReflectionContext,
    SituationView,
    Trigger,
    TriggerKind,
    ValidatedDecision,
    ValidatedReflection,
    ValidTargets,
    agent_ref,
    place_ref,
)
from sandbox.domain.disruptions import Disruption, DisruptionType
from sandbox.domain.memory import MemoryKind, Perception
from sandbox.domain.routine import Phase, distance_to, phase_of

# Who and what a prompt lists (U6 and the plan's section 4).
TALK_RADIUS = 5  # tiles: about one block
MAX_NEIGHBOURS = 5
MAX_NEWS_TARGETS = 8
TOP_MEMORIES = 8
# U8 (2026-10-29): the model's level is held only to the distance cap, not to D16's calm
# and reactive bounds (see burden.cap_level). True restores the council's clamp.
MODEL_BAND_LIMITS = False
REFLECTION_MEMORIES = 15
NEAREST_PARKS = 2
NEAREST_CIVIC = 1

KIND_WORDS = {
    DisruptionType.ROADBLOCK: "roadblock",
    DisruptionType.ROAD_CLOSURE: "road closure",
    DisruptionType.CONSTRUCTION: "construction site",
}
ROLE_ORDER = ("home", "work", "shop", "park", "civic")


def decision_constants() -> tuple[tuple[str, float | int | str], ...]:
    """The Stage 3 numbers a run with decisions uses, for its configuration record."""
    return (
        ("avoid_ticks", AVOID_TICKS),
        ("buffer_max_items", mind_module.BUFFER_MAX_ITEMS),
        ("buffer_ticks", mind_module.BUFFER_TICKS),
        ("cap_fraction", gating.CAP_FRACTION),
        ("decision_budget_tokens", prompt.DECISION_BUDGET_TOKENS),
        ("delay_debounce", gating.DELAY_DEBOUNCE),
        ("delay_min_lost", gating.DELAY_MIN_LOST),
        ("delay_sets_burden", 1),
        ("event_reflect_gap", gating.EVENT_REFLECT_GAP),
        ("importance", ",".join(f"{k.value}:{v}" for k, v in sorted(memory.IMPORTANCE.items()))),
        ("max_neighbours", MAX_NEIGHBOURS),
        ("onset_raises_to_level", 1),
        ("model_band_limits", int(MODEL_BAND_LIMITS)),
        ("non_latin_max_share", validation.NON_LATIN_MAX_SHARE),
        ("rationale_max_words", validation.RATIONALE_MAX_WORDS),
        ("rationale_min_words", validation.RATIONALE_MIN_WORDS),
        ("reflection_max_words", validation.REFLECTION_MAX_WORDS),
        ("reflection_min_words", validation.REFLECTION_MIN_WORDS),
        ("repeat_trigram", validation.REPEAT_TRIGRAM),
        ("repeat_word_run", validation.REPEAT_WORD_RUN),
        ("utterance_max_words", validation.UTTERANCE_MAX_WORDS),
        ("utterance_min_words", validation.UTTERANCE_MIN_WORDS),
        ("max_news_targets", MAX_NEWS_TARGETS),
        ("memory_budget_tokens", prompt.MEMORY_BUDGET_TOKENS),
        ("move_to_trips", MOVE_TO_TRIPS),
        ("nearest_civic", NEAREST_CIVIC),
        ("nearest_parks", NEAREST_PARKS),
        ("news_trust", mind_module.NEWS_TRUST),
        ("prompt_version", prompt.PROMPT_VERSION),
        ("recall_weight_importance", memory.W_IMPORTANCE),
        ("recall_weight_recency", memory.W_RECENCY),
        ("recall_weight_relevance", memory.W_RELEVANCE),
        ("recency_decay", memory.RECENCY_DECAY),
        ("reflect_every", gating.REFLECT_EVERY),
        ("reflection_budget_tokens", prompt.REFLECTION_BUDGET_TOKENS),
        ("reflection_memories", REFLECTION_MEMORIES),
        ("reflection_memory_budget_tokens", prompt.REFLECTION_MEMORY_BUDGET_TOKENS),
        ("social_debounce", gating.SOCIAL_DEBOUNCE),
        ("talk_radius", TALK_RADIUS),
        ("talk_trust", mind_module.TALK_TRUST),
        ("top_memories", TOP_MEMORIES),
        ("trust_start", mind_module.TRUST_START),
    )


# --- Small views -------------------------------------------------------------------------


def _disruption(cfg: WorldConfig, disruption_id: int) -> Disruption:
    for d in cfg.disruptions:
        if d.disruption_id == disruption_id:
            return d
    raise ValueError(f"no disruption {disruption_id} in this run")


def place_role(cfg: WorldConfig, index: int, place_id: int) -> str:
    """What a place is to this agent: its home, work or one of its shops, else its kind."""
    d = cfg.destinations[index]
    if place_id == d.home:
        return "home"
    if place_id == d.work:
        return "work"
    if place_id in d.shops:
        return "shop"
    return cfg.city.places[place_id].kind.value


def _band_word(cfg: WorldConfig, stimulus: burden.Stimulus) -> str:
    dband = burden.distance_band(stimulus.distance, stimulus.severity, cfg.reach)
    return prompt.BAND_WORDS[dband if dband is not None else len(prompt.BAND_WORDS) - 1]


def _what(cfg: WorldConfig, index: int, d: Disruption) -> str:
    word = KIND_WORDS[d.kind]
    if d.kind == DisruptionType.CONSTRUCTION and d.place_id is not None:
        role = place_role(cfg, index, d.place_id)
        if role in ("home", "work", "shop"):
            return f"{word} closing your {role} ({place_ref(d.place_id)})"
    return word


def _from_anchors(distance: int) -> str:
    if distance == 0:
        return "at your home or work"
    unit = "street" if distance == 1 else "streets"
    return f"{distance} {unit} from your home or work"


def event_line(
    cfg: WorldConfig, index: int, kind: str, d: Disruption, stimulus: burden.Stimulus, tick: int
) -> str:
    """The engine's own words for a stimulus, as the agent notices and remembers it."""
    where = f"{_band_word(cfg, stimulus)}, {_from_anchors(stimulus.distance)}"
    severity = prompt.severity_word(d.severity)
    what = _what(cfg, index, d)
    if kind == "onset":
        return f"{prompt.when(tick)}: a {severity} {what} began {where}."
    if kind == "change":
        return (
            f"{prompt.when(tick)}: the disruption that matters most to you is now"
            f" a {severity} {what} {where}."
        )
    return f"{prompt.when(tick)}: the {KIND_WORDS[d.kind]} {where}, has been cleared."


# --- Observe -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Observed:
    """A tick's candidate triggers, the D7 re-queues dropped before gating (stale: their
    disruption no longer leads, or a new event replaced them; counted lost), and the
    agents whose charging disruption ended (event-triggered reflections)."""

    candidates: tuple[Trigger, ...]
    stale: tuple[Trigger, ...]
    ended_charged: frozenset[int]


def observe(
    cfg: WorldConfig,
    state: WorldState,
    perceived: Perceived,
    mind: MindState,
    *,
    full_activation: bool = False,
) -> Observed:
    """Write what each agent notices this tick into its mind and collect the triggers."""
    tick = perceived.tick
    candidates: list[Trigger] = []
    stale: list[Trigger] = []
    ended_charged: set[int] = set()
    for i, a in enumerate(state.agents):
        aid = a.agent_id
        m = mind.agent(aid)
        fresh_event = False
        lead = perceived.leads[i]
        if lead is not None:
            d = _disruption(cfg, lead.stimulus.disruption_id)
            line = event_line(cfg, i, lead.kind, d, lead.stimulus, tick)
            mind.perceive(
                Perception(
                    aid,
                    tick,
                    MemoryKind.EVENT,
                    line,
                    disruption_id=d.disruption_id,
                    distance=lead.stimulus.distance,
                )
            )
            mind.remember(aid, tick, MemoryKind.EVENT, line, disruption_id=d.disruption_id)
            candidates.append(
                Trigger(
                    aid, TriggerKind(lead.kind), tick, disruption_id=d.disruption_id, detail=line
                )
            )
            fresh_event = True
        # A disruption the agent reacted to has ended, whether or not it still led.
        over = {c for c in m.charged if not _disruption(cfg, c).active_at(tick)}
        if over:
            ended_charged.add(aid)
            m.charged -= over
        if tick > 0 and m.last_lost >= gating.DELAY_MIN_LOST:
            line = f"{prompt.when(tick - 1)}: your trip lost {m.last_lost} steps in traffic."
            mind.perceive(Perception(aid, tick, MemoryKind.OBSERVATION, line))
            mind.remember(aid, tick, MemoryKind.OBSERVATION, line)
            candidates.append(Trigger(aid, TriggerKind.DELAY, tick, detail=line))
        candidates.extend(m.inbox)
        m.inbox.clear()
        if m.requeue is not None:
            r, m.requeue = m.requeue, None
            now = perceived.current[i]
            if r.kind in BURDEN_TRIGGERS and (now is None or now.disruption_id != r.disruption_id):
                stale.append(r)
            elif fresh_event and r.kind not in BURDEN_TRIGGERS:
                stale.append(r)
            else:
                candidates.append(r)
        if full_activation:
            candidates.append(Trigger(aid, TriggerKind.ROUTINE, tick))
    return Observed(tuple(candidates), tuple(stale), frozenset(ended_charged))


def carry_over(mind: MindState, capped: Sequence[Trigger], tick: int) -> tuple[Trigger, ...]:
    """Put news and conversation triggers that lost their call to the per-tick cap back in
    the listener's inbox for the next tick, once (council rule: the mock count showed the
    cap binding on more than 5% of ticks with a talkative provider, so capped social
    triggers wait one tick instead of being dropped at once). A trigger already carried
    (two ticks old) and delay triggers are dropped. Returns the triggers carried."""
    carried = []
    for t in capped:
        if t.kind in SOCIAL_TRIGGERS and tick - t.origin_tick <= 1:
            mind.agent(t.agent_id).inbox.append(t)
            carried.append(t)
    return tuple(carried)


# --- Contexts ----------------------------------------------------------------------------


def _xy(cfg: WorldConfig, place_id: int) -> tuple[int, int]:
    return cfg.city.xy(cfg.city.places[place_id].building)


def _tiles(cfg: WorldConfig, a: int, b: int) -> int:
    (ax, ay), (bx, by) = _xy(cfg, a), _xy(cfg, b)
    return abs(ax - bx) + abs(ay - by)


def neighbours_of(cfg: WorldConfig, state: WorldState, index: int) -> tuple[tuple[int, int], ...]:
    """(agent id, tiles) of the agents within TALK_RADIUS of this agent's place at the start
    of the tick, nearest first then lower id, at most MAX_NEIGHBOURS (U6)."""
    me = state.agents[index]
    near = sorted(
        (_tiles(cfg, me.place_id, b.place_id), b.agent_id)
        for b in state.agents
        if b.agent_id != me.agent_id
    )
    return tuple((aid, t) for t, aid in near if t <= TALK_RADIUS)[:MAX_NEIGHBOURS]


def place_options(
    cfg: WorldConfig, state: WorldState, perceived: Perceived, index: int
) -> tuple[PlaceOption, ...]:
    """The places a prompt lists: home, work, the agent's shops, the nearest parks and the
    nearest civic place, with road distances from where the agent is now."""
    city, roads = cfg.city, perceived.world.roads
    here = state.agents[index].place_id
    field = cfg.router.field(city.places[here].entrances, roads.blocked)
    d = cfg.destinations[index]
    chosen: list[int] = [d.home, d.work, *d.shops]
    for kind, n in ((PlaceKind.PARK, NEAREST_PARKS), (PlaceKind.CIVIC, NEAREST_CIVIC)):
        ranked = sorted(
            (distance_to(field, p), p.place_id)
            for p in city.places_of(kind)
            if distance_to(field, p) >= 0
        )
        chosen.extend(pid for _, pid in ranked[:n])
    seen: set[int] = set()
    options = []
    for pid in chosen:
        if pid in seen:
            continue
        seen.add(pid)
        p = city.places[pid]
        options.append(PlaceOption(pid, place_role(cfg, index, pid), distance_to(field, p)))
    return tuple(sorted(options, key=lambda o: (ROLE_ORDER.index(o.role), o.distance, o.place_id)))


def _disruption_view(
    cfg: WorldConfig, index: int, stimulus: burden.Stimulus | None, tick: int
) -> DisruptionView | None:
    if stimulus is None:
        return None
    d = _disruption(cfg, stimulus.disruption_id)
    dband = burden.distance_band(stimulus.distance, stimulus.severity, cfg.reach)
    site_role = None
    if d.kind == DisruptionType.CONSTRUCTION and d.place_id is not None:
        role = place_role(cfg, index, d.place_id)
        site_role = role if role in ("home", "work", "shop") else None
    return DisruptionView(
        d.disruption_id,
        d.kind.value,
        dband if dband is not None else 2,
        stimulus.distance,
        d.severity,
        d.end_tick - tick,
        site_role,
    )


def _view(record: memory.MemoryRecord) -> MemoryView:
    return MemoryView(record.memory_id, record.tick, record.kind.value, record.content)


def decision_context(
    cfg: WorldConfig,
    state: WorldState,
    perceived: Perceived,
    mind: MindState,
    index: int,
    trigger: Trigger,
    *,
    memory_on: bool = True,
) -> tuple[PromptContext, tuple[int, ...]]:
    """The prompt context for a served trigger and the ids of the memories it shows (the
    retrieval log). With memory off (U2's comparison arm) nothing is recalled."""
    tick = perceived.tick
    a = state.agents[index]
    aid = a.agent_id
    city = cfg.city
    here = a.place_id
    routine = routine_target(cfg, index, aid, tick)
    if routine == here:
        routine = None
    current = perceived.current[index]
    situation = SituationView(
        tick=tick,
        phase=phase_of(tick).name.lower(),
        place_id=here,
        place_role=place_role(cfg, index, here),
        routine_place_id=routine,
        routine_role=place_role(cfg, index, routine) if routine is not None else None,
        disruption=_disruption_view(cfg, index, current, tick),
        lost_steps_last_tick=mind.agent(aid).last_lost,
    )

    near = neighbours_of(cfg, state, index)
    near_ids = frozenset(n for n, _ in near)
    trusted = mind.trusted(aid)
    neighbours = tuple(Neighbour(n, t, mind.trust_of(aid, n)) for n, t in near)
    index_of = {b.agent_id: k for k, b in enumerate(state.agents)}
    contacts = tuple(
        Neighbour(c, _tiles(cfg, here, state.agents[index_of[c]].place_id), mind.trust_of(aid, c))
        for c in mind.contacts(aid)[:MAX_NEWS_TARGETS]
    )

    recent: tuple[MemoryView, ...] = ()
    shown: tuple[MemoryView, ...] = ()
    if memory_on:
        recent = tuple(
            MemoryView(-1, p.tick, p.kind.value, p.content) for p in mind.recent(aid, tick)
        )
        query = memory.RetrievalQuery(
            tick=tick,
            trigger_kind=trigger.kind.value,
            disruption_id=(
                trigger.disruption_id
                if trigger.disruption_id is not None
                else (current.disruption_id if current is not None else None)
            ),
            nearby=near_ids,
            trusted=trusted,
        )
        # Layer 1 and the trigger line are already in the prompt; layer 2 adds only the rest.
        seen = {m.content for m in recent} | {trigger.detail}
        ranked = mind.retrieve(aid, query, TOP_MEMORIES + mind_module.BUFFER_MAX_ITEMS)
        older = [
            _view(s.memory) for s in ranked if s.memory.tick < tick and s.memory.content not in seen
        ][:TOP_MEMORIES]
        shown = prompt.fit_memories(older)

    places = place_options(cfg, state, perceived, index)
    roads = perceived.world.roads
    news_to: list[int] = [n for n, _ in near]
    for c in contacts:
        if c.agent_id not in news_to:
            news_to.append(c.agent_id)
    targets = ValidTargets(
        talk_to=tuple(sorted(near_ids)),
        share_news=tuple(sorted(news_to[:MAX_NEWS_TARGETS])),
        move_to=tuple(
            sorted(
                o.place_id
                for o in places
                if o.place_id not in (here, routine)
                and o.distance >= 0
                and not is_closed(city.places[o.place_id], roads)
            )
        ),
        avoid=tuple(sorted(o.place_id for o in places if o.role != "home" and o.place_id != here)),
    )
    ctx = PromptContext(
        agent_id=aid,
        persona_code=cfg.specs[index].code,
        situation=situation,
        trigger=trigger,
        recent=recent,
        memories=shown,
        neighbours=neighbours,
        contacts=contacts,
        places=places,
        targets=targets,
    )
    return ctx, tuple(v.memory_id for v in shown)


def reflection_context(
    cfg: WorldConfig, mind: MindState, index: int, tick: int
) -> ReflectionContext:
    """What a reflection shows: the memories written since the agent's last reflection
    memory (by memory order, so nothing written later in a reflection tick is skipped), the
    newest REFLECTION_MEMORIES of them, trimmed (oldest first) to the reflection's memory
    budget, so the ids the runner logs are exactly the memories shown."""
    aid = cfg.specs[index].agent_id
    since = mind.unreflected(aid)
    picked = prompt.fit_reflection_memories(tuple(_view(r) for r in since[-REFLECTION_MEMORIES:]))
    return ReflectionContext(
        agent_id=aid,
        persona_code=cfg.specs[index].code,
        tick=tick,
        memories=picked,
    )


def rule_values(
    cfg: WorldConfig, perceived: Perceived, index: int, trigger: Trigger
) -> tuple[float | None, float | None]:
    """The distance rule's clamped and raw values for a burden trigger's disruption, when
    it still leads for the agent; (None, None) otherwise."""
    current = perceived.current[index]
    if trigger.kind not in BURDEN_TRIGGERS or current is None:
        return None, None
    if current.disruption_id != trigger.disruption_id:
        return None, None
    persona = cfg.personas[index]
    return (
        burden.onset_increase(persona, current.severity, current.distance, cfg.reach),
        burden.raw_increase(persona, current.severity, current.distance, cfg.reach),
    )


# --- Apply -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Channel:
    """What the burden channel did with an applied decision: the level after the D16 clamp
    and the burden actually charged."""

    level: float
    charged: float


@dataclass(frozen=True)
class Applied:
    decided: Decided
    channels: Mapping[int, Channel]


def _deliver_talk(mind: MindState, speaker: int, listener: int, utterance: str, tick: int) -> None:
    heard = f'{prompt.when(tick)}: {agent_ref(speaker)} said to you: "{utterance}"'
    mind.perceive(Perception(listener, tick, MemoryKind.CONVERSATION, heard, source_agent=speaker))
    mind.remember(listener, tick, MemoryKind.CONVERSATION, heard, source_agent=speaker)
    said = f'{prompt.when(tick)}: you said to {agent_ref(listener)}: "{utterance}"'
    mind.remember(speaker, tick, MemoryKind.CONVERSATION, said, source_agent=listener)
    mind.agent(listener).inbox.append(
        Trigger(listener, TriggerKind.CONVERSATION, tick, source_agent=speaker, detail=heard)
    )
    mind.adjust_trust(speaker, listener, mind_module.TALK_TRUST)
    mind.adjust_trust(listener, speaker, mind_module.TALK_TRUST)


def _deliver_news(
    cfg: WorldConfig,
    state: WorldState,
    perceived: Perceived,
    mind: MindState,
    speaker_index: int,
    listener: int,
    utterance: str,
    tick: int,
) -> None:
    speaker = state.agents[speaker_index].agent_id
    about = perceived.current[speaker_index]
    disruption_id = about.disruption_id if about is not None else None
    inbox = mind.agent(listener).inbox
    if any(
        t.kind == TriggerKind.NEWS
        and t.origin_tick == tick
        and t.source_agent == speaker
        and t.disruption_id == disruption_id
        for t in inbox
    ):
        return
    fact = ""
    if about is not None:
        d = _disruption(cfg, about.disruption_id)
        listener_index = next(k for k, b in enumerate(state.agents) if b.agent_id == listener)
        distance = anchor_distance(cfg.city, cfg.anchors(listener_index), d)
        fact = (
            f" a {prompt.severity_word(d.severity)} {KIND_WORDS[d.kind]},"
            f" {_from_anchors(distance)}."
        )
    line = f'{prompt.when(tick)}: {agent_ref(speaker)} shared news:{fact} They said: "{utterance}"'
    mind.perceive(
        Perception(
            listener, tick, MemoryKind.NEWS, line, source_agent=speaker, disruption_id=disruption_id
        )
    )
    mind.remember(
        listener, tick, MemoryKind.NEWS, line, source_agent=speaker, disruption_id=disruption_id
    )
    passed = f'{prompt.when(tick)}: you passed news to {agent_ref(listener)}: "{utterance}"'
    mind.remember(
        speaker, tick, MemoryKind.NEWS, passed, source_agent=listener, disruption_id=disruption_id
    )
    inbox.append(
        Trigger(
            listener,
            TriggerKind.NEWS,
            tick,
            disruption_id=disruption_id,
            source_agent=speaker,
            detail=line,
        )
    )
    mind.adjust_trust(listener, speaker, mind_module.NEWS_TRUST)


def apply_outcomes(
    cfg: WorldConfig,
    state: WorldState,
    perceived: Perceived,
    mind: MindState,
    outcomes: Sequence[CallOutcome],
    *,
    charge_to_level: bool = True,
) -> Applied:
    """Apply this tick's call outcomes: every reflection first (so its memory precedes all
    memories this tick's decisions write, and the next reflection sees them), then the
    decisions in agent-id order; then each agent's trip target for this tick.

    `charge_to_level`: a disruption reply raises burden at most up to its level (the model's
    upset is how bothered the agent is now, not an increment). False for the rule-based
    provider, whose answer is the distance rule's increment, so it stays Stage 2's rule."""
    tick = perceived.tick
    index_of = {a.agent_id: k for k, a in enumerate(state.agents)}
    delta: dict[int, float] = {}
    charged: dict[int, float] = {}
    channels: dict[int, Channel] = {}
    order = {CallKind.REFLECT: 0, CallKind.DECIDE: 1}
    for out in sorted(outcomes, key=lambda o: (order[o.call_kind], o.agent_id)):
        aid, i = out.agent_id, index_of[out.agent_id]
        m = mind.agent(aid)
        result = out.result
        if out.call_kind == CallKind.REFLECT:
            if isinstance(result, ValidatedReflection):
                mind.remember(
                    aid, tick, MemoryKind.REFLECTION, f"{prompt.when(tick)}: {result.text}"
                )
            continue
        if not isinstance(result, ValidatedDecision):
            if out.requeue is not None:
                m.requeue = out.requeue
            continue
        trigger = out.trigger
        current = perceived.current[i]
        if (
            trigger is not None
            and trigger.kind in BURDEN_TRIGGERS
            and current is not None
            and current.disruption_id == trigger.disruption_id
        ):
            dband = burden.distance_band(current.distance, current.severity, cfg.reach)
            assert dband is not None
            if MODEL_BAND_LIMITS:
                level = burden.clamp_level(cfg.personas[i], result.upset, current.severity, dband)
            else:
                level = burden.cap_level(result.upset, dband)
            d, c = burden.charge(perceived.charges[i].charged, level)
            # A disruption reply raises burden up to its level, never on top of what jams or an
            # earlier disruption left (decided 2026-11-11), so stacked charges cannot pin an
            # agent at the ceiling. Under the tuned rules (2026-12-03) it adds on top instead:
            # the hold keeps only the disruption's own charge, so traffic upset still fades.
            if charge_to_level and not cfg.tuning.reply_on_top:
                d = min(d, max(0.0, level - perceived.recovered[i]))
            delta[aid], charged[aid] = d, c
            channels[aid] = Channel(level, d)
            if result.upset > 0:
                m.charged.add(current.disruption_id)
        elif trigger is not None and trigger.kind == TriggerKind.DELAY:
            # Being stuck counts: the reply raises burden to its level (decided 2026-11-06).
            # Under the tuned rules a hold-up while a disruption still reaches the agent adds a
            # share of it on top instead, so repeated hold-ups build up (2026-12-01).
            level = burden.delay_level(result.upset)
            stack = cfg.tuning.delay_stack
            if current is None:
                stack = cfg.tuning.everyday_stack
            if stack > 0:
                d = stack * level * (1.0 - perceived.recovered[i])  # less as it nears 1
            else:
                d = burden.delay_increase(result.upset, perceived.recovered[i])
            delta[aid] = d
            channels[aid] = Channel(level, d)
        if result.action == Action.TALK_TO and result.target is not None and result.utterance:
            _deliver_talk(mind, aid, result.target, result.utterance, tick)
        elif result.action == Action.SHARE_NEWS and result.target is not None and result.utterance:
            _deliver_news(cfg, state, perceived, mind, i, result.target, result.utterance, tick)
        elif result.action == Action.MOVE_TO and result.target is not None:
            m.move_to = result.target
            role = place_role(cfg, i, result.target)
            mind.remember(
                aid,
                tick,
                MemoryKind.OBSERVATION,
                f"{prompt.when(tick)}: you decided to go to {place_ref(result.target)} ({role})"
                " on your next trip.",
            )
        elif result.action == Action.AVOID and result.target is not None:
            m.avoid[result.target] = tick + AVOID_TICKS - 1
            role = place_role(cfg, i, result.target)
            mind.remember(
                aid,
                tick,
                MemoryKind.OBSERVATION,
                f"{prompt.when(tick)}: you decided to stay away from {place_ref(result.target)}"
                f" ({role}) for two days.",
            )
    targets = trip_targets(cfg, state, perceived, mind)
    return Applied(Decided(delta=delta, charged=charged, targets=targets), channels)


def trip_targets(
    cfg: WorldConfig, state: WorldState, perceived: Perceived, mind: MindState
) -> dict[int, int]:
    """This tick's trip targets that differ from the routine: a pending move_to (consumed
    by the first day trip, U7) and avoided places remapped to the nearest open place of the
    same kind. Expired avoidances are dropped. None at night."""
    tick = perceived.tick
    for a in state.agents:
        m = mind.agent(a.agent_id)
        for place in [p for p, until in m.avoid.items() if until < tick]:
            del m.avoid[place]
    if phase_of(tick) == Phase.NIGHT:
        return {}
    roads = perceived.world.roads
    targets: dict[int, int] = {}
    for i, a in enumerate(state.agents):
        m = mind.agent(a.agent_id)
        routine = routine_target(cfg, i, a.agent_id, tick)
        target = routine
        if m.move_to is not None:
            target, m.move_to = m.move_to, None
        avoided = frozenset(m.avoid)
        home = cfg.destinations[i].home
        if target is not None and target in avoided and target != home:
            remapped = open_destination(
                cfg.city, target, Roads(roads.blocked, roads.slow, roads.closed | avoided)
            )
            if remapped is not None:
                target = remapped
        if target is not None and target != routine:
            targets[a.agent_id] = target
    return targets


def settle(mind: MindState, out: TickOutput) -> None:
    """After resolve: remember each agent's lost steps for the next tick's delay trigger."""
    for row in out.agents:
        mind.agent(row.agent_id).last_lost = row.lost
