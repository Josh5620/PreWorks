import importlib.util
import json
from pathlib import Path

import pytest

from sandbox.domain.actions import Action
from sandbox.domain.burden import onset_increase
from sandbox.domain.decision import (
    CallKind,
    CallRequest,
    FailureReason,
    RawReply,
    Trigger,
    TriggerKind,
    ValidatedReflection,
    ValidTargets,
)
from sandbox.domain.persona import Persona
from sandbox.domain.validation import word_count
from sandbox.providers.errors import ReplayError, ReplayMismatchError, ReplayMissingError
from sandbox.providers.replay import ReplayEntry, ReplayProvider
from sandbox.providers.rulebased import RuleBasedProvider, rule_reflection
from sandbox.providers.schema import check_reply
from sandbox.providers.scripted import ScriptedProvider, quiet_policy, talkative_policy

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "calibrate_garble.py"
spec = importlib.util.spec_from_file_location("calibrate_garble", SCRIPT)
calibrate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(calibrate)

SOCIAL = ValidTargets(talk_to=(3, 12), share_news=(3, 12, 20), move_to=(301, 305), avoid=(305,))
NEWS_ONLY = ValidTargets(share_news=(20,), move_to=(301,), avoid=(305,))
PLACES = ValidTargets(move_to=(301, 305), avoid=(305,))
AVOID_ONLY = ValidTargets(avoid=(305,))


def request(
    agent_id=7,
    tick=10,
    call_kind=CallKind.DECIDE,
    attempt=1,
    trigger_kind=TriggerKind.ONSET,
    targets=SOCIAL,
    rule_level=None,
    prompt_hash="hash",
):
    trigger = Trigger(agent_id=agent_id, kind=trigger_kind, origin_tick=tick)
    return CallRequest(
        agent_id=agent_id,
        tick=tick,
        call_kind=call_kind,
        attempt=attempt,
        messages=(),
        prompt_hash=prompt_hash,
        prompt_version="test",
        trigger=trigger if call_kind == CallKind.DECIDE else None,
        targets=targets,
        rule_level=rule_level,
    )


def mixed_batch():
    """Requests from several agents, ticks, kinds and attempts, in no particular order."""
    return [
        request(agent_id=9, tick=12),
        request(agent_id=2, tick=12, call_kind=CallKind.REFLECT),
        request(agent_id=5, tick=11, targets=PLACES, trigger_kind=TriggerKind.DELAY),
        request(agent_id=5, tick=12, attempt=2, targets=NEWS_ONLY),
        request(agent_id=1, tick=12, targets=ValidTargets(), rule_level=0.25 * 0.83),
    ]


# --- Rule-based provider -----------------------------------------------------------------


def rule_levels():
    """Every distinct level the distance rule gives over a grid of personas, severities
    and distances, plus hand-picked products of the D16 bounds and the survey decay."""
    levels = {0.25 * 0.83, 0.65 * 0.64, 0.9 * 0.83, 0.9 * 0.64, 0.25 * 0.64, 0.65 * 0.83}
    levels |= {0.1 + 0.2, 1 / 3, 2 / 3, 5e-324, 1e-17, 0.0, 0.9, 0.83, 0.64}
    for opt in range(5):
        for chg in range(5):
            for pat in range(5):
                for tru in (0, 2, 4):
                    persona = Persona(
                        age=1, hhd=1, emp=0, zone=0, yrs=2, ten=0, med=1,
                        opt=opt, chg=chg, eng=2, pat=pat, tru=tru,
                    )  # fmt: skip
                    for severity in (0.3, 0.55, 0.7, 0.8, 0.95, 1.0):
                        for distance in (0, 4, 7, 15):
                            levels.add(onset_increase(persona, severity, distance))
    return sorted(levels)


def test_rule_provider_keeps_rule_level_bit_exact():
    """For every level the distance rule gives (hundreds of floats, including
    0.25 x 0.83, 0.65 x 0.64 and 0.9 x 0.83), the rule provider's JSON carries the level
    bit for bit, and check_reply's validated upset and raw upset are bit-identical to it.
    The rule-pipeline equivalence proof depends on this."""
    levels = rule_levels()
    assert len(levels) > 200
    provider = RuleBasedProvider()
    requests = [request(tick=i, rule_level=level) for i, level in enumerate(levels)]
    replies = provider.decide_batch(requests)
    for req, level, reply in zip(requests, levels, replies, strict=True):
        assert json.loads(reply.text)["upset"].hex() == level.hex()
        validation = check_reply(req, reply.text)
        assert validation.ok, validation
        assert validation.result.upset.hex() == level.hex()
        assert validation.result.raw_upset.hex() == level.hex()
        assert validation.result.action == Action.DO_NOTHING
        assert not validation.result.out_of_range


