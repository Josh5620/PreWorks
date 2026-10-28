"""Every agent's mind between ticks: the three memory layers (D6), trust, and the small
bookkeeping the decision loop needs (vault note `stage-3-plan`, sections 1-4).

The mind is kept apart from WorldState on purpose. WorldState stays frozen and its Stage 2
fingerprint never changes; the mind is a mutable object that the tick loop updates in
place, with an explicit deep `copy()` for callers that need a snapshot.

Layer 1 is a per-agent perception buffer: the last BUFFER_TICKS ticks, at most
BUFFER_MAX_ITEMS items. Layer 2 is the run-wide memory store, append-only in memory-id
order and de-duplicated per agent (FR-24). Layer 3, reflection, writes a `reflection`
memory into layer 2 through the same `remember()`.

Checkpoints hold only the small mutable part (buffers, intentions, clocks, trust, the next
memory id). Memories are stored as database rows and reloaded on resume; a SHA-256 hash
chain over the rows, kept in the checkpoint, proves the reloaded rows are exactly the ones
written. The fingerprint therefore covers the memories through the chain.
"""

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from sandbox.core import state as world_state
from sandbox.domain.decision import Trigger, TriggerKind
from sandbox.domain.memory import (
    IMPORTANCE,
    TOP_N,
    MemoryKind,
    MemoryRecord,
    Perception,
    RetrievalQuery,
    ScoredMemory,
    dedup_key,
    normalise_content,
    rank,
)

MIND_VERSION = 1

# Layer 1 (plan section 4): the last 4 ticks, at most 12 items.
BUFFER_TICKS = 4
BUFFER_MAX_ITEMS = 12

# Trust (plan section 2, step 13): starts at 0.5 on first contact, stays in [0, 1], and
# never touches burden. talk_to adds TALK_TRUST both ways; share_news adds NEWS_TRUST from
# receiver to sender.
TRUST_START = 0.5
TRUST_MIN = 0.0
TRUST_MAX = 1.0
TALK_TRUST = 0.05
NEWS_TRUST = 0.03
TRUSTED_ABOVE = 0.5

# Debounce groups for AgentMind.clocks (gating, plan section 2 step 5 and BD2).
DELAY_CLOCK = "delay"
SOCIAL_CLOCK = "social"

# The hash-chain head before any memory is written.
CHAIN_START = "0" * 64


@dataclass
class AgentMind:
    """One agent's mutable mind between ticks.

    - `buffer`: layer 1, oldest first.
    - `last_reflection`: the tick of the last reflection memory (None before the first);
      `new_since_reflection`: memories written since then.
    - `move_to`: a pending one-trip override of the next day trip's target (place id, U7).
    - `avoid`: place id -> the last tick, inclusive, the avoidance holds (U7: 8 ticks).
    - `requeue`: a D7 re-queue for the next tick.
    - `inbox`: news and conversation triggers delivered for the next tick, in delivery order.
    - `last_lost`: steps lost in traffic on the last tick.
    - `clocks`: debounce group ("delay", "social") -> the last tick a trigger of that group
      was served.
    - `charged`: ids of the disruptions that added burden to this agent, so an `ended`
      trigger knows to schedule a reflection.
    """

    buffer: list[Perception] = field(default_factory=list)
    last_reflection: int | None = None
    new_since_reflection: int = 0
    move_to: int | None = None
    avoid: dict[int, int] = field(default_factory=dict)
    requeue: Trigger | None = None
    inbox: list[Trigger] = field(default_factory=list)
    last_lost: int = 0
    clocks: dict[str, int] = field(default_factory=dict)
    charged: set[int] = field(default_factory=set)

    def copy(self) -> "AgentMind":
        """A copy sharing no mutable container (perceptions and triggers are frozen)."""
        return AgentMind(
            buffer=list(self.buffer),
            last_reflection=self.last_reflection,
            new_since_reflection=self.new_since_reflection,
            move_to=self.move_to,
            avoid=dict(self.avoid),
            requeue=self.requeue,
            inbox=list(self.inbox),
            last_lost=self.last_lost,
            clocks=dict(self.clocks),
            charged=set(self.charged),
        )


