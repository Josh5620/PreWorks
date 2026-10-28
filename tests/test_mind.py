import json
from dataclasses import replace

import pytest

from sandbox.core.mind import (
    BUFFER_MAX_ITEMS,
    BUFFER_TICKS,
    CHAIN_START,
    MIND_VERSION,
    NEWS_TRUST,
    TALK_TRUST,
    TRUST_START,
    AgentMind,
    MindState,
    perception_from_dict,
    perception_to_dict,
    trigger_from_dict,
    trigger_to_dict,
)
from sandbox.domain.decision import REQUEUE_ATTEMPT, Trigger, TriggerKind
from sandbox.domain.memory import (
    IMPORTANCE,
    MemoryKind,
    Perception,
    RetrievalQuery,
    rank,
)

OBS = MemoryKind.OBSERVATION


def seen(agent_id, tick, content="traffic is slow", kind=OBS, **kw):
    return Perception(agent_id, tick, kind, content, **kw)


def rich_mind():
    """A mind with something in every checkpointed field and a few memories."""
    mind = MindState.empty([2, 0, 1, 3])
    for tick in range(6):
        mind.perceive(seen(0, tick, f"saw the queue at t{tick}", distance=tick))
    mind.perceive(seen(1, 5, "heard about the roadblock", MemoryKind.NEWS, source_agent=0))
    mind.remember(0, 1, MemoryKind.EVENT, "A roadblock went up on Jalan Ampang", disruption_id=4)
    mind.remember(1, 2, MemoryKind.NEWS, "Agent 0 says the road is shut", source_agent=0)
    mind.remember(0, 3, MemoryKind.CONVERSATION, "Talked to 1 about the queue", source_agent=1)
    mind.remember(0, 3, MemoryKind.REFLECTION, "The last two days were tiring")
    mind.remember(2, 4, OBS, "Lost four steps in traffic")
    a0 = mind.agent(0)
    a0.move_to = 301
    a0.avoid = {512: 11, 120: 9}
    a0.requeue = Trigger(0, TriggerKind.ONSET, 4, attempt=REQUEUE_ATTEMPT, disruption_id=4)
    a0.inbox = [
        Trigger(0, TriggerKind.NEWS, 5, source_agent=1, detail="The road is shut"),
        Trigger(0, TriggerKind.CONVERSATION, 5, source_agent=3, detail="Hello there"),
    ]
    a0.last_lost = 5
    a0.clocks = {"social": 4, "delay": 2}
    a0.charged = {9, 4}
    mind.adjust_trust(0, 1, TALK_TRUST)
    mind.adjust_trust(1, 0, TALK_TRUST)
    mind.adjust_trust(2, 0, 1 / 3)
    mind.adjust_trust(3, 1, -0.1 - 0.2)
    return mind


# --- Agents and layer 1 -----------------------------------------------------------------


def test_empty_mind_has_sorted_agents_and_nothing_else():
    """An empty mind lists its agents in id order, each with a blank AgentMind, and has no
    memories, trust or pending outputs; the chain starts at 64 zeros."""
    mind = MindState.empty([3, 1, 2])
    assert mind.agent_ids == (1, 2, 3)
    assert all(mind.agent(a) == AgentMind() for a in mind.agent_ids)
    assert mind.memories == () and dict(mind.trust) == {}
    assert (mind.next_memory_id, mind.chain) == (0, CHAIN_START)
    assert mind.drain_new_memories() == () and mind.drain_trust_changes() == ()


def test_unknown_and_duplicate_agents_are_rejected():
    """Asking for an agent the mind does not hold is a KeyError; duplicate ids a ValueError."""
    mind = MindState.empty([0, 1])
    with pytest.raises(KeyError):
        mind.agent(7)
    with pytest.raises(KeyError):
        mind.remember(7, 0, OBS, "something")
    with pytest.raises(ValueError):
        MindState.empty([0, 0])


def test_buffer_drops_items_older_than_buffer_ticks():
    """With one item per tick for ticks 0-9, the buffer keeps the last 4 ticks (6-9)."""
    mind = MindState.empty([0])
    for tick in range(10):
        mind.perceive(seen(0, tick, f"t{tick}"))
    assert [p.tick for p in mind.agent(0).buffer] == [6, 7, 8, 9]
    assert BUFFER_TICKS == 4


def test_buffer_keeps_at_most_the_newest_items():
    """Twenty items in one tick leave only the 12 newest, oldest first."""
    mind = MindState.empty([0])
    for i in range(20):
        mind.perceive(seen(0, 3, f"item {i}"))
    assert BUFFER_MAX_ITEMS == 12
    assert [p.content for p in mind.agent(0).buffer] == [f"item {i}" for i in range(8, 20)]


