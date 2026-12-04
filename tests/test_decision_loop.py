"""Stage 3 end to end: runs that decide through the model pipeline, on offline providers.

The gate items checked here (build pipeline Stage 3): the rule-based provider through the
pipeline reproduces the Stage 2 run exactly; each action has its stated effect; only onset
and change decisions move burden (U1); D7's attempts, re-queue, lost rate and invalid
flag; a replay reproduces a run exactly, including a repaired call, and refuses a changed
prompt or a missing entry with a typed failure; a killed run resumes with its minds to the
same fingerprints; caps stop a run with a resumable typed failure.
"""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from sandbox.domain import burden
from sandbox.domain.citymap import build_map, town2_map
from sandbox.domain.decision import CallKind
from sandbox.domain.disruptions import Disruption, DisruptionType, PlacementError
from sandbox.providers.errors import ReplayMismatchError, ReplayMissingError, SpendCapError
from sandbox.providers.scripted import ScriptedProvider, talkative_policy
from sandbox.runner import db
from sandbox.runner.run import (
    RunConfig,
    decision_stats,
    replay_config,
    resume_run,
    start_run,
    validate_placements,
)
from sandbox.runner.scenarios import ROADBLOCK_TILE
from sandbox.settings import Settings

CITY = town2_map()
GRID31 = dict(map_layout="grid", map_width=31, map_height=21, map_block=10)
TOWN2 = dict(map_layout="town2", map_width=41, map_height=31, map_block=None)
N_AGENTS = 12
TICKS = 28


def _scenario() -> tuple[Disruption, ...]:
    """A roadblock at the centre from tick 2, then a more severe two-tile road closure from
    tick 10 near it, so leaders change; both checked for a valid placement."""
    block = Disruption(0, DisruptionType.ROADBLOCK, 0.6, 2, 16, (ROADBLOCK_TILE,))
    cx, cy = CITY.xy(ROADBLOCK_TILE)
    for x in range(cx - 6, cx + 7):
        for y in range(cy - 5, cy + 6):
            tiles = (CITY.tile(x, y), CITY.tile(x + 1, y))
            if not all(t in CITY.roads for t in tiles) or block.tiles[0] in tiles:
                continue
            closure = Disruption(1, DisruptionType.ROAD_CLOSURE, 0.9, 10, 8, tiles)
            try:
                validate_placements(CITY, (block, closure))
            except PlacementError:
                continue
            return block, closure
    raise AssertionError("no valid closure placement near the centre")


SCENARIO = _scenario()
BASE = RunConfig(seed=2, n_agents=N_AGENTS, n_ticks=TICKS, disruptions=SCENARIO)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None, database_path=tmp_path / "s.db", call_log_dir=tmp_path / "calls"
    )


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "s.db"