class MindState:
    """Every agent's mind, the run's memories and trust, and the outputs not yet drained.

    Build one with `MindState.empty(agent_ids)` or `MindState.from_json(...)`. Unknown agent
    ids raise KeyError.
    """

    def __init__(self, agent_ids: Iterable[int] = ()) -> None:
        ids = sorted(agent_ids)
        if len(set(ids)) != len(ids):
            raise ValueError("agent ids must be unique")
        self._ids: tuple[int, ...] = tuple(ids)
        self._agents: dict[int, AgentMind] = {a: AgentMind() for a in ids}
        # Layers 2 and 3: append-only, in memory-id order.
        self._memories: list[MemoryRecord] = []
        # Derived from _memories, never checkpointed.
        self._by_agent: dict[int, list[MemoryRecord]] = {a: [] for a in ids}
        self._keys: dict[int, set[str]] = {a: set() for a in ids}
        # Sparse trust, (truster, trustee) -> value.
        self._trust: dict[tuple[int, int], float] = {}
        self.next_memory_id = 0
        self.chain = CHAIN_START
        # Outputs since the last drain, for the tick's database write.
        self._new_memories: list[MemoryRecord] = []
        self._trust_changes: dict[tuple[int, int], float] = {}

    @classmethod
    def empty(cls, agent_ids: Iterable[int]) -> "MindState":
        """A fresh mind for these agents: empty buffers, no memories, no trust."""
        return cls(agent_ids)

    # --- Agents -------------------------------------------------------------------------

    @property
    def agent_ids(self) -> tuple[int, ...]:
        return self._ids

    def agent(self, agent_id: int) -> AgentMind:
        try:
            return self._agents[agent_id]
        except KeyError:
            raise KeyError(f"no agent {agent_id} in the mind") from None

    # --- Layer 1: the perception buffer -------------------------------------------------

    def perceive(self, p: Perception) -> None:
        """Append a perception, then drop items from BUFFER_TICKS or more ticks before it
        and keep at most the BUFFER_MAX_ITEMS newest. Perceptions must arrive in tick
        order; an older one than the buffer's newest is an error."""
        buffer = self.agent(p.agent_id).buffer
        if buffer and p.tick < buffer[-1].tick:
            raise ValueError(
                f"agent {p.agent_id}: perception from tick {p.tick} after one from "
                f"tick {buffer[-1].tick}"
            )
        buffer.append(p)
        oldest_kept = p.tick - BUFFER_TICKS
        kept = [item for item in buffer if item.tick > oldest_kept]
        buffer[:] = kept[-BUFFER_MAX_ITEMS:]

    def recent(self, agent_id: int, tick: int) -> tuple[Perception, ...]:
        """The buffer's items from the BUFFER_TICKS ticks up to and including `tick`
        (tick - BUFFER_TICKS < item tick <= tick), oldest first."""
        return tuple(p for p in self.agent(agent_id).buffer if tick - BUFFER_TICKS < p.tick <= tick)

    # --- Layers 2 and 3: the memory store -----------------------------------------------

    @property
    def memories(self) -> tuple[MemoryRecord, ...]:
        """Every memory of the run, in memory-id order."""
        return tuple(self._memories)

    def remember(
        self,
        agent_id: int,
        tick: int,
        kind: MemoryKind,
        content: str,
        *,
        source_agent: int | None = None,
        disruption_id: int | None = None,
    ) -> MemoryRecord | None:
        """Store a memory for one agent, or return None if that agent already has one with
        the same de-duplication key (FR-24).

        The memory takes the next memory id and its kind's fixed importance, extends the
        hash chain and is queued for `drain_new_memories()`. A reflection sets the agent's
        `last_reflection` to `tick` and resets `new_since_reflection`; any other kind adds
        one to it. Content that is empty once normalised is an error.
        """
        mind = self.agent(agent_id)
        kind = MemoryKind(kind)
        if tick < 0:
            raise ValueError(f"memory tick cannot be negative, got {tick}")
        if not normalise_content(content):
            raise ValueError(f"agent {agent_id}: empty memory content {content!r}")
        key = dedup_key(agent_id, kind, disruption_id, source_agent, content)
        keys = self._keys[agent_id]
        if key in keys:
            return None
        record = MemoryRecord(
            memory_id=self.next_memory_id,
            agent_id=agent_id,
            tick=tick,
            kind=kind,
            content=content,
            importance=IMPORTANCE[kind],
            source_agent=source_agent,
            disruption_id=disruption_id,
        )
        keys.add(key)
        self._memories.append(record)
        self._by_agent[agent_id].append(record)
        self._new_memories.append(record)
        self.chain = extend_chain(self.chain, record)
        self.next_memory_id += 1
        if kind == MemoryKind.REFLECTION:
            mind.last_reflection = tick
            mind.new_since_reflection = 0
        else:
            mind.new_since_reflection += 1
        return record

    def memories_of(self, agent_id: int) -> tuple[MemoryRecord, ...]:
        """One agent's memories, in memory-id order."""
        self.agent(agent_id)
        return tuple(self._by_agent[agent_id])

    def memories_since(self, agent_id: int, tick: int | None) -> tuple[MemoryRecord, ...]:
        """One agent's memories from strictly after `tick` (all of them for None), in
        memory-id order."""
        self.agent(agent_id)
        return tuple(m for m in self._by_agent[agent_id] if tick is None or m.tick > tick)

    def unreflected(self, agent_id: int) -> tuple[MemoryRecord, ...]:
        """One agent's memories written after its latest reflection memory (all of them if
        it has none), in memory-id order. Its length is `new_since_reflection` whenever the
        mind has only been changed through `remember()`."""
        self.agent(agent_id)
        own = self._by_agent[agent_id]
        start = 0
        for i in range(len(own) - 1, -1, -1):
            if own[i].kind == MemoryKind.REFLECTION:
                start = i + 1
                break
        return tuple(own[start:])

    def retrieve(
        self, agent_id: int, query: RetrievalQuery, top_n: int = TOP_N
    ) -> tuple[ScoredMemory, ...]:
        """The agent's `top_n` best memories for this query (domain.memory.rank)."""
        return rank(self.memories_of(agent_id), query, top_n)

    # --- Trust --------------------------------------------------------------------------

    @property
    def trust(self) -> Mapping[tuple[int, int], float]:
        """A read-only view of every trust entry, (truster, trustee) -> value."""
        return MappingProxyType(self._trust)

    def trust_of(self, truster: int, trustee: int) -> float | None:
        """`truster`'s trust in `trustee`; None if they have never interacted."""
        return self._trust.get((truster, trustee))

    def adjust_trust(self, truster: int, trustee: int, delta: float) -> float:
        """Add `delta` to `truster`'s trust in `trustee` (from TRUST_START on first contact),
        clamp to [0, 1], queue the pair for `drain_trust_changes()`, and return the value."""
        if truster == trustee:
            raise ValueError(f"agent {truster} cannot trust itself")
        self.agent(truster)
        self.agent(trustee)
        if not math.isfinite(delta):
            raise ValueError(f"trust delta must be finite, got {delta}")
        pair = (truster, trustee)
        value = max(TRUST_MIN, min(TRUST_MAX, self._trust.get(pair, TRUST_START) + delta))
        self._trust[pair] = value
        self._trust_changes[pair] = value
        return value

    def contacts(self, agent_id: int) -> tuple[int, ...]:
        """Agents `agent_id` has a trust entry for, most trusted first, then by id."""
        self.agent(agent_id)
        entries = [(b, v) for (a, b), v in self._trust.items() if a == agent_id]
        entries.sort(key=lambda e: (-e[1], e[0]))
        return tuple(b for b, _ in entries)

    def trusted(self, agent_id: int, above: float = TRUSTED_ABOVE) -> frozenset[int]:
        """Agents `agent_id` trusts strictly above `above`."""
        self.agent(agent_id)
        return frozenset(b for (a, b), v in self._trust.items() if a == agent_id and v > above)

    # --- Pending outputs ----------------------------------------------------------------

    def drain_new_memories(self) -> tuple[MemoryRecord, ...]:
        """The memories written since the last drain, in memory-id order; then clears them."""
        out = tuple(self._new_memories)
        self._new_memories.clear()
        return out

    def drain_trust_changes(self) -> tuple[tuple[int, int, float], ...]:
        """(truster, trustee, value) for each pair changed since the last drain, with its
        latest value, sorted by (truster, trustee); then clears them."""
        out = tuple((a, b, v) for (a, b), v in sorted(self._trust_changes.items()))
        self._trust_changes.clear()
        return out

    # --- Checkpoints --------------------------------------------------------------------

    def to_canonical(self) -> dict[str, Any]:
        """A JSON-able dict of the checkpointed part, agents in id order, floats at full
        precision. Memories (database rows, covered by `chain`) and pending outputs are
        not included."""
        return {
            "version": MIND_VERSION,
            "agents": [_agent_to_dict(a, self._agents[a]) for a in self._ids],
            "trust": [[a, b, v] for (a, b), v in sorted(self._trust.items())],
            "next_memory_id": self.next_memory_id,
            "chain": self.chain,
        }

    def to_json(self) -> str:
        return world_state.canonical_json(self.to_canonical())

    def fingerprint(self) -> str:
        """SHA-256 of the canonical JSON with every float rounded to 9 decimals, as
        WorldState.fingerprint does."""
        data = _round_floats(self.to_canonical(), world_state.FINGERPRINT_DECIMALS)
        return hashlib.sha256(world_state.canonical_json(data).encode()).hexdigest()

    @classmethod
    def from_json(cls, text: str, memories: Sequence[MemoryRecord]) -> "MindState":
        """Rebuild a mind from its checkpoint and the run's memory rows.

        The rows are taken in memory-id order. Their ids must be 0..n-1 with n equal to
        the checkpoint's next memory id, each must belong to a known agent, and the hash
        chain over them must equal the checkpoint's; otherwise ValueError. The per-agent
        index and de-duplication keys are rebuilt from the rows.
        """
        data = json.loads(text)
        if data.get("version") != MIND_VERSION:
            raise ValueError(f"mind version {data.get('version')}, expected {MIND_VERSION}")
        agents = {int(a["agent_id"]): _agent_from_dict(a) for a in data["agents"]}
        if len(agents) != len(data["agents"]):
            raise ValueError("duplicate agent ids in the mind checkpoint")
        mind = cls(agents)
        mind._agents = {a: agents[a] for a in mind._ids}
        for truster, trustee, value in data["trust"]:
            pair = (int(truster), int(trustee))
            if pair[0] == pair[1] or pair[0] not in agents or pair[1] not in agents:
                raise ValueError(f"bad trust entry {pair}")
            mind._trust[pair] = float(value)

        rows = sorted((_normalise_record(m) for m in memories), key=lambda m: m.memory_id)
        ids = [m.memory_id for m in rows]
        if ids != list(range(len(rows))):
            raise ValueError("memory ids are not 0..n-1 without gaps or repeats")
        next_memory_id = int(data["next_memory_id"])
        if next_memory_id != len(rows):
            raise ValueError(f"checkpoint expects {next_memory_id} memories, got {len(rows)}")
        chain = CHAIN_START
        for m in rows:
            if m.agent_id not in agents:
                raise ValueError(f"memory {m.memory_id} belongs to unknown agent {m.agent_id}")
            chain = extend_chain(chain, m)
            mind._memories.append(m)
            mind._by_agent[m.agent_id].append(m)
            mind._keys[m.agent_id].add(
                dedup_key(m.agent_id, m.kind, m.disruption_id, m.source_agent, m.content)
            )
        if chain != data["chain"]:
            raise ValueError("memory rows do not match the checkpoint's hash chain")
        mind.next_memory_id = next_memory_id
        mind.chain = chain
        return mind

    def copy(self) -> "MindState":
        """A deep copy: no list, dict or set is shared with this mind."""
        other = MindState(self._ids)
        other._agents = {a: m.copy() for a, m in self._agents.items()}
        other._memories = list(self._memories)
        other._by_agent = {a: list(ms) for a, ms in self._by_agent.items()}
        other._keys = {a: set(ks) for a, ks in self._keys.items()}
        other._trust = dict(self._trust)
        other.next_memory_id = self.next_memory_id
        other.chain = self.chain
        other._new_memories = list(self._new_memories)
        other._trust_changes = dict(self._trust_changes)
        return other


