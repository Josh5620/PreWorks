"""The rule-based baseline as a provider (council verdict BD1; stage-3-plan §1).

Every decision is do_nothing with `upset` equal to the request's `rule_level`, the
distance rule's clamped level for the trigger's disruption (`burden.onset_increase`). Run
through the same pipeline as a model, this reproduces the Stage 2 distance rule exactly:
the equivalence proof compares the two runs' fingerprints. That needs the level to survive
JSON bit for bit, which it does: json.dumps writes the shortest repr of a float, and
json.loads reads it back as the same float.

Reflections are a fixed template naming the day. Nothing here reads a clock or draws a
random number; the reply depends only on the request.
"""

import json
from collections.abc import Sequence
from typing import Any

from sandbox.domain.decision import CallKind, CallRequest, RawReply
from sandbox.domain.routine import TICKS_PER_DAY

OFFLINE_OUTPUT_MODE = "offline"
RULE_RATIONALE = "I will keep to my usual routine and see how this affects my day."


def day_of(tick: int) -> int:
    """The day a tick falls on, counting from 1 (as the viewer shows it)."""
    return tick // TICKS_PER_DAY + 1


def rule_reflection(tick: int) -> dict[str, Any]:
    """The template reflection for a tick: 32 words that name the day."""
    return {
        "reflection": (
            f"Looking back on day {day_of(tick)}, the last two days were mostly about "
            "getting through my usual routine. I noticed what changed around the "
            "neighbourhood, and I will keep it in mind tomorrow."
        )
    }


def rule_decision(request: CallRequest) -> dict[str, Any]:
    """do_nothing, with upset equal to the request's rule level (0.0 when there is none)."""
    level = request.rule_level if request.rule_level is not None else 0.0
    return {
        "action": "do_nothing",
        "target": None,
        "utterance": None,
        "upset": level,
        "rationale": RULE_RATIONALE,
    }


def offline_reply(request: CallRequest, text: str, provider: str) -> RawReply:
    """An offline provider's reply: no latency, no cost, no tokens."""
    return RawReply(
        key=request.key,
        text=text,
        model="",
        provider_served=provider,
        output_mode=OFFLINE_OUTPUT_MODE,
        latency_ms=0,
        cost=0.0,
    )


class RuleBasedProvider:
    """Answers every call by the distance rule. `name` "rule", `model` ""."""

    name = "rule"
    model = ""

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        return [offline_reply(r, json.dumps(self.answer(r)), self.name) for r in requests]

    @staticmethod
    def answer(request: CallRequest) -> dict[str, Any]:
        if request.call_kind == CallKind.REFLECT:
            return rule_reflection(request.tick)
        return rule_decision(request)

    def close(self) -> None:
        return None
