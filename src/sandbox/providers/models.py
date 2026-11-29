"""What each live model accepts: the request features the client may ask for (Stage 3 plan
section 4 "Client"; risk 3).

A model on OpenRouter may reject strict structured output, token probabilities, a seed, a
temperature or the reasoning switch, or answer them silently wrong. The client asks only for
what a model's flags allow, so a known gap never costs a failed call. An unknown model gets
the defaults (everything on except token probabilities, which many routes reject; no
provider pinning): a rejected structured-output request then falls back to `json_object`
once (see `openrouter.py`), and any other rejected parameter ends the run with a typed
`provider_config` error, so a wrong flag is loud.

Flags are written by the probe (build order step 10) and are provisional until it runs.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelCapabilities:
    """What to ask a model for.

    `strict_schema`: send `response_format: json_schema` with `strict: true` (otherwise
    `json_object`). `reasoning_off`: send
    `reasoning: {effort: "none"}` (thinking off). `temperature`: send temperature and top_p.
    `seed`: send the request's seed. `provider_order`: pin these OpenRouter providers, in
    order, with fallbacks to other providers off unless `allow_fallbacks`.
    """

    strict_schema: bool = True
    reasoning_off: bool = True
    temperature: bool = True
    seed: bool = True
    provider_order: tuple[str, ...] = ()
    allow_fallbacks: bool = False


DEFAULT_CAPABILITIES = ModelCapabilities()

# The D1 working default (2026-10-13): pinned to the two providers the v8 runs used
# (FYPTesting/tools/run_pinned.py), fallbacks off so every reply comes from a known host.
DEEPSEEK_V41_FLASH = "deepseek/deepseek-v4.1-flash"

# Probe of 2026-10-29 (docs/research/stage3-probe.json): strict json_schema, reasoning off and the
# seed are all accepted on DeepInfra (9 of 9 replies valid). Neither DeepInfra nor CoreWeave
# returns token probabilities for this model, so the product does not ask for them
# (dropped 2026-11-23); `decisions.action_top5_json` stays NULL for stored databases.
# The other three flags come from OpenRouter's listed supported parameters (2026-11-28) and
# are provisional until the probe runs.
QWEN_FLASH = "qwen/qwen3.8-flash"
GPT_LUNA = "openai/gpt-6-luna"
GEMINI_FLASH_LITE = "google/gemini-2.5-flash-lite"
CAPABILITIES: dict[str, ModelCapabilities] = {
    DEEPSEEK_V41_FLASH: ModelCapabilities(provider_order=("DeepInfra", "CoreWeave")),
    QWEN_FLASH: ModelCapabilities(),
    GPT_LUNA: ModelCapabilities(temperature=False),
    GEMINI_FLASH_LITE: ModelCapabilities(),
}

# The models a new run may name, in the order the setup page shows them.
MODEL_LABELS = {
    DEEPSEEK_V41_FLASH: "DeepSeek V4.1 Flash",
    QWEN_FLASH: "Qwen3.8 Flash",
    GPT_LUNA: "GPT-6 Luna",
    GEMINI_FLASH_LITE: "Gemini 2.5 Flash Lite",
}
MODEL_CHOICES = tuple(MODEL_LABELS)


def capabilities_for(model: str) -> ModelCapabilities:
    """The flags for `model`; the defaults, with no provider pinning, for an unknown one."""
    return CAPABILITIES.get(model, DEFAULT_CAPABILITIES)