# --- Hash chain -------------------------------------------------------------------------


def memory_to_dict(m: MemoryRecord) -> dict[str, Any]:
    """A memory row as a JSON-able dict (the form the hash chain is computed over)."""
    return {
        "memory_id": m.memory_id,
        "agent_id": m.agent_id,
        "tick": m.tick,
        "kind": MemoryKind(m.kind).value,
        "content": m.content,
        "importance": m.importance,
        "source_agent": m.source_agent,
        "disruption_id": m.disruption_id,
    }


def memory_from_dict(d: Mapping[str, Any]) -> MemoryRecord:
    return MemoryRecord(
        memory_id=int(d["memory_id"]),
        agent_id=int(d["agent_id"]),
        tick=int(d["tick"]),
        kind=MemoryKind(d["kind"]),
        content=str(d["content"]),
        importance=float(d["importance"]),
        source_agent=_opt_int(d.get("source_agent")),
        disruption_id=_opt_int(d.get("disruption_id")),
    )


def extend_chain(chain: str, m: MemoryRecord) -> str:
    """The next chain head: SHA-256 hex of the previous head + the row's canonical JSON."""
    row = world_state.canonical_json(memory_to_dict(m))
    return hashlib.sha256((chain + row).encode("utf-8")).hexdigest()


def _normalise_record(m: MemoryRecord) -> MemoryRecord:
    """A row read back from the database may carry the kind as a plain string."""
    return m if isinstance(m.kind, MemoryKind) else replace(m, kind=MemoryKind(m.kind))


