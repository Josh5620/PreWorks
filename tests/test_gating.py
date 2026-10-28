from collections import Counter

import pytest

from sandbox.core.gating import (
    CAPPED,
    DEBOUNCED,
    DELAY_DEBOUNCE,
    SOCIAL_DEBOUNCE,
    SUPERSEDED,
    cap_for,
    debounce_group,
    gate,
    is_capped,
    is_requeue,
    reflections_due,
)
from sandbox.domain.decision import (
    EVENT_TRIGGERS,
    REQUEUE_ATTEMPT,
    TRIGGER_PRIORITY,
    Trigger,
    TriggerKind,
)
from sandbox.domain.rng import stream

K = TriggerKind


def trig(agent, kind, origin=10, attempt=1, disruption=None, source=None, detail=""):
    return Trigger(
        agent_id=agent,
        kind=kind,
        origin_tick=origin,
        attempt=attempt,
        disruption_id=disruption,
        source_agent=source,
        detail=detail,
    )


def run(triggers, tick=10, seed=1, n_agents=40, clocks=None):
    return gate(triggers, tick=tick, seed=seed, n_agents=n_agents, clocks=clocks or {})


def accounted(result):
    return Counter(result.served) + Counter(t for t, _ in result.dropped)


@pytest.mark.expected("cap")
@pytest.mark.parametrize(
    "n, cap", [(0, 0), (1, 1), (3, 1), (4, 2), (10, 3), (39, 12), (40, 12), (41, 13), (100, 30)]
)
def test_cap_is_ceil_of_thirty_percent(n, cap):
    """cap_for(n) is ceil(0.3 x n) in integer arithmetic: 12 for 40 agents, 13 for 41."""
    assert cap_for(n) == cap


def test_cap_rejects_a_negative_population():
    """cap_for raises ValueError for a negative number of agents."""
    with pytest.raises(ValueError):
        cap_for(-1)


@pytest.mark.expected("group")
@pytest.mark.parametrize(
    "kind, group",
    [
        (K.DELAY, "delay"),
        (K.NEWS, "social"),
        (K.CONVERSATION, "social"),
        (K.ONSET, None),
        (K.CHANGE, None),
        (K.ENDED, None),
        (K.ROUTINE, None),
    ],
)
def test_debounce_groups(kind, group):
    """Delay debounces as "delay", news and conversation share "social", others have none."""
    assert debounce_group(kind) == group


def test_one_agent_with_every_kind_is_served_its_onset():
    """An agent with one trigger of every kind is served the onset; the other six are
    dropped as superseded."""
    triggers = [trig(1, kind) for kind in reversed(TRIGGER_PRIORITY)]
    result = run(triggers)
    assert result.served == (trig(1, K.ONSET),)
    assert sorted(r for _, r in result.dropped) == [SUPERSEDED] * 6


@pytest.mark.parametrize(
    "higher, lower", list(zip(TRIGGER_PRIORITY, TRIGGER_PRIORITY[1:], strict=False))
)
def test_priority_order_between_neighbouring_kinds(higher, lower):
    """Of two triggers of adjacent priority, the higher one is served whichever comes
    first in the input."""
    for triggers in ([trig(1, lower), trig(1, higher)], [trig(1, higher), trig(1, lower)]):
        result = run(triggers)
        assert result.served == (trig(1, higher),)
        assert result.dropped == ((trig(1, lower), SUPERSEDED),)


def test_earlier_origin_tick_wins_between_equal_kinds():
    """Two news triggers for one agent: the one from the earlier origin tick is served."""
    late, early = trig(1, K.NEWS, origin=9, source=4), trig(1, K.NEWS, origin=8, source=5)
    assert run([late, early]).served == (early,)


def test_source_agent_breaks_ties_with_none_last():
    """Equal kind and origin: the lower source agent is served and None comes last."""
    a, b, c = trig(1, K.NEWS, source=None), trig(1, K.NEWS, source=7), trig(1, K.NEWS, source=3)
    assert run([a, b, c]).served == (c,)