def run_row(db_path, run_id):
    with closing(db.connect_reader(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()


def query(db_path, sql, *args):
    with closing(db.connect_reader(db_path)) as conn:
        return conn.execute(sql, args).fetchall()


# --- Equivalence -------------------------------------------------------------------------


def test_rule_provider_through_the_pipeline_matches_the_distance_rule(db_path, settings):
    """A run deciding with the rule-based provider ends with the same world fingerprint as
    the Stage 2 distance-rule run, and every agent tick's burden is equal; expected: equal."""
    start_run(db_path, BASE, run_id="stage2", settings=settings)
    start_run(db_path, replace(BASE, decider="rule"), run_id="rule", settings=settings)
    a, b = run_row(db_path, "stage2"), run_row(db_path, "rule")
    assert a["status"] == b["status"] == "complete"
    assert a["final_fingerprint"] == b["final_fingerprint"]
    sql = "SELECT tick, agent_id, burden FROM agent_ticks WHERE run_id = ? ORDER BY tick, agent_id"
    assert query(db_path, sql, "stage2") == query(db_path, sql, "rule")
    charged = query(
        db_path,
        "SELECT COUNT(*) FROM decisions WHERE run_id = 'rule' AND burden_channel = 1",
    )[0][0]
    assert charged > 0
    assert b["lost_rate"] == 0.0 and json.loads(b["flags_json"])["invalid"] is False


def test_a_replay_of_a_rule_run_keeps_the_rule_charges(db_path, settings):
    """A replay of a rule-based run charges as the rule did (added, not raised to a level);
    expected: the replay ends with the rule run's fingerprint."""
    start_run(db_path, replace(BASE, decider="rule"), run_id="rule2", settings=settings)
    start_run(db_path, replay_config(db_path, "rule2"), run_id="again", settings=settings)
    a, b = run_row(db_path, "rule2"), run_row(db_path, "again")
    assert b["status"] == "complete"
    assert a["final_fingerprint"] == b["final_fingerprint"]


def test_a_stage2_run_has_no_decision_block_or_rows(db_path, settings):
    """A run without a decider keeps Stage 2's configuration and writes no Stage 3 rows;
    expected: no "decision" key, zero decisions, no mind checkpoint."""
    start_run(db_path, BASE, run_id="plain", settings=settings)
    row = run_row(db_path, "plain")
    assert "decision" not in json.loads(row["config_json"])
    assert query(db_path, "SELECT COUNT(*) FROM decisions WHERE run_id = 'plain'")[0][0] == 0
    assert (
        query(
            db_path,
            "SELECT COUNT(*) FROM checkpoints WHERE run_id = 'plain' AND mind_json IS NOT NULL",
        )[0][0]
        == 0
    )


# --- What actions do ---------------------------------------------------------------------


def scripted(action_for):
    """A provider that answers decisions with `action_for(request)` (a dict, or None for
    the quiet default) and reflections with the default template."""

    def script(request):
        if request.call_kind == CallKind.REFLECT:
            return talkative_policy(request, 0)
        reply = action_for(request)
        if reply is None:
            return {
                "action": "do_nothing",
                "target": None,
                "utterance": None,
                "upset": request.rule_level or 0.0,
                "rationale": "Nothing about this needs me to change my plans today at all.",
            }
        return reply

    return ScriptedProvider(script)


def first_listed(request, action):
    targets = getattr(request.targets, action)
    return targets[0] if targets else None


def test_talk_to_delivers_a_conversation_and_builds_trust(db_path, settings):
    """talk_to gives the listener a conversation memory, a conversation trigger next tick,
    and trust +0.05 both ways; expected: all three stored."""

    def talk(request):
        target = first_listed(request, "talk_to")
        if target is None:
            return None
        return {
            "action": "talk_to",
            "target": f"A{target}",
            "utterance": "Did you see the roadblock near the junction this morning?",
            "upset": request.rule_level or 0.1,
            "rationale": "I want to know whether my neighbour has been affected by it too.",
        }

    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="talk",
        provider=scripted(talk),
        settings=settings,
    )
    talks = query(
        db_path,
        "SELECT tick, agent_id, target FROM decisions WHERE run_id = 'talk'"
        " AND action = 'talk_to' ORDER BY tick, agent_id",
    )
    assert talks
    tick, speaker, target = talks[0]
    listener = int(target[1:])
    heard = query(
        db_path,
        "SELECT COUNT(*) FROM memories WHERE run_id = 'talk' AND agent_id = ? AND tick = ?"
        " AND kind = 'conversation' AND source_agent = ? AND content LIKE '%said to you%'",
        listener,
        tick,
        speaker,
    )[0][0]
    assert heard == 1
    # Trust lives in the mind checkpoint (only the last is kept); it never falls, so the
    # end-of-run value is at least what the talk gave.
    [(mind_json,)] = query(db_path, "SELECT mind_json FROM checkpoints WHERE run_id = 'talk'")
    trust = {(a, b): v for a, b, v in json.loads(mind_json)["trust"]}
    assert trust[(speaker, listener)] >= 0.55 and trust[(listener, speaker)] >= 0.55
    later = query(
        db_path,
        "SELECT COUNT(*) FROM triggers WHERE run_id = 'talk' AND agent_id = ? AND tick = ?"
        " AND kind = 'conversation' AND source_agent = ?",
        listener,
        tick + 1,
        speaker,
    )[0][0]
    assert later == 1


def test_only_onset_change_and_delay_decisions_move_burden(db_path, settings):
    """Under the legacy rules, with a talkative provider, decisions on news, conversation
    and ended triggers never charge burden (U1); a reply about a hold-up does (2026-11-06);
    expected: every burden_channel row is onset, change or delay, and the charges sum to
    d_decision."""
    start_run(
        db_path,
        replace(BASE, decider="scripted", tuning=burden.LEGACY_TUNING),
        run_id="talky",
        provider=ScriptedProvider(seed=4),
        settings=settings,
    )
    kinds = {
        k
        for (k,) in query(
            db_path,
            "SELECT DISTINCT trigger_kind FROM decisions WHERE run_id = 'talky'"
            " AND burden_channel = 1",
        )
    }
    assert kinds and kinds <= {"onset", "change", "delay"}
    other = {
        k
        for (k,) in query(
            db_path, "SELECT DISTINCT trigger_kind FROM decisions WHERE run_id = 'talky'"
        )
    }
    assert other & {"news", "conversation", "ended"}
    total_decision = query(
        db_path, "SELECT COALESCE(SUM(d_decision), 0) FROM agent_ticks WHERE run_id = 'talky'"
    )[0][0]
    charged = query(
        db_path, "SELECT COALESCE(SUM(delta_charged), 0) FROM decisions WHERE run_id = 'talky'"
    )[0][0]
    assert total_decision == pytest.approx(charged)


def test_move_to_sends_the_next_day_trip_to_the_chosen_place(db_path, settings):
    """move_to on a day tick replaces that tick's routine trip; expected: the agent ends the
    tick at the chosen place."""

    def move(request):
        if request.trigger is None or request.trigger.kind.value != "onset":
            return None
        target = first_listed(request, "move_to")
        if target is None:
            return None
        return {
            "action": "move_to",
            "target": f"P{target}",
            "utterance": None,
            "upset": request.rule_level or 0.2,
            "rationale": "I would rather go somewhere quieter until the road is clear again.",
        }

    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="move",
        provider=scripted(move),
        settings=settings,
    )
    moves = query(
        db_path,
        "SELECT tick, agent_id, target FROM decisions WHERE run_id = 'move'"
        " AND action = 'move_to' AND tick % 4 != 3 ORDER BY tick, agent_id",
    )
    assert moves
    tick, agent, target = moves[0]
    place = query(
        db_path,
        "SELECT place_id FROM agent_ticks WHERE run_id = 'move' AND tick = ? AND agent_id = ?",
        tick,
        agent,
    )[0][0]
    assert place == int(target[1:])


