"""Regression tests for the fresh-agent review of the Stage 3 build (2026-10-29).

Each test pins a defect the review confirmed: money safety (caps by default, every paid
call counted across a failed tick and a resume), the council's rule that the D16 clamp never
reaches a prompt, reflections that miss memories, replays that drop the injected flag,
resumes that accept a changed prompt, a breaker blind on quiet ticks, and analysis that
crashed on thin cells.
"""

import json
import math
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from sandbox.core.mind import MindState
from sandbox.domain.decision import CallKind, FailureReason, RawReply
from sandbox.providers.errors import CreditError, ProviderDownError, SpendCapError
from sandbox.providers.scripted import ScriptedProvider, talkative_policy
from sandbox.runner import db
from sandbox.runner import run as run_module
from sandbox.runner.analysis import MIN_CELL, _summary
from sandbox.runner.decide import BREAKER_STREAK, CallLog
from sandbox.runner.run import (
    CALL_CAP_SHARE,
    ConfigMismatchError,
    RunConfig,
    _decision_loop,
    resume_run,
    start_run,
)
from sandbox.runner.scenarios import scenario
from sandbox.settings import Settings

TICKS, DISRUPTIONS = scenario("stage3-dev")
BASE = RunConfig(seed=101, n_agents=40, n_ticks=TICKS, disruptions=DISRUPTIONS)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "r.db"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        database_path=tmp_path / "r.db",
        call_log_dir=tmp_path / "calls",
        openrouter_api_key=None,
    )


def query(path, sql, *args):
    with closing(db.connect_reader(path)) as conn:
        return conn.execute(sql, args).fetchall()


def status(path, run_id):
    with closing(db.connect_reader(path)) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()


class Priced:
    """A scripted provider whose every call costs a fixed amount, counting calls served."""

    name, model = "scripted", ""

    def __init__(self, cost: float) -> None:
        self.inner = ScriptedProvider(seed=1)
        self.cost = cost
        self.served = 0

    def decide_batch(self, requests):
        self.served += len(requests)
        return [replace(r, cost=self.cost) for r in self.inner.decide_batch(requests)]

    def close(self):
        pass


def test_every_paid_call_is_counted_across_a_failed_tick_and_a_resume(db_path, settings):
    """A run stopped by its spend cap mid-tick, then resumed at the same cap, makes no
    further calls, and the call log holds every call the provider served; expected: the
    resume stops at once, log lines == calls served."""
    provider = Priced(0.01)
    cfg = replace(BASE, decider="scripted", spend_cap=0.25)
    with pytest.raises(SpendCapError):
        start_run(db_path, cfg, run_id="cap", provider=provider, settings=settings)
    served_before = provider.served
    with pytest.raises(SpendCapError):
        resume_run(db_path, "cap", provider=provider, settings=settings, spend_cap=0.25)
    assert provider.served == served_before
    spent, calls, _ = CallLog.totals(settings.call_log_dir, "cap")
    assert calls == provider.served
    assert spent == pytest.approx(0.01 * provider.served)


def test_a_live_run_gets_the_default_caps(db_path, settings, tmp_path):
    """A live run with no caps given gets the configured spend cap (U4) and a call cap of
    the stated share of agent-ticks; expected: $2 and ceil(0.5 x agents x ticks)."""
    record = {"n_agents": 40, "n_ticks": 120}
    decision = {"decider": "live", "model": "m/x", "activation": "gated", "memory": True}
    loop = _decision_loop(
        db_path,
        "live-caps",
        decision,
        1,
        MindState.empty(range(40)),
        ScriptedProvider(seed=1),
        settings,
        None,
        None,
        record,
    )
    loop.log.close()
    assert loop.budget.spend_cap == settings.spend_cap_usd == 2.0
    assert loop.budget.call_cap == math.ceil(CALL_CAP_SHARE["gated"] * 40 * 120)


def zero_upset(request):
    """Always do nothing with upset 0 (the clamp alone then decides any charge)."""
    if request.call_kind == CallKind.REFLECT:
        return talkative_policy(request, 0)
    return {
        "action": "do_nothing",
        "target": None,
        "utterance": None,
        "upset": 0.0,
        "rationale": "This does not bother me enough to change anything I do today.",
    }


