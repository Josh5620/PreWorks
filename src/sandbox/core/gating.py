"""Gating: which agents call the model this tick, and which agents reflect (FR-09, BD2).

Each agent is served at most one trigger per tick. Triggers are first debounced (delay
every 4 ticks, news and conversation every 2), then each agent's best trigger is chosen in
the order of TRIGGER_PRIORITY, with D7 re-queues ahead of everything. Events, re-queues
and routine are never capped; news, conversation and delay are capped at ceil(0.3 x agents)
per tick. Over the cap, a seeded shuffle of the agent ids picks who keeps their call; the
rest fall back to a trigger that is not capped (routine, in full activation) or are dropped
and counted (council verdict 2026-10-28: simple drop-and-count). Gating itself never
carries a trigger over; because the mock count showed the cap binding on more than 5% of
ticks, the caller puts capped news and conversation back in the inbox once
(`core.apply.carry_over`).

Every input trigger comes back exactly once, served or dropped with a reason, so the
`triggers` table can record all of them. Pure: randomness only from a named seeded stream.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sandbox.domain.decision import (
    CAPPED_TRIGGERS,
    REQUEUE_ATTEMPT,
    TRIGGER_PRIORITY,
    Trigger,
    TriggerKind,
)
from sandbox.domain.rng import stream

CAP_FRACTION = 0.3  # the cap is ceil(CAP_FRACTION x agents), computed in integers
DELAY_MIN_LOST = 4  # lost steps on the last trip that make a delay trigger
DELAY_DEBOUNCE = 4  # ticks between two served delay triggers for one agent
SOCIAL_DEBOUNCE = 2  # ticks between two served news or conversation triggers
REFLECT_EVERY = 8  # periodic reflection every two days, on the night tick
EVENT_REFLECT_GAP = 4  # an ended-disruption reflection waits this long after the last one

DELAY_GROUP = "delay"
SOCIAL_GROUP = "social"
DEBOUNCE_TICKS: dict[str, int] = {DELAY_GROUP: DELAY_DEBOUNCE, SOCIAL_GROUP: SOCIAL_DEBOUNCE}

# Reasons a trigger is dropped.
SUPERSEDED = "superseded"  # the agent had a better trigger this tick
CAPPED = "cap"  # over the per-tick cap and no uncapped trigger to fall back to
DEBOUNCED = "debounced"  # the agent was served one of this group too recently


def cap_for(n_agents: int) -> int:
    """ceil(0.3 x n_agents) in integer arithmetic: 12 for 40 agents."""
    if n_agents < 0:
        raise ValueError(f"the number of agents cannot be negative, got {n_agents}")
    return (3 * n_agents + 9) // 10


def debounce_group(kind: TriggerKind) -> str | None:
    """ "delay" for delay triggers, "social" for news and conversation, else None."""
    if kind == TriggerKind.DELAY:
        return DELAY_GROUP
    if kind in (TriggerKind.NEWS, TriggerKind.CONVERSATION):
        return SOCIAL_GROUP
    return None


def is_requeue(trigger: Trigger) -> bool:
    return trigger.attempt == REQUEUE_ATTEMPT


def is_capped(trigger: Trigger) -> bool:
    """Counted against the per-tick cap: news, conversation and delay, unless re-queued."""
    return trigger.kind in CAPPED_TRIGGERS and not is_requeue(trigger)


def _none_last(value: int | None) -> tuple[int, int]:
    return (1, 0) if value is None else (0, value)


def trigger_order(trigger: Trigger) -> tuple:
    """Sort key for one agent's triggers, best first: re-queues, then TRIGGER_PRIORITY,
    then the earlier origin tick, then disruption id and source agent (None last), then
    the detail text, so that the order never depends on the order of the input."""
    return (
        0 if is_requeue(trigger) else 1,
        TRIGGER_PRIORITY.index(trigger.kind),
        trigger.origin_tick,
        _none_last(trigger.disruption_id),
        _none_last(trigger.source_agent),
        trigger.detail,
        trigger.attempt,
    )


@dataclass(frozen=True)
class GateResult:
    """One tick's gating.

    `served` holds at most one trigger per agent, in agent-id order. `dropped` holds every
    other input trigger with its reason ("superseded", "cap" or "debounced"), in agent-id
    order. `clocks` holds (agent, group, tick) for each served trigger that has a debounce
    group, for the caller to store as that agent's new debounce clock.
    """

    served: tuple[Trigger, ...]
    dropped: tuple[tuple[Trigger, str], ...]
    clocks: tuple[tuple[int, str, int], ...]

    def dropped_for(self, reason: str) -> tuple[Trigger, ...]:
        return tuple(t for t, r in self.dropped if r == reason)


def _debounced(trigger: Trigger, tick: int, clocks: Mapping[tuple[int, str], int]) -> bool:
    if is_requeue(trigger):
        return False
    group = debounce_group(trigger.kind)
    if group is None:
        return False
    last = clocks.get((trigger.agent_id, group))
    return last is not None and tick - last < DEBOUNCE_TICKS[group]


def gate(
    triggers: Sequence[Trigger],
    *,
    tick: int,
    seed: int,
    n_agents: int,
    clocks: Mapping[tuple[int, str], int],
) -> GateResult:
    """Serve at most one trigger per agent this tick.

    1. Debounce: a news, conversation or delay trigger whose group was served to the
       agent fewer than its debounce ticks ago is dropped "debounced". Re-queues never are.
    2. Each agent's remaining triggers are ordered by `trigger_order`; the first is the
       agent's candidate.
    3. If more agents than cap_for(n_agents) have a capped candidate, a seeded shuffle of
       their sorted ids (stream(seed, "gate:<tick>")) keeps the first `cap`; each of the
       others falls back to its best trigger that is not capped, or loses its call.
    4. The candidate that lost to the cap is dropped "cap"; every other trigger that was
       not served is dropped "superseded".
    """
    by_agent: dict[int, list[Trigger]] = {}
    dropped: list[tuple[Trigger, str]] = []
    for trigger in triggers:
        if _debounced(trigger, tick, clocks):
            dropped.append((trigger, DEBOUNCED))
        else:
            by_agent.setdefault(trigger.agent_id, []).append(trigger)

    ordered = {agent: sorted(ts, key=trigger_order) for agent, ts in by_agent.items()}
    chosen = {agent: ts[0] for agent, ts in ordered.items()}

    over_cap: list[int] = []
    capped_agents = sorted(agent for agent, t in chosen.items() if is_capped(t))
    cap = cap_for(n_agents)
    if len(capped_agents) > cap:
        shuffled = list(capped_agents)
        stream(seed, f"gate:{tick}").shuffle(shuffled)
        over_cap = sorted(shuffled[cap:])

    lost_to_cap: dict[int, Trigger] = {}
    for agent in over_cap:
        lost_to_cap[agent] = chosen.pop(agent)
        fallback = next((t for t in ordered[agent] if not is_capped(t)), None)
        if fallback is not None:
            chosen[agent] = fallback

    for agent in sorted(ordered):
        cap_loss = lost_to_cap.get(agent)
        served = chosen.get(agent)
        for trigger in ordered[agent]:
            if trigger is served:
                served = None  # mark only the one object, even if an equal trigger repeats
            elif trigger is cap_loss:
                dropped.append((trigger, CAPPED))
                cap_loss = None
            else:
                dropped.append((trigger, SUPERSEDED))

    served_triggers = tuple(chosen[agent] for agent in sorted(chosen))
    new_clocks = tuple(
        (t.agent_id, group, tick)
        for t in served_triggers
        if (group := debounce_group(t.kind)) is not None
    )
    dropped.sort(key=lambda item: (item[0].agent_id, trigger_order(item[0]), item[1]))
    return GateResult(served=served_triggers, dropped=tuple(dropped), clocks=new_clocks)


def reflections_due(
    tick: int,
    *,
    agents: Sequence[int],
    last_reflection: Mapping[int, int | None],
    new_counts: Mapping[int, int],
    ended_charged: Iterable[int],
) -> tuple[int, ...]:
    """The agents that reflect this tick, sorted and unique.

    Periodic: on the night tick where tick % 8 == 7, every agent with at least one new
    memory since its last reflection. On an event: every agent in `ended_charged` (a
    disruption that charged it has ended) whose last reflection is None or at least 4
    ticks ago. Agents not in `agents` are ignored.
    """
    population = set(agents)
    due: set[int] = set()
    if tick % REFLECT_EVERY == REFLECT_EVERY - 1:
        due.update(a for a in population if new_counts.get(a, 0) >= 1)
    for agent in ended_charged:
        if agent not in population:
            continue
        last = last_reflection.get(agent)
        if last is None or tick - last >= EVENT_REFLECT_GAP:
            due.add(agent)
    return tuple(sorted(due))
