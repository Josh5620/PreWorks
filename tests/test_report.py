"""The run report: facts counted from a stored run, and the written analysis made by one
call, kept, and served again without a second call. The model is an httpx.MockTransport:
no test reaches the network or spends money."""

import json
import sqlite3
import time
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient

from sandbox.api.app import _town_names, create_app
from sandbox.domain.town2 import STREETS
from sandbox.runner import db, readers, report
from sandbox.runner.scenarios import ROADBLOCK_TILE
from sandbox.settings import Settings, get_settings

RUN = {
    "seed": 1,
    "agents": 40,
    "ticks": 16,
    "disruptions": [
        {"kind": "roadblock", "tiles": [ROADBLOCK_TILE], "severity": 0.9, "start_tick": 1,
         "duration": 6},
    ],
}  # fmt: skip
MODEL = "test/report-model"


def make_client(db_path, key="sk-test"):
    app = create_app()
    settings = Settings(
        _env_file=None,
        database_path=db_path,
        call_log_dir=db_path.parent / "calls",
        openrouter_api_key=key,
        sim_model=None,
        respondents="synthetic",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def finished(client, **extra):
    run_id = client.post("/api/runs", json={**RUN, **extra}).json()["run_id"]
    deadline = time.monotonic() + 60
    while client.get(f"/api/runs/{run_id}").json()["status"] in ("pending", "running"):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return run_id


def as_live(db_path, run_id):
    """Mark a scripted run as made by a live model, so its report can be written: the
    scripted replies stand in for the model's without any call."""
    with closing(sqlite3.connect(db_path)) as conn, conn:
        config = json.loads(conn.execute("SELECT config_json FROM runs WHERE run_id = ?",
                                         (run_id,)).fetchone()[0])  # fmt: skip
        config["decision"] |= {"decider": "live", "model": MODEL}
        conn.execute(
            "UPDATE runs SET config_json = ? WHERE run_id = ?", (json.dumps(config), run_id)
        )


def reply_for(run_id, client, ratings=None):
    ids = [
        d["disruption_id"] for d in client.get(f"/api/runs/{run_id}/report").json()["disruptions"]
    ]
    analysis = {
        "headline": "The roadblock upset the streets around it",
        "summary": "Residents nearby were held up and said so.",
        "suggestions": ["Warn residents a day ahead.", "Open a detour.", "Shorten it.", "Extra"],
        "feasibility": ratings
        or [{"disruption_id": i, "rating": 3, "reason": "Mixed."} for i in ids],
    }
    return {
        "model": MODEL,
        "choices": [{"message": {"content": json.dumps(analysis)}}],
        "usage": {"cost": 0.012},
    }


class FakeModel:
    """Answers each call with the next body and records what was sent."""

    def __init__(self, *bodies):
        self.bodies = list(bodies)
        self.sent = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(json.loads(request.content))
        return httpx.Response(200, json=self.bodies.pop(0))


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("report") / "sandbox.db"
    with make_client(db_path) as client:
        scripted = finished(client, decider="scripted")
        rule = finished(client, decider="none", seed=2)
        yield client, db_path, scripted, rule


# --- Facts --------------------------------------------------------------------------------


def test_the_facts_are_counted_from_the_stored_run(runs):
    """The index, the upset count at the worst moment and the street table agree with the
    run's own rows: every resident lives on one named street, streets come most upset
    first, and the time lost covers every day of the run."""
    client, db_path, run_id, _ = runs
    with readers.open_reader(db_path) as conn:
        summary = readers.run_summary(conn, run_id)
        facts = report.run_facts(conn, summary, *_town_names("town2"))
        series = readers.index_series(conn, run_id)
        peak = max(series, key=lambda p: p.value)
        at_peak = readers.agent_rows(conn, run_id, peak.tick)
    assert facts.peak_index == peak.value and facts.peak_tick == peak.tick
    assert facts.mean_index == pytest.approx(sum(p.value for p in series) / len(series))
    assert facts.upset_at_peak == sum(r.burden >= 0.5 for r in at_peak)
    assert 0 < sum(s.residents for s in facts.streets) <= 40  # only homes near a disruption
    assert {s.name for s in facts.streets} <= set(STREETS.values())
    order = [(s.upset, s.upset / s.residents) for s in facts.streets]
    assert order == sorted(order, reverse=True)
    assert facts.disrupted_days + facts.undisrupted_days == RUN["ticks"] // 4
    (d,) = facts.disruptions
    assert d.where in STREETS.values() and (d.start_tick, d.end_tick) == (1, 6)
    assert 0 <= d.upset_nearby <= d.reached <= 40


def test_the_headline_is_the_hit_residents_upset_while_it_lasted(runs):
    """The headline index is 100 x the mean burden of the residents the disruption reached,
    over the ticks it was up, weighted down when it reached under a quarter of the town
    (decided 2026-12-01); with one disruption, they are the residents its onset reached;
    expected: the same count and value from the raw rows."""
    client, db_path, run_id, _ = runs
    with readers.open_reader(db_path) as conn:
        summary = readers.run_summary(conn, run_id)
        facts = report.run_facts(conn, summary, *_town_names("town2"))
        hit = {a for (a,) in conn.execute(
            "SELECT DISTINCT agent_id FROM stimuli WHERE run_id = ? AND kind = 'onset'", (run_id,)
        )}  # fmt: skip
        rows = conn.execute(
            "SELECT tick, agent_id, burden FROM agent_ticks WHERE run_id = ?", (run_id,)
        ).fetchall()
    values = [b for t, a, b in rows if a in hit and 1 <= t <= 6]
    calm = [b for _, a, b in rows if a not in hit]
    everyday = 100 * sum(calm) / len(calm)
    (d,) = facts.disruptions
    assert hit and facts.hit_residents == len(hit) == d.reached
    weight = min(1.0, len(hit) / (0.2 * facts.residents))
    hit_level = 100 * sum(values) / len(values)
    assert facts.everyday_index == pytest.approx(everyday)
    assert facts.hit_index == pytest.approx(weight * hit_level + (1 - weight) * everyday)


def test_hit_index_counts_each_resident_only_while_a_disruption_reaching_them_is_up():
    """Resident 1 is reached by disruption ticks 0-1 and 1-2 (overlapping), resident 2 only
    by ticks 2-2; resident 3 by none; expected: the mean of the four (resident, tick) pairs,
    each counted once, x 100."""
    rows = [(t, a, 0.1 * a + 0.01 * t) for t in range(4) for a in (1, 2, 3)]
    windows = {1: [(0, 1), (1, 2)], 2: [(2, 2)]}
    pairs = [0.10, 0.11, 0.12, 0.22]
    assert report.hit_index(rows, windows) == pytest.approx(100 * sum(pairs) / 4)


def test_the_headline_counts_in_full_once_a_fifth_of_the_town_is_reached():
    """Reaching 8 of 40 residents or more counts their upset in full; reaching 3 counts 3/8
    of it, the other 5/8 of that fifth at the everyday level (10); expected: 60, 60 and
    28.75."""
    assert report.reach_weighted(60.0, 8, 40, 10.0) == 60.0
    assert report.reach_weighted(60.0, 18, 40, 10.0) == 60.0
    assert report.reach_weighted(60.0, 3, 40, 10.0) == pytest.approx(28.75)


def test_a_run_that_reached_nobody_reads_the_everyday_level():
    """With nobody reached the headline is the everyday level, never 0; expected: 12."""
    assert report.hit_index([(0, 1, 0.5)], {}) == 0.0
    assert report.reach_weighted(0.0, 0, 40, 12.0) == 12.0


def test_everyday_level_is_the_unreached_residents_mean():
    """The everyday level is 100 x the mean burden of the residents no disruption reached,
    over the run; with everyone reached, the whole town's; expected: 20 and 30."""
    rows = [(0, 1, 0.5), (0, 2, 0.1), (1, 2, 0.3)]
    assert report.everyday_level(rows, {1: [(0, 0)]}) == pytest.approx(20.0)
    assert report.everyday_level(rows, {1: [(0, 0)], 2: [(0, 1)]}) == pytest.approx(30.0)


def test_quotes_are_the_most_upset_residents_own_words(runs):
    """Quotes come from what residents said aloud, most upset first, with the model's ids
    for residents and places written out."""
    client, db_path, run_id, rule = runs
    body = client.get(f"/api/runs/{run_id}/report").json()
    assert body["quotes"] and all(q["text"] for q in body["quotes"])
    assert not any(report.AGENT_REF.search(q["text"]) for q in body["quotes"])
    assert client.get(f"/api/runs/{rule}/report").json()["quotes"] == []


def test_each_street_carries_its_most_upset_speakers_words(runs):
    """A street's quote is from a resident living on it, the most upset one who spoke; a
    rule run's streets carry none."""
    client, db_path, run_id, rule = runs
    with readers.open_reader(db_path) as conn:
        summary = readers.run_summary(conn, run_id)
        facts = report.run_facts(conn, summary, *_town_names("town2"))
    quoted = [s for s in facts.streets if s.quote]
    assert quoted
    for s in quoted:
        assert s.quote.street == s.name and s.quote.text
        assert s.quote.peak == max(q.peak for q in facts.quotes + [s.quote] if q.street == s.name)
    body = client.get(f"/api/runs/{run_id}/report").json()
    assert body["streets"][0]["quote"] is None or body["streets"][0]["quote"]["text"]
    assert all(s["quote"] is None for s in client.get(f"/api/runs/{rule}/report").json()["streets"])


def test_streets_rank_only_homes_within_a_disruptions_reach(runs):
    """A resident living beyond every disruption's reach is left off the streets and counted
    apart, so a far street cannot top the list on its commuters alone."""
    client, db_path, run_id, _ = runs
    with readers.open_reader(db_path) as conn:
        summary = readers.run_summary(conn, run_id)
        facts = report.run_facts(conn, summary, *_town_names("town2"))
    assert sum(s.residents for s in facts.streets) <= summary.n_agents
    assert facts.upset_further >= 0
    assert client.get(f"/api/runs/{run_id}/report").json()["upset_further"] == facts.upset_further


def test_a_home_belongs_to_the_nearest_named_street():
    """Nearest by straight-line distance; a tie goes to the name first in the alphabet."""
    streets = {0: "West", 4: "East"}
    assert report._nearest_street(1, 5, streets) == "West"
    assert report._nearest_street(3, 5, streets) == "East"
    assert report._nearest_street(2, 5, streets) == "East"
    assert report._nearest_street(2, 5, {}) is None


# --- The endpoint -------------------------------------------------------------------------


def test_a_run_without_ai_gets_the_facts_and_a_note_and_no_call(runs):
    """A distance-rule run's report has every fact and a plain note; asking for the
    analysis makes no call and keeps nothing."""
    client, _, _, rule = runs
    fake = FakeModel()
    client.app.state.report_transport = httpx.MockTransport(fake)
    body = client.get(f"/api/runs/{rule}/report").json()
    assert body["analysis_state"] == "no_ai" and body["analysis"] is None
    assert "without AI" in body["note"] and body["streets"]
    again = client.post(f"/api/runs/{rule}/report/analysis").json()
    assert again["analysis_state"] == "no_ai" and fake.sent == []


def test_the_analysis_is_written_once_kept_and_served_again(tmp_path):
    """The first request makes one call with a strict schema and a low temperature, given
    only the facts and quotes; the reply is kept, and later requests return it with no
    call. A bad reply keeps nothing and says so."""
    db_path = tmp_path / "sandbox.db"
    with make_client(db_path) as client:
        run_id = finished(client, decider="scripted")
        as_live(db_path, run_id)
        assert client.get(f"/api/runs/{run_id}/report").json()["analysis_state"] == "can_write"

        bad = reply_for(run_id, client, ratings=[{"disruption_id": 9, "rating": 3, "reason": "x"}])
        fake = FakeModel(bad, reply_for(run_id, client))
        client.app.state.report_transport = httpx.MockTransport(fake)
        failed = client.post(f"/api/runs/{run_id}/report/analysis").json()
        assert failed["analysis_state"] == "failed" and "Nothing was kept" in failed["note"]

        # a failure is not tried again on its own, only when asked
        again = client.post(f"/api/runs/{run_id}/report/analysis").json()
        assert again["analysis_state"] == "failed" and again["note"] == failed["note"]
        assert client.get(f"/api/runs/{run_id}/report").json()["analysis_state"] == "failed"
        assert len(fake.sent) == 1

        body = client.post(f"/api/runs/{run_id}/report/analysis?retry=true").json()
        assert body["analysis_state"] == "ready" and len(fake.sent) == 2
        analysis = body["analysis"]
        assert analysis["model"] == MODEL and len(analysis["suggestions"]) == 3
        assert [r["disruption_id"] for r in analysis["feasibility"]] == [0]

        sent = fake.sent[-1]
        assert sent["model"] == MODEL and sent["temperature"] == report.ANALYSIS_TEMPERATURE
        assert sent["response_format"]["json_schema"]["strict"] is True
        prompt = sent["messages"][1]["content"]
        assert body["quotes"][0]["text"] in prompt

        assert client.post(f"/api/runs/{run_id}/report/analysis").json()["analysis"] == analysis
        assert client.get(f"/api/runs/{run_id}/report").json()["analysis"] == analysis
        assert len(fake.sent) == 2
    with make_client(db_path) as client:  # kept across a restart
        assert client.get(f"/api/runs/{run_id}/report").json()["analysis"] == analysis


def test_without_a_key_the_report_says_what_to_add(runs, tmp_path):
    """An AI run on a server without an OpenRouter key gets the facts and a note."""
    _, db_path, run_id, _ = runs
    copy = tmp_path / "copy.db"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(copy)) as dst:
        src.backup(dst)
    as_live(copy, run_id)
    with make_client(copy, key=None) as client:
        body = client.get(f"/api/runs/{run_id}/report").json()
    assert body["analysis_state"] == "no_key" and "OPENROUTER_API_KEY" in body["note"]


