"""The D7 loop and the call log: the only place model calls are made and checked (Stage 3).

For one tick: every first attempt (decisions, re-queued decisions and reflections) goes out
as one batch; each reply is checked (`providers.schema.check_reply`); a repairable failure
gets one same-tick repair at a cooler temperature, as a second batch. A decision that still
fails, or failed transiently, is re-queued for the next tick as attempt 3; a re-queued call
that fails is lost. Reflections get the repair but no re-queue. Every attempt becomes a
`decisions` row, a `replay_log` row and one line in the call log (NFR-06).

The spend cap and the call cap are checked before each batch (U4: $2 per run by default);
the circuit breaker opens when half or more of a batch's calls fail transiently. Both stop
the run with a typed, resumable failure.
"""

import json
import zlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Any

from sandbox.core.apply import (
    Channel,
    apply_outcomes,
    carry_over,
    decision_context,
    observe,
    reflection_context,
    rule_values,
    settle,
)
from sandbox.core.gating import CAPPED, GateResult, gate, reflections_due
from sandbox.core.mind import MindState
from sandbox.core.prompt import (
    PROMPT_VERSION,
    decision_messages,
    prompt_hash,
    reflection_messages,
    repair_messages,
)
from sandbox.core.state import WorldConfig, WorldState, canonical_json
from sandbox.core.step import Perceived, TickOutput, perceive, resolve
from sandbox.domain.actions import ACTION_RULES, TargetKind
from sandbox.domain.decision import (
    REPAIR_ATTEMPT,
    REPAIRABLE,
    REQUEUE_ATTEMPT,
    TRANSIENT,
    Attempt,
    CallKind,
    CallOutcome,
    CallRequest,
    FailureReason,
    RawReply,
    Trigger,
    ValidatedDecision,
    ValidatedReflection,
    Validation,
    agent_ref,
    place_ref,
)
from sandbox.domain.rng import derive_seed
from sandbox.providers.base import Provider
from sandbox.providers.errors import ProviderDownError, SpendCapError
from sandbox.providers.schema import check_reply
from sandbox.runner.db import DecisionRow, MemoryRow, ReplayRow, TriggerRow, TrustRow

REPAIR_TEMPERATURE = 0.6
BREAKER_SHARE = 0.5  # half or more of a batch failing transiently opens the breaker...
BREAKER_MIN_CALLS = 4  # ...when the batch has at least this many calls
BREAKER_STREAK = 8  # and so do this many transient failures in a row, across quiet ticks


@dataclass
class CallBudget:
    """Spend and call caps for one run, and the circuit breaker's streak. `spent` and
    `calls` carry over a resume when the caller seeds them from the call log, which holds
    every call made, including those of a tick that failed before it was stored. A reply
    with no cost (the provider left `usage.cost` out) is counted in `missing_cost`; the call
    cap is the backstop for it."""

    spend_cap: float | None = None
    call_cap: int | None = None
    spent: float = 0.0
    calls: int = 0
    missing_cost: int = 0
    transient_streak: int = 0

    def check(self, upcoming: int) -> None:
        if self.spend_cap is not None and self.spent >= self.spend_cap:
            raise SpendCapError(f"spent ${self.spent:.4f} of the ${self.spend_cap:.2f} cap")
        if self.call_cap is not None and self.calls + upcoming > self.call_cap:
            raise SpendCapError(
                f"{self.calls} calls made; {upcoming} more would pass the cap of {self.call_cap}"
            )

    def add(self, replies: Iterable[RawReply]) -> None:
        for r in replies:
            self.calls += 1
            if r.cost is None:
                self.missing_cost += 1
            self.spent += r.cost or 0.0