def test_requeue_beats_an_onset():
    """A D7 re-queue (attempt 3) is served ahead of a fresh onset for the same agent."""
    requeue = trig(1, K.CONVERSATION, origin=9, attempt=REQUEUE_ATTEMPT, source=2)
    onset = trig(1, K.ONSET, disruption=1)
    result = run([onset, requeue])
    assert result.served == (requeue,)
    assert result.dropped == ((onset, SUPERSEDED),)


def test_requeue_is_never_debounced():
    """A re-queued delay is served even though a delay was served to the agent last tick."""
    requeue = trig(1, K.DELAY, origin=9, attempt=REQUEUE_ATTEMPT)
    result = run([requeue], tick=10, clocks={(1, "delay"): 9})
    assert result.served == (requeue,)


def test_requeues_are_never_capped():
    """Twenty re-queued news triggers in a population of 20 (cap 6) are all served."""
    triggers = [trig(a, K.NEWS, origin=9, attempt=REQUEUE_ATTEMPT, source=0) for a in range(20)]
    result = run(triggers, n_agents=20)
    assert len(result.served) == 20 and not result.dropped


@pytest.mark.parametrize("event", sorted(EVENT_TRIGGERS))
def test_events_are_never_capped(event):
    """With the cap binding (40 agents, cap 12; 20 with news), all 20 agents with an onset,
    change or ended trigger are served it, and exactly 12 of the 20 news agents."""
    triggers = [trig(a, event, disruption=1) for a in range(20)]
    triggers += [trig(a, K.NEWS, source=99) for a in range(20, 40)]
    result = run(triggers, n_agents=40)
    kinds = Counter(t.kind for t in result.served)
    assert kinds == {event: 20, K.NEWS: 12}
    assert [t.kind for t in result.dropped_for(CAPPED)] == [K.NEWS] * 8


def test_routine_is_never_capped():
    """With the cap binding (50 agents, cap 15; 20 with delay), all 30 routine-only agents
    are served routine and exactly 15 of the 20 delay agents their delay."""
    triggers = [trig(a, K.ROUTINE) for a in range(30)]
    triggers += [trig(a, K.DELAY) for a in range(30, 50)]
    result = run(triggers, n_agents=50)
    kinds = Counter(t.kind for t in result.served)
    assert kinds == {K.ROUTINE: 30, K.DELAY: 15}
    assert len(result.dropped_for(CAPPED)) == 5


@pytest.mark.expected("served")
@pytest.mark.parametrize("tick, served", [(10, False), (11, False), (13, False), (14, True)])
def test_delay_debounce_window(tick, served):
    """After a delay is served at tick 10, delays are debounced while fewer than 4 ticks
    have passed (ticks 10-13) and served again from tick 14."""
    assert DELAY_DEBOUNCE == 4
    result = run([trig(1, K.DELAY, origin=tick - 1)], tick=tick, clocks={(1, "delay"): 10})
    assert bool(result.served) is served
    if not served:
        assert result.dropped[0][1] == DEBOUNCED


@pytest.mark.expected("served")
@pytest.mark.parametrize(
    "kind, tick, served",
    [
        (K.NEWS, 11, False),
        (K.NEWS, 12, True),
        (K.CONVERSATION, 11, False),
        (K.CONVERSATION, 12, True),
    ],
)
def test_social_debounce_window(kind, tick, served):
    """After news or conversation is served at tick 10, both are debounced at tick 11 and
    served again from tick 12 (they share the social clock)."""
    assert SOCIAL_DEBOUNCE == 2
    result = run([trig(1, kind, source=2)], tick=tick, clocks={(1, "social"): 10})
    assert bool(result.served) is served
    assert result.dropped == (() if served else ((trig(1, kind, source=2), DEBOUNCED),))


