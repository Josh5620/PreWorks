"""Memory record types for the three layers (decision D6), and layer-2 retrieval scoring.

Layer 1 holds the last few ticks of perceptions. Layer 2 is the scored memory store.
Layer 3 is reflection, which writes a `reflection` record into layer 2.

Retrieval (vault notes `memory-architecture` and `stage-3-plan` section 4) ranks an agent's
memories by score = recency + importance + relevance, each in [0, 1] with weight 1, and the
prompt shows the top 8. Relevance is the mean of four structural yes/no signals, with no
embeddings (FR-21), so retrieval is cheap, deterministic and explainable.

Deliberate deviation from `memory-architecture`: recency there decays with the ticks since a
memory was last *used*. Stage 3 drops last-used tracking (plan section 4), so recency here
counts from the tick the memory was *created*. Retrieval then never writes state, and a
memory's score depends only on its own row and the query.

No pow, exp or log: the recency table is built by repeated multiplication, so every value
is the same on every operating system.
"""

import hashlib
import json
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class MemoryKind(StrEnum):
    OBSERVATION = "observation"
    EVENT = "event"
    CONVERSATION = "conversation"
    NEWS = "news"
    REFLECTION = "reflection"


# Fixed importance per kind, 0-1, set once when a memory is written. Provisional; tuned in
# Stage 3.
IMPORTANCE: dict[MemoryKind, float] = {
    MemoryKind.OBSERVATION: 0.2,
    MemoryKind.CONVERSATION: 0.5,
    MemoryKind.NEWS: 0.6,
    MemoryKind.EVENT: 0.8,
    MemoryKind.REFLECTION: 0.9,
}


@dataclass(frozen=True)
class Perception:
    """Layer 1: something the agent noticed this tick."""

    agent_id: int
    tick: int
    kind: MemoryKind
    content: str
    source_agent: int | None = None
    disruption_id: int | None = None
    distance: int | None = None


@dataclass(frozen=True)
class MemoryRecord:
    """Layer 2 (and layer 3's output): a stored memory that retrieval can rank."""

    memory_id: int
    agent_id: int
    tick: int
    kind: MemoryKind
    content: str
    importance: float
    source_agent: int | None = None
    disruption_id: int | None = None

    @classmethod
    def from_perception(cls, memory_id: int, perception: Perception) -> "MemoryRecord":
        return cls(
            memory_id=memory_id,
            agent_id=perception.agent_id,
            tick=perception.tick,
            kind=perception.kind,
            content=perception.content,
            importance=IMPORTANCE[perception.kind],
            source_agent=perception.source_agent,
            disruption_id=perception.disruption_id,
        )


# --- Recency (plan section 4: x 0.92 per tick, from a table) ----------------------------

RECENCY_DECAY = 0.92
# 120 days of ticks. 0.92 ** 480 is about 4e-18, so anything older scores as this age.
MAX_AGE = 480


def _recency_table() -> tuple[float, ...]:
    """RECENCY[k] = 0.92 ** k for k = 0..MAX_AGE, by repeated multiplication (no pow)."""
    values = [1.0]
    for _ in range(MAX_AGE):
        values.append(values[-1] * RECENCY_DECAY)
    return tuple(values)


RECENCY: tuple[float, ...] = _recency_table()


def recency(age: int) -> float:
    """Recency of a memory `age` ticks old: 1 when new, x 0.92 per tick, flat past MAX_AGE.

    Age counts from the tick the memory was created (no last-used tracking in Stage 3).
    """
    if age < 0:
        raise ValueError(f"memory age cannot be negative, got {age}")
    return RECENCY[min(age, MAX_AGE)]


# --- Relevance (FR-21: structural signals, no embeddings) -------------------------------

# The memory kind that matches each trigger kind (relevance signal 4), keyed by the
# TriggerKind values of domain.decision (plain strings, so this module imports nothing from
# there; a test checks the keys match). A routine trigger (full activation, D18) has no
# matching kind, so that signal is always off for it.
TRIGGER_MEMORY_KIND: dict[str, MemoryKind | None] = {
    "onset": MemoryKind.EVENT,
    "change": MemoryKind.EVENT,
    "ended": MemoryKind.EVENT,
    "news": MemoryKind.NEWS,
    "conversation": MemoryKind.CONVERSATION,
    "delay": MemoryKind.OBSERVATION,
    "routine": None,
}

RELEVANCE_SIGNALS = 4


