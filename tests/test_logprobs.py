import json
import math
from pathlib import Path

import pytest

from sandbox.providers.logprobs import OTHER, action_for, extract_action_top5

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "openrouter"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def trace(tokens, at=None, top=()):
    """An OpenAI-format logprobs object over `tokens`; the token at index `at` carries the
    (token, logprob) candidates in `top`, every other token only itself."""
    content = []
    for i, token in enumerate(tokens):
        alts = top if i == at else [(token, -0.01)]
        content.append(
            {
                "token": token,
                "logprob": alts[0][1] if alts else -0.01,
                "top_logprobs": [{"token": t, "logprob": lp} for t, lp in alts],
            }
        )
    return {"content": content}


def expected(mass):
    """{name: summed logprob candidates} -> the normalised, sorted top-5 the extractor gives."""
    probs = {name: sum(math.exp(lp) for lp in lps) for name, lps in mass.items()}
    total = sum(probs.values())
    ranked = sorted(((n, p / total) for n, p in probs.items()), key=lambda i: (-i[1], i[0]))
    return ranked[:5]


def assert_top(actual, wanted):
    assert actual is not None
    assert [name for name, _ in actual] == [name for name, _ in wanted]
    assert [p for _, p in actual] == pytest.approx([p for _, p in wanted])
    assert sum(p for _, p in actual) <= 1.0 + 1e-9


def test_separate_quote_token_maps_candidates_to_actions():
    """A recorded-style decision where `"` and `move` are separate tokens: the candidates
    at `move` (move, avoid, do, talk, share) become move_to, avoid, do_nothing, talk_to and
    share_news, renormalised to sum to 1, best first."""
    logprobs = load("decide_ok.json")["choices"][0]["logprobs"]

    top = extract_action_top5(logprobs)

    assert_top(
        top,
        expected(
            {
                "move_to": [-0.105],
                "avoid": [-2.6],
                "do_nothing": [-4.1],
                "talk_to": [-5.3],
                "share_news": [-6.9],
            }
        ),
    )
    assert sum(p for _, p in top) == pytest.approx(1.0)


def test_merged_quote_and_split_action_name():
    """`"do` is one token and `_nothing` the next: the candidates at `"do` (with their
    quote) map by prefix, and the bare `"` candidate goes to "other"."""
    logprobs = load("logprobs_merged_quote.json")

    top = extract_action_top5(logprobs)

    assert_top(
        top,
        expected(
            {
                "do_nothing": [-0.4],
                "talk_to": [-1.6],
                "share_news": [-2.3],
                OTHER: [-3.0],
                "move_to": [-4.0],
            }
        ),
    )
    assert top[0][0] == "do_nothing"


def test_key_colon_and_quote_in_one_token():
    """`{"action":"` is a single token, so the value starts at the next token: "talk" and
    "t" both count for talk_to (summed), "I" goes to "other"."""
    logprobs = load("logprobs_compact.json")

    top = extract_action_top5(logprobs)

    assert_top(
        top,
        expected(
            {
                "talk_to": [-0.7, -4.0],
                "share_news": [-0.9],
                "do_nothing": [-2.5],
                OTHER: [-5.0],
            }
        ),
    )


def test_whole_value_in_one_token():
    """A token carrying the quote, the whole action and the closing punctuation
    (` "avoid",`) still maps: the text before the value is dropped from each candidate."""
    tokens = ['{"', "action", '":', ' "avoid",', ' "target', '":', ' "P3"}']
    top = [(' "avoid",', -0.2), (' "move_to",', -1.9), (' "do_nothing",', -3.0)]

    result = extract_action_top5(trace(tokens, at=3, top=top))

    assert_top(result, expected({"avoid": [-0.2], "move_to": [-1.9], "do_nothing": [-3.0]}))


def test_value_start_inside_a_token_with_key_text():
    """The token covering the value also holds the end of the key (`": "mo`): the part
    before the value is dropped from candidates that share it."""
    tokens = ['{"action', '": "mo', "ve_to", '"}']
    top = [('": "mo', -0.3), ('": "av', -1.5), ('": "sh', -2.5)]

    result = extract_action_top5(trace(tokens, at=1, top=top))

    assert_top(result, expected({"move_to": [-0.3], "avoid": [-1.5], "share_news": [-2.5]}))