class CallLog:
    """One JSON line per model call (NFR-06): model, provider served, tokens, cost,
    latency, outcome. Opened by the runner per run; never holds the prompt or the key."""

    def __init__(self, stream: IO[str] | None, run_id: str) -> None:
        self._stream = stream
        self._run_id = run_id

    @classmethod
    def open(cls, directory: Path, run_id: str) -> "CallLog":
        directory.mkdir(parents=True, exist_ok=True)
        return cls((directory / f"{run_id}.jsonl").open("a", encoding="utf-8"), run_id)

    @staticmethod
    def totals(directory: Path, run_id: str) -> tuple[float, int, int]:
        """(spent, calls, calls with no cost) from a run's call log; zeros if none."""
        path = directory / f"{run_id}.jsonl"
        if not path.is_file():
            return 0.0, 0, 0
        spent, calls, missing = 0.0, 0, 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            cost = json.loads(line).get("cost")
            calls += 1
            if cost is None:
                missing += 1
            else:
                spent += cost
        return spent, calls, missing

    def write(self, attempt: Attempt) -> None:
        if self._stream is None:
            return
        req, rep, val = attempt.request, attempt.reply, attempt.validation
        line = {
            "run_id": self._run_id,
            "tick": req.tick,
            "agent_id": req.agent_id,
            "call_kind": req.call_kind.value,
            "attempt": req.attempt,
            "model": rep.model,
            "provider": rep.provider_served,
            "output_mode": rep.output_mode,
            "tokens_in": rep.tokens_in,
            "tokens_out": rep.tokens_out,
            "cost": rep.cost,
            "latency_ms": rep.latency_ms,
            "outcome": "ok" if val.ok else (val.failure.value if val.failure else "failed"),
            "warnings": list(val.warnings),
        }
        self._stream.write(json.dumps(line, sort_keys=True) + "\n")
        self._stream.flush()

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None


NO_LOG = CallLog(None, "")


def _check(request: CallRequest, reply: RawReply) -> Validation:
    if reply.error is not None:
        return Validation(None, reply.error)
    return check_reply(request, reply.text)


def _batch(
    provider: Provider, requests: Sequence[CallRequest], budget: CallBudget, log: CallLog
) -> list[Attempt]:
    """Send one batch. Every call is logged as soon as it returns, before anything can
    fail the tick, so the call log (and a resumed run's budget) counts every paid call."""
    if not requests:
        return []
    budget.check(len(requests))
    replies = provider.decide_batch(requests)
    if len(replies) != len(requests):
        raise RuntimeError(f"{provider.name} answered {len(replies)} of {len(requests)} calls")
    budget.add(replies)
    attempts = []
    for req, rep in zip(requests, replies, strict=True):
        if rep.key != req.key:
            raise RuntimeError(f"{provider.name} answered {rep.key} for {req.key}")
        attempts.append(Attempt(req, rep, _check(req, rep)))
    for a in attempts:
        log.write(a)
    transient = 0
    for a in attempts:
        if a.validation.failure in TRANSIENT:
            transient += 1
            budget.transient_streak += 1
        else:
            budget.transient_streak = 0
    if len(attempts) >= BREAKER_MIN_CALLS and transient >= BREAKER_SHARE * len(attempts):
        raise ProviderDownError(f"{transient} of {len(attempts)} calls failed after retries")
    if budget.transient_streak >= BREAKER_STREAK:
        raise ProviderDownError(f"{budget.transient_streak} calls in a row failed after retries")
    return attempts


def repair_request(first: Attempt) -> CallRequest:
    """The same-tick repair of a failed first attempt: the original messages, the bad reply
    and a line naming the problem, at the cooler repair temperature (D7)."""
    req, failure = first.request, first.validation.failure
    assert failure is not None
    messages = repair_messages(req.messages, failure, first.reply.text)
    return replace(
        req,
        attempt=REPAIR_ATTEMPT,
        messages=messages,
        prompt_hash=prompt_hash(messages),
        temperature=REPAIR_TEMPERATURE,
        repair_of=failure,
        injected=False,
    )


def run_calls(
    provider: Provider,
    requests: Sequence[CallRequest],
    *,
    budget: CallBudget,
    log: CallLog = NO_LOG,
    on_attempt: Callable[[Attempt], None] | None = None,
) -> tuple[tuple[CallOutcome, ...], tuple[Attempt, ...]]:
    """Make one tick's calls under D7. Returns the outcomes, one per request in request
    order, and every attempt in the order made."""
    firsts = _batch(provider, requests, budget, log)
    to_repair = [
        a
        for a in firsts
        if a.request.attempt != REQUEUE_ATTEMPT and a.validation.failure in REPAIRABLE
    ]
    repairs = _batch(provider, [repair_request(a) for a in to_repair], budget, log)
    repaired = {a.request.key[:3]: a for a in repairs}

    attempts: list[Attempt] = []
    outcomes: list[CallOutcome] = []
    for first in firsts:
        req = first.request
        tried = [first]
        second = repaired.get(req.key[:3])
        if second is not None:
            tried.append(second)
        last = tried[-1]
        attempts.extend(tried)
        result = last.validation.result
        requeue, lost = None, False
        if result is None:
            retryable = req.call_kind == CallKind.DECIDE and req.attempt != REQUEUE_ATTEMPT
            if retryable and req.trigger is not None:
                requeue = replace(req.trigger, attempt=REQUEUE_ATTEMPT)
            else:
                lost = True
        outcomes.append(
            CallOutcome(
                req.agent_id, req.call_kind, req.trigger, tuple(tried), result, requeue, lost
            )
        )
    if on_attempt is not None:
        for a in attempts:
            on_attempt(a)
    return tuple(outcomes), tuple(attempts)