def test_perceptions_must_arrive_in_tick_order():
    """A perception from an earlier tick than the buffer's newest is a ValueError."""
    mind = MindState.empty([0])
    mind.perceive(seen(0, 5))
    with pytest.raises(ValueError, match="tick"):
        mind.perceive(seen(0, 4))


@pytest.mark.expected("ticks")
@pytest.mark.parametrize("tick, ticks", [(9, [6, 7, 8, 9]), (10, [7, 8, 9]), (8, [6, 7, 8])])
def test_recent_returns_the_last_buffer_ticks(tick, ticks):
    """recent(tick) gives the items with tick - 4 < item tick <= tick, oldest first."""
    mind = MindState.empty([0])
    for t in range(10):
        mind.perceive(seen(0, t, f"t{t}"))
    assert [p.tick for p in mind.recent(0, tick)] == ticks


# --- Layer 2 ----------------------------------------------------------------------------


def test_remember_assigns_sequential_ids_and_kind_importance():
    """Memories take ids 0, 1, 2 ... across all agents, and their kind's fixed importance."""
    mind = MindState.empty([0, 1])
    kinds = [MemoryKind.EVENT, OBS, MemoryKind.NEWS, MemoryKind.CONVERSATION]
    records = [mind.remember(i % 2, i, k, f"memory {i}") for i, k in enumerate(kinds)]
    assert [r.memory_id for r in records] == [0, 1, 2, 3]
    assert [r.importance for r in records] == [IMPORTANCE[k] for k in kinds]
    assert mind.next_memory_id == 4
    assert [m.memory_id for m in mind.memories] == [0, 1, 2, 3]
    assert [m.memory_id for m in mind.memories_of(1)] == [1, 3]


def test_remember_deduplicates_per_agent_not_across_agents():
    """The same memory again for the same agent (any case or spacing) returns None and uses
    no id; the same text for another agent is stored."""
    mind = MindState.empty([0, 1])
    first = mind.remember(0, 1, MemoryKind.NEWS, "Road shut", source_agent=1, disruption_id=2)
    again = mind.remember(0, 5, MemoryKind.NEWS, "  road SHUT. ", source_agent=1, disruption_id=2)
    other = mind.remember(1, 5, MemoryKind.NEWS, "Road shut", source_agent=0, disruption_id=2)
    assert first is not None and again is None and other is not None
    assert other.memory_id == 1
    assert mind.agent(0).new_since_reflection == 1


def test_remember_keeps_distinct_content():
    """Different content for the same agent is stored as a separate memory."""
    mind = MindState.empty([0])
    assert mind.remember(0, 1, OBS, "Road shut") is not None
    assert mind.remember(0, 1, OBS, "Road open") is not None
    assert len(mind.memories_of(0)) == 2


def test_remember_rejects_empty_content():
    """Content that is empty once normalised is a ValueError, not a blank memory."""
    mind = MindState.empty([0])
    with pytest.raises(ValueError, match="empty"):
        mind.remember(0, 1, OBS, "  ... ")


def test_reflection_resets_the_counter_and_sets_last_reflection():
    """Three memories count 3; a reflection at tick 7 sets last_reflection 7 and the count
    to 0; one more memory counts 1. unreflected() always has that many memories."""
    mind = MindState.empty([0])
    for t in range(3):
        mind.remember(0, t, OBS, f"seen at {t}")
    a = mind.agent(0)
    assert (a.last_reflection, a.new_since_reflection) == (None, 3)
    assert len(mind.unreflected(0)) == 3
    mind.remember(0, 7, MemoryKind.REFLECTION, "Things are getting worse")
    assert (a.last_reflection, a.new_since_reflection) == (7, 0)
    assert mind.unreflected(0) == ()
    mind.remember(0, 8, OBS, "seen at 8")
    assert a.new_since_reflection == 1
    assert [m.content for m in mind.unreflected(0)] == ["seen at 8"]


def test_memories_since_is_strictly_after():
    """memories_since(tick) gives the agent's memories from later ticks only; None gives
    all of them."""
    mind = MindState.empty([0, 1])
    for t in range(5):
        mind.remember(0, t, OBS, f"seen at {t}")
    mind.remember(1, 4, OBS, "someone else's")
    assert [m.tick for m in mind.memories_since(0, 2)] == [3, 4]
    assert len(mind.memories_since(0, None)) == 5