def test_debounce_does_not_cross_groups():
    """A recent delay clock does not debounce news, and a recent social clock does not
    debounce a delay."""
    news, delay = trig(1, K.NEWS, source=2), trig(2, K.DELAY)
    result = run([news, delay], tick=10, clocks={(1, "delay"): 9, (2, "social"): 9})
    assert result.served == (news, delay)


def test_debounced_trigger_lets_the_next_one_through():
    """A debounced news trigger does not block the same agent's delay trigger."""
    news, delay = trig(1, K.NEWS, source=2), trig(1, K.DELAY)
    result = run([news, delay], tick=10, clocks={(1, "social"): 9})
    assert result.served == (delay,)
    assert result.dropped == ((news, DEBOUNCED),)


def test_served_triggers_set_their_debounce_clocks():
    """Served news and delay return (agent, group, tick) clocks; onset and routine none."""
    triggers = [trig(1, K.NEWS, source=2), trig(2, K.DELAY), trig(3, K.ONSET), trig(4, K.ROUTINE)]
    result = run(triggers, tick=12)
    assert result.clocks == ((1, "social", 12), (2, "delay", 12))


def test_cap_keeps_exactly_cap_and_is_deterministic():
    """Twenty agents with news in a population of 20 (cap 6): exactly 6 are served and 14
    dropped "cap", and the same seed and tick give the same choice."""
    triggers = [trig(a, K.NEWS, source=99) for a in range(20)]
    first = run(triggers, n_agents=20, seed=5, tick=30)
    again = run(list(reversed(triggers)), n_agents=20, seed=5, tick=30)
    assert len(first.served) == cap_for(20) == 6
    assert len(first.dropped_for(CAPPED)) == 14
    assert first == again


def test_cap_choice_depends_on_seed_and_tick():
    """Different seeds or ticks pick different agents to keep: the shuffle is live."""
    triggers = [trig(a, K.DELAY) for a in range(20)]
    picks = {
        tuple(t.agent_id for t in run(triggers, n_agents=20, seed=s, tick=t).served)
        for s in range(1, 4)
        for t in (10, 11)
    }
    assert len(picks) > 1


def test_cap_falls_back_to_routine():
    """In full activation, 20 agents with news and routine (cap 6): 6 are served news and
    14 are served routine; those 14 news are dropped "cap" and only the 6 news agents'
    routine triggers are superseded."""
    triggers = [t for a in range(20) for t in (trig(a, K.NEWS, source=99), trig(a, K.ROUTINE))]
    result = run(triggers, n_agents=20)
    kinds = Counter(t.kind for t in result.served)
    assert kinds == {K.NEWS: 6, K.ROUTINE: 14}
    assert [t.kind for t in result.dropped_for(CAPPED)] == [K.NEWS] * 14
    news_agents = sorted(t.agent_id for t in result.served if t.kind == K.NEWS)
    superseded = result.dropped_for(SUPERSEDED)
    assert [(t.agent_id, t.kind) for t in superseded] == [(a, K.ROUTINE) for a in news_agents]


def test_cap_counts_only_capped_candidates():
    """Twelve onsets do not use up the cap: with 12 delays more in a population of 20
    (cap 6), 12 onsets and 6 delays are served."""
    triggers = [trig(a, K.ONSET, disruption=1) for a in range(12)]
    triggers += [trig(a, K.DELAY) for a in range(12, 24)]
    result = run(triggers, n_agents=20)
    kinds = Counter(t.kind for t in result.served)
    assert kinds == {K.ONSET: 12, K.DELAY: 6}


def test_served_and_dropped_follow_agent_order_whatever_the_input_order():
    """Served triggers are in agent-id order and the result does not depend on the
    order of the input."""
    triggers = [trig(5, K.NEWS, source=1), trig(2, K.ONSET), trig(9, K.DELAY), trig(2, K.DELAY)]
    result = run(triggers)
    assert [t.agent_id for t in result.served] == [2, 5, 9]
    assert run(list(reversed(triggers))) == result