# Rows -------------------------------------------------------------------------------------


def _target_text(decision: ValidatedDecision) -> str | None:
    if decision.target is None:
        return None
    kind = ACTION_RULES[decision.action].target
    return agent_ref(decision.target) if kind == TargetKind.AGENT else place_ref(decision.target)


def _targets(request: CallRequest) -> str | None:
    if request.call_kind != CallKind.DECIDE:
        return None
    t = request.targets
    return json.dumps(
        {
            "talk_to": list(t.talk_to),
            "share_news": list(t.share_news),
            "move_to": list(t.move_to),
            "avoid": list(t.avoid),
        },
        sort_keys=True,
    )


def _top5(reply: RawReply) -> str | None:
    if reply.action_top5 is None:
        return None
    return json.dumps([[a, p] for a, p in reply.action_top5])


def decision_rows(
    attempts: Sequence[Attempt], channels: Mapping[int, Channel] | None = None
) -> list[DecisionRow]:
    """One row per attempt. The channel's level and charge go on the attempt whose result
    was applied (the last attempt of a successful decide call)."""
    channels = channels or {}
    rows = []
    finals = {}
    for a in attempts:
        if a.validation.ok and a.request.call_kind == CallKind.DECIDE:
            finals[a.request.agent_id] = a.request.key
    for a in attempts:
        req, rep, val = a.request, a.reply, a.validation
        trig = req.trigger
        applied = finals.get(req.agent_id) == req.key
        ch = channels.get(req.agent_id) if applied else None
        res = val.result
        decision = res if isinstance(res, ValidatedDecision) else None
        reflection = res if isinstance(res, ValidatedReflection) else None
        failure = val.failure
        if decision is not None and decision.out_of_range:
            failure = FailureReason.OUT_OF_RANGE
        rows.append(
            DecisionRow(
                agent_id=req.agent_id,
                call_kind=req.call_kind.value,
                attempt=req.attempt,
                prompt_hash=req.prompt_hash,
                prompt_version=req.prompt_version,
                trigger_kind=trig.kind.value if trig is not None else None,
                origin_tick=trig.origin_tick if trig is not None else None,
                disruption_id=trig.disruption_id if trig is not None else None,
                burden_channel=ch is not None,
                raw_reply=rep.text,
                parsed_json=val.parsed_json,
                action=decision.action.value if decision is not None else None,
                target=_target_text(decision) if decision is not None else None,
                utterance=decision.utterance if decision is not None else None,
                rationale=(
                    decision.rationale
                    if decision is not None
                    else (reflection.text if reflection is not None else None)
                ),
                delta_raw=decision.raw_upset if decision is not None else None,
                delta_clamped=ch.level if ch is not None else None,
                delta_charged=ch.charged if ch is not None else None,
                rule_level=req.rule_level,
                raw_increase=req.raw_increase,
                failure_reason=failure.value if failure is not None else None,
                warnings_json=json.dumps(list(val.warnings)) if val.warnings else None,
                memory_ids_json=json.dumps(list(req.memory_ids)) if req.memory_ids else None,
                targets_json=_targets(req),
                action_top5_json=_top5(rep),
                model=rep.model or None,
                provider_served=rep.provider_served or None,
                output_mode=rep.output_mode or None,
                seed=req.seed,
                tokens_in=rep.tokens_in,
                tokens_out=rep.tokens_out,
                latency_ms=rep.latency_ms,
                cost=rep.cost,
                injected=req.injected,
            )
        )
    return rows


def prompt_blob(request: CallRequest) -> bytes:
    """The messages sent, as zlib-compressed canonical JSON (for the replay log)."""
    data: list[Any] = [[m.role, m.content] for m in request.messages]
    return zlib.compress(canonical_json(data).encode("utf-8"), 9)


def replay_rows(attempts: Sequence[Attempt]) -> list[ReplayRow]:
    return [
        ReplayRow(
            agent_id=a.request.agent_id,
            call_kind=a.request.call_kind.value,
            attempt=a.request.attempt,
            prompt_hash=a.request.prompt_hash,
            reply=a.reply.text,
            error_kind=a.reply.error.value if a.reply.error is not None else None,
            prompt_blob=prompt_blob(a.request),
        )
        for a in attempts
    ]


