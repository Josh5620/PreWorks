"""A scripted provider for tests, the mock count and the repair-path smoke test.

`ScriptedProvider` answers each request from, in order: `inject` (a deliberate fault: any
string it returns is the reply text, unchecked), then `script` (a dict, sent as JSON, or a
raw string), then `talkative_policy`. Both policies are deterministic: each draw comes from
a stream named by the call's tick, agent, kind and attempt, so a batch's replies do not
depend on its order or size.

`talkative_policy` takes the most social action the targets allow, which gives the upper
bound on calls in the mock count (stage-3-plan step 7); `quiet_policy` always does nothing.
"""

import json
import random
from collections.abc import Callable, Sequence
from typing import Any

from sandbox.domain.actions import Action
from sandbox.domain.decision import (
    CallKind,
    CallRequest,
    RawReply,
    TriggerKind,
    agent_ref,
    place_ref,
)
from sandbox.domain.rng import stream
from sandbox.providers.rulebased import offline_reply, rule_reflection

Script = Callable[[CallRequest], dict[str, Any] | str]
Inject = Callable[[CallRequest], str | None]

# Triggers on which a talkative agent with nobody to talk to heads somewhere else.
MOVE_TRIGGERS = frozenset({TriggerKind.DELAY, TriggerKind.ONSET, TriggerKind.CHANGE})
SEEDED_UPSET_MAX = 0.3

_TALK_LINES = (
    "Have you seen what is going on out there today?",
    "The roads around here are a mess again, are you alright?",
    "I wanted to ask how you are coping with all of this.",
)
_NEWS_LINES = (
    "Heads up, there is trouble on the roads near here today.",
    "Just so you know, part of the neighbourhood is blocked off right now.",
)
_RATIONALES = {
    Action.TALK_TO: "I want to check in with someone nearby about what is happening.",
    Action.SHARE_NEWS: "People around me should know about this before they head out.",
    Action.MOVE_TO: "The usual way is too slow today, so I will go somewhere else instead.",
    Action.AVOID: "That area is causing trouble today, so I will stay away from it for now.",
    Action.DO_NOTHING: "There is nothing useful I can do about this right now, so I wait.",
}


def _stream(request: CallRequest, seed: int) -> random.Random:
    name = f"scripted:{request.tick}:{request.agent_id}:{request.call_kind.value}"
    return stream(seed, f"{name}:{request.attempt}")


def _upset(request: CallRequest, rng: random.Random) -> float:
    if request.rule_level is not None:
        return request.rule_level
    return rng.random() * SEEDED_UPSET_MAX


def _decision(
    action: Action, target: str | None, utterance: str | None, upset: float
) -> dict[str, Any]:
    return {
        "action": action.value,
        "target": target,
        "utterance": utterance,
        "upset": upset,
        "rationale": _RATIONALES[action],
    }


def talkative_policy(request: CallRequest, seed: int) -> dict[str, Any]:
    """The most social choice the listed targets allow: talk_to a listed agent, else
    share_news, else move_to (on delay, onset and change triggers), else avoid, else
    do_nothing. Upset is the rule level when given, else a seeded value in [0, 0.3).
    Reflections are the rule provider's template."""
    if request.call_kind == CallKind.REFLECT:
        return rule_reflection(request.tick)
    rng = _stream(request, seed)
    upset = _upset(request, rng)
    targets = request.targets
    kind = request.trigger.kind if request.trigger is not None else None
    if targets.talk_to:
        who = agent_ref(rng.choice(targets.talk_to))
        return _decision(Action.TALK_TO, who, rng.choice(_TALK_LINES), upset)
    if targets.share_news:
        who = agent_ref(rng.choice(targets.share_news))
        return _decision(Action.SHARE_NEWS, who, rng.choice(_NEWS_LINES), upset)
    if targets.move_to and kind in MOVE_TRIGGERS:
        where = place_ref(rng.choice(targets.move_to))
        return _decision(Action.MOVE_TO, where, None, upset)
    if targets.avoid:
        where = place_ref(rng.choice(targets.avoid))
        return _decision(Action.AVOID, where, None, upset)
    return _decision(Action.DO_NOTHING, None, None, upset)


def quiet_policy(request: CallRequest, seed: int) -> dict[str, Any]:
    """do_nothing with upset equal to the rule level (0.0 when there is none). Reflections
    are the rule provider's template. `seed` is unused; it keeps the policies' signature."""
    if request.call_kind == CallKind.REFLECT:
        return rule_reflection(request.tick)
    level = request.rule_level if request.rule_level is not None else 0.0
    return _decision(Action.DO_NOTHING, None, None, level)


class ScriptedProvider:
    """Answers from an injected fault, a script, or the talkative policy. `name`
    "scripted", `model` ""."""

    name = "scripted"
    model = ""

    def __init__(
        self,
        script: Script | None = None,
        *,
        seed: int = 0,
        inject: Inject | None = None,
    ) -> None:
        self.script = script
        self.seed = seed
        self.inject = inject

    def reply_text(self, request: CallRequest) -> str:
        if self.inject is not None:
            injected = self.inject(request)
            if injected is not None:
                return injected
        if self.script is not None:
            answer = self.script(request)
        else:
            answer = talkative_policy(request, self.seed)
        return answer if isinstance(answer, str) else json.dumps(answer)

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        return [offline_reply(r, self.reply_text(r), self.name) for r in requests]

    def close(self) -> None:
        return None
