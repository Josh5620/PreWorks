import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "traffic_experiment.py"
spec = importlib.util.spec_from_file_location("traffic_experiment", SCRIPT)
te = importlib.util.module_from_spec(spec)
spec.loader.exec_module(te)

VERDICTS = {"supported", "not supported", "null", "null (untestable)"}


@pytest.fixture(scope="module")
def smoke():
    return te.run_experiment((1,), 24, log=lambda *_: None)


def test_design_matches_the_preregistration():
    """The script's constants are the pre-registered design: map seed 1, seeds 1-10, 40
    agents, 120 ticks, severity 0.8, roadblock ticks 8-80, bins <=4 / 5-10 / 11-19 / >=20."""
    assert te.MAP_SEED == 1 and te.SEEDS == tuple(range(1, 11))
    assert (te.AGENTS, te.TICKS, te.SEVERITY) == (40, 120, 0.8)
    assert (te.BLOCK_START, te.BLOCK_LAST) == (8, 80)
    assert te.BLOCK_LAST - te.BLOCK_START + 1 >= 24
    assert te.H1_WINDOW == (8, 80) and te.H2_WINDOW == (20, 80)
    assert te.BINS == (("street", 0, 4), ("near", 5, 10), ("mid", 11, 19), ("far", 20, None))
    assert (te.MIN_BIN_PAIRS, te.RESAMPLES, te.BOOT_SEED) == (10, 10_000, 2026)
    assert te.FULL_OUT[0].parent.name == "research" and te.SMOKE_OUT[0].parent.name == "reports"


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    ("distance", "expected"),
    [(0, "street"), (4, "street"), (5, "near"), (10, "near"), (11, "mid"), (19, "mid"),
     (20, "far"), (60, "far")],
)  # fmt: skip
def test_bins_edges(distance, expected):
    """Anchor distances fall into the pre-registered bins, edges inclusive."""
    assert te.bin_of(distance) == expected


def test_t_interval_and_bootstrap():
    """The t interval uses t(df) and needs two values; the seed bootstrap is deterministic."""
    assert te.t_interval([1.0]) is None
    lo, hi = te.t_interval([1.0, 3.0])
    assert lo == pytest.approx(2.0 - 12.706) and hi == pytest.approx(2.0 + 12.706)
    values = {1: 0.0, 2: 1.0, 3: 2.0}

    def stat(sample):
        return sum(values[s] for s in sample) / len(sample)

    first = te.cluster_bootstrap([1, 2, 3], stat)
    assert first == te.cluster_bootstrap([1, 2, 3], stat)
    assert 0.0 <= first["interval"][0] <= first["interval"][1] <= 2.0


def test_h2_is_untestable_when_an_end_bin_is_small():
    """With fewer than 10 pooled pairs in the street or far bin, H2 is a null (untestable)."""
    table = {
        "bins": {n: {"pairs": 10, "mean": 0.0, "bootstrap_interval": [0, 0]} for n in
                 ("street", "near", "mid")} | {"far": {"pairs": 9, "mean": 0.0,
                                                        "bootstrap_interval": [0, 0]}},
        "street_minus_far": {"bootstrap_interval": [0, 0]},
    }  # fmt: skip
    assert te.h2_verdict(table)["verdict"] == "null (untestable)"


def h2_table(gap, **bins):
    """A bin table for h2_verdict: each bin as (pairs, mean, bootstrap interval)."""
    return {
        "bins": {
            name: {"pairs": p, "mean": m, "bootstrap_interval": ci}
            for name, (p, m, ci) in bins.items()
        },
        "street_minus_far": {"bootstrap_interval": gap},
    }


H2_CASES = {
    "supported": h2_table(
        [0.1, 0.5],
        street=(10, 0.3, [0.1, 0.5]), near=(12, 0.2, [-0.1, 0.4]),
        mid=(10, 0.1, [-0.1, 0.3]), far=(10, 0.0, [-0.1, 0.1]),
    ),
    # A traffic signal in the street bin, but the means rise from street to near.
    "not supported": h2_table(
        [-0.1, 0.2],
        street=(10, 0.1, [0.05, 0.2]), near=(12, 0.3, [-0.1, 0.6]),
        mid=(10, 0.1, [-0.1, 0.3]), far=(10, 0.0, [-0.1, 0.1]),
    ),
    "null": h2_table(
        [-0.1, 0.2],
        street=(10, 0.1, [-0.05, 0.2]), near=(12, 0.0, [-0.1, 0.1]),
        mid=(10, 0.0, [-0.1, 0.1]), far=(10, 0.0, [-0.1, 0.1]),
    ),
    # Only a bin under 10 pairs excludes 0: still a signal, so not a null.
    "small bin signal": h2_table(
        [-0.1, 0.2],
        street=(10, 0.1, [-0.05, 0.2]), near=(4, 0.2, [0.1, 0.3]),
        mid=(10, 0.0, [-0.1, 0.1]), far=(10, 0.0, [-0.1, 0.1]),
    ),
    "untestable": h2_table(
        [0.1, 0.5],
        street=(9, 0.3, [0.1, 0.5]), near=(12, 0.2, [0.1, 0.4]),
        mid=(10, 0.1, [0.05, 0.3]), far=(10, 0.0, [-0.1, 0.1]),
    ),
}  # fmt: skip


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    ("case", "expected"),
    [("supported", "supported"), ("not supported", "not supported"), ("null", "null"),
     ("small bin signal", "not supported"), ("untestable", "null (untestable)")],
)  # fmt: skip
def test_h2_decision_rule_branches(case, expected):
    """Every branch of the pre-registered H2 rule: supported when (a), (b) and (c) hold;
    null when no bin's bootstrap interval excludes 0 (small bins included) or when an end
    bin has under 10 pairs; not supported otherwise."""
    decision = te.h2_verdict(H2_CASES[case])
    assert decision["verdict"] == expected
    if case == "small bin signal":
        assert decision["eligible_bins"] == ["street", "mid", "far"]


