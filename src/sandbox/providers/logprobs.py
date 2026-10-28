"""Token probabilities at the action token (Stage 3 plan section 4 "Client"; risk 3).

With logprobs on, a reply carries the top 5 candidates for every output token. The
candidates at the first token of the `action` value are the model's alternatives to the
action it chose, so they give a distribution over the five actions (D8): how sure the model
was, reported next to its choice. `action` is the first field of the decision schema, so
this token is not conditioned on the rationale.

Probabilities come per token, not per JSON field, and tokenisers cut the JSON differently:
`"` and `do` may be separate tokens, or `"do` may be one token and `_nothing` the next, or
`":"` may swallow the opening quote. So the value's start is found in the joined token
text, the token covering it is taken, the text before the value is dropped from each of its
candidates, and what is left is matched to an action by unique prefix of the action names.
Ported from MVPTest/sim/actionprobs.py, which matched fixed prefixes and lost the position
when the key and the value shared a token.

It is an approximation: a candidate "m" counts for move_to although the model might have
gone on to write something else. It is reported, never used to decide anything, and it is
None whenever the position cannot be found.
"""

import math
import re
from collections.abc import Mapping
from typing import Any

from sandbox.domain.actions import Action

ACTIONS: tuple[str, ...] = tuple(a.value for a in Action)
OTHER = "other"
TOP_K = 5

# `"action"`, the colon and the opening quote of the value, with any whitespace between.
_ACTION_VALUE = re.compile(r'"action"\s*:\s*"')
# Characters a candidate token may carry before the value itself.
_LEADING = ' \t\r\n:"'


def action_for(candidate: str) -> str | None:
    """The action a candidate's text stands for: the one action whose name it begins
    ("mov" -> move_to) or which it begins with ("avoid" from `avoid",`); None when no
    action or several match."""
    text = candidate.lstrip(_LEADING).split('"', 1)[0].strip().lower()
    if not text:
        return None
    matches = [a for a in ACTIONS if a.startswith(text) or text.startswith(a)]
    return matches[0] if len(matches) == 1 else None


def _token(entry: Any) -> str:
    if isinstance(entry, Mapping) and isinstance(entry.get("token"), str):
        return entry["token"]
    return ""


def _value_position(content: list[Any]) -> tuple[Mapping[str, Any], str] | None:
    """The entry of the token covering the first character of the action value, and the
    part of that token before the value; None when there is no action value."""
    tokens = [_token(entry) for entry in content]
    match = _ACTION_VALUE.search("".join(tokens))
    if match is None:
        return None
    value_start = match.end()
    start = 0
    for entry, token in zip(content, tokens, strict=True):
        end = start + len(token)
        if start <= value_start < end and isinstance(entry, Mapping):
            return entry, token[: value_start - start]
        start = end
    return None


def extract_action_top5(
    logprobs: Mapping[str, Any] | None,
) -> tuple[tuple[str, float], ...] | None:
    """[(action, probability), ...] at the action token, best first, at most 5.

    `logprobs` is a choice's OpenAI-format `logprobs`: {"content": [{"token", "logprob",
    "top_logprobs": [{"token", "logprob"}, ...]}, ...]}. Each candidate's probability goes
    to its action; candidates that match no action go to "other". The sums are renormalised
    to 1 and sorted by probability, then by name; actions no candidate named are left out.
    None when logprobs are absent or the action value's token cannot be found.
    """
    if not isinstance(logprobs, Mapping):
        return None
    content = logprobs.get("content")
    if not isinstance(content, list) or not content:
        return None
    found = _value_position(content)
    if found is None:
        return None
    entry, before_value = found
    candidates = entry.get("top_logprobs")
    if not isinstance(candidates, list) or not candidates:
        return None

    mass: dict[str, float] = {}
    for candidate in candidates:
        token = _token(candidate)
        logprob = candidate.get("logprob") if isinstance(candidate, Mapping) else None
        if isinstance(logprob, bool) or not isinstance(logprob, int | float):
            continue
        if math.isnan(logprob):
            continue
        if before_value and token.startswith(before_value):
            token = token[len(before_value) :]
        name = action_for(token) or OTHER
        mass[name] = mass.get(name, 0.0) + math.exp(min(logprob, 0.0))

    total = sum(mass.values())
    if not total > 0:
        return None
    ranked = sorted(
        ((name, p / total) for name, p in mass.items() if p > 0),
        key=lambda item: (-item[1], item[0]),
    )
    return tuple(ranked[:TOP_K])
