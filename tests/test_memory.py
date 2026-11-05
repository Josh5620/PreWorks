import pytest

from sandbox.domain.decision import TriggerKind
from sandbox.domain.memory import (
    IMPORTANCE,
    MAX_AGE,
    RECENCY,
    RECENCY_DECAY,
    TRIGGER_MEMORY_KIND,
    W_IMPORTANCE,
    W_RECENCY,
    W_RELEVANCE,
    MemoryKind,
    MemoryRecord,
    RetrievalQuery,
    dedup_key,
    normalise_content,
    rank,
    recency,
    relevance,
    score,
)


def memory(memory_id=0, tick=0, kind=MemoryKind.REFLECTION, source=None, disruption=None, imp=None):
    return MemoryRecord(
        memory_id=memory_id,
        agent_id=1,
        tick=tick,
        kind=kind,
        content=f"memory {memory_id}",
        importance=IMPORTANCE[kind] if imp is None else imp,
        source_agent=source,
        disruption_id=disruption,
    )


def query(tick=10, trigger="routine", disruption=None, nearby=(), trusted=()):
    return RetrievalQuery(tick, trigger, disruption, frozenset(nearby), frozenset(trusted))


# --- Recency ----------------------------------------------------------------------------


def test_recency_table_is_built_by_repeated_multiplication():
    """RECENCY has MAX_AGE + 1 entries, starts at exactly 1.0, and each entry is exactly the
    previous one times 0.92 (and within 1e-12 of 0.92 ** k)."""
    assert len(RECENCY) == MAX_AGE + 1
    assert RECENCY[0] == 1.0
    for k in range(1, MAX_AGE + 1):
        assert RECENCY[k] == RECENCY[k - 1] * RECENCY_DECAY
        assert RECENCY[k] == pytest.approx(RECENCY_DECAY**k, rel=1e-12)


def test_recency_is_strictly_decreasing_and_positive():
    """Every older age scores strictly lower than a newer one, and never reaches 0."""
    assert all(a > b for a, b in zip(RECENCY, RECENCY[1:], strict=False))
    assert RECENCY[MAX_AGE] > 0


@pytest.mark.expected("expected")
@pytest.mark.parametrize("age, expected", [(0, 1.0), (1, 0.92), (2, 0.92 * 0.92)])
def test_recency_of_young_memories(age, expected):
    """A new memory scores 1, one a tick old 0.92, two ticks old 0.92 x 0.92."""
    assert recency(age) == expected


@pytest.mark.parametrize("age", [MAX_AGE, MAX_AGE + 1, 10_000])
def test_recency_is_flat_beyond_max_age(age):
    """Any age from MAX_AGE on scores RECENCY[MAX_AGE]."""
    assert recency(age) == RECENCY[MAX_AGE]


def test_negative_age_is_rejected():
    """A memory cannot be from the future: a negative age is a ValueError."""
    with pytest.raises(ValueError, match="negative"):
        recency(-1)


# --- Relevance --------------------------------------------------------------------------


def test_trigger_memory_kind_covers_every_trigger_kind():
    """TRIGGER_MEMORY_KIND has exactly one entry per TriggerKind value, with the decided
    pairs: events -> event, news -> news, conversation -> conversation, delay ->
    observation, routine -> none."""
    assert set(TRIGGER_MEMORY_KIND) == {k.value for k in TriggerKind}
    assert TRIGGER_MEMORY_KIND == {
        "onset": MemoryKind.EVENT,
        "change": MemoryKind.EVENT,
        "ended": MemoryKind.EVENT,
        "news": MemoryKind.NEWS,
        "conversation": MemoryKind.CONVERSATION,
        "delay": MemoryKind.OBSERVATION,
        "routine": None,
    }


