import hashlib
import json

import pytest

from sandbox.domain.population import (
    MATCH_GATE,
    PopulationMatchError,
    max_deviation,
    sample_population,
    zone_sizes,
)
from sandbox.domain.survey import Respondent
from sandbox.tables import load_respondents

RESPONDENTS = load_respondents()
REFERENCE = [r.code for r in RESPONDENTS]
SEED_1_FINGERPRINT = "710e4eea860bc5a675b9acbe4afcff2961feb1ebe3101d338194baee1cd1bfbc"


def fingerprint(population):
    rows = [[a.agent_id, a.respondent_id, a.code, a.zone] for a in population]
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def test_seeded_population_matches_committed_fingerprint():
    """Seed 1 with 40 agents gives exactly the committed population."""
    assert fingerprint(sample_population(RESPONDENTS, 40, seed=1)) == SEED_1_FINGERPRINT


def test_same_seed_same_population_and_different_seed_differs():
    """The same seed repeats the population; another seed gives a different one."""
    a = sample_population(RESPONDENTS, 40, seed=7)
    assert a == sample_population(RESPONDENTS, 40, seed=7)
    assert a != sample_population(RESPONDENTS, 40, seed=8)


@pytest.mark.parametrize("seed", range(20))
def test_forty_agents_within_gate_of_survey(seed):
    """A 40-agent population is within 6 points of the survey on every trait level."""
    population = sample_population(RESPONDENTS, 40, seed=seed)
    assert max_deviation([a.code for a in population], REFERENCE) <= MATCH_GATE


@pytest.mark.parametrize("n", [40, 80, 120])
def test_larger_populations_within_gate(n):
    """Populations above 40 also stay within the 6-point gate."""
    population = sample_population(RESPONDENTS, n, seed=3)
    assert max_deviation([a.code for a in population], REFERENCE) <= MATCH_GATE


@pytest.mark.parametrize(
    "n, sizes", [(40, (10, 11, 19)), (45, (11, 13, 21)), (10, (2, 3, 5)), (120, (29, 35, 56))]
)
@pytest.mark.expected("sizes")
def test_zone_sizes_follow_survey_shares(n, sizes):
    """Agents split across zones in proportion 11:13:21, by largest remainder."""
    assert zone_sizes(RESPONDENTS, n) == sizes


def test_agents_copy_respondents_from_their_own_zone():
    """Every agent is an exact copy of a respondent in its own zone."""
    by_id = {r.respondent_id: r for r in RESPONDENTS}
    for agent in sample_population(RESPONDENTS, 40, seed=2):
        source = by_id[agent.respondent_id]
        assert (agent.code, agent.zone) == (source.code, source.zone)


def test_zone_counts_match_requested_sizes():
    """Each zone gets exactly the number of agents asked for."""
    population = sample_population(RESPONDENTS, 30, seed=4, sizes=(10, 10, 10), gate=None)
    assert [sum(a.zone == z for a in population) for z in range(3)] == [10, 10, 10]


def test_oversized_zone_uses_every_respondent_evenly():
    """With more agents than respondents, each respondent is used once per full round."""
    population = sample_population(RESPONDENTS, 90, seed=5, sizes=(22, 26, 42))
    counts = {}
    for agent in population:
        counts[agent.respondent_id] = counts.get(agent.respondent_id, 0) + 1
    assert set(counts.values()) == {2}


def test_partly_filled_round_uses_each_respondent_two_or_three_times():
    """With 93 agents over 45 respondents, each is used twice and some a third time."""
    population = sample_population(RESPONDENTS, 93, seed=6, sizes=(23, 27, 43))
    counts = {}
    for agent in population:
        counts[agent.respondent_id] = counts.get(agent.respondent_id, 0) + 1
    assert set(counts.values()) == {2, 3}
    assert sum(counts.values()) == 93


@pytest.mark.parametrize("n", [10, 20])
def test_small_populations_fail_the_gate_loudly(n):
    """A population too small to match the survey raises PopulationMatchError unless the
    gate is turned off."""
    with pytest.raises(PopulationMatchError):
        sample_population(RESPONDENTS, n, seed=0)
    assert len(sample_population(RESPONDENTS, n, seed=0, gate=None)) == n


def test_agent_ids_run_from_zero():
    """Agent ids are 0 to n - 1."""
    population = sample_population(RESPONDENTS, 40, seed=0)
    assert [a.agent_id for a in population] == list(range(40))


@pytest.mark.parametrize(
    "n, sizes", [(0, None), (40, (10, 10, 10)), (40, (10, 30)), (40, (-1, 21, 20))]
)
def test_bad_requests_raise(n, sizes):
    """Zero agents, or zone sizes that do not split n over three zones, raise ValueError."""
    with pytest.raises(ValueError):
        sample_population(RESPONDENTS, n, seed=0, sizes=sizes)


def test_zone_without_respondents_raises():
    """Asking for agents in a zone that has no respondents raises ValueError."""
    only_zone_two = [Respondent("R01", "110211232404", 2)]
    with pytest.raises(ValueError):
        sample_population(only_zone_two, 3, seed=0, sizes=(1, 1, 1))


def test_max_deviation_ignores_zone_digit():
    """Two sets that differ only in ZONE have zero deviation."""
    assert max_deviation(["110011232404"], ["110211232404"]) == 0