@pytest.mark.parametrize(
    "req",
    [
        request(rule_level=0.4),
        request(rule_level=None, trigger_kind=TriggerKind.NEWS),
        request(targets=ValidTargets(), trigger_kind=TriggerKind.ENDED),
        request(call_kind=CallKind.REFLECT, tick=0),
        request(call_kind=CallKind.REFLECT, tick=119),
    ],
    ids=["decide", "no-level", "no-targets", "reflect-first-tick", "reflect-last-tick"],
)
def test_rule_provider_replies_pass_the_checks(req):
    """Every rule-provider reply passes check_reply without failure; a decision without a
    rule level has upset 0.0."""
    (reply,) = RuleBasedProvider().decide_batch([req])
    validation = check_reply(req, reply.text)
    assert validation.ok and validation.failure is None
    if req.call_kind == CallKind.DECIDE and req.rule_level is None:
        assert validation.result.upset == 0.0


def test_rule_provider_reply_metadata():
    """Rule replies carry the request key, provider "rule", model "", output mode
    "offline", latency 0 and cost 0.0, with no error."""
    req = request(rule_level=0.3)
    (reply,) = RuleBasedProvider().decide_batch([req])
    assert reply.key == req.key and reply.error is None
    assert (reply.provider_served, reply.model, reply.output_mode) == ("rule", "", "offline")
    assert (reply.latency_ms, reply.cost) == (0, 0.0)
    provider = RuleBasedProvider()
    assert (provider.name, provider.model) == ("rule", "")
    provider.close()
    provider.close()


@pytest.mark.expected("day")
@pytest.mark.parametrize("tick, day", [(0, 1), (3, 1), (4, 2), (31, 8), (119, 30)])
def test_rule_reflection_names_the_day(tick, day):
    """The template reflection names the 1-based day of its tick, is 15-80 words and is
    the same every time for the same tick."""
    text = rule_reflection(tick)["reflection"]
    assert f"day {day}," in text
    assert 15 <= word_count(text) <= 80
    assert rule_reflection(tick) == rule_reflection(tick)


# --- Scripted provider -------------------------------------------------------------------


def test_scripted_provider_is_deterministic():
    """The same seed gives the same replies for the same requests, however the batch is
    ordered; a different seed changes the seeded upsets."""
    batch = mixed_batch()
    first = [r.text for r in ScriptedProvider(seed=4).decide_batch(batch)]
    again = [r.text for r in ScriptedProvider(seed=4).decide_batch(batch)]
    reversed_texts = [r.text for r in ScriptedProvider(seed=4).decide_batch(batch[::-1])]
    other = [r.text for r in ScriptedProvider(seed=5).decide_batch(batch)]
    assert first == again == reversed_texts[::-1]
    assert first != other


@pytest.mark.expected("action")
@pytest.mark.parametrize(
    "targets, trigger_kind, action",
    [
        (SOCIAL, TriggerKind.NEWS, Action.TALK_TO),
        (NEWS_ONLY, TriggerKind.NEWS, Action.SHARE_NEWS),
        (PLACES, TriggerKind.DELAY, Action.MOVE_TO),
        (PLACES, TriggerKind.ONSET, Action.MOVE_TO),
        (PLACES, TriggerKind.CHANGE, Action.MOVE_TO),
        (PLACES, TriggerKind.CONVERSATION, Action.AVOID),
        (AVOID_ONLY, TriggerKind.DELAY, Action.AVOID),
        (ValidTargets(), TriggerKind.ONSET, Action.DO_NOTHING),
    ],
)  # fmt: skip
def test_talkative_policy_takes_the_most_social_action(targets, trigger_kind, action):
    """Talkative agents talk when anyone is listed, else share news, else move on delay,
    onset and change triggers, else avoid, else do nothing; the reply passes the checks
    with a listed target."""
    req = request(targets=targets, trigger_kind=trigger_kind)
    (reply,) = ScriptedProvider(seed=1).decide_batch([req])
    validation = check_reply(req, reply.text)
    assert validation.ok, validation
    assert validation.result.action == action
    if action != Action.DO_NOTHING:
        assert validation.result.target in targets.for_action(action)


def test_talkative_upset_is_the_rule_level_or_a_small_seeded_value():
    """Talkative upset equals the rule level when given, else lies in [0, 0.3]."""
    assert talkative_policy(request(rule_level=0.65 * 0.64), 0)["upset"] == 0.65 * 0.64
    for agent_id in range(30):
        upset = talkative_policy(request(agent_id=agent_id), 0)["upset"]
        assert 0.0 <= upset <= 0.3