def h1_seeds(diffs):
    return [
        {"seed": s, "trips": {"control": {"lost_per_trip": 1.0},
                              "rule_off": {"lost_per_trip": 1.0 + d}}}
        for s, d in enumerate(diffs, start=1)
    ]  # fmt: skip


@pytest.mark.expected("expected")
@pytest.mark.parametrize(
    ("diffs", "expected"),
    [([1.0, 1.2, 0.9, 1.1, 1.05], "supported"), ([-1.0, -1.2, -0.9, -1.1, -1.05], "not supported"),
     ([-1.0, 1.0, -1.0, 1.0], "null")],
)  # fmt: skip
def test_h1_decision_rule_branches(diffs, expected):
    """H1 is supported when both intervals of the paired difference lie above 0, not
    supported when both lie below, null otherwise."""
    result = te.analyse_h1(h1_seeds(diffs))
    assert result["verdict"] == expected
    assert result["mean"] == pytest.approx(sum(diffs) / len(diffs))


def test_full_run_refuses_a_modified_tree(monkeypatch):
    """With require_clean (the full run), a modified tree is refused before any simulation;
    the smoke path does not check."""
    monkeypatch.setattr(
        te, "code_state", lambda: {"git_commit": "abc", "tree_clean": False, "frozen_paths": []}
    )
    monkeypatch.setattr(te, "generate_map", lambda *_: pytest.fail("simulated anyway"))
    with pytest.raises(te.DirtyTreeError):
        te.run_experiment((1,), 24, log=lambda *_: None, require_clean=True)


def test_smoke_run_produces_every_section(smoke):
    """A one-seed, 24-tick run gives H1, H2 and H3 sections with a verdict from the
    pre-registered set, and every agent in a bin."""
    assert smoke["h1"]["verdict"] in VERDICTS
    assert smoke["h2_rule_off"]["decision"]["verdict"] in VERDICTS
    seed = smoke["per_seed"][0]
    assert len(seed["agents"]) == te.AGENTS
    pairs = sum(b["pairs"] for b in smoke["h2_rule_off"]["bins"].values())
    assert pairs == te.AGENTS
    assert smoke["design"]["h2_window"] == [20, 23]


def test_results_record_the_code(smoke):
    """The design block records the model constants, code version, Python version, the git
    commit and whether the frozen paths were unmodified."""
    d = smoke["design"]
    assert d["model_constants"] == dict(te.model_constants())
    assert d["code_version"] == te.CODE_VERSION
    assert d["python"].startswith("3.11")
    assert d["git_commit"] is None or len(d["git_commit"]) == 40
    assert isinstance(d["tree_clean"], bool)
    assert d["frozen_paths"] == list(te.FROZEN_PATHS)


def test_smoke_arms_are_wired(smoke):
    """Rule off and rule on have identical trips; the roadblock costs lost steps; the rule
    adds burden on top of traffic, so rule-on differences are never below rule-off ones."""
    seed = smoke["per_seed"][0]
    assert seed["trips_identical_off_on"]
    assert seed["trips"]["rule_off"]["lost_per_trip"] > seed["trips"]["control"]["lost_per_trip"]
    for a in seed["agents"]:
        assert a["diff_on"] >= a["diff_off"] - 1e-12


def test_smoke_writes_json_and_markdown(smoke, tmp_path):
    """write() produces parseable JSON and a markdown report marked as a smoke test."""
    json_path, md_path = tmp_path / "out.json", tmp_path / "out.md"
    te.write(smoke, json_path, md_path, smoke=True)
    assert json.loads(json_path.read_text(encoding="utf-8"))["h1"] == json.loads(
        json.dumps(smoke["h1"])
    )
    assert "SMOKE TEST" in md_path.read_text(encoding="utf-8")