# --- Serialisation helpers --------------------------------------------------------------


def _opt_int(value: Any) -> int | None:
    return None if value is None else int(value)


def trigger_to_dict(t: Trigger) -> dict[str, Any]:
    return {
        "agent_id": t.agent_id,
        "kind": TriggerKind(t.kind).value,
        "origin_tick": t.origin_tick,
        "attempt": t.attempt,
        "disruption_id": t.disruption_id,
        "source_agent": t.source_agent,
        "detail": t.detail,
    }


def trigger_from_dict(d: Mapping[str, Any]) -> Trigger:
    return Trigger(
        agent_id=int(d["agent_id"]),
        kind=TriggerKind(d["kind"]),
        origin_tick=int(d["origin_tick"]),
        attempt=int(d["attempt"]),
        disruption_id=_opt_int(d.get("disruption_id")),
        source_agent=_opt_int(d.get("source_agent")),
        detail=str(d.get("detail", "")),
    )


def perception_to_dict(p: Perception) -> dict[str, Any]:
    return {
        "agent_id": p.agent_id,
        "tick": p.tick,
        "kind": MemoryKind(p.kind).value,
        "content": p.content,
        "source_agent": p.source_agent,
        "disruption_id": p.disruption_id,
        "distance": p.distance,
    }


def perception_from_dict(d: Mapping[str, Any]) -> Perception:
    return Perception(
        agent_id=int(d["agent_id"]),
        tick=int(d["tick"]),
        kind=MemoryKind(d["kind"]),
        content=str(d["content"]),
        source_agent=_opt_int(d.get("source_agent")),
        disruption_id=_opt_int(d.get("disruption_id")),
        distance=_opt_int(d.get("distance")),
    )


