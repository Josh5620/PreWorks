"""Memory record types for the three layers (decision D6).

Layer 1 holds the last few ticks of perceptions. Layer 2 is the scored memory store.
Layer 3 is reflection, which writes a `reflection` record into layer 2.
"""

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