def test_avoid_keeps_routine_trips_away_for_two_days(db_path, settings):
    """avoid on the agent's workplace sends its morning trips elsewhere while it holds;
    expected: no morning tick ends at work during the avoidance."""

    def avoid(request):
        if request.trigger is None or request.trigger.kind.value != "onset":
            return None
        listed = request.targets.avoid
        work = [p for p in listed if p in WORK]
        if not work:
            return None
        return {
            "action": "avoid",
            "target": f"P{work[0]}",
            "utterance": None,
            "upset": request.rule_level or 0.2,
            "rationale": "Getting to work means going past the closure so I will stay away.",
        }

    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="avoid",
        provider=scripted(avoid),
        settings=settings,
    )
    avoids = query(
        db_path,
        "SELECT tick, agent_id, target FROM decisions WHERE run_id = 'avoid' AND action = 'avoid'",
    )
    assert avoids
    for tick, agent, target in avoids:
        place = int(target[1:])
        mornings = [t for t in range(tick, tick + 8) if t % 4 == 0 and t < TICKS]
        for t in mornings:
            (ended_at,) = query(
                db_path,
                "SELECT place_id FROM agent_ticks WHERE run_id = 'avoid' AND tick = ?"
                " AND agent_id = ?",
                t,
                agent,
            )[0]
            assert ended_at != place


WORK = frozenset(p.place_id for p in CITY.places if p.kind.value == "work")


# --- D7 ----------------------------------------------------------------------------------


def test_failed_replies_are_repaired_requeued_then_lost(db_path, settings):
    """A reply that always fails validation gets attempt 1, a same-tick repair (attempt 2),
    a next-tick re-queue (attempt 3), then counts as lost; the run is flagged invalid;
    expected: attempts 1-3 stored, lost_rate above 2%, invalid flag set."""

    def broken(request):
        return "not json at all"

    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="broken",
        provider=ScriptedProvider(broken),
        settings=settings,
    )
    attempts = {
        a
        for (a,) in query(
            db_path,
            "SELECT DISTINCT attempt FROM decisions WHERE run_id = 'broken'"
            " AND call_kind = 'decide'",
        )
    }
    assert attempts == {1, 2, 3}
    row = run_row(db_path, "broken")
    assert row["status"] == "complete"
    assert row["lost_rate"] > 0.02
    assert json.loads(row["flags_json"])["invalid"] is True
    with closing(db.connect_reader(db_path)) as conn:
        stats = decision_stats(conn, "broken")
    assert stats["lost"] == stats["decisions"]


