import importlib.util
from pathlib import Path

import pytest

from sandbox.api.schemas import RunRequest
from sandbox.runner import readers
from sandbox.runner.__main__ import _parser
from sandbox.runner.e2 import E2_TRAFFIC
from sandbox.runner.run import RunConfig, start_run

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "town2_checks.py"
spec = importlib.util.spec_from_file_location("town2_checks", SCRIPT)
tc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tc)


def test_choose_traffic_takes_the_closest_and_the_smaller_on_a_tie():
    ref = {"before": 0.04, "closure": 0.39}
    measured = {
        30: {"before": 0.01, "closure": 0.30},
        40: {"before": 0.03, "closure": 0.37},
        50: {"before": 0.05, "closure": 0.41},
        60: {"before": 0.08, "closure": 0.45},
    }
    assert tc.choose_traffic(measured, ref) == 40


def test_late_shares_count_resident_trips_four_or_more_steps_late(tmp_path):
    path = tmp_path / "t.db"
    start_run(path, RunConfig(n_ticks=8), run_id="r")
    with readers.open_reader(path) as conn:
        shares = tc.late_shares(conn, "r")
        rows = [r for t in range(8) for r in readers.agent_rows(conn, "r", t) if r.travelled]
    assert shares["before"] == pytest.approx(sum(r.lost >= 4 for r in rows) / len(rows))
    assert shares["day"] is None and shares["closure"] is None


def test_the_traffic_defaults_agree():
    assert RunConfig().n_traffic == RunRequest().traffic == E2_TRAFFIC == 30
    assert _parser().parse_args(["run"]).traffic == 30


def test_the_scenario_checks_name_every_scenario(monkeypatch, tmp_path):
    monkeypatch.setattr(tc, "TICKS", 8)  # the run length scenario_checks uses; 120 in real use
    result = tc.scenario_checks(tmp_path / "s.db")
    assert set(result) == {"scenario-a", "scenario-b", "none", "stage3"}
    assert set(result["stage3"]) == {"1", "2", "3"}
