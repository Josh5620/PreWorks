"""Build a population from copies of real survey respondents.

Agents copy respondents from one pool: the town has no zones (removed 2026-11-04). The run
seed picks which respondents are copied; there is no check on how closely the picked set
matches the survey. The ZONE digit stays in each code as the respondent's survey area, but
nothing in the simulation uses it.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sandbox.domain.rng import stream
from sandbox.domain.survey import Respondent


@dataclass(frozen=True)
class AgentSpec:
    agent_id: int
    respondent_id: str
    code: str


def sample_population(respondents: Sequence[Respondent], n: int, seed: int) -> list[AgentSpec]:
    """n agents copied from respondents, picked by the seed.

    When there are more agents than respondents, every respondent is used once per full round
    and the remainder is drawn without replacement. The picked set is then shuffled.
    """
    if n < 1:
        raise ValueError("a population needs at least one agent")
    if not respondents:
        raise ValueError("a population needs at least one respondent to copy")

    rng = stream(seed, "population")
    full, rest = divmod(n, len(respondents))
    order = list(respondents) * full + rng.sample(list(respondents), rest)
    rng.shuffle(order)
    return [
        AgentSpec(agent_id=i, respondent_id=r.respondent_id, code=r.code)
        for i, r in enumerate(order)
    ]
