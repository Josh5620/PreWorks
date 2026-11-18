"""The E2 pattern checks and D18's descriptive measures: known answers on hand-made calls,
then a free scripted run read through the real tables.

The pre-registered rules these pin are in docs/e2-patterns-preregistration.md.
"""

import json
from contextlib import closing
from dataclasses import replace

import pytest

from sandbox.core.apply import decision_constants
from sandbox.domain import memory, persona
from sandbox.domain.burden import Band
from sandbox.providers.scripted import ScriptedProvider
from sandbox.runner import db
from sandbox.runner.analysis import MIN_CELL, arm_measures, difference_bootstrap
from sandbox.runner.e2 import Call, data_problems, load_calls, load_patterns, p1, p2, p3, p4, p5, p6
from sandbox.runner.run import RunConfig, start_run
from sandbox.runner.scenarios import scenario
from sandbox.settings import Settings

FAST = 200  # permutations: enough to separate these clear-cut cases


def call(agent: int, raw: float = 0.5, seed: int = 1, tick: int = 8, **fields) -> Call:
    return Call(
        seed=seed,
        agent=agent,
        tick=tick,
        origin_tick=fields.pop("origin_tick", tick),
        trigger=fields.pop("trigger", "onset"),
        raw=raw,
        action=fields.pop("action", "do_nothing"),
        **fields,
    )


def cell(n_agents: int, start: int = 0, per_agent: int = 5, **fields) -> list[Call]:
    return [
        call(start + a, tick=8 + k, **fields) for a in range(n_agents) for k in range(per_agent)
    ]


# --- The difference bootstrap ------------------------------------------------------------


def test_the_difference_interval_separates_two_clear_cells():
    """Cells a clear 0.5 apart; expected: the difference is 0.5 and its interval is above 0."""
    a = {(1, k): [0.7, 0.8] for k in range(10)}
    b = {(1, k): [0.2, 0.3] for k in range(10, 20)}
    diff, low, high, empty = difference_bootstrap(a, b, resamples=500)
    assert diff == pytest.approx(0.5)
    assert 0 < low <= diff <= high
    assert empty == 0


def test_an_agent_in_both_cells_moves_together():
    """Every agent is in both cells, always 0.1 apart; expected: no spread at all."""
    a = {(1, k): [0.1 * k + 0.1] for k in range(10)}
    b = {(1, k): [0.1 * k] for k in range(10)}
    _, low, high, _ = difference_bootstrap(a, b, resamples=500)
    assert low == pytest.approx(0.1)
    assert high == pytest.approx(0.1)


def test_a_resample_with_an_empty_cell_is_counted_and_left_out():
    """One agent holds all of cell a, so some resamples miss it; expected: they are counted,
    and the interval still comes from the rest."""
    a = {(1, 0): [1.0]}
    b = {(1, k): [0.0] for k in range(1, 3)}
    _, low, high, empty = difference_bootstrap(a, b, resamples=500)
    assert 0 < empty < 500
    assert low == high == 1.0


def test_the_difference_bootstrap_is_repeatable():
    """Same inputs and generator seed; expected: the same interval."""
    a = {(1, k): [k / 10] for k in range(10)}
    b = {(1, k): [k / 20] for k in range(10, 20)}
    assert difference_bootstrap(a, b, resamples=200) == difference_bootstrap(a, b, resamples=200)


# --- P1 ----------------------------------------------------------------------------------


def _bands(street: float, nearby: float, area: float) -> list[Call]:
    made = []
    for offset, band, base in ((0, "street", street), (10, "nearby", nearby), (20, "area", area)):
        for a in range(10):
            for k in range(3):
                made.append(call(offset + a, base + a * 0.001, tick=8 + k, band=band))
    return made


def test_p1_is_reproduced_when_upset_falls_with_distance():
    """Street 0.6, nearby 0.5, area 0.4; expected: reproduced, ratios beside the survey's."""
    result = p1(_bands(0.6, 0.5, 0.4))
    assert result["outcome"] == "reproduced"
    assert result["ratios"]["area_street"] == pytest.approx(0.4 / 0.6, abs=0.01)
    assert result["survey_ratios"] == {"nearby_street": 0.83, "area_street": 0.64}