def test_the_reactive_floor_never_reaches_a_prompt(db_path, settings, monkeypatch):
    """With a model that always answers upset 0, changing the reactive floor changes burden
    but no prompt (it used to decide which agents reflect later); expected: equal hashes."""
    from sandbox.domain import burden

    ticks, disruptions = scenario("stage3")
    cfg = RunConfig(seed=1, n_agents=40, n_ticks=ticks, disruptions=disruptions, decider="scripted")
    start_run(
        db_path, cfg, run_id="floorA", provider=ScriptedProvider(zero_upset), settings=settings
    )
    monkeypatch.setattr(burden, "REACTIVE_ONSET_MIN", 0.0)
    start_run(
        db_path, cfg, run_id="floorB", provider=ScriptedProvider(zero_upset), settings=settings
    )
    sql = (
        "SELECT tick, agent_id, call_kind, attempt, prompt_hash FROM decisions"
        " WHERE run_id = ? ORDER BY tick, agent_id, call_kind, attempt"
    )
    assert query(db_path, sql, "floorA") == query(db_path, sql, "floorB")


def test_every_reflection_is_shown_something(db_path, settings):
    """Memories written in a reflection tick reach the next reflection, so no reflection is
    asked about nothing; expected: every reflect call logs memory ids."""
    ticks, disruptions = scenario("stage3")
    cfg = RunConfig(seed=1, n_agents=40, n_ticks=ticks, disruptions=disruptions, decider="scripted")
    start_run(db_path, cfg, run_id="refl", provider=ScriptedProvider(seed=3), settings=settings)
    empty = query(
        db_path,
        "SELECT COUNT(*) FROM decisions WHERE run_id = 'refl' AND call_kind = 'reflect'"
        " AND memory_ids_json IS NULL",
    )[0][0]
    total = query(
        db_path, "SELECT COUNT(*) FROM decisions WHERE run_id = 'refl' AND call_kind = 'reflect'"
    )[0][0]
    assert total > 0 and empty == 0


def test_a_replay_keeps_the_injected_flag(db_path, settings):
    """Replaying a run with an injected garbled attempt marks that attempt injected again;
    expected: the same (tick, agent, attempt, injected) rows."""
    first = query_first(db_path, settings)
    source = replace(BASE, decider="scripted", inject=(first,))
    start_run(db_path, source, run_id="isrc", provider=ScriptedProvider(seed=2), settings=settings)
    cfg = run_module.replay_config(db_path, "isrc")
    start_run(db_path, cfg, run_id="irep", settings=settings)
    sql = (
        "SELECT tick, agent_id, call_kind, attempt, injected, failure_reason FROM decisions"
        " WHERE run_id = ? ORDER BY tick, agent_id, call_kind, attempt"
    )
    assert query(db_path, sql, "isrc") == query(db_path, sql, "irep")
    assert any(row[4] == 1 for row in query(db_path, sql, "irep"))


def query_first(db_path, settings):
    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="first",
        provider=ScriptedProvider(seed=2),
        settings=settings,
    )
    return tuple(
        query(
            db_path,
            "SELECT tick, agent_id FROM decisions WHERE run_id = 'first' AND call_kind = 'decide'"
            " ORDER BY tick, agent_id LIMIT 1",
        )[0]
    )


def test_resume_refuses_a_changed_prompt(db_path, settings, monkeypatch):
    """A run stopped and resumed under a different prompt version is refused; expected:
    ConfigMismatchError, status failed with config_mismatch."""
    cfg = replace(BASE, decider="scripted")
    start_run(
        db_path,
        cfg,
        run_id="prompt",
        provider=ScriptedProvider(seed=1),
        settings=settings,
        stop=lambda tick: tick == 5,
    )
    monkeypatch.setattr(run_module, "PROMPT_VERSION", "s3-changed")
    with pytest.raises(ConfigMismatchError):
        resume_run(db_path, "prompt", provider=ScriptedProvider(seed=1), settings=settings)
    assert status(db_path, "prompt")["failure_reason"].startswith("config_mismatch")


class Down:
    """Every call fails transiently, as during an outage."""

    name, model = "scripted", ""

    def decide_batch(self, requests):
        return [RawReply(r.key, None, error=FailureReason.PROVIDER_ERROR) for r in requests]

    def close(self):
        pass