# The per-tick loop ----------------------------------------------------------------------


class InjectingProvider:
    """Wraps a provider and answers the first attempt of chosen calls with a garbled reply
    instead of calling it (the smoke test of the repair path; rows are marked injected).
    Every other call goes to the wrapped provider."""

    GARBLED = (
        '{"action": "do_nothing", "target": null, "utterance": null, "upset": 0.1,'
        ' "rationale": "the the the the the the the the the the"}'
    )

    def __init__(self, inner: Provider, keys: Iterable[tuple[int, int]]) -> None:
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self._keys = frozenset(keys)

    def injects(self, request: CallRequest) -> bool:
        return (
            request.call_kind == CallKind.DECIDE
            and request.attempt == 1
            and (request.tick, request.agent_id) in self._keys
        )

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        passed = [r for r in requests if not self.injects(r)]
        answers = iter(self.inner.decide_batch(passed) if passed else [])
        return [
            RawReply(r.key, self.GARBLED, output_mode="injected", cost=0.0, latency_ms=0)
            if self.injects(r)
            else next(answers)
            for r in requests
        ]

    def close(self) -> None:
        self.inner.close()


@dataclass(frozen=True)
class LoopSettings:
    """How a run with decisions calls the model. `full_activation` is D18's mode (a call
    for every agent every tick); `memory_on=False` is U2's memory-off arm (the model is
    shown no recent perceptions or memories and nobody reflects)."""

    full_activation: bool = False
    memory_on: bool = True
    temperature: float = 1.0
    top_p: float = 0.9
    max_tokens_decide: int = 400
    max_tokens_reflect: int = 250


@dataclass(frozen=True)
class TickRows:
    """The Stage 3 rows of one tick and the mind's checkpoint after it."""

    decisions: list[DecisionRow]
    replay: list[ReplayRow]
    triggers: list[TriggerRow]
    memories: list[MemoryRow]
    trust: list[TrustRow]
    mind_json: str
    mind_fingerprint: str


def call_seed(run_seed: int, tick: int, agent_id: int, kind: CallKind, attempt: int) -> int:
    """The seed sent with a call: recorded, never relied on (providers may ignore it)."""
    return derive_seed(run_seed, f"call:{tick}:{agent_id}:{kind.value}:{attempt}") % 2**31


