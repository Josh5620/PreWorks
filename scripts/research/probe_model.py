"""The live probe: about ten real calls to settle what the client cannot know offline.

PAID. Needs OPENROUTER_API_KEY and refuses to run without --yes. Costs well under $0.01.

What it checks for the model (default: the D1 working default):
- strict json_schema is accepted, or the client fell back to json_object (and why);
- token probabilities come back under it, and the action's top 5 can be read;
- which provider served, the latency, tokens and cost of each call;
- each reply passes the D13 checks;
- a deliberately wrong key ends with a typed AuthError (a 401 costs nothing).

The prompts are real: a 40-agent `stage3-dev` world on town2 (seed 101, synthetic respondents) is
run offline with the rule-based provider up to its first onset tick, and the requests the
decision loop builds there (plus one reflection) are sent to the model. Writes
docs/research/stage3-probe.json; the capability flags in src/sandbox/providers/models.py are then
set from it by hand.

    .venv/Scripts/python.exe scripts/probe_model.py --yes [--model deepseek/deepseek-v4.1-flash]
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path

from sandbox.core.mind import MindState
from sandbox.core.state import WorldConfig, initial_state
from sandbox.domain.citymap import town2_map
from sandbox.domain.decision import CallKind, CallRequest, RawReply
from sandbox.domain.population import sample_population
from sandbox.domain.routine import assign_destinations
from sandbox.providers.errors import AuthError, ProviderError
from sandbox.providers.models import capabilities_for
from sandbox.providers.openrouter import ClientConfig, OpenRouterProvider
from sandbox.providers.rulebased import RuleBasedProvider
from sandbox.providers.schema import check_reply
from sandbox.runner.decide import DecisionLoop
from sandbox.runner.run import DEFAULT_MODEL
from sandbox.runner.scenarios import scenario
from sandbox.settings import get_settings
from sandbox.tables import SYNTHETIC_PATH, load_respondents

ROOT = Path(__file__).resolve().parents[2]
SEED = 101
DECISIONS = 8


class Capture:
    """Answers with the rule-based provider and keeps every request it is sent."""

    name, model = "rule", ""

    def __init__(self) -> None:
        self.inner = RuleBasedProvider()
        self.requests: list[CallRequest] = []

    def decide_batch(self, requests: Sequence[CallRequest]) -> list[RawReply]:
        self.requests.extend(requests)
        return self.inner.decide_batch(requests)

    def close(self) -> None:
        pass


def real_requests() -> list[CallRequest]:
    """Decision requests from the first tick with onsets, and one reflection request."""
    ticks, disruptions = scenario("stage3-dev")
    city = town2_map()
    specs = tuple(sample_population(load_respondents(SYNTHETIC_PATH), 40, SEED))
    cfg = WorldConfig(
        city,
        specs,
        tuple(assign_destinations(city, specs, SEED)),
        disruptions,
        seed=SEED,
        n_ticks=ticks,
        decision_mode="pipeline",
    )
    capture = Capture()
    loop = DecisionLoop(capture, MindState.empty(s.agent_id for s in specs))
    state = initial_state(cfg)
    decisions: list[CallRequest] = []
    reflection: CallRequest | None = None
    while state.tick < cfg.n_ticks and (len(decisions) < DECISIONS or reflection is None):
        before = len(capture.requests)
        state, _, _ = loop.tick(cfg, state)
        for r in capture.requests[before:]:
            if r.call_kind == CallKind.DECIDE and len(decisions) < DECISIONS:
                decisions.append(r)
            elif r.call_kind == CallKind.REFLECT and reflection is None:
                reflection = r
    requests = list(decisions) + ([reflection] if reflection else [])
    # The probe's calls are keyed apart from any run (tick numbers stay; attempt 1).
    return [replace(r, rule_level=None, raw_increase=None) for r in requests]


def describe(request: CallRequest, reply: RawReply) -> dict:
    validation = check_reply(request, reply.text)
    return {
        "call_kind": request.call_kind.value,
        "trigger": request.trigger.kind.value if request.trigger else None,
        "output_mode": reply.output_mode,
        "provider_served": reply.provider_served,
        "model": reply.model,
        "latency_ms": reply.latency_ms,
        "tokens_in": reply.tokens_in,
        "tokens_out": reply.tokens_out,
        "cost": reply.cost,
        "action_top5": reply.action_top5,
        "error": reply.error.value if reply.error else None,
        "valid": validation.ok,
        "failure": validation.failure.value if validation.failure else None,
        "warnings": list(validation.warnings),
        "reply": reply.text,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="make the paid calls")
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)
    settings = get_settings()
    model = args.model or settings.sim_model or DEFAULT_MODEL
    requests = real_requests()
    print(f"model {model}: {len(requests)} calls built from real prompts, plus one wrong-key call")
    if not args.yes:
        print("dry run: nothing sent. Re-run with --yes to make the paid calls.")
        return 0
    key = settings.openrouter_api_key
    if key is None or not key.get_secret_value():
        print("error: OPENROUTER_API_KEY is not set", file=sys.stderr)
        return 1

    caps = capabilities_for(model)
    with OpenRouterProvider(
        key.get_secret_value(),
        model,
        capabilities=caps,
        config=ClientConfig.from_settings(settings),
    ) as provider:
        replies = provider.decide_batch(requests)
        calls = [describe(q, r) for q, r in zip(requests, replies, strict=True)]
        fell_back = provider.fell_back

    wrong_key: dict = {"typed_auth_error": False, "error": None}
    try:
        with OpenRouterProvider("sk-or-v1-probe-wrong-key", model, capabilities=caps) as bad:
            bad.decide_batch(requests[:1])
    except AuthError as e:
        wrong_key = {"typed_auth_error": True, "message": str(e)[:200]}
    except ProviderError as e:
        wrong_key = {"typed_auth_error": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}

    decides = [c for c in calls if c["call_kind"] == "decide"]
    result = {
        "model": model,
        "capabilities_sent": asdict(caps),
        "strict_schema_accepted": not fell_back,
        "logprobs_returned": sum(c["action_top5"] is not None for c in decides),
        "valid": sum(c["valid"] for c in calls),
        "calls": len(calls),
        "providers_served": sorted({c["provider_served"] for c in calls if c["provider_served"]}),
        "latency_ms": sorted(c["latency_ms"] for c in calls if c["latency_ms"] is not None),
        "cost_total": sum(c["cost"] or 0.0 for c in calls),
        "cost_missing": sum(c["cost"] is None for c in calls),
        "wrong_key": wrong_key,
        "details": calls,
    }
    out = ROOT / "docs" / "research" / "stage3-probe.json"
    out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    summary = {k: v for k, v in result.items() if k != "details"}
    print(json.dumps(summary, indent=2, default=str))
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
