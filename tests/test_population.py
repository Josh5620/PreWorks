import hashlib
import json

import pytest

from sandbox.domain.population import (
    MATCH_GATE,
    PopulationMatchError,
    max_deviation,
    sample_population,
)
from sandbox.domain.survey import Respondent
from sandbox.tables import load_respondents

RESPONDENTS = load_respondents()
REFERENCE = [r.code for r in RESPONDENTS]
SEED_1_FINGERPRINT = "4aaa089337407aa00af4bd69a7b690996e6166b10b11e0ff5724f1ddb41805a2"


def fingerprint(population):
    rows = [[a.agent_id, a.respondent_id, a.code] for a in population]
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


def test_agents_copy_respondents():
    """40 agents for seed 2; expected: every agent's trait code is exactly its respondent's
    code, and no respondent is copied twice while there are more respondents than agents."""
    by_id = {r.respondent_id: r for r in RESPONDENTS}
    population = sample_population(RESPONDENTS, 40, seed=2)
    for agent in population:
        assert agent.code == by_id[agent.respondent_id].code
    assert len({a.respondent_id for a in population}) == 40


def test_agents_come_from_one_pool_whatever_the_survey_area():
    """A pool whose respondents all come from one survey area (ZONE digit 2), asked for more
    agents than it holds; expected: the population is filled from that pool alone, every
    respondent used twice, with no error about the other areas."""
    pool = [r for r in RESPONDENTS if r.zone == 2]
    population = sample_population(pool, 2 * len(pool), seed=4, gate=None)
    counts = {}
    for agent in population:
        counts[agent.respondent_id] = counts.get(agent.respondent_id, 0) + 1
    assert set(counts) == {r.respondent_id for r in pool}
    assert set(counts.values()) == {2}


def test_more_agents_than_respondents_uses_every_respondent_evenly():
    """90 agents over the 45 respondents; expected: each respondent is used exactly twice,
    once per full round."""
    population = sample_population(RESPONDENTS, 90, seed=5)
    counts = {}
    for agent in population:
        counts[agent.respondent_id] = counts.get(agent.respondent_id, 0) + 1
    assert set(counts.values()) == {2}


def test_partly_filled_round_uses_each_respondent_two_or_three_times():
    """93 agents over the 45 respondents; expected: each respondent is used twice and three
    of them a third time, 93 in all."""
    population = sample_population(RESPONDENTS, 93, seed=6)
    counts = {}
    for agent in population:
        counts[agent.respondent_id] = counts.get(agent.respondent_id, 0) + 1
    assert sorted(counts.values()).count(3) == 3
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


@pytest.mark.parametrize("n, respondents", [(0, 45), (-1, 45), (40, 0)])
def test_bad_requests_raise(n, respondents):
    """Zero or negative agents, or no respondents to copy (the first `respondents` of the
    table); expected: ValueError."""
    with pytest.raises(ValueError):
        sample_population(RESPONDENTS[:respondents], n, seed=0, gate=None)


def test_a_single_respondent_fills_any_population():
    """One respondent, three agents, gate off; expected: three copies of that respondent."""
    only_one = [Respondent("R01", "110211232404", 2)]
    population = sample_population(only_one, 3, seed=0, gate=None)
    assert [(a.respondent_id, a.code) for a in population] == [("R01", "110211232404")] * 3


def test_max_deviation_ignores_zone_digit():
    """Two sets that differ only in ZONE have zero deviation."""
    assert max_deviation(["110011232404"], ["110211232404"]) == 0