def test_an_injected_garbled_first_attempt_is_repaired(db_path, settings):
    """An injected garbled first attempt is marked injected and followed by a same-tick
    repair that is applied; expected: attempt 1 injected and failed, attempt 2 applied."""
    first = query_first_decision(db_path, settings)
    cfg = replace(BASE, decider="scripted", inject=(first,))
    start_run(db_path, cfg, run_id="inj", provider=ScriptedProvider(seed=1), settings=settings)
    rows = query(
        db_path,
        "SELECT attempt, injected, failure_reason FROM decisions WHERE run_id = 'inj'"
        " AND tick = ? AND agent_id = ? AND call_kind = 'decide' ORDER BY attempt",
        *first,
    )
    assert rows[0] == (1, 1, "garbled_content")
    assert rows[1][0] == 2 and rows[1][2] in (None, "out_of_range")


def query_first_decision(db_path, settings):
    """(tick, agent) of the first decision a scripted run makes."""
    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="probe",
        provider=ScriptedProvider(seed=1),
        settings=settings,
    )
    return tuple(
        query(
            db_path,
            "SELECT tick, agent_id FROM decisions WHERE run_id = 'probe' AND call_kind = 'decide'"
            " ORDER BY tick, agent_id LIMIT 1",
        )[0]
    )


# --- Replay ------------------------------------------------------------------------------

DECISION_COLUMNS = (
    "tick, agent_id, call_kind, attempt, prompt_hash, raw_reply, action, target, utterance,"
    " delta_raw, delta_clamped, delta_charged, failure_reason, memory_ids_json"
)
DECISIONS_SQL = (
    f"SELECT {DECISION_COLUMNS} FROM decisions WHERE run_id = ?"
    " ORDER BY tick, agent_id, call_kind, attempt"
)


def test_replay_reproduces_a_run_with_a_repair_exactly(db_path, settings):
    """Replaying a run (one injected repair included) from its replay log gives the same
    world and mind fingerprints and the same decision rows; expected: identical."""
    first = query_first_decision(db_path, settings)
    source = replace(BASE, decider="scripted", inject=(first,))
    start_run(db_path, source, run_id="src", provider=ScriptedProvider(seed=7), settings=settings)
    replay_cfg = replace(source, decider="replay", replay_of="src", inject=())
    start_run(db_path, replay_cfg, run_id="rep", settings=settings)
    a, b = run_row(db_path, "src"), run_row(db_path, "rep")
    assert b["status"] == "complete"
    assert a["final_fingerprint"] == b["final_fingerprint"]
    assert a["final_mind_fingerprint"] == b["final_mind_fingerprint"]
    sql = DECISIONS_SQL
    assert query(db_path, sql, "src") == query(db_path, sql, "rep")


def test_a_legacy_run_replays_to_its_stored_index(db_path, settings):
    """A run made under the legacy tuning (every run before 2026-12-01) replays to the same
    index on every tick, though new runs default to the tuned rules; expected: identical
    index series and fingerprints."""
    source = replace(BASE, decider="scripted", tuning=burden.LEGACY_TUNING)
    start_run(db_path, source, run_id="old", provider=ScriptedProvider(seed=7), settings=settings)
    start_run(db_path, replay_config(db_path, "old"), run_id="old-rep", settings=settings)
    sql = "SELECT tick, value FROM index_series WHERE run_id = ? ORDER BY tick, scope"
    assert query(db_path, sql, "old") == query(db_path, sql, "old-rep")
    old, rep = run_row(db_path, "old"), run_row(db_path, "old-rep")
    assert old["final_fingerprint"] == rep["final_fingerprint"]


def test_replay_refuses_a_changed_prompt(db_path, settings, monkeypatch):
    """A replay whose prompt differs from the logged one stops with a typed failure;
    expected: ReplayMismatchError and status failed with code replay_mismatch."""
    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="src2",
        provider=ScriptedProvider(seed=3),
        settings=settings,
    )
    from sandbox.domain.decision import Message
    from sandbox.runner import decide

    original = decide.decision_messages

    def changed(ctx):
        return (*original(ctx), Message("user", "One more line the logged run never sent."))

    monkeypatch.setattr(decide, "decision_messages", changed)
    with pytest.raises(ReplayMismatchError):
        start_run(
            db_path,
            replace(BASE, decider="replay", replay_of="src2"),
            run_id="rep2",
            settings=settings,
        )
    row = run_row(db_path, "rep2")
    assert row["status"] == "failed" and row["failure_reason"].startswith("replay_mismatch")


def test_replay_refuses_a_missing_entry(db_path, settings):
    """A replay that needs a call the log lacks stops with a typed failure; expected:
    ReplayMissingError."""
    start_run(
        db_path,
        replace(BASE, decider="scripted", n_ticks=8),
        run_id="short",
        provider=ScriptedProvider(seed=3),
        settings=settings,
    )
    with pytest.raises(ReplayMissingError):
        start_run(
            db_path,
            replace(BASE, decider="replay", replay_of="short"),
            run_id="long",
            settings=settings,
        )