def test_talkative_replies_always_pass_the_checks():
    """Over many agents, ticks and seeds, every talkative reply passes check_reply."""
    for seed in range(3):
        for agent_id in range(20):
            for targets in (SOCIAL, NEWS_ONLY, PLACES, AVOID_ONLY):
                req = request(agent_id=agent_id, tick=agent_id * 3, targets=targets)
                validation = check_reply(req, json.dumps(talkative_policy(req, seed)))
                assert validation.ok, (validation, req)


def test_quiet_policy_does_nothing():
    """The quiet policy is do_nothing with upset equal to the rule level, or 0.0 without
    one; reflections are the rule template."""
    assert quiet_policy(request(rule_level=0.9 * 0.83), 0)["upset"] == 0.9 * 0.83
    decision = quiet_policy(request(), 0)
    assert decision["action"] == "do_nothing" and decision["upset"] == 0.0
    reflect = request(call_kind=CallKind.REFLECT, tick=8)
    assert quiet_policy(reflect, 0) == rule_reflection(8)
    provider = ScriptedProvider(lambda r: quiet_policy(r, 0))
    (reply,) = provider.decide_batch([request()])
    assert check_reply(request(), reply.text).result.action == Action.DO_NOTHING


def test_inject_overrides_the_script():
    """A string from `inject` is the reply text as given; when inject returns None, the
    script answers. An injected fault fails the checks as the repair test needs."""

    def inject(req):
        return "{not json" if req.attempt == 1 else None

    provider = ScriptedProvider(seed=2, inject=inject)
    first, repair = provider.decide_batch([request(attempt=1), request(attempt=2)])
    assert first.text == "{not json"
    assert check_reply(request(attempt=1), first.text).failure == FailureReason.PARSE_ERROR
    assert check_reply(request(attempt=2), repair.text).ok


def test_script_may_return_a_dict_or_a_string():
    """A script's dict is sent as JSON; a script's string is sent as it is."""
    as_dict = ScriptedProvider(lambda r: {"reflection": "x"}).decide_batch([request()])
    as_text = ScriptedProvider(lambda r: "raw text").decide_batch([request()])
    assert json.loads(as_dict[0].text) == {"reflection": "x"}
    assert as_text[0].text == "raw text"
    assert as_text[0].provider_served == "scripted" and as_text[0].output_mode == "offline"


def test_scripted_reflections_pass_the_checks():
    """The talkative policy answers reflections with the rule template, which passes."""
    req = request(call_kind=CallKind.REFLECT, tick=23)
    (reply,) = ScriptedProvider().decide_batch([req])
    validation = check_reply(req, reply.text)
    assert isinstance(validation.result, ValidatedReflection)


# --- Replay provider ---------------------------------------------------------------------


def logged(batch, texts):
    return {r.key: ReplayEntry(r.prompt_hash, text) for r, text in zip(batch, texts, strict=True)}


def test_replay_returns_the_logged_replies_exactly():
    """Replay returns each logged reply text exactly, keyed by (tick, agent, kind,
    attempt), with output mode "replay" and the logged run's model."""
    batch = mixed_batch()
    texts = [f'{{"n": {i}}}  ' for i in range(len(batch))]
    provider = ReplayProvider(logged(batch, texts), model="deepseek/v4")
    replies = provider.decide_batch(batch)
    assert [r.text for r in replies] == texts
    assert [r.key for r in replies] == [r.key for r in batch]
    assert all(r.output_mode == "replay" and r.model == "deepseek/v4" for r in replies)
    assert provider.name == "replay"


def test_replay_of_a_missing_call_raises():
    """A call the log lacks raises ReplayMissingError naming the call's key."""
    batch = mixed_batch()
    provider = ReplayProvider(logged(batch[:2], ["a", "b"]))
    missing = request(agent_id=33, tick=40, attempt=3)
    with pytest.raises(ReplayMissingError, match=r"\(40, 33, 'decide', 3\)"):
        provider.decide_batch([batch[0], missing])


def test_replay_of_a_changed_prompt_raises():
    """A call whose prompt hash differs from the logged one raises ReplayMismatchError."""
    req = request()
    provider = ReplayProvider({req.key: ReplayEntry("other-hash", "{}")})
    with pytest.raises(ReplayMismatchError):
        provider.decide_batch([req])


@pytest.mark.parametrize("kind", [FailureReason.TIMEOUT, FailureReason.PROVIDER_ERROR])
def test_replay_of_a_failed_call_returns_the_error(kind):
    """A logged transient failure replays as a reply with no text and that error."""
    req = request()
    provider = ReplayProvider({req.key: ReplayEntry("hash", None, kind.value)})
    (reply,) = provider.decide_batch([req])
    assert reply == RawReply(
        key=req.key,
        text=None,
        error=kind,
        model="replay",
        provider_served="replay",
        output_mode="replay",
    )