def test_p1_needs_the_three_means_in_order():
    """Street above area but nearby highest; expected: inconclusive, not reproduced."""
    assert p1(_bands(0.6, 0.7, 0.4))["outcome"] == "inconclusive"


def test_p1_is_contradicted_when_upset_rises_with_distance():
    """Area clearly above street; expected: contradicted."""
    assert p1(_bands(0.4, 0.5, 0.6))["outcome"] == "contradicted"


def test_p1_ignores_news_and_conversation():
    """A loud social call with a band; expected: not counted (onset and change only)."""
    calls = _bands(0.6, 0.5, 0.4)
    before = p1(calls)["counts"]["street"]["decisions"]
    noise = call(0, 0.0, tick=50, band="street", trigger="news")
    assert p1([*calls, noise])["counts"]["street"]["decisions"] == before


def test_a_thin_cell_makes_p1_untestable():
    """Nearby has fewer than MIN_CELL decisions; expected: untestable, reported inconclusive,
    with the counts."""
    calls = [c for c in _bands(0.6, 0.5, 0.4) if c.band != "nearby"]
    calls += [call(30, 0.5, tick=8 + k, band="nearby") for k in range(MIN_CELL - 1)]
    result = p1(calls)
    assert result["untestable"] and result["outcome"] == "inconclusive"
    assert result["counts"]["nearby"]["decisions"] == MIN_CELL - 1


# --- P2 to P5 ----------------------------------------------------------------------------


def test_p2_compares_low_trust_with_high_trust():
    """Low trust 0.7, high trust 0.3, middle trust left out; expected: reproduced, +0.4."""
    calls = (
        [replace(c, raw=0.7 + c.agent * 0.001) for c in cell(10, tru=1)]
        + [replace(c, raw=0.3 + c.agent * 0.001) for c in cell(10, start=10, tru=4)]
        + [replace(c, raw=0.99) for c in cell(5, start=20, tru=2)]
    )
    result = p2(calls)
    assert result["outcome"] == "reproduced"
    assert result["difference"] == pytest.approx(0.4, abs=0.02)
    assert result["counts"]["tru_low"]["decisions"] == 50


def test_p2_is_contradicted_when_low_trust_is_calmer():
    """Low trust clearly less upset; expected: contradicted."""
    calls = [replace(c, raw=0.2) for c in cell(10, tru=0)]
    calls += [replace(c, raw=0.8) for c in cell(10, start=10, tru=3)]
    assert p2(calls)["outcome"] == "contradicted"


def _reactive_calm(severity: float, reactive: float, calm: float, tick: int = 8) -> list[Call]:
    made = [
        replace(c, raw=reactive + c.agent * 0.001, tick=c.tick + tick)
        for c in cell(10, reactivity=Band.REACTIVE, severity=severity)
    ]
    made += [
        replace(c, raw=calm + c.agent * 0.001, tick=c.tick + tick)
        for c in cell(10, start=10, reactivity=Band.CALM, severity=severity)
    ]
    return made


def test_p3_needs_the_gap_where_no_floor_applies_too():
    """Reactive above calm at severity 0.8, but level at 0.6; expected: inconclusive overall."""
    level = [
        replace(c, raw=0.4 + (0.1 if c.agent % 2 else -0.1))
        for c in _reactive_calm(0.6, 0.4, 0.4, tick=40)
    ]
    result = p3(_reactive_calm(0.8, 0.9, 0.2) + level)
    assert result["outcome"] == "inconclusive"
    assert result["all_decisions"]["low"] > 0


def test_p3_is_reproduced_when_both_comparisons_hold():
    """Reactive above calm at both severities; expected: reproduced."""
    calls = _reactive_calm(0.8, 0.9, 0.2) + _reactive_calm(0.6, 0.7, 0.2, tick=40)
    assert p3(calls)["outcome"] == "reproduced"


def test_p3_counts_severity_0_7_as_no_floor():
    """Severity exactly 0.7: the floor applies only above it; expected: in the subset."""
    result = p3(_reactive_calm(0.7, 0.9, 0.2))
    assert result["severity_0_7_or_less"]["counts"]["reactive"]["decisions"] == 50