# --- Resume and caps ---------------------------------------------------------------------


def test_a_stopped_run_resumes_with_its_minds_to_the_same_fingerprints(db_path, settings):
    """A run stopped at tick 13 and resumed ends with the world and mind fingerprints of an
    uninterrupted run, with the same decisions and memories; expected: identical."""
    cfg = replace(BASE, decider="scripted")
    start_run(db_path, cfg, run_id="whole", provider=ScriptedProvider(seed=5), settings=settings)
    start_run(
        db_path,
        cfg,
        run_id="split",
        provider=ScriptedProvider(seed=5),
        settings=settings,
        stop=lambda tick: tick == 13,
    )
    assert run_row(db_path, "split")["status"] == "stopped"
    resume_run(db_path, "split", provider=ScriptedProvider(seed=5), settings=settings)
    a, b = run_row(db_path, "whole"), run_row(db_path, "split")
    assert b["status"] == "complete"
    assert a["final_fingerprint"] == b["final_fingerprint"]
    assert a["final_mind_fingerprint"] == b["final_mind_fingerprint"]
    sql = DECISIONS_SQL
    assert query(db_path, sql, "whole") == query(db_path, sql, "split")
    mem = (
        "SELECT memory_id, agent_id, tick, kind, content FROM memories WHERE run_id = ?"
        " ORDER BY memory_id"
    )
    assert query(db_path, mem, "whole") == query(db_path, mem, "split")


def test_the_call_cap_stops_a_run_resumably(db_path, settings):
    """A run that would pass its call cap stops with a typed, resumable spend_cap failure,
    and resumes to completion with a higher cap; expected: failed then complete."""
    cfg = replace(BASE, decider="scripted", call_cap=10)
    with pytest.raises(SpendCapError):
        start_run(
            db_path, cfg, run_id="capped", provider=ScriptedProvider(seed=2), settings=settings
        )
    row = run_row(db_path, "capped")
    assert row["status"] == "failed" and row["failure_reason"].startswith("spend_cap")
    resume_run(db_path, "capped", provider=ScriptedProvider(seed=2), settings=settings)
    assert run_row(db_path, "capped")["status"] == "complete"


def test_full_activation_calls_every_agent_every_tick(db_path, settings):
    """In full activation (D18) every agent decides every tick; expected: one decide call
    per agent per tick (first attempts)."""
    cfg = replace(BASE, decider="rule", activation="full", n_ticks=8)
    start_run(db_path, cfg, run_id="full", settings=settings)
    (n,) = query(
        db_path,
        "SELECT COUNT(*) FROM decisions WHERE run_id = 'full' AND call_kind = 'decide'"
        " AND attempt = 1",
    )[0]
    assert n == N_AGENTS * 8


def test_memory_off_shows_no_memories_and_nobody_reflects(db_path, settings):
    """With memory off (U2's arm) no prompt shows a memory and no reflection is made;
    expected: no memory ids logged, zero reflect calls."""
    cfg = replace(BASE, decider="scripted", memory=False)
    start_run(db_path, cfg, run_id="nomem", provider=ScriptedProvider(seed=2), settings=settings)
    assert (
        query(
            db_path,
            "SELECT COUNT(*) FROM decisions WHERE run_id = 'nomem' AND memory_ids_json IS NOT NULL",
        )[0][0]
        == 0
    )
    assert (
        query(
            db_path,
            "SELECT COUNT(*) FROM decisions WHERE run_id = 'nomem' AND call_kind = 'reflect'",
        )[0][0]
        == 0
    )


def test_reflections_reach_later_prompts(db_path, settings):
    """A reflection memory is retrieved into a later decision's prompt (the live gate's
    reflection check); expected: at least one reflection id in a later memory_ids_json."""
    cfg = replace(BASE, decider="scripted", n_ticks=TICKS)
    start_run(db_path, cfg, run_id="refl", provider=ScriptedProvider(seed=6), settings=settings)
    reflections = {
        mid
        for (mid,) in query(
            db_path, "SELECT memory_id FROM memories WHERE run_id = 'refl' AND kind = 'reflection'"
        )
    }
    assert reflections
    shown = set()
    for (ids,) in query(
        db_path,
        "SELECT memory_ids_json FROM decisions WHERE run_id = 'refl'"
        " AND memory_ids_json IS NOT NULL",
    ):
        shown |= set(json.loads(ids))
    assert reflections & shown