def test_replay_from_rows():
    """from_rows builds the provider from replay_log rows; a key logged twice or an
    unknown error kind is a corrupt log (ReplayError)."""
    req = request(tick=5, agent_id=8, attempt=2)
    rows = [(5, 8, "decide", 2, "hash", "logged", None), (5, 9, "reflect", 1, "h", None, "timeout")]
    (reply,) = ReplayProvider.from_rows(rows).decide_batch([req])
    assert reply.text == "logged"
    with pytest.raises(ReplayError):
        ReplayProvider.from_rows(rows + rows[:1])
    with pytest.raises(ReplayError):
        ReplayProvider.from_rows([(5, 8, "decide", 2, "hash", None, "crashed")])


# --- Every provider ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "make",
    [RuleBasedProvider, ScriptedProvider, lambda: ReplayProvider(logged(mixed_batch(), "abcde"))],
    ids=["rule", "scripted", "replay"],
)
def test_reply_order_equals_request_order(make):
    """Each offline provider returns one reply per request, in request order, and close()
    is safe to call twice."""
    batch = mixed_batch()
    provider = make()
    replies = provider.decide_batch(batch)
    assert [r.key for r in replies] == [r.key for r in batch]
    assert isinstance(provider.name, str) and isinstance(provider.model, str)
    provider.close()
    provider.close()


# --- Garble calibration script -----------------------------------------------------------


def write_log(path, decisions):
    lines = [json.dumps({"event": "tick_start", "tick": 1})]
    for tick, agent, rationale, utterance in decisions:
        action = {"action": "talk_to", "rationale": rationale, "utterance": utterance}
        event = {"event": "decision", "tick": tick, "agent_id": agent, "action": action}
        lines.append(json.dumps(event))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_calibration_script_scores_a_tiny_fixture(tmp_path, capsys):
    """On a four-decision fixture (two labelled garbled), the calibration script counts
    what each check catches and flags: garble_issues catches the non-Latin rationale and
    falsely flags a clean text with a word run; the length check catches the 90-word
    utterance; the language warning catches the same one."""
    clean = "The road near my home is closed so I am checking on my neighbour."
    write_log(
        tmp_path / "test_09_seed_0.jsonl",
        [
            (1, "a01", clean, None),
            (1, "a02", "Дорога закрыта уже третий день и никто ничего не говорит", None),
            (2, "a01", clean, " ".join(f"zq{i}" for i in range(90))),
        ],
    )
    write_log(tmp_path / "test_09_seed_1.jsonl", [(1, "a03", clean, "no no no no, not again")])
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps({"garbled": {"s0:t1:a02": "", "s0:t2:a01": ""}}))

    summary = calibrate.main([str(tmp_path), "--labels", str(labels)])
    checks = summary["checks"]
    assert summary["decisions"] == 4
    assert summary["garbled"] == ["s0:t1:a02", "s0:t2:a01"]
    garble = checks["hard (as built): garble_issues (character set, repetition)"]
    assert garble == {"caught": ["s0:t1:a02"], "false_positives": ["s1:t1:a03"]}
    length = checks["warning (as built): length (rationale > 100 or utterance > 80 words)"]
    assert length == {"caught": ["s0:t2:a01"], "false_positives": []}
    language = checks["soft: language_warnings (function words < 10%)"]
    assert language["caught"] == ["s0:t2:a01"]
    assert "caught 1/2, false positives 1/2" in capsys.readouterr().out


def test_calibration_script_rejects_unknown_labels(tmp_path):
    """A label naming a decision not in the logs stops the script."""
    write_log(tmp_path / "test_09_seed_0.jsonl", [(1, "a01", "fine words here", None)])
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps({"garbled": {"s0:t9:a09": ""}}))
    with pytest.raises(SystemExit):
        calibrate.main([str(tmp_path), "--labels", str(labels)])


def test_shipped_labels_name_nine_decisions_four_one_four_by_seed():
    """scripts/garble_labels.json labels 9 decisions, 4, 1 and 4 by seed (the audit's
    count), and keeps borderline cases apart from them."""
    labels = json.loads(calibrate.DEFAULT_LABELS.read_text(encoding="utf-8"))
    seeds = [key.split(":")[0] for key in labels["garbled"]]
    assert (seeds.count("s0"), seeds.count("s1"), seeds.count("s2")) == (4, 1, 4)
    assert not set(labels["garbled"]) & set(labels["borderline"])