def test_p3_is_untestable_without_a_moderate_disruption():
    """Only severity 0.8 decisions; expected: untestable."""
    result = p3(_reactive_calm(0.8, 0.9, 0.2))
    assert result["untestable"] and result["outcome"] == "inconclusive"


def test_p4_counts_only_calls_that_could_talk():
    """Engaged agents talk half the time, others never; unlisted calls ignored; expected:
    reproduced, the shares 0.5 and 0."""
    high = [
        replace(c, action="talk_to" if c.tick % 2 else "share_news" if c.agent % 2 else "avoid")
        for c in cell(10, eng=4, talk_listed=True, per_agent=4)
    ]
    low = cell(10, start=10, eng=0, talk_listed=True, per_agent=4)
    unlisted = [replace(c, action="talk_to") for c in cell(5, start=20, eng=0, talk_listed=False)]
    result = p4(high + low + unlisted)
    assert result["outcome"] == "reproduced"
    assert result["means"]["eng_low"] == 0
    assert result["counts"]["eng_low"]["decisions"] == 40


def test_p4_counts_every_trigger_kind():
    """Decide calls on a news trigger count for P4; expected: they are in the cell."""
    calls = cell(10, eng=4, talk_listed=True, trigger="news")
    assert p4(calls)["counts"]["eng_high"]["decisions"] == 50


def test_p5_counts_moving_on_onset_and_change_only():
    """Street agents move, area agents do not, delay calls ignored; expected: reproduced."""
    street = [
        replace(c, action="move_to" if c.tick % 2 else "avoid") for c in cell(10, band="street")
    ]
    area = cell(10, start=10, band="area")
    delay = [replace(c, action="do_nothing") for c in cell(5, band="street", trigger="delay")]
    result = p5(street + area + delay)
    assert result["outcome"] == "reproduced"
    assert result["counts"]["street"]["decisions"] == 50


# --- P6 ----------------------------------------------------------------------------------


def _p6_case(move_toward: bool) -> tuple[list[Call], dict]:
    """40 listeners at 0.3 each hear one speaker at 0.8, then shift by 0.2; 10 bystanders at
    0.3 make a stand-in as likely to pull them down as up."""
    calls: list[Call] = []
    spoke = {}
    for a in range(40):
        calls.append(call(a, 0.3, tick=8))
        new = 0.5 if move_toward else 0.1
        calls.append(call(a, new, tick=11, origin_tick=10, trigger="conversation", speaker=100))
        spoke[(1, a, 10)] = frozenset({100})
    calls.append(call(100, 0.8, tick=10, trigger="onset"))
    calls += [call(200 + a, 0.1, tick=9) for a in range(40)]
    return calls, spoke


def test_p6_is_reproduced_when_listeners_move_toward_the_speaker():
    """Listeners move toward a speaker while stand-ins sit either side; expected: reproduced."""
    calls, spoke = _p6_case(True)
    result = p6(calls, spoke, permutations=FAST)
    assert result["outcome"] == "reproduced"
    assert result["mean_s"] == pytest.approx(0.2)
    assert result["sign_agreement"] == 1.0
    assert result["null_sign_agreement"] < 1.0


def test_p6_is_contradicted_when_listeners_move_away():
    """Listeners move away from the speaker; expected: contradicted."""
    calls, spoke = _p6_case(False)
    assert p6(calls, spoke, permutations=FAST)["outcome"] == "contradicted"


def test_p6_uses_upset_from_before_the_tick_not_the_decision_itself():
    """The listener's own new upset must not count as its previous one; expected: s = +0.2,
    from the previous 0.3 to 0.5."""
    calls, spoke = _p6_case(True)
    assert p6(calls, spoke, permutations=FAST)["mean_s"] == pytest.approx(0.2)


def test_p6_leaves_out_a_listener_with_no_earlier_upset():
    """A listener's first decision has nothing to move from; expected: left out and counted."""
    calls, spoke = _p6_case(True)
    calls.append(call(50, 0.5, tick=11, origin_tick=10, trigger="news", speaker=100))
    assert p6(calls, spoke, permutations=FAST)["counts"]["left_out"] == 1