def test_duplicate_triggers_are_each_accounted_once():
    """Two equal delay triggers for one agent: one is served, the other superseded."""
    a, b = trig(1, K.DELAY), trig(1, K.DELAY)
    result = run([a, b])
    assert len(result.served) == 1
    assert accounted(result) == Counter([a, b])


def test_reflections_periodic_on_the_night_tick():
    """At tick 7 (tick % 8 == 7) agents with at least one new memory reflect; at tick 6
    and tick 3 nobody does."""
    kwargs = dict(agents=[1, 2, 3], last_reflection={}, new_counts={1: 2, 2: 0}, ended_charged=())
    assert reflections_due(7, **kwargs) == (1,)
    assert reflections_due(15, **kwargs) == (1,)
    assert reflections_due(6, **kwargs) == ()
    assert reflections_due(3, **kwargs) == ()


@pytest.mark.expected("due")
@pytest.mark.parametrize("last, due", [(None, True), (7, False), (6, True), (2, True)])
def test_reflections_on_an_ended_disruption(last, due):
    """At tick 10, an agent whose charging disruption ended reflects if it never has or
    last did at least 4 ticks ago (tick 6 or earlier)."""
    result = reflections_due(
        10, agents=[4], last_reflection={4: last}, new_counts={}, ended_charged=[4]
    )
    assert result == ((4,) if due else ())


def test_reflections_are_sorted_unique_and_in_the_population():
    """An agent due both ways appears once, the result is sorted, and ids outside the
    population are ignored."""
    result = reflections_due(
        23,
        agents=[9, 3, 5],
        last_reflection={3: None},
        new_counts={9: 1, 3: 4},
        ended_charged=[3, 3, 42],
    )
    assert result == (3, 9)


def _random_tick(rng):
    n_agents = rng.randint(1, 40)
    kinds = list(TriggerKind)
    triggers = []
    for _ in range(rng.randint(0, 3 * n_agents)):
        agent = rng.randrange(n_agents)
        attempt = REQUEUE_ATTEMPT if rng.random() < 0.1 else 1
        triggers.append(
            trig(
                agent,
                rng.choice(kinds),
                origin=rng.randint(5, 10),
                attempt=attempt,
                disruption=rng.choice([None, 1, 2]),
                source=rng.choice([None, rng.randrange(n_agents)]),
            )
        )
    clocks = {
        (a, g): rng.randint(0, 10)
        for a in range(n_agents)
        for g in ("delay", "social")
        if rng.random() < 0.3
    }
    return triggers, n_agents, clocks


def test_gate_invariants_on_random_ticks():
    """Over 100 seeded random ticks: at most one trigger served per agent; every input
    trigger appears exactly once in served or dropped; no event or re-queue is ever capped
    or debounced, and an agent with exactly one of them is served it; capped kinds served
    never exceed the cap; and the result does not depend on the input order."""
    rng = stream(2026, "test:gate-property")
    for case in range(100):
        triggers, n_agents, clocks = _random_tick(rng)
        result = gate(triggers, tick=10, seed=case, n_agents=n_agents, clocks=clocks)
        served_agents = [t.agent_id for t in result.served]
        assert served_agents == sorted(set(served_agents)), case
        assert accounted(result) == Counter(triggers), case
        for t, reason in result.dropped:
            assert reason in (SUPERSEDED, CAPPED, DEBOUNCED), case
            if t.kind in EVENT_TRIGGERS or is_requeue(t):
                assert reason == SUPERSEDED, case
        for agent in set(t.agent_id for t in triggers):
            firm = [
                t
                for t in triggers
                if t.agent_id == agent and (t.kind in EVENT_TRIGGERS or is_requeue(t))
            ]
            if len(firm) == 1:
                assert firm[0] in result.served, case
        assert sum(is_capped(t) for t in result.served) <= cap_for(n_agents), case
        shuffled = list(triggers)
        rng.shuffle(shuffled)
        again = gate(shuffled, tick=10, seed=case, n_agents=n_agents, clocks=clocks)
        assert again == result, case