def test_retrieve_ranks_the_agent_own_memories():
    """retrieve() equals domain.memory.rank over that agent's memories, never another's;
    a query before a stored memory's tick is a ValueError."""
    mind = rich_mind()
    q = RetrievalQuery(6, "onset", 4, frozenset({1}), mind.trusted(0))
    assert mind.retrieve(0, q) == rank(mind.memories_of(0), q)
    assert {s.memory.agent_id for s in mind.retrieve(0, q)} == {0}
    with pytest.raises(ValueError):
        mind.retrieve(0, RetrievalQuery(2, "onset", 4, frozenset(), frozenset()))


# --- Trust ------------------------------------------------------------------------------


def test_trust_starts_at_one_half_and_is_directed():
    """A first adjustment starts from 0.5; trust is one-way, so the reverse pair stays
    unknown (None)."""
    mind = MindState.empty([0, 1])
    assert mind.trust_of(0, 1) is None
    assert mind.adjust_trust(0, 1, 0.0) == TRUST_START == 0.5
    assert mind.adjust_trust(0, 1, TALK_TRUST) == 0.5 + TALK_TRUST
    assert mind.trust_of(1, 0) is None
    assert (TALK_TRUST, NEWS_TRUST) == (0.05, 0.03)


@pytest.mark.expected("expected")
@pytest.mark.parametrize("deltas, expected", [((0.7,), 1.0), ((0.7, -3.0), 0.0), ((-0.6,), 0.0)])
def test_trust_is_clamped_to_zero_and_one(deltas, expected):
    """Trust never leaves [0, 1], however large the adjustments."""
    mind = MindState.empty([0, 1])
    for d in deltas:
        value = mind.adjust_trust(0, 1, d)
    assert value == expected == mind.trust_of(0, 1)


def test_self_trust_and_non_finite_deltas_are_rejected():
    """An agent cannot trust itself, and a NaN or infinite delta is a ValueError."""
    mind = MindState.empty([0, 1])
    with pytest.raises(ValueError, match="itself"):
        mind.adjust_trust(1, 1, 0.05)
    with pytest.raises(ValueError, match="finite"):
        mind.adjust_trust(0, 1, float("nan"))
    with pytest.raises(KeyError):
        mind.adjust_trust(0, 9, 0.05)


def test_contacts_and_trusted():
    """contacts() lists trustees by trust, highest first, then by id; trusted() keeps those
    strictly above the threshold (0.5 by default)."""
    mind = MindState.empty(range(5))
    mind.adjust_trust(0, 1, 0.1)
    mind.adjust_trust(0, 2, 0.1)
    mind.adjust_trust(0, 3, 0.2)
    mind.adjust_trust(0, 4, 0.0)
    mind.adjust_trust(1, 0, 0.4)
    assert mind.contacts(0) == (3, 1, 2, 4)
    assert mind.trusted(0) == frozenset({1, 2, 3})
    assert mind.trusted(0, above=0.65) == frozenset({3})
    assert mind.contacts(2) == () and mind.trusted(2) == frozenset()


# --- Pending outputs --------------------------------------------------------------------


def test_drains_return_the_pending_outputs_then_clear_them():
    """drain_new_memories gives the new memories in id order and drain_trust_changes the
    latest value of each changed pair sorted by (truster, trustee); a second drain is
    empty."""
    mind = MindState.empty([0, 1, 2])
    mind.remember(1, 0, OBS, "first")
    mind.remember(0, 0, OBS, "second")
    mind.adjust_trust(2, 0, 0.05)
    mind.adjust_trust(0, 1, 0.05)
    mind.adjust_trust(0, 1, 0.05)
    assert [m.content for m in mind.drain_new_memories()] == ["first", "second"]
    assert mind.drain_trust_changes() == ((0, 1, 0.5 + 0.05 + 0.05), (2, 0, 0.55))
    assert mind.drain_new_memories() == () and mind.drain_trust_changes() == ()
    mind.remember(0, 1, OBS, "third")
    assert [m.memory_id for m in mind.drain_new_memories()] == [2]


# --- Checkpoints ------------------------------------------------------------------------


def test_canonical_round_trip_is_exact():
    """to_json -> from_json with the memory rows gives the same JSON and fingerprint, the
    same memories, and a mind that goes on exactly as the original (same dedup, ids and
    chain)."""
    original = rich_mind()
    restored = MindState.from_json(original.to_json(), original.memories)
    assert restored.to_json() == original.to_json()
    assert restored.fingerprint() == original.fingerprint()
    assert restored.memories == original.memories
    assert restored.agent(0) == original.agent(0)
    assert restored.trust_of(2, 0) == original.trust_of(2, 0) == 0.5 + 1 / 3
    assert restored.drain_new_memories() == () and restored.drain_trust_changes() == ()
    again = "a roadblock went up on jalan ampang."
    assert restored.remember(0, 6, MemoryKind.EVENT, again, disruption_id=4) is None
    for mind in (original, restored):
        mind.remember(3, 6, OBS, "A new thing")
    assert restored.to_json() == original.to_json()


