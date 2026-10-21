import pytest

from sandbox.domain.actions import ACTION_RULES, Action, TargetKind
from sandbox.domain.memory import IMPORTANCE, MemoryKind, MemoryRecord, Perception
from sandbox.domain.rng import derive_seed, stream


def test_five_actions():
    """The action set is exactly the five decided actions."""
    assert {a.value for a in Action} == {"do_nothing", "talk_to", "share_news", "move_to", "avoid"}


@pytest.mark.parametrize(
    "action, target, utterance",
    [
        (Action.DO_NOTHING, TargetKind.NONE, False),
        (Action.TALK_TO, TargetKind.AGENT, True),
        (Action.SHARE_NEWS, TargetKind.AGENT, True),
        (Action.MOVE_TO, TargetKind.PLACE, False),
        (Action.AVOID, TargetKind.PLACE, False),
    ],
)
@pytest.mark.expected("target", "utterance")
def test_action_rules(action, target, utterance):
    """Each action has its decided target kind and utterance rule."""
    assert ACTION_RULES[action].target == target
    assert ACTION_RULES[action].needs_utterance is utterance


def test_every_memory_kind_has_an_importance_in_range():
    """Every memory kind has a fixed importance between 0 and 1."""
    assert set(IMPORTANCE) == set(MemoryKind)
    assert all(0 <= v <= 1 for v in IMPORTANCE.values())


def test_reflection_ranks_above_routine_observation():
    """Reflections and events are more important than routine observations."""
    assert IMPORTANCE[MemoryKind.REFLECTION] > IMPORTANCE[MemoryKind.OBSERVATION]
    assert IMPORTANCE[MemoryKind.EVENT] > IMPORTANCE[MemoryKind.OBSERVATION]


def test_record_from_perception_takes_kind_importance():
    """A stored memory copies the perception and takes its kind's fixed importance."""
    perception = Perception(3, 12, MemoryKind.EVENT, "A roadblock went up", disruption_id=1)
    record = MemoryRecord.from_perception(7, perception)
    assert (record.memory_id, record.agent_id, record.tick) == (7, 3, 12)
    assert record.importance == IMPORTANCE[MemoryKind.EVENT]
    assert record.disruption_id == 1


def test_named_streams_are_repeatable_and_independent():
    """A stream repeats for the same seed and name, and differs across names and seeds."""
    assert stream(1, "map").random() == stream(1, "map").random()
    assert derive_seed(1, "map") != derive_seed(1, "population")
    assert derive_seed(1, "map") != derive_seed(2, "map")