def test_the_breaker_opens_on_quiet_ticks(db_path, settings):
    """With only three agents (one to three calls a tick), a run of transient failures still
    stops the run as provider_down; expected: failed with provider_down, few calls made."""
    cfg = replace(BASE, n_agents=3, gate=None, decider="scripted")
    with pytest.raises(ProviderDownError):
        start_run(db_path, cfg, run_id="down", provider=Down(), settings=settings)
    assert status(db_path, "down")["failure_reason"].startswith("provider_down")
    _, calls, _ = CallLog.totals(settings.call_log_dir, "down")
    assert calls <= BREAKER_STREAK + 3


def test_a_decider_needs_the_distance_rule_on():
    """The rule-off arm has no decider (decisions replace the rule); expected: ValueError."""
    with pytest.raises(ValueError, match="rule-off"):
        replace(BASE, decider="rule", distance_rule=False)


def test_a_thin_cell_is_untestable_not_a_crash():
    """Fewer than MIN_CELL matched decisions give "untestable" instead of a bootstrap;
    expected: outcome untestable with the count."""
    result = _summary({(1, 0): [0.1] * (MIN_CELL - 1)}, MIN_CELL - 1, 0.9)
    assert result == {"matched": MIN_CELL - 1, "level": 0.9, "outcome": "untestable"}


def test_the_listed_targets_are_stored_with_each_decision(db_path, settings):
    """Each decide row stores the targets its prompt listed (E2 P4 needs them); expected:
    JSON with the four action lists, and the chosen target among them."""
    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="targets",
        provider=ScriptedProvider(seed=1),
        settings=settings,
    )
    rows = query(
        db_path,
        "SELECT action, target, targets_json FROM decisions WHERE run_id = 'targets'"
        " AND call_kind = 'decide' AND action IN ('talk_to', 'share_news')",
    )
    assert rows
    for action, target, listed in rows:
        assert int(target[1:]) in json.loads(listed)[action]


# --- The 2026-11-06 audit ----------------------------------------------------------------


class Recording:
    """A scripted provider that keeps every request it is sent."""

    name, model = "scripted", ""

    def __init__(self) -> None:
        self.inner = ScriptedProvider(seed=3)
        self.requests = []

    def decide_batch(self, requests):
        self.requests += requests
        return self.inner.decide_batch(requests)

    def close(self):
        pass


def _section(text, header):
    return set(text.split(f"{header}\n", 1)[1].split("\n\n", 1)[0].splitlines())


def test_no_memory_is_shown_twice_in_one_prompt(db_path, settings):
    """A line under "Things you noticed recently" is not repeated under "What you remember";
    expected: the two sections share no line in any decide prompt."""
    ticks, disruptions = scenario("stage3")
    cfg = RunConfig(seed=1, n_agents=40, n_ticks=ticks, disruptions=disruptions, decider="scripted")
    rec = Recording()
    start_run(db_path, cfg, run_id="twice", provider=rec, settings=settings)
    decides = [r for r in rec.requests if r.call_kind == CallKind.DECIDE]
    assert decides
    for r in decides:
        text = r.messages[-1].content
        recent = _section(text, "Things you noticed recently:")
        assert not recent & _section(text, "What you remember:"), r.key


class PaysThenFails:
    """A provider whose every batch is served except one call, which hits a fatal 402."""

    name, model = "scripted", ""

    def __init__(self) -> None:
        self.inner = Priced(0.01)

    def decide_batch(self, requests):
        error = CreditError("402")
        error.replies = tuple(self.inner.decide_batch(requests[1:]))
        raise error

    def close(self):
        pass


def test_calls_served_before_a_fatal_error_are_counted(db_path, settings):
    """A batch where one call is fatal and the rest were served and paid for; expected: the
    call log counts every served call and its cost."""
    provider = PaysThenFails()
    with pytest.raises(CreditError):
        start_run(
            db_path,
            replace(BASE, decider="scripted"),
            run_id="paid",
            provider=provider,
            settings=settings,
        )
    spent, calls, _ = CallLog.totals(settings.call_log_dir, "paid")
    assert calls == provider.inner.served > 0
    assert spent == pytest.approx(0.01 * calls)


def test_a_torn_call_log_line_does_not_block_a_resume(tmp_path):
    """A hard power-off can leave the last log line half written or zero-filled; expected:
    the totals skip it and count the whole lines."""
    lines = ['{"cost": 0.01}', '{"cost": 0.02}', '{"cost": 0.0', "\x00\x00\x00"]
    (tmp_path / "torn.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert CallLog.totals(tmp_path, "torn") == (pytest.approx(0.03), 2, 0)
