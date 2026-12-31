"""Hosted free-tier provider and model catalog. Filename: catalog.py.

Every provider below exposes an OpenAI-compatible HTTP API, so one adapter
(see client.py) serves all of them. Catalog entries marked ``free_tier``
are believed to be on that provider's free tier; vendors change free tiers
without notice, so re-verify with live discovery (``evolve models list
--live``) before relying on an entry. OpenRouter additionally reports
per-model pricing, which the policy trusts over this catalog.
"""

from dataclasses import dataclass

from evolve.providers.types import ModelSpec


@dataclass(frozen=True)
class ProviderSpec:
    """Connection details for one hosted free-tier provider."""

    provider_id: str
    display_name: str
    base_url: str


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec("groq", "Groq", "https://api.groq.com/openai/v1"),
    ProviderSpec("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
    ProviderSpec(
        "gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"
    ),
    ProviderSpec("cerebras", "Cerebras", "https://api.cerebras.ai/v1"),
    ProviderSpec("nvidia", "NVIDIA NIM", "https://integrate.api.nvidia.com/v1"),
    ProviderSpec("huggingface", "Hugging Face", "https://router.huggingface.co/v1"),
    ProviderSpec("zai", "Z.AI (GLM)", "https://api.z.ai/api/paas/v4"),
    ProviderSpec("llm7", "LLM7", "https://api.llm7.io/v1"),
    ProviderSpec("agnes", "Agnes AI", "https://apihub.agnes-ai.com/v1"),
    # DeepSeek is credentialled but paid: its models stay blocked by the
    # zero-cost policy unless EVOLVE_MODEL_ALLOW_PAID_MODELS=true.
    ProviderSpec("deepseek", "DeepSeek", "https://api.deepseek.com/v1"),
    ProviderSpec("opencode", "OpenCode Zen", "https://opencode.ai/zen/v1"),
)

PROVIDER_BY_ID: dict[str, ProviderSpec] = {spec.provider_id: spec for spec in PROVIDERS}

# Curated free-tier models, in default routing preference order. Keep this
# list short and current: an entry here is admitted without a pricing
# check, so a stale entry could spend money if a vendor moved it behind a
# paywall. Ids are provider API names, not display names. Groq/NVIDIA/Z.AI/
# LLM7/OpenCode entries were verified against live `/models` discovery on
# 2026-12-30 with the operator's keys; re-verify before trusting them.
CATALOG: tuple[ModelSpec, ...] = (
    ModelSpec("groq", "openai/gpt-oss-120b", free_tier=True, context_window_tokens=131_072),
    ModelSpec("groq", "openai/gpt-oss-20b", free_tier=True, context_window_tokens=131_072),
    ModelSpec("groq", "qwen/qwen3.8-27b", free_tier=True, context_window_tokens=131_072),
    ModelSpec("cerebras", "llama-3.3-70b", free_tier=True, context_window_tokens=131_072),
    ModelSpec("cerebras", "llama3.1-8b", free_tier=True, context_window_tokens=131_072),
    ModelSpec("gemini", "gemini-2.5-flash", free_tier=True, context_window_tokens=1_048_576),
    ModelSpec("gemini", "gemini-2.5-flash-lite", free_tier=True, context_window_tokens=1_048_576),
    ModelSpec("gemini", "gemini-2.0-flash", free_tier=True, context_window_tokens=1_048_576),
    # Live-verified $0-pricing entries (2026-12-30 discovery); the older
    # llama-3.3/gemini-2.0 :free ids now 404 on chat completions.
    ModelSpec("openrouter", "openrouter/free", free_tier=True, context_window_tokens=131_072),
    ModelSpec(
        "openrouter",
        "google/gemma-4-31b-it:free",
        free_tier=True,
        context_window_tokens=131_072,
    ),
    # Only this NVIDIA model was chat-verified live (2026-12-30): other
    # /models-listed ids (gemma-3-*, starcoder2) 404 on chat completions
    # and kimi-k3.1-pro/minimax-m3.1-flash timed out at 55s.
    ModelSpec(
        "nvidia",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        free_tier=True,
        context_window_tokens=131_072,
    ),
    ModelSpec(
        "huggingface",
        "meta-llama/Llama-3.3-70B-Instruct",
        free_tier=True,
        context_window_tokens=131_072,
    ),
    ModelSpec("zai", "glm-5.3-flash", free_tier=True, context_window_tokens=131_072),
    ModelSpec("zai", "glm-4.5-air", free_tier=True, context_window_tokens=131_072),
    ModelSpec("llm7", "Qwen3.8-Flash", free_tier=True, context_window_tokens=131_072),
    ModelSpec("llm7", "XiaomiMiMo/MiMo-V2.6-Flash", free_tier=True, context_window_tokens=131_072),
    ModelSpec("agnes", "agnes-2.5-flash", free_tier=True, context_window_tokens=131_072),
    ModelSpec("agnes", "agnes-2.0-flash", free_tier=True, context_window_tokens=131_072),
    ModelSpec("opencode", "mimo-v2.6-flash-free", free_tier=True, context_window_tokens=131_072),
    ModelSpec(
        "opencode", "deepseek-v4.1-flash-free", free_tier=True, context_window_tokens=131_072
    ),
    ModelSpec("opencode", "jev-1.13", free_tier=True, context_window_tokens=131_072),
    ModelSpec("opencode", "big-pickle", free_tier=True, context_window_tokens=131_072),
    ModelSpec("deepseek", "deepseek-flash", free_tier=False, context_window_tokens=131_072),
    ModelSpec("deepseek", "deepseek-v4-pro", free_tier=False, context_window_tokens=131_072),
)

CATALOG_BY_REF: dict[str, ModelSpec] = {spec.ref: spec for spec in CATALOG}


def catalog_for_provider(provider_id: str) -> tuple[ModelSpec, ...]:
    """Return catalog models for one provider, in preference order."""
    return tuple(spec for spec in CATALOG if spec.provider_id == provider_id)