def test_every_call_is_logged_once(db_path, settings, tmp_path):
    """The call log has one JSON line per stored attempt (NFR-06); expected: equal counts."""
    start_run(
        db_path,
        replace(BASE, decider="scripted", n_ticks=12),
        run_id="logged",
        provider=ScriptedProvider(seed=2),
        settings=settings,
    )
    lines = (tmp_path / "calls" / "logged.jsonl").read_text(encoding="utf-8").splitlines()
    (n,) = query(db_path, "SELECT COUNT(*) FROM decisions WHERE run_id = 'logged'")[0]
    assert len(lines) == n > 0
    assert all("api_key" not in line for line in lines)


def test_prompts_never_depend_on_burden_or_the_clamp(db_path, settings, monkeypatch):
    """Two scripted runs, the second with the D16 clamp sizes changed, send prompts with
    identical hashes although burden differs: burden never enters a prompt, so a later
    resize of D16 can be re-applied by replay (council rule); expected: equal hashes,
    different burden."""
    from sandbox.domain import burden

    cfg = replace(BASE, decider="scripted")
    start_run(db_path, cfg, run_id="clampA", provider=ScriptedProvider(seed=8), settings=settings)
    monkeypatch.setattr(burden, "CALM_ONSET_MAX", 0.1)
    monkeypatch.setattr(burden, "REACTIVE_ONSET_MIN", 0.85)
    monkeypatch.setattr(burden, "ONSET_CAP", 0.7)
    start_run(db_path, cfg, run_id="clampB", provider=ScriptedProvider(seed=8), settings=settings)
    hashes = (
        "SELECT tick, agent_id, call_kind, attempt, prompt_hash FROM decisions"
        " WHERE run_id = ? ORDER BY tick, agent_id, call_kind, attempt"
    )
    assert query(db_path, hashes, "clampA") == query(db_path, hashes, "clampB")
    burdens = "SELECT burden FROM agent_ticks WHERE run_id = ? ORDER BY tick, agent_id"
    assert query(db_path, burdens, "clampA") != query(db_path, burdens, "clampB")


def test_logical_decisions_count_first_attempts(db_path, settings):
    """A decision is counted once, at its first attempt, even when an agent answers a
    conversation the tick after it heard it; expected: decisions == attempt-1 decide rows."""
    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="count",
        provider=ScriptedProvider(seed=9),
        settings=settings,
    )
    (first,) = query(
        db_path,
        "SELECT COUNT(*) FROM decisions WHERE run_id = 'count' AND call_kind = 'decide'"
        " AND attempt = 1",
    )[0]
    with closing(db.connect_reader(db_path)) as conn:
        assert decision_stats(conn, "count")["decisions"] == first


def test_a_reply_about_a_hold_up_raises_burden_to_its_level(db_path, settings):
    """On the town runs use, with 100 residents and the pinned disruptions early, some trips
    lose 4 or more steps; replies of 0.7 about them go to burden, each charge is what lifts
    the agent to 0.7, and the charges add up to d_decision; expected: delay rows charge > 0."""
    from sandbox.runner.scenarios import scenario

    _, pinned = scenario("stage3")
    early = tuple(replace(d, start_tick=d.start_tick % 8) for d in pinned)

    def upset(request):
        kind = request.trigger.kind.value if request.trigger is not None else None
        return {
            "action": "do_nothing",
            "target": None,
            "utterance": None,
            "upset": 0.7 if kind == "delay" else 0.0,
            "rationale": "I keep to my day and see how the roads are later on this week.",
        }

    start_run(
        db_path,
        RunConfig(seed=1, n_ticks=16, disruptions=early, decider="scripted"),
        run_id="jam",
        provider=scripted(upset),
        settings=settings,
    )
    rows = query(
        db_path,
        "SELECT burden_channel, delta_clamped, delta_charged FROM decisions"
        " WHERE run_id = 'jam' AND trigger_kind = 'delay' AND action IS NOT NULL",
    )
    assert rows and all(ch == 1 and level == 0.7 for ch, level, _ in rows)
    assert sum(c for _, _, c in rows) > 0
    total_decision = query(
        db_path, "SELECT COALESCE(SUM(d_decision), 0) FROM agent_ticks WHERE run_id = 'jam'"
    )[0][0]
    charged = query(
        db_path, "SELECT COALESCE(SUM(delta_charged), 0) FROM decisions WHERE run_id = 'jam'"
    )[0][0]
    assert total_decision == pytest.approx(charged)


