"""The live gate's checks, exercised on offline runs before any money is spent."""

from contextlib import closing
from dataclasses import replace

import pytest

from sandbox.providers.scripted import ScriptedProvider
from sandbox.runner import db
from sandbox.runner.gate_checks import gate, percentile, wilson_lower
from sandbox.runner.run import RunConfig, start_run
from sandbox.runner.scenarios import scenario
from sandbox.settings import Settings

TICKS, DISRUPTIONS = scenario("stage3-dev")
BASE = RunConfig(seed=101, n_agents=40, n_ticks=TICKS, disruptions=DISRUPTIONS)


@pytest.mark.expected("passes")
@pytest.mark.parametrize("valid, n, passes", [(493, 500, True), (492, 500, False)])
def test_wilson_bound_needs_493_of_500(valid, n, passes):
    """The live gate's 97% Wilson lower bound needs 493 valid decisions of 500 (98.6%);
    expected: 493 passes, 492 does not."""
    assert (wilson_lower(valid, n) >= 0.97) is passes


def test_wilson_and_percentile_edges():
    """No decisions give a bound of 0; the nearest-rank percentile of 1..10 is 5 at the
    median and 9 at p90; expected: as stated."""
    assert wilson_lower(0, 0) == 0.0
    assert percentile(list(range(1, 11)), 50) == 5
    assert percentile(list(range(1, 11)), 90) == 9
    assert percentile([], 50) is None


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("gate")
    path = tmp / "g.db"
    settings = Settings(_env_file=None, database_path=path, call_log_dir=tmp / "calls")
    start_run(
        path,
        replace(BASE, decider="scripted"),
        run_id="talky",
        provider=ScriptedProvider(seed=1),
        settings=settings,
    )
    start_run(
        path,
        replace(BASE, decider="scripted"),
        run_id="broken",
        provider=ScriptedProvider(lambda r: "not json"),
        settings=settings,
    )
    return path


def test_a_clean_offline_run_reports_every_check(runs):
    """A talkative scripted dev run has no lost decisions, a valid share of 1, a reflection
    shown in a later prompt (with the prompt line found) and clamp counts per band;
    expected: those values, and every check key present."""
    with closing(db.connect_reader(runs)) as conn:
        result = gate(conn, ["talky"])
    run = result["runs"]["talky"]
    assert run["lost"] == 0 and run["valid_share"] == 1.0
    assert run["reflection_reached"] is not None
    assert run["reflection_reached"]["prompt_line"]
    assert run["clamp_by_band"]
    assert set(result["checks"]) == {
        "decisions_at_least_500",
        "valid_lower_bound_at_least_97pct",
        "lost_below_2pct_every_run",
        "move_to_at_least_5pct",
        "under_10pct_agents_at_limit_every_run",
        "a_reflection_reaches_a_later_prompt",
    }
    assert result["checks"]["a_reflection_reaches_a_later_prompt"]


def test_a_run_whose_replies_all_fail_fails_the_gate(runs):
    """When every reply fails, valid share is 0, every decision is lost and the gate fails;
    expected: valid 0, lost check false, passed false."""
    with closing(db.connect_reader(runs)) as conn:
        result = gate(conn, ["broken"])
    assert result["valid"] == 0
    assert not result["checks"]["lost_below_2pct_every_run"]
    assert not result["passed"]