def test_query_takes_a_trigger_kind_member_and_rejects_unknown_kinds():
    """A TriggerKind member is stored as its plain value; an unknown kind is a ValueError."""
    q = RetrievalQuery(3, TriggerKind.NEWS, None, frozenset(), frozenset())
    assert q.trigger_kind == "news" and type(q.trigger_kind) is str
    with pytest.raises(ValueError, match="trigger kind"):
        RetrievalQuery(3, "gossip", None, frozenset(), frozenset())


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "mem, q, expected",
    [
        pytest.param(memory(), query(), 0.0, id="nothing-matches"),
        pytest.param(memory(disruption=7), query(disruption=7), 0.25, id="1-disruption-on"),
        pytest.param(memory(disruption=7), query(disruption=8), 0.0, id="1-other-disruption"),
        pytest.param(memory(), query(disruption=None), 0.0, id="1-none-is-not-a-match"),
        pytest.param(memory(source=5), query(nearby={5}), 0.25, id="2-source-nearby"),
        pytest.param(memory(source=5), query(nearby={6}), 0.0, id="2-source-not-nearby"),
        pytest.param(memory(source=5), query(trusted={5}), 0.25, id="3-source-trusted"),
        pytest.param(memory(source=5), query(trusted={6}), 0.0, id="3-source-not-trusted"),
        pytest.param(memory(kind=MemoryKind.EVENT), query(trigger="onset"), 0.25, id="4-kind"),
        pytest.param(memory(kind=MemoryKind.NEWS), query(trigger="onset"), 0.0, id="4-other"),
        pytest.param(
            memory(kind=MemoryKind.NEWS, source=5, disruption=7),
            query(trigger="news", disruption=7, nearby={5}, trusted={5}),
            1.0,
            id="all-four",
        ),
        pytest.param(
            memory(kind=MemoryKind.CONVERSATION, source=5, disruption=7),
            query(trigger="conversation", disruption=7, trusted={5}),
            0.75,
            id="three-of-four",
        ),
    ],
)
def test_relevance_signals(mem, q, expected):
    """Relevance is the mean of four yes/no signals (same disruption, source nearby, source
    trusted, kind matches the trigger), so each signal alone gives 0.25."""
    assert relevance(mem, q) == expected


@pytest.mark.parametrize("kind", list(MemoryKind))
def test_routine_trigger_matches_no_memory_kind(kind):
    """For a routine trigger the kind signal is off for every memory kind."""
    assert relevance(memory(kind=kind), query(trigger="routine")) == 0.0


# --- Score and rank ---------------------------------------------------------------------


def test_weights_start_at_one():
    """The three score weights start at 1 (memory-architecture)."""
    assert (W_RECENCY, W_IMPORTANCE, W_RELEVANCE) == (1.0, 1.0, 1.0)


def test_score_is_recency_plus_importance_plus_relevance():
    """score = recency(age) + importance + relevance, for a memory 3 ticks old, of kind
    event (0.8), matching the trigger's disruption and kind (relevance 0.5)."""
    mem = memory(tick=7, kind=MemoryKind.EVENT, disruption=2)
    q = query(tick=10, trigger="onset", disruption=2)
    assert relevance(mem, q) == 0.5
    assert score(mem, q) == RECENCY[3] + 0.8 + 0.5


def test_rank_puts_the_highest_score_first():
    """A relevant recent event beats an old one and a recent routine observation; the
    result is ordered by score."""
    old_event = memory(0, tick=0, kind=MemoryKind.EVENT, disruption=1)
    observation = memory(1, tick=9, kind=MemoryKind.OBSERVATION)
    new_event = memory(2, tick=9, kind=MemoryKind.EVENT, disruption=1)
    ranked = rank([old_event, observation, new_event], query(10, "onset", disruption=1))
    assert [s.memory.memory_id for s in ranked] == [2, 0, 1]
    assert [s.score for s in ranked] == sorted((s.score for s in ranked), reverse=True)


def test_rank_breaks_exact_ties_by_newer_tick_then_higher_id():
    """Memories older than MAX_AGE share one recency, so equal kinds tie exactly: the newer
    tick goes first, then the higher memory id; input order does not matter."""
    mems = [memory(0, tick=1), memory(1, tick=2), memory(2, tick=2), memory(3, tick=1)]
    q = query(tick=2 + MAX_AGE + 10)
    assert len({score(m, q) for m in mems}) == 1
    expected = [2, 1, 3, 0]
    assert [s.memory.memory_id for s in rank(mems, q)] == expected
    assert [s.memory.memory_id for s in rank(reversed(mems), q)] == expected


