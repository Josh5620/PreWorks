"""What each live model accepts: the request features the client may ask for (Stage 3 plan
section 4 "Client"; risk 3).

A model on OpenRouter may reject strict structured output, token probabilities, a seed, a
temperature or the reasoning switch, or answer them silently wrong. The client asks only for
what a model's flags allow, so a known gap never costs a failed call. An unknown model gets
the defaults (everything on, no provider pinning): a rejected structured-output request
then falls back to `json_object` once (see `openrouter.py`), and any other rejected
parameter ends the run with a typed `provider_config` error, so a wrong flag is loud.

Flags are written by the probe (build order step 10) and are provisional until it runs.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelCapabilities:
    """What to ask a model for.

    `strict_schema`: send `response_format: json_schema` with `strict: true` (otherwise
    `json_object`). `logprobs`: ask for the top 5 token probabilities. `reasoning_off`: send
    `reasoning: {effort: "none"}` (thinking off). `temperature`: send temperature and top_p.
    `seed`: send the request's seed. `provider_order`: pin these OpenRouter providers, in
    order, with fallbacks to other providers off unless `allow_fallbacks`.
    """

    strict_schema: bool = True
    logprobs: bool = True
    reasoning_off: bool = True
    temperature: bool = True
    seed: bool = True
    provider_order: tuple[str, ...] = ()
    allow_fallbacks: bool = False


DEFAULT_CAPABILITIES = ModelCapabilities()

# The D1 working default (2026-10-13): pinned to the two providers the v8 runs used
# (FYPTesting/tools/run_pinned.py), fallbacks off so every reply comes from a known host.
DEEPSEEK_V41_FLASH = "deepseek/deepseek-v4.1-flash"

# Probe of 2026-10-29 (docs/stage3-probe.json): strict json_schema, reasoning off and the
# seed are all accepted on DeepInfra (9 of 9 replies valid). Neither DeepInfra nor CoreWeave
# returns token probabilities for this model, with strict schema or json_object, so they are
# not asked for and `action_top5_json` stays NULL (the user's logprob requirement cannot be
# met on this model and route; recorded in the vault).
CAPABILITIES: dict[str, ModelCapabilities] = {
    DEEPSEEK_V41_FLASH: ModelCapabilities(
        logprobs=False, provider_order=("DeepInfra", "CoreWeave")
    ),
}

# Entries whose flags the probe has not confirmed yet. Remove a model from here once the
# probe has written its flags.
PROVISIONAL: frozenset[str] = frozenset()


def capabilities_for(model: str) -> ModelCapabilities:
    """The flags for `model`; the defaults, with no provider pinning, for an unknown one."""
    return CAPABILITIES.get(model, DEFAULT_CAPABILITIES)