def test_p6_never_uses_a_speaker_as_a_stand_in():
    """Every other agent spoke that tick, so no stand-in is left; expected: left out."""
    calls = [call(0, 0.3, tick=8), call(1, 0.8, tick=9), call(2, 0.1, tick=9)]
    calls.append(call(0, 0.5, tick=11, origin_tick=10, trigger="conversation", speaker=1))
    result = p6(calls, {(1, 0, 10): frozenset({1, 2})}, permutations=FAST)
    assert result["counts"]["left_out"] == 1


def test_p6_is_untestable_with_few_decisions():
    """Under MIN_CELL usable decisions; expected: untestable."""
    calls, spoke = _p6_case(True)
    assert p6(calls[:10], spoke, permutations=FAST)["untestable"]


def test_p6_is_repeatable():
    """Same data and generator seed; expected: the same result."""
    calls, spoke = _p6_case(True)
    assert p6(calls, spoke, permutations=FAST) == p6(calls, spoke, permutations=FAST)


# --- A real run through the real tables, and D18's measures ------------------------------


@pytest.fixture
def scripted_run(tmp_path):
    path = tmp_path / "r.db"
    settings = Settings(
        _env_file=None,
        database_path=path,
        call_log_dir=tmp_path / "calls",
        openrouter_api_key=None,
    )
    ticks, disruptions = scenario("stage3-dev")
    config = RunConfig(
        seed=101, n_agents=40, n_ticks=ticks, disruptions=disruptions, decider="scripted"
    )
    start_run(
        path,
        config,
        run_id="scripted",
        provider=ScriptedProvider(seed=1),
        settings=settings,
    )
    return path


def test_load_calls_reads_the_applied_decisions_with_their_cells(scripted_run):
    """A scripted run; expected: every applied decide row once, onset and change with a
    band, social calls with their speaker, and the persona's traits from its code."""
    with closing(db.connect_reader(scripted_run)) as conn:
        calls = load_calls(conn, "scripted")
        applied = conn.execute(
            "SELECT COUNT(*) FROM decisions WHERE run_id = 'scripted' AND call_kind = 'decide'"
            " AND action IS NOT NULL AND (failure_reason IS NULL"
            " OR failure_reason = 'out_of_range')"
        ).fetchone()[0]
        code = conn.execute(
            "SELECT code FROM agents WHERE run_id = 'scripted' AND agent_id = ?", (calls[0].agent,)
        ).fetchone()[0]
    assert len(calls) == applied > 0
    onset = [c for c in calls if c.trigger in ("onset", "change")]
    assert onset and all(c.band in ("street", "nearby", "area") for c in onset)
    assert all(c.severity is not None for c in onset)
    social = [c for c in calls if c.trigger in ("conversation", "news")]
    assert social and all(c.speaker is not None for c in social)
    assert calls[0].tru == persona.decode(code).tru
    assert any(c.talk_listed for c in calls)


def test_every_pattern_runs_on_a_real_run_and_reports_an_outcome(scripted_run):
    """P1-P6 on a scripted run; expected: six results with a pre-registered outcome word."""
    with closing(db.connect_reader(scripted_run)) as conn:
        found = load_patterns(conn, ["scripted"])
    assert [p["id"] for p in found] == ["P1", "P2", "P3", "P4", "P5", "P6"]
    assert {p["outcome"] for p in found} <= {"reproduced", "contradicted", "inconclusive"}
    json.dumps(found)  # the script writes them out


def test_load_patterns_refuses_a_repeated_seed(scripted_run):
    """Two runs of one seed would merge different agents into one; expected: ValueError."""
    with closing(db.connect_reader(scripted_run)) as conn, pytest.raises(ValueError, match="seed"):
        load_patterns(conn, ["scripted", "scripted"])


def test_a_run_that_is_not_the_preregistered_data_is_named(scripted_run):
    """The dev scenario on a scripted provider; expected: the reasons are listed."""
    with closing(db.connect_reader(scripted_run)) as conn:
        problems = "\n".join(data_problems(conn, ["scripted", "missing"]))
    assert "not the pinned stage3 scenario" in problems
    assert "no model behind it" in problems
    assert "not the real respondents" in problems
    assert "missing: not in this database" in problems