def test_an_unfinished_or_unknown_run_has_no_report(runs):
    client, *_ = runs
    assert client.get("/api/runs/run-nope/report").status_code == 404


def test_a_file_from_before_the_report_still_opens(runs, tmp_path):
    """A version 6 file without the report table reads as having no analysis, and the next
    writer adds the table without touching anything else."""
    _, db_path, run_id, _ = runs
    old = tmp_path / "old.db"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(old)) as dst:
        src.backup(dst)
        dst.execute("DROP TABLE run_reports")
        dst.commit()
    with readers.open_reader(old) as conn:
        assert readers.stored_report(conn, run_id) is None
        assert readers.run_summary(conn, run_id) is not None
    with closing(db.connect_writer(old)) as conn:
        assert db.has_table(conn, "run_reports") and db.schema_version(conn) == db.SCHEMA_VERSION


# --- The comparison report ----------------------------------------------------------------


def compare_reply(*run_ids):
    analysis = {
        "headline": "The second plan upset fewer residents",
        "what_differed": "The first plan's roadblock sat on a busy street.",
        "suggestions": ["Warn residents.", "Open a detour.", "Shorten it.", "Extra"],
        "ratings": [{"run_id": r, "rating": 3, "reason": "Mixed."} for r in run_ids],
    }
    return {
        "model": MODEL,
        "choices": [{"message": {"content": json.dumps(analysis)}}],
        "usage": {"cost": 0.015},
    }