class DecisionLoop:
    """One run's decisions: owns the mind and the provider and advances the world a tick at
    a time (perceive, observe, gate, prompts, calls under D7, apply, resolve, settle)."""

    def __init__(
        self,
        provider: Provider,
        mind: MindState,
        *,
        settings: LoopSettings | None = None,
        budget: CallBudget | None = None,
        log: CallLog = NO_LOG,
    ) -> None:
        self.provider = provider
        self.mind = mind
        self.settings = settings or LoopSettings()
        self.budget = budget or CallBudget()
        self.log = log

    def _clocks(self) -> dict[tuple[int, str], int]:
        return {
            (aid, group): t
            for aid in self.mind.agent_ids
            for group, t in self.mind.agent(aid).clocks.items()
        }

    def _decide_request(
        self, cfg: WorldConfig, state: WorldState, perceived: Perceived, trigger: Trigger
    ) -> CallRequest:
        index = next(k for k, a in enumerate(state.agents) if a.agent_id == trigger.agent_id)
        ctx, memory_ids = decision_context(
            cfg, state, perceived, self.mind, index, trigger, memory_on=self.settings.memory_on
        )
        messages = decision_messages(ctx)
        rule_level, raw_increase = rule_values(cfg, perceived, index, trigger)
        tick = perceived.tick
        request = CallRequest(
            agent_id=trigger.agent_id,
            tick=tick,
            call_kind=CallKind.DECIDE,
            attempt=trigger.attempt,
            messages=messages,
            prompt_hash=prompt_hash(messages),
            prompt_version=PROMPT_VERSION,
            trigger=trigger,
            targets=ctx.targets,
            temperature=self.settings.temperature,
            top_p=self.settings.top_p,
            max_tokens=self.settings.max_tokens_decide,
            seed=call_seed(cfg.seed, tick, trigger.agent_id, CallKind.DECIDE, trigger.attempt),
            memory_ids=memory_ids,
            rule_level=rule_level,
            raw_increase=raw_increase,
        )
        if isinstance(self.provider, InjectingProvider) and self.provider.injects(request):
            request = replace(request, injected=True)
        return request

    def _reflect_request(self, cfg: WorldConfig, index: int, tick: int) -> CallRequest:
        ctx = reflection_context(cfg, self.mind, index, tick)
        messages = reflection_messages(ctx)
        aid = ctx.agent_id
        return CallRequest(
            agent_id=aid,
            tick=tick,
            call_kind=CallKind.REFLECT,
            attempt=1,
            messages=messages,
            prompt_hash=prompt_hash(messages),
            prompt_version=PROMPT_VERSION,
            trigger=None,
            temperature=self.settings.temperature,
            top_p=self.settings.top_p,
            max_tokens=self.settings.max_tokens_reflect,
            seed=call_seed(cfg.seed, tick, aid, CallKind.REFLECT, 1),
            memory_ids=tuple(m.memory_id for m in ctx.memories),
        )

    def tick(self, cfg: WorldConfig, state: WorldState) -> tuple[WorldState, TickOutput, TickRows]:
        tick = state.tick
        perceived = perceive(cfg, state)
        observed = observe(
            cfg, state, perceived, self.mind, full_activation=self.settings.full_activation
        )
        gated = gate(
            observed.candidates,
            tick=tick,
            seed=cfg.seed,
            n_agents=len(state.agents),
            clocks=self._clocks(),
        )
        for aid, group, t in gated.clocks:
            self.mind.agent(aid).clocks[group] = t
        carried = carry_over(self.mind, gated.dropped_for(CAPPED), tick)
        reflecting: tuple[int, ...] = ()
        if self.settings.memory_on:
            ids = self.mind.agent_ids
            reflecting = reflections_due(
                tick,
                agents=ids,
                last_reflection={a: self.mind.agent(a).last_reflection for a in ids},
                new_counts={a: self.mind.agent(a).new_since_reflection for a in ids},
                ended_charged=observed.ended_charged,
            )
        index_of = {a.agent_id: k for k, a in enumerate(state.agents)}
        requests = [self._decide_request(cfg, state, perceived, t) for t in gated.served]
        requests += [self._reflect_request(cfg, index_of[a], tick) for a in reflecting]

        outcomes, attempts = run_calls(self.provider, requests, budget=self.budget, log=self.log)
        applied = apply_outcomes(cfg, state, perceived, self.mind, outcomes)
        new_state, out = resolve(cfg, state, perceived, applied.decided)
        settle(self.mind, out)

        memories = self.mind.drain_new_memories()
        for m in memories:
            if m.tick != tick:
                raise RuntimeError(f"memory {m.memory_id} has tick {m.tick} in tick {tick}")
        rows = TickRows(
            decisions=decision_rows(attempts, applied.channels),
            replay=replay_rows(attempts),
            triggers=_trigger_rows(gated, observed.stale, carried),
            memories=[
                MemoryRow(
                    m.memory_id,
                    m.agent_id,
                    m.kind.value,
                    m.content,
                    m.importance,
                    m.source_agent,
                    m.disruption_id,
                )
                for m in memories
            ],
            trust=[TrustRow(a, b, v) for a, b, v in self.mind.drain_trust_changes()],
            mind_json=self.mind.to_json(),
            mind_fingerprint=self.mind.fingerprint(),
        )
        return new_state, out, rows


def _trigger_rows(
    gated: GateResult, stale: Sequence[Trigger], carried: Sequence[Trigger] = ()
) -> list[TriggerRow]:
    """Every trigger of the tick: served, dropped by gating (with its reason; "carried"
    for a capped social trigger moved to the next tick) and D7 re-queues dropped as stale,
    numbered per agent in that order."""
    moved = {id(t) for t in carried}
    entries: list[tuple[Trigger, str, str | None]] = [(t, "served", None) for t in gated.served]
    entries += [
        (t, "dropped", "carried" if id(t) in moved else reason) for t, reason in gated.dropped
    ]
    entries += [(t, "dropped", "stale") for t in stale]
    seq: dict[int, int] = {}
    rows = []
    for t, outcome, reason in sorted(entries, key=lambda e: e[0].agent_id):
        n = seq.get(t.agent_id, 0)
        seq[t.agent_id] = n + 1
        rows.append(
            TriggerRow(
                agent_id=t.agent_id,
                seq=n,
                kind=t.kind.value,
                origin_tick=t.origin_tick,
                attempt=t.attempt,
                disruption_id=t.disruption_id,
                source_agent=t.source_agent,
                outcome=outcome,
                reason=reason,
            )
        )
    return rows