def test_ties_are_sorted_by_name():
    """Equal probabilities are ordered by action name: share_news before talk_to."""
    tokens = ['{"action": "', "talk", '_to"}']
    top = [("talk", -1.0), ("share", -1.0)]

    result = extract_action_top5(trace(tokens, at=1, top=top))

    assert [name for name, _ in result] == ["share_news", "talk_to"]
    assert [p for _, p in result] == pytest.approx([0.5, 0.5])


def test_at_most_five_entries_are_kept():
    """Six buckets (five actions and "other") keep the five most probable; the kept
    probabilities are still normalised over all the candidates."""
    tokens = ['{"action": "', "do", '_nothing"}']
    top = [("do", -0.5), ("talk", -1.0), ("share", -1.5), ("move", -2.0), ("avoid", -2.5)]
    top.append(("x", -6.0))

    result = extract_action_top5(trace(tokens, at=1, top=top))

    assert len(result) == 5
    assert OTHER not in [name for name, _ in result]
    assert sum(p for _, p in result) < 1.0


def test_candidates_without_a_usable_logprob_are_skipped():
    """A candidate whose logprob is missing or not a number adds nothing."""
    tokens = ['{"action": "', "move", '_to"}']
    content = trace(tokens, at=1, top=[("move", -0.1), ("avoid", -1.0)])
    content["content"][1]["top_logprobs"].append({"token": "talk", "logprob": None})
    content["content"][1]["top_logprobs"].append({"token": "share"})

    result = extract_action_top5(content)

    assert [name for name, _ in result] == ["move_to", "avoid"]


@pytest.mark.parametrize(
    "logprobs",
    [None, {}, {"content": None}, {"content": []}, "not a mapping"],
    ids=["none", "empty", "content-none", "content-empty", "wrong-type"],
)
def test_absent_logprobs_give_none(logprobs):
    """No logprobs, or an empty trace, gives None."""
    assert extract_action_top5(logprobs) is None


def test_reply_without_action_key_gives_none():
    """A reflection reply has no "action" key, so there is no action position: None."""
    tokens = ['{"', "reflection", '":', ' "', "Tired", " of", " detours", '."}']

    assert extract_action_top5(trace(tokens, at=4, top=[("Tired", -0.1)])) is None


def test_trace_ending_before_the_value_gives_none():
    """A trace cut off right after `"action": "` has no value token: None."""
    tokens = ['{"', "action", '":', ' "']

    assert extract_action_top5(trace(tokens, at=3, top=[(' "', -0.1)])) is None


def test_value_token_without_candidates_gives_none():
    """A value token with an empty top_logprobs list gives None."""
    tokens = ['{"action": "', "move", '_to"}']

    assert extract_action_top5(trace(tokens, at=1, top=[])) is None


def test_escaped_action_key_inside_a_string_is_not_matched():
    """`\\"action\\": \\"` inside a string value is not the action key: None."""
    tokens = ['{"reflection": "I said \\"action\\": \\"', "move", '\\" twice"}']

    assert extract_action_top5(trace(tokens, at=1, top=[("move", -0.1)])) is None


@pytest.mark.parametrize(
    ("candidate", "action"),
    [
        ("do", "do_nothing"),
        ("d", "do_nothing"),
        (' "do', "do_nothing"),
        ("do_nothing", "do_nothing"),
        ("mov", "move_to"),
        ('avoid",', "avoid"),
        (' "Talk', "talk_to"),
        ("share_news", "share_news"),
        ('"', None),
        ("", None),
        ("don", None),
        ("_nothing", None),
        ("I", None),
    ],
)
@pytest.mark.expected("action")
def test_action_for_matches_by_unique_prefix(candidate, action):
    """A candidate maps to the one action whose name it begins or which it begins with,
    after leading quotes and spaces; anything else maps to no action."""
    assert action_for(candidate) == action
