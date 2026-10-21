"""The five actions an agent can choose, and what each one needs (decision D8)."""

from dataclasses import dataclass
from enum import StrEnum


class Action(StrEnum):
    DO_NOTHING = "do_nothing"
    TALK_TO = "talk_to"
    SHARE_NEWS = "share_news"
    MOVE_TO = "move_to"
    AVOID = "avoid"


class TargetKind(StrEnum):
    NONE = "none"
    AGENT = "agent"
    PLACE = "place"


@dataclass(frozen=True)
class ActionRule:
    target: TargetKind
    needs_utterance: bool


ACTION_RULES: dict[Action, ActionRule] = {
    Action.DO_NOTHING: ActionRule(TargetKind.NONE, needs_utterance=False),
    Action.TALK_TO: ActionRule(TargetKind.AGENT, needs_utterance=True),
    Action.SHARE_NEWS: ActionRule(TargetKind.AGENT, needs_utterance=True),
    Action.MOVE_TO: ActionRule(TargetKind.PLACE, needs_utterance=False),
    Action.AVOID: ActionRule(TargetKind.PLACE, needs_utterance=False),
}