def test_the_comparison_counts_each_runs_facts_and_the_differences(runs):
    """Each run's facts are its own report's; upset at some point is counted from its rows;
    the reasons name the higher index and peak. A run without AI means no written comparison and no
    call."""
    client, db_path, scripted, rule = runs
    fake = FakeModel()
    client.app.state.report_transport = httpx.MockTransport(fake)
    body = client.get(f"/api/compare/report?runs={scripted},{rule}").json()
    assert [r["run"]["run_id"] for r in body["runs"]] == [scripted, rule]
    for r in body["runs"]:
        alone = client.get(f"/api/runs/{r['run']['run_id']}/report").json()
        assert r["report"]["hit_index"] == alone["hit_index"]
        assert r["report"]["disruptions"] == alone["disruptions"]
        with readers.open_reader(db_path) as conn:
            (ever,) = conn.execute(
                "SELECT COUNT(*) FROM (SELECT MAX(burden) AS m FROM agent_ticks WHERE run_id = ?"
                " GROUP BY agent_id) WHERE m >= 0.5",
                (r["run"]["run_id"],),
            ).fetchone()
        assert r["upset_ever"] == ever
    assert any(x.startswith("Disruption index") for x in body["reasons"])
    assert any(x.startswith("Whole-town peak index") for x in body["reasons"])
    assert body["analysis_state"] == "no_ai" and "without AI" in body["note"]
    again = client.post(f"/api/compare/report/analysis?runs={scripted},{rule}").json()
    assert again["analysis_state"] == "no_ai" and fake.sent == []