def test_round_trip_accepts_rows_in_any_order():
    """Memory rows are put back in id order before the chain is checked."""
    original = rich_mind()
    restored = MindState.from_json(original.to_json(), list(reversed(original.memories)))
    assert restored.fingerprint() == original.fingerprint()


def test_canonical_form_holds_only_the_checkpointed_part():
    """The canonical form has version, agents, trust, next_memory_id and chain; agent
    fields are sorted (avoid, clocks, charged); memory text and pending outputs are not in
    it."""
    mind = rich_mind()
    data = mind.to_canonical()
    assert set(data) == {"version", "agents", "trust", "next_memory_id", "chain"}
    assert data["version"] == MIND_VERSION
    assert [a["agent_id"] for a in data["agents"]] == [0, 1, 2, 3]
    a0 = data["agents"][0]
    assert set(a0) == {
        "agent_id", "buffer", "last_reflection", "new_since_reflection", "move_to", "avoid",
        "requeue", "inbox", "last_lost", "clocks", "charged",
    }  # fmt: skip
    assert a0["avoid"] == [[120, 9], [512, 11]]
    assert list(a0["clocks"]) == ["delay", "social"]
    assert a0["charged"] == [4, 9]
    assert data["trust"] == [[a, b, v] for (a, b), v in sorted(mind.trust.items())]
    assert "Jalan Ampang" not in mind.to_json()
    drained = mind.copy()
    drained.drain_new_memories()
    drained.drain_trust_changes()
    assert drained.to_json() == mind.to_json()


def renumber(rows):
    return [replace(m, memory_id=i) for i, m in enumerate(rows)]


TAMPERS = {
    "content-changed": lambda ms: [replace(ms[0], content="x")] + ms[1:],
    "importance-changed": lambda ms: [replace(ms[0], importance=0.1)] + ms[1:],
    "agent-changed": lambda ms: [replace(ms[0], agent_id=3)] + ms[1:],
    "last-dropped": lambda ms: ms[:-1],
    "middle-dropped": lambda ms: ms[:2] + ms[3:],
    "middle-dropped-renumbered": lambda ms: renumber(ms[:2] + ms[3:]),
    "row-repeated": lambda ms: ms + [ms[-1]],
    "swapped-and-renumbered": lambda ms: renumber([ms[1], ms[0]] + ms[2:]),
    "extra-row": lambda ms: ms + [replace(ms[-1], memory_id=len(ms), content="extra")],
}


@pytest.mark.parametrize("tamper", TAMPERS.values(), ids=TAMPERS.keys())
def test_tampered_memory_rows_are_rejected(tamper):
    """A changed, dropped, repeated, reordered or extra memory row fails the id, count or
    hash-chain check with a ValueError."""
    mind = rich_mind()
    with pytest.raises(ValueError):
        MindState.from_json(mind.to_json(), tamper(list(mind.memories)))


def test_wrong_version_is_rejected():
    """A checkpoint from another mind version is refused."""
    data = rich_mind().to_canonical()
    data["version"] = 99
    with pytest.raises(ValueError, match="version"):
        MindState.from_json(json.dumps(data), rich_mind().memories)


@pytest.mark.expected("changes")
@pytest.mark.parametrize(
    ("delta", "changes"),
    [
        pytest.param(1e-9, True, id="9th-decimal"),
        pytest.param(1e-12, False, id="12th-decimal"),
    ],
)
def test_fingerprint_rounds_trust_to_9_decimals(delta, changes):
    """A change in the 9th decimal of a trust value changes the fingerprint; one in the
    12th does not, though the full-precision checkpoint differs."""
    base, moved = MindState.empty([0, 1]), MindState.empty([0, 1])
    base.adjust_trust(0, 1, 0.123456789)
    moved.adjust_trust(0, 1, 0.123456789 + delta)
    assert (base.fingerprint() != moved.fingerprint()) is changes
    assert base.to_json() != moved.to_json()


def test_fingerprint_covers_memories_through_the_chain():
    """Two minds that differ only in one memory's text have different fingerprints."""
    a, b = MindState.empty([0]), MindState.empty([0])
    a.remember(0, 1, OBS, "The road is shut")
    b.remember(0, 1, OBS, "The road is open")
    assert a.fingerprint() != b.fingerprint()