@pytest.mark.expected("count")
@pytest.mark.parametrize("top_n, count", [(0, 0), (3, 3), (8, 8), (20, 10)])
def test_rank_returns_at_most_top_n(top_n, count):
    """rank keeps the best top_n of 10 memories (all of them when top_n exceeds 10)."""
    mems = [memory(i, tick=i) for i in range(10)]
    ranked = rank(mems, query(tick=10), top_n)
    assert len(ranked) == count
    assert [s.memory.memory_id for s in ranked] == list(range(9, 9 - count, -1))


def test_rank_default_is_top_8_and_rejects_negative_top_n():
    """The default keeps 8; a negative top_n is a ValueError."""
    mems = [memory(i, tick=i) for i in range(10)]
    assert len(rank(mems, query(tick=10))) == 8
    with pytest.raises(ValueError):
        rank(mems, query(tick=10), -1)


def test_rank_rejects_memories_from_after_the_query():
    """A memory from a later tick than the query is a ValueError."""
    with pytest.raises(ValueError, match="after"):
        rank([memory(0, tick=5), memory(1, tick=11)], query(tick=10))


# --- De-duplication ---------------------------------------------------------------------


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    "text, expected",
    [
        ("  Road   CLOSED near\tthe market  ", "road closed near the market"),
        ("...Road closed!!", "road closed"),
        ("“The road is shut…”", "the road is shut"),
        ("Jalan Ampang, again?", "jalan ampang, again"),
        ("  !?  ", ""),
    ],
)
def test_normalise_content(text, expected):
    """Lower case, collapse whitespace, strip punctuation (Unicode too) and whitespace from
    both ends; punctuation inside the text stays."""
    assert normalise_content(text) == expected


def test_dedup_key_ignores_case_whitespace_and_edge_punctuation():
    """Variants that differ only in case, spacing or edge punctuation share one key, a
    64-character SHA-256 hex digest."""
    base = dedup_key(1, MemoryKind.NEWS, 3, 7, "The road is closed")
    assert len(base) == 64 and int(base, 16) >= 0
    assert dedup_key(1, MemoryKind.NEWS, 3, 7, "  the ROAD is   closed. ") == base
    assert dedup_key(1, "news", 3, 7, "the road is closed") == base


def test_dedup_key_ignores_the_engine_time_stamp():
    """FR-24: the same line heard on two ticks is one memory; expected: equal keys, though
    the "Day N, phase:" stamps differ."""
    line = 'A0 said to you: "Roads are jammed again today"'
    early = dedup_key(1, MemoryKind.CONVERSATION, None, 0, f"Day 2, morning: {line}")
    late = dedup_key(1, MemoryKind.CONVERSATION, None, 0, f"Day 3, night: {line}")
    assert early == late


@pytest.mark.parametrize(
    "args",
    [
        pytest.param((1, MemoryKind.NEWS, 3, 7, "The road is open"), id="content"),
        pytest.param((2, MemoryKind.NEWS, 3, 7, "The road is closed"), id="agent"),
        pytest.param((1, MemoryKind.EVENT, 3, 7, "The road is closed"), id="kind"),
        pytest.param((1, MemoryKind.NEWS, None, 7, "The road is closed"), id="disruption"),
        pytest.param((1, MemoryKind.NEWS, 3, None, "The road is closed"), id="source"),
        pytest.param((1, MemoryKind.NEWS, 3, 7, "The road, is closed"), id="inner-punctuation"),
    ],
)
def test_dedup_key_changes_with_any_field(args):
    """Changing the content, agent, kind, disruption or source gives a different key."""
    assert dedup_key(*args) != dedup_key(1, MemoryKind.NEWS, 3, 7, "The road is closed")