def test_a_disruption_reply_raises_burden_to_its_level_not_on_top(db_path, settings):
    """Decided 2026-11-11: an onset or change reply lifts burden at most to its level, never
    on top of what hold-ups or an earlier disruption left. Replies of 0.6 about hold-ups,
    0.3 on onset and 0.8 on change, pinned disruptions early; expected: wherever a decision
    charged, burden before traffic is at most 0.8, and some change charge was cut short."""
    from sandbox.runner.scenarios import scenario

    _, pinned = scenario("stage3")
    early = tuple(replace(d, start_tick=d.start_tick % 8) for d in pinned)
    levels = {"delay": 0.6, "onset": 0.3, "change": 0.8}

    def reply(request):
        kind = request.trigger.kind.value if request.trigger is not None else None
        return {
            "action": "do_nothing",
            "target": None,
            "utterance": None,
            "upset": levels.get(kind, 0.0),
            "rationale": "I keep to my day and see how the roads are later on this week.",
        }

    start_run(
        db_path,
        RunConfig(
            seed=1, n_ticks=24, disruptions=early, decider="scripted", tuning=burden.LEGACY_TUNING
        ),
        run_id="level",
        provider=scripted(reply),
        settings=settings,
    )
    rows = query(
        db_path,
        "SELECT burden, d_traffic FROM agent_ticks WHERE run_id = 'level' AND d_decision > 0",
    )
    assert rows and all(b - t <= 0.8 + 1e-9 for b, t in rows)
    cut = query(
        db_path,
        "SELECT COUNT(*) FROM decisions WHERE run_id = 'level' AND burden_channel = 1"
        " AND trigger_kind = 'change' AND delta_charged > 0"
        " AND delta_charged < delta_clamped - 0.3 - 1e-9",
    )[0][0]
    assert cut > 0


def test_the_models_level_is_held_only_to_the_distance_cap(db_path, settings):
    """U8: every charged level is the model's own upset, capped only at 0.9 x DECAY for its
    distance band; calm agents can exceed 0.25; expected: level == min(raw, cap) always."""
    from sandbox.domain.burden import DECAY, ONSET_CAP

    start_run(
        db_path,
        replace(BASE, decider="scripted"),
        run_id="u8",
        provider=scripted(
            lambda r: {
                "action": "do_nothing",
                "target": None,
                "utterance": None,
                "upset": 0.8,
                "rationale": "This bothers me a great deal and I keep thinking about it today.",
            }
        ),
        settings=settings,
    )
    rows = query(
        db_path,
        "SELECT d.delta_raw, d.delta_clamped, s.band FROM decisions d JOIN stimuli s"
        " ON s.run_id = d.run_id AND s.tick = d.tick AND s.agent_id = d.agent_id"
        " AND s.kind = d.trigger_kind WHERE d.run_id = 'u8' AND d.burden_channel = 1",
    )
    assert rows
    bands = {"street": 0, "nearby": 1, "area": 2}
    for raw, level, band in rows:
        assert level == min(raw, ONSET_CAP * DECAY[bands[band]])