def test_overlap_counts_the_ticks_two_disruptions_share():
    d = report.DisruptionFact
    assert report.overlap_ticks([d(0, "roadblock", 1, None, 2, 5, 0, 0)]) == []
    both = [d(0, "roadblock", 1, None, 2, 5, 0, 0), d(1, "roadblock", 1, None, 4, 9, 0, 0)]
    assert report.overlap_ticks(both) == [4, 5]


def test_the_comparison_is_written_once_kept_and_served_again(tmp_path):
    """One call, kept under the sorted run ids: asking again, in either order, makes no
    call. A reply that does not rate each plan keeps nothing."""
    db_path = tmp_path / "sandbox.db"
    with make_client(db_path) as client:
        a = finished(client, decider="scripted")
        b = finished(client, decider="scripted", seed=2)
        as_live(db_path, a)
        as_live(db_path, b)
        url = f"/api/compare/report?runs={a},{b}"
        assert client.get(url).json()["analysis_state"] == "can_write"

        fake = FakeModel(compare_reply(a), compare_reply(b, a))
        client.app.state.report_transport = httpx.MockTransport(fake)
        failed = client.post(f"/api/compare/report/analysis?runs={a},{b}").json()
        assert failed["analysis_state"] == "failed" and "Nothing was kept" in failed["note"]

        again = client.post(f"/api/compare/report/analysis?runs={a},{b}").json()
        assert again["analysis_state"] == "failed" and again["note"] == failed["note"]
        assert client.get(url).json()["analysis_state"] == "failed" and len(fake.sent) == 1

        body = client.post(f"/api/compare/report/analysis?runs={a},{b}&retry=true").json()
        assert body["analysis_state"] == "ready" and len(fake.sent) == 2
        analysis = body["analysis"]
        assert [r["run_id"] for r in analysis["ratings"]] == [a, b]
        assert len(analysis["suggestions"]) == 3 and analysis["model"] == MODEL
        prompt = fake.sent[-1]["messages"][1]["content"]
        assert a in prompt and b in prompt and body["reasons"][0] in prompt

        assert client.post(f"/api/compare/report/analysis?runs={b},{a}").json()["analysis"] == (
            analysis
        )
        assert client.get(f"/api/compare/report?runs={b},{a}").json()["analysis"] == analysis
        assert len(fake.sent) == 2
    with make_client(db_path) as client:  # kept across a restart
        assert client.get(url).json()["analysis"] == analysis


def test_a_comparison_needs_two_to_four_finished_runs(runs, tmp_path):
    client, db_path, scripted, rule = runs
    assert client.get(f"/api/compare/report?runs={scripted}").status_code == 400
    assert client.get(f"/api/compare/report?runs={scripted},{scripted}").status_code == 400
    assert client.get(f"/api/compare/report?runs={scripted},run-nope").status_code == 404
    copy = tmp_path / "copy.db"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(copy)) as dst:
        src.backup(dst)
        dst.execute("UPDATE runs SET status = 'stopped' WHERE run_id = ?", (rule,))
        dst.commit()
    with make_client(copy) as other:
        assert other.get(f"/api/compare/report?runs={scripted},{rule}").status_code == 409