def test_a_grid_town_run_is_not_e2_data(scripted_run):
    """E2 is pre-registered on town2; expected: a run recorded on the 31 x 21 grid is named."""
    with closing(db.connect_writer(scripted_run)) as conn:
        (config,) = conn.execute(
            "SELECT config_json FROM runs WHERE run_id = 'scripted'"
        ).fetchone()
        record = {**json.loads(config), "map": {"seed": 1, "width": 31, "height": 21, "block": 10}}
        conn.execute(
            "INSERT INTO runs (run_id, status, config_json, config_hash, seed, map_seed,"
            " map_fingerprint, code_version, lost_rate)"
            " VALUES ('grid', 'complete', ?, 'h', 1, 1, 'f', 'v', 0)",
            (json.dumps(record),),
        )
        conn.commit()
    with closing(db.connect_reader(scripted_run)) as conn:
        assert "grid: on the grid town, not town2" in data_problems(conn, ["grid"])


def test_arm_measures_counts_calls_and_handles_a_free_run(scripted_run):
    """A scripted run costs nothing; expected: calls per agent-tick from the tables, no cost."""
    with closing(db.connect_reader(scripted_run)) as conn:
        measures = arm_measures(conn, ["scripted"])
        calls = conn.execute(
            "SELECT COUNT(*) FROM decisions WHERE run_id = 'scripted' AND call_kind = 'decide'"
        ).fetchone()[0]
    assert measures["decide_calls"] == calls
    assert measures["calls_per_agent_tick"] == pytest.approx(calls / (40 * 24))
    assert measures["cost"] is None


def test_a_replay_takes_its_cost_and_latency_from_the_run_it_replays(tmp_path):
    """A replay's calls are free and instant; expected: the recorded run's figures, and the
    replay's own figures when that run is not in the file."""
    path = tmp_path / "r.db"
    with closing(db.connect_writer(path)) as conn:
        for run_id, replay_of in (("source", None), ("copy", "source"), ("lost", "gone")):
            conn.execute(
                "INSERT INTO runs (run_id, status, config_json, config_hash, seed, map_seed,"
                " map_fingerprint, code_version, lost_rate)"
                " VALUES (?, 'complete', ?, 'h', 1, 1, 'f', 'v', 0)",
                (run_id, json.dumps({"decision": {"replay_of": replay_of}})),
            )
            conn.execute(
                "INSERT INTO places VALUES (?, 0, 'home', 0, '[]')",
                (run_id,),
            )
            conn.execute(
                "INSERT INTO agents VALUES (?, 0, 'r', '000000000000', 0, 0, '[]')",
                (run_id,),
            )
            conn.execute(
                "INSERT INTO decisions (run_id, tick, agent_id, call_kind, attempt, prompt_hash,"
                " raw_reply, latency_ms, cost) VALUES (?, 1, 0, 'decide', 1, 'h', '{}', ?, ?)",
                (run_id, 900 if replay_of is None else None, 0.01 if replay_of is None else None),
            )
        conn.commit()
    with closing(db.connect_reader(path)) as conn:
        copied = arm_measures(conn, ["copy"])
        lost = arm_measures(conn, ["lost"])
    assert copied["cost"] == 0.01
    assert copied["first_attempt_latency_ms"]["median"] == 900
    assert lost["cost"] is None and lost["first_attempt_latency_ms"] is None


# --- Recorded constants ------------------------------------------------------------------


def test_the_recall_weights_and_reflection_budget_are_recorded():
    """The to-do from the Stage 3 decisions: a resume with changed values must be refused,
    so they are in the constants a run records; expected: the values the code uses."""
    constants = dict(decision_constants())
    assert constants["recall_weight_recency"] == memory.W_RECENCY
    assert constants["recall_weight_importance"] == memory.W_IMPORTANCE
    assert constants["recall_weight_relevance"] == memory.W_RELEVANCE
    assert constants["reflection_memory_budget_tokens"] == 800