def _agent_to_dict(agent_id: int, m: AgentMind) -> dict[str, Any]:
    return {
        "agent_id": agent_id,
        "buffer": [perception_to_dict(p) for p in m.buffer],
        "last_reflection": m.last_reflection,
        "new_since_reflection": m.new_since_reflection,
        "move_to": m.move_to,
        "avoid": [[place, until] for place, until in sorted(m.avoid.items())],
        "requeue": None if m.requeue is None else trigger_to_dict(m.requeue),
        "inbox": [trigger_to_dict(t) for t in m.inbox],
        "last_lost": m.last_lost,
        "clocks": {group: m.clocks[group] for group in sorted(m.clocks)},
        "charged": sorted(m.charged),
    }


def _agent_from_dict(d: Mapping[str, Any]) -> AgentMind:
    return AgentMind(
        buffer=[perception_from_dict(p) for p in d["buffer"]],
        last_reflection=_opt_int(d["last_reflection"]),
        new_since_reflection=int(d["new_since_reflection"]),
        move_to=_opt_int(d["move_to"]),
        avoid={int(place): int(until) for place, until in d["avoid"]},
        requeue=None if d["requeue"] is None else trigger_from_dict(d["requeue"]),
        inbox=[trigger_from_dict(t) for t in d["inbox"]],
        last_lost=int(d["last_lost"]),
        clocks={str(group): int(tick) for group, tick in d["clocks"].items()},
        charged={int(x) for x in d["charged"]},
    )


def _round_floats(value: Any, decimals: int) -> Any:
    """A copy of a JSON-able value with every float rounded (bools and ints untouched)."""
    if isinstance(value, float):
        return round(value, decimals)
    if isinstance(value, dict):
        return {k: _round_floats(v, decimals) for k, v in value.items()}
    if isinstance(value, list):
        return [_round_floats(v, decimals) for v in value]
    return value