@dataclass(frozen=True)
class RetrievalQuery:
    """What a retrieval is for: the tick it runs at, the trigger's kind and disruption, the
    agents near the deciding agent now, and the agents it trusts above 0.5.

    `trigger_kind` is a TriggerKind value ("onset", "news", ...); a TriggerKind member is
    accepted and stored as its plain value. An unknown kind is an error.
    """

    tick: int
    trigger_kind: str
    disruption_id: int | None
    nearby: frozenset[int]
    trusted: frozenset[int]

    def __post_init__(self) -> None:
        kind = str(self.trigger_kind)
        if kind not in TRIGGER_MEMORY_KIND:
            raise ValueError(f"unknown trigger kind {self.trigger_kind!r}")
        object.__setattr__(self, "trigger_kind", kind)
        object.__setattr__(self, "nearby", frozenset(self.nearby))
        object.__setattr__(self, "trusted", frozenset(self.trusted))


def relevance(memory: MemoryRecord, query: RetrievalQuery) -> float:
    """The mean of four yes/no signals, so 0, 0.25, 0.5, 0.75 or 1:

    1. the memory concerns the trigger's disruption;
    2. the memory's source agent is near the deciding agent now;
    3. the memory's source agent is one the deciding agent trusts above 0.5 (trust now,
       not trust when the memory formed);
    4. the memory's kind matches the trigger's kind (TRIGGER_MEMORY_KIND).
    """
    hits = 0
    if memory.disruption_id is not None and memory.disruption_id == query.disruption_id:
        hits += 1
    if memory.source_agent is not None and memory.source_agent in query.nearby:
        hits += 1
    if memory.source_agent is not None and memory.source_agent in query.trusted:
        hits += 1
    if memory.kind == TRIGGER_MEMORY_KIND[query.trigger_kind]:
        hits += 1
    return hits / RELEVANCE_SIGNALS


# --- Score and rank ---------------------------------------------------------------------

# Weights start at 1 (memory-architecture); each component is already in [0, 1].
W_RECENCY = 1.0
W_IMPORTANCE = 1.0
W_RELEVANCE = 1.0
TOP_N = 8


def score(memory: MemoryRecord, query: RetrievalQuery) -> float:
    """W_RECENCY x recency + W_IMPORTANCE x importance + W_RELEVANCE x relevance, in [0, 3].

    The terms are added in this fixed order, so the float result is the same everywhere.
    """
    return (
        W_RECENCY * recency(query.tick - memory.tick)
        + W_IMPORTANCE * memory.importance
        + W_RELEVANCE * relevance(memory, query)
    )


@dataclass(frozen=True)
class ScoredMemory:
    memory: MemoryRecord
    score: float


def rank(
    memories: Iterable[MemoryRecord], query: RetrievalQuery, top_n: int = TOP_N
) -> tuple[ScoredMemory, ...]:
    """The `top_n` best memories, highest score first.

    Exact ties go to the newer memory (higher tick), then the higher memory id, so the
    order never depends on the input order. A memory from after the query's tick is an
    error: an agent cannot recall what has not happened yet.
    """
    if top_n < 0:
        raise ValueError(f"top_n cannot be negative, got {top_n}")
    scored = []
    for m in memories:
        if m.tick > query.tick:
            raise ValueError(f"memory {m.memory_id} is from tick {m.tick}, after {query.tick}")
        scored.append(ScoredMemory(m, score(m, query)))
    scored.sort(key=lambda s: (-s.score, -s.memory.tick, -s.memory.memory_id))
    return tuple(scored[:top_n])


# --- De-duplication (FR-24) -------------------------------------------------------------


def _is_edge_char(ch: str) -> bool:
    """Whitespace or any Unicode punctuation (so curly quotes and ellipses count too)."""
    return ch.isspace() or unicodedata.category(ch).startswith("P")


def normalise_content(text: str) -> str:
    """Lower case, whitespace runs collapsed to one space, and leading or trailing
    punctuation and whitespace stripped. Punctuation inside the text is kept."""
    collapsed = " ".join(text.lower().split())
    start, end = 0, len(collapsed)
    while start < end and _is_edge_char(collapsed[start]):
        start += 1
    while end > start and _is_edge_char(collapsed[end - 1]):
        end -= 1
    return collapsed[start:end]


def dedup_key(
    agent_id: int,
    kind: MemoryKind,
    disruption_id: int | None,
    source_agent: int | None,
    content: str,
) -> str:
    """SHA-256 hex of a memory's canonical form, for FR-24 de-duplication.

    Two memories of one agent with the same kind, disruption, source and normalised
    content share a key, whatever their tick: the same thing heard twice is stored once.
    """
    canonical = json.dumps(
        [agent_id, MemoryKind(kind).value, disruption_id, source_agent, normalise_content(content)],
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
