"""The written analysis is checked against the facts it was given: banned words, numbers and
place names the facts do not hold. One retry, then a plain failure. The model is faked."""

import json

import httpx

from sandbox.api.app import get_settings
from sandbox.runner import report
from test_report import MODEL, FakeModel, as_live, finished, make_client, reply_for

FACTS = {
    "residents": 40,
    "average": 14.4,
    "streets": [{"street": "Mill Lane", "residents": 8, "upset": 6}],
    "disruptions": [{"where": "Mill Lane", "days": [2, 4]}],
}


def check(*texts):
    return report.check_grounded(texts, FACTS)


def test_numbers_must_match_the_facts_with_rounding():
    assert check("Residents averaged 14 on Mill Lane.", "About 14.4 for 40 residents.") == []
    assert check("Day 3 was the worst.") == []
    assert check("75% of the 8 residents were upset.") == []  # 6 of 8
    assert check("One resident, two streets.") == []
    assert "the number 37 is not in the facts" in check("37 residents left.")


def test_names_must_be_in_the_facts():
    assert check("Mill Lane was closed.") == []
    assert check("Open Mill Lane to buses.") == []
    assert check("Ford Road was closed.") == ["the name \u201cFord Road\u201d is not in the facts"]


def test_a_name_must_match_as_a_whole_not_by_its_last_words():
    facts = {"streets": [{"street": "Mill Road"}, {"street": "Mill Lane"}]}

    def got(text):
        return report.check_grounded([text], facts)

    assert got("Mill Road was closed.") == [] and got("The Mill Road shop shut.") == []
    assert got("Upper Mill Road was closed.") == ["the name “Upper Mill Road” is not in the facts"]
    assert got("Elm Walk was quiet.") == ["the name “Elm Walk” is not in the facts"]
    curly = {"places": ["St Mary’s Church"]}
    assert report.check_grounded(["St Mary’s Church was shut."], curly) == []


def test_numbers_may_be_ratios_sums_and_hedged_figures():
    facts = {"a": 10, "b": 4, "c": 42.3, "d": 7}

    def got(text):
        return report.check_grounded([text], facts)

    assert got("About 40 were upset.") == [] and got("Over 45 were upset.") == []
    assert got("2.5 times as many.") == [] and got("11 in all.") == []
    assert got("It was 40 residents.") != []  # no hedge, no match
    assert got("About 90 were upset.") != []


def test_banned_words_are_caught_whatever_the_case():
    got = check("This was Significantly worse.", "It underscores the harm.")
    assert len(got) == 2 and all("not allowed" in g for g in got)
    assert check("Insignificant change.") == []  # whole words only


def test_a_flagged_reply_is_asked_again_once_with_the_problems(tmp_path):
    db_path = tmp_path / "sandbox.db"
    with make_client(db_path) as client:
        run_id = finished(client, decider="scripted")
        as_live(db_path, run_id)
        bad = reply_for(run_id, client)
        content = json.loads(bad["choices"][0]["message"]["content"])
        content["headline"] = "A significant upset on Ford Road"
        bad["choices"][0]["message"]["content"] = json.dumps(content)
        fake = FakeModel(bad, reply_for(run_id, client))
        client.app.state.report_transport = httpx.MockTransport(fake)
        body = client.post(f"/api/runs/{run_id}/report/analysis").json()
        assert body["analysis_state"] == "ready" and len(fake.sent) == 2
        last = fake.sent[1]["messages"][-1]["content"]
        assert "significant" in last and "Ford Road" in last


def test_a_reply_still_flagged_after_the_retry_is_not_kept(tmp_path):
    db_path = tmp_path / "sandbox.db"
    with make_client(db_path) as client:
        run_id = finished(client, decider="scripted")
        as_live(db_path, run_id)
        bad = reply_for(run_id, client)
        content = json.loads(bad["choices"][0]["message"]["content"])
        content["summary"] = "Crucial harm."
        bad["choices"][0]["message"]["content"] = json.dumps(content)
        fake = FakeModel(bad, bad)
        client.app.state.report_transport = httpx.MockTransport(fake)
        body = client.post(f"/api/runs/{run_id}/report/analysis").json()
        assert body["analysis_state"] == "failed" and "Nothing was kept" in body["note"]
        assert client.get(f"/api/runs/{run_id}/report").json()["analysis_state"] == "failed"


def test_a_finished_live_run_is_written_without_a_request(tmp_path):
    db_path = tmp_path / "sandbox.db"
    with make_client(db_path) as client:
        run_id = finished(client, decider="scripted")
        as_live(db_path, run_id)
        fake = FakeModel(reply_for(run_id, client))
        client.app.state.report_transport = httpx.MockTransport(fake)
        settings = client.app.dependency_overrides[get_settings]()
        client.app.state.runs.on_complete(run_id, settings)  # what the queue calls
        body = client.get(f"/api/runs/{run_id}/report").json()
        assert body["analysis_state"] == "ready" and body["analysis"]["model"] == MODEL
        assert len(fake.sent) == 1