@pytest.mark.parametrize("layout", [GRID31, TOWN2], ids=["grid", "town2"])
def test_a_rule_run_replays_to_the_same_fingerprint_on_either_town(db_path, settings, layout):
    # Without a disruption nobody is stirred, so there are no decisions to replay.
    city = build_map(layout["map_layout"], 1, layout["map_width"], layout["map_height"],
                     layout["map_block"])  # fmt: skip
    road = min(city.roads, key=lambda t: abs(t % city.width - 15) + abs(t // city.width - 10))
    block = (Disruption(0, DisruptionType.ROADBLOCK, 0.6, 2, 16, (road,)),)
    cfg = RunConfig(seed=2, n_agents=N_AGENTS, n_ticks=TICKS, n_traffic=30, decider="rule",
                    disruptions=block, **layout)  # fmt: skip
    start_run(db_path, cfg, run_id="src", settings=settings)
    start_run(db_path, replay_config(db_path, "src"), run_id="again", settings=settings)
    a, b = run_row(db_path, "src"), run_row(db_path, "again")
    assert b["status"] == "complete" and a["final_fingerprint"] == b["final_fingerprint"]
    assert json.loads(a["config_json"])["map"] == json.loads(b["config_json"])["map"]


# --- Tuned charges for hold-ups (2026-12-01) ---------------------------------------------


def _charge_of(kind, upset, now, tuning, reached=False):
    """The burden one reply of this trigger kind adds for agent 0 when its burden after
    recovery is `now` and a disruption does (`reached`) or does not reach it, applied
    straight through apply_outcomes."""
    from dataclasses import replace as _replace

    from sandbox.core.apply import apply_outcomes
    from sandbox.core.mind import MindState
    from sandbox.core.state import WorldConfig, initial_state
    from sandbox.core.step import perceive
    from sandbox.domain.citymap import generate_map
    from sandbox.domain.decision import Action, CallOutcome, Trigger, TriggerKind, ValidatedDecision
    from sandbox.domain.population import sample_population
    from sandbox.domain.routine import assign_destinations
    from sandbox.domain.synthetic import synthetic_respondents

    city = generate_map(1)
    specs = tuple(sample_population(synthetic_respondents(0), 4, 1))
    cfg = WorldConfig(
        city, specs, tuple(assign_destinations(city, specs, 1)), (), seed=1, n_ticks=4,
        decision_mode="pipeline", tuning=tuning,
    )  # fmt: skip
    state = initial_state(cfg)
    p = perceive(cfg, state)
    lead = burden.Stimulus(0, 0.5, 1) if reached else None
    p = _replace(p, recovered=(now,) + p.recovered[1:], current=(lead,) + p.current[1:])
    aid = state.agents[0].agent_id
    source = state.agents[1].agent_id
    about = 0 if kind in ("onset", "change") else None
    trigger = Trigger(aid, TriggerKind(kind), 0, disruption_id=about, source_agent=source)
    reply = ValidatedDecision(Action.DO_NOTHING, None, None, upset, "because", upset)
    mind = MindState.empty(a.agent_id for a in state.agents)
    outcome = CallOutcome(aid, CallKind.DECIDE, trigger, (), reply)
    applied = apply_outcomes(cfg, state, p, mind, [outcome])
    return applied.decided.delta.get(aid, 0.0)


STACK = burden.Tuning(False, 0.5)


def test_delay_adds_up_while_a_disruption_reaches_the_agent():
    """With delay_stack 0.5, a hold-up reply of 0.4 while a disruption reaches the agent adds
    0.5 x 0.4 of the room left below 1 on top of 0.3; expected: 0.14."""
    assert _charge_of("delay", 0.4, 0.3, STACK, reached=True) == pytest.approx(0.14)


def test_added_hold_ups_never_reach_the_ceiling():
    """Even at full stack and the strongest reply, an agent at 0.95 gains less than the 0.05
    left; expected: below 0.05."""
    full = burden.Tuning(False, 1.0)
    assert _charge_of("delay", 1.0, 0.95, full, reached=True) < 0.05


def test_everyday_hold_ups_add_up_under_everyday_stack():
    """With everyday_stack 0.5 and no disruption reaching the agent, a hold-up reply of 0.4
    adds 0.5 x 0.4 of the room left below 1 on top of 0.3; expected: 0.14."""
    everyday = burden.Tuning(False, 0.0, False, everyday_stack=0.5)
    assert _charge_of("delay", 0.4, 0.3, everyday) == pytest.approx(0.14)


def test_an_everyday_delay_still_raises_to_its_level():
    """With stacking on but no disruption reaching the agent, an everyday hold-up of 0.4
    raises 0.3 to 0.4, as before; expected: 0.1."""
    assert _charge_of("delay", 0.4, 0.3, STACK) == pytest.approx(0.1)


def test_delay_raises_to_level_when_stack_is_zero():
    """Without stacking a hold-up reply of 0.4 raises 0.3 to 0.4 even while reached;
    expected: 0.1."""
    assert _charge_of("delay", 0.4, 0.3, burden.LEGACY_TUNING, reached=True) == pytest.approx(0.1)


ON_TOP = burden.Tuning(True, 0.0, True)


def test_a_disruption_reply_adds_on_top_under_the_tuned_rules():
    """With reply_on_top, a disruption reply adds its level whatever traffic upset the agent
    already had, where the legacy rules only raise it to that level; expected: the same
    charge at 0.3 as at 0, and more than the legacy charge at 0.3."""
    on_top = _charge_of("onset", 0.4, 0.3, ON_TOP, reached=True)
    assert on_top > 0
    assert on_top == pytest.approx(_charge_of("onset", 0.4, 0.0, ON_TOP, reached=True))
    assert on_top > _charge_of("onset", 0.4, 0.3, burden.LEGACY_TUNING, reached=True)


def test_news_never_charges():
    """News never charges burden, whatever the tuning (U1); expected: 0."""
    assert _charge_of("news", 0.6, 0.05, STACK, reached=True) == 0.0
