import json

import pytest

from sandbox.core.state import AgentState, WorldConfig, WorldState, initial_state
from sandbox.domain.citymap import generate_map
from sandbox.domain.population import AgentSpec
from sandbox.domain.routine import assign_destinations

AWKWARD = (1 / 3, 0.1 + 0.2, 2.0**-40, 0.9999999999999999, 0.0)


def state(burdens=AWKWARD, tick=5):
    return WorldState(
        tick,
        tuple(
            AgentState(i, 10 + i, b, charged=b / 7, leader=None if i % 2 else 3)
            for i, b in enumerate(burdens)
        ),
    )


def test_canonical_round_trip_is_exact():
    """State -> canonical JSON text -> state gives back the same floats bit for bit."""
    original = state()
    text = original.to_json()
    restored = WorldState.from_json(text)
    assert restored == original
    assert [a.burden.hex() for a in restored.agents] == [a.burden.hex() for a in original.agents]
    assert WorldState.from_canonical(json.loads(json.dumps(original.to_canonical()))) == original


def test_canonical_form_is_sorted_and_has_an_empty_rng():
    """Agents are listed in id order whatever the input order, and `rng` is empty."""
    shuffled = WorldState(1, tuple(reversed(state().agents)))
    data = shuffled.to_canonical()
    assert [a["agent_id"] for a in data["agents"]] == sorted(a["agent_id"] for a in data["agents"])
    assert data["rng"] == {}
    assert shuffled.fingerprint() == WorldState(1, state().agents).fingerprint()


def test_wrong_version_is_rejected():
    """A checkpoint from another state version is refused."""
    data = state().to_canonical()
    data["version"] = 99
    with pytest.raises(ValueError, match="version"):
        WorldState.from_canonical(data)


def test_fingerprint_is_stable():
    """The same state always has the same fingerprint, also after a round trip."""
    s = state()
    assert s.fingerprint() == state().fingerprint()
    assert WorldState.from_json(s.to_json()).fingerprint() == s.fingerprint()
    assert len(s.fingerprint()) == 64


@pytest.mark.expected("changes")
@pytest.mark.parametrize(
    ("delta", "changes"),
    [
        pytest.param(1e-9, True, id="9th-decimal"),
        pytest.param(1e-12, False, id="12th-decimal"),
    ],
)
def test_fingerprint_rounds_burden_to_9_decimals(delta, changes):
    """A change in the 9th decimal of one burden changes the fingerprint; one in the 12th
    does not, though the full-precision checkpoint differs."""
    base = state((0.123456789, 0.5))
    moved = state((0.123456789 + delta, 0.5))
    assert (base.fingerprint() != moved.fingerprint()) is changes
    assert base.to_json() != moved.to_json()


def test_initial_state_and_config_checks():
    """Everyone starts at home with no burden; misaligned configurations are refused."""
    city = generate_map(1)
    specs = (AgentSpec(0, "S01", "000000022222", 0), AgentSpec(1, "S02", "000000022222", 2))
    dests = tuple(assign_destinations(city, specs, 1))
    cfg = WorldConfig(city, specs, dests, seed=1, n_ticks=4)
    s = initial_state(cfg)
    assert s.tick == 0
    assert [(a.place_id, a.burden, a.charged, a.leader) for a in s.agents] == [
        (d.home, 0.0, 0.0, None) for d in dests
    ]
    with pytest.raises(ValueError):
        WorldConfig(city, specs[::-1], dests[::-1])
    with pytest.raises(ValueError):
        WorldConfig(city, specs, dests[:1])