def test_copy_is_independent():
    """Changing every part of a copy leaves the original's JSON, fingerprint, memories and
    pending outputs as they were."""
    original = rich_mind()
    before = (original.to_json(), original.fingerprint(), original.memories)
    pending_before = original.copy()
    clone = original.copy()
    assert clone.to_json() == before[0]
    clone.perceive(seen(0, 6, "a new sight"))
    clone.remember(0, 6, OBS, "a new memory")
    clone.adjust_trust(0, 1, 0.2)
    a = clone.agent(0)
    a.avoid[999] = 20
    a.clocks["delay"] = 6
    a.charged.add(77)
    a.inbox.append(Trigger(0, TriggerKind.NEWS, 6))
    a.buffer.clear()
    clone.drain_new_memories()
    clone.drain_trust_changes()
    assert (original.to_json(), original.fingerprint(), original.memories) == before
    assert original.drain_new_memories() == pending_before.drain_new_memories()
    assert original.drain_trust_changes() == pending_before.drain_trust_changes()


def test_trigger_and_perception_dicts_round_trip():
    """Triggers and perceptions survive to_dict -> JSON -> from_dict unchanged."""
    trigger = Trigger(3, TriggerKind.DELAY, 7, attempt=REQUEUE_ATTEMPT, detail="Lost 5 steps")
    perception = seen(3, 7, "queue", MemoryKind.EVENT, disruption_id=2, distance=4)
    assert trigger_from_dict(json.loads(json.dumps(trigger_to_dict(trigger)))) == trigger
    assert perception_from_dict(json.loads(json.dumps(perception_to_dict(perception)))) == (
        perception
    )


# --- Stage 3 gate: memory growth is linear ----------------------------------------------

AGENTS = 40


def run_pattern(n_ticks):
    """A fixed per-tick pattern for 40 agents: 3 perceptions each, one new observation,
    an event memory every 4th tick, a repeated memory that de-duplicates, a talk every
    tick, and a reflection on night ticks where tick % 8 == 7."""
    mind = MindState.empty(range(AGENTS))
    max_buffer = 0
    for tick in range(n_ticks):
        for a in range(AGENTS):
            for i in range(3):
                mind.perceive(seen(a, tick, f"sight {i} at t{tick:04d}"))
            mind.remember(a, tick, OBS, f"walked past the market at t{tick:04d}")
            mind.remember(a, tick, OBS, "the market is busy")  # stored once, then duplicates
            if tick % 4 == 0:
                mind.remember(a, tick, MemoryKind.EVENT, f"roadblock t{tick:04d}", disruption_id=1)
            other = (a + 1) % AGENTS
            mind.remember(a, tick, MemoryKind.CONVERSATION, f"talk t{tick:04d}", source_agent=other)
            mind.adjust_trust(a, other, TALK_TRUST)
            if tick % 8 == 7 and mind.agent(a).new_since_reflection:
                mind.remember(a, tick, MemoryKind.REFLECTION, f"reflection t{tick:04d}")
            max_buffer = max(max_buffer, len(mind.agent(a).buffer))
        mind.drain_new_memories()
        mind.drain_trust_changes()
    return mind, max_buffer


def test_memory_growth_is_linear():
    """Running the same per-tick pattern for 40, 80 and 120 ticks stores memories with one
    constant slope (80 ticks hold exactly twice the memories of 40, 120 three times, less
    the one-off duplicate), while the buffer stays at most 12 items and the checkpoint
    does not grow with the memories."""
    runs = {n: run_pattern(n) for n in (40, 80, 120)}
    counts = {n: len(mind.memories) - AGENTS for n, (mind, _) in runs.items()}
    assert counts[80] - counts[40] == counts[120] - counts[80] == counts[40]
    for n, (mind, max_buffer) in runs.items():
        assert max_buffer <= BUFFER_MAX_ITEMS
        assert all(len(mind.agent(a).buffer) <= BUFFER_MAX_ITEMS for a in mind.agent_ids)
        assert all(len(mind.recent(a, n - 1)) <= BUFFER_MAX_ITEMS for a in mind.agent_ids)
        assert [m.memory_id for m in mind.memories] == list(range(len(mind.memories)))
    shapes = {
        (sum(len(mind.agent(a).buffer) for a in mind.agent_ids), len(mind.trust))
        for mind, _ in runs.values()
    }
    assert len(shapes) == 1
    # Only digits differ: ticks 39 -> 119 in each buffered perception and last_reflection,
    # and one more digit in next_memory_id.
    sizes = {n: len(mind.to_json()) for n, (mind, _) in runs.items()}
    assert sizes[120] - sizes[40] <= (BUFFER_MAX_ITEMS + 1) * AGENTS + 1
