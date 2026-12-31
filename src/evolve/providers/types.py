"""Typed model-gateway contracts. Filename: types.py."""

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Message:
    """One chat message in a provider-agnostic conversation."""

    role: str
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass(frozen=True)
class ChatRequest:
    """A chat completion request routed by the free-model router."""

    messages: tuple[Message, ...]
    # Either "provider:model_id" or a bare model_id resolved against the
    # catalog/configured providers. None means router preference order.
    model_ref: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass(frozen=True)
class ModelPricing:
    """Per-token USD pricing as reported by a provider, when available."""

    prompt_per_token: Decimal
    completion_per_token: Decimal

    @property
    def is_zero_cost(self) -> bool:
        """Return True when both token prices are exactly zero."""
        return self.prompt_per_token == 0 and self.completion_per_token == 0

    def cost_for(self, prompt_tokens: int, completion_tokens: int) -> Decimal:
        """Compute the USD cost of one completion under this pricing."""
        return self.prompt_per_token * prompt_tokens + self.completion_per_token * completion_tokens


@dataclass(frozen=True)
class ModelSpec:
    """Registry record for one model offered by one provider."""

    provider_id: str
    model_id: str
    # True only for curated entries known to sit on a provider free tier.
    # Free tiers change without notice; re-verify with discovery.
    free_tier: bool = False
    context_window_tokens: int | None = None
    pricing: ModelPricing | None = None

    @property
    def ref(self) -> str:
        """Return the canonical ``provider:model_id`` reference."""
        return f"{self.provider_id}:{self.model_id}"


def parse_model_ref(ref: str) -> tuple[str | None, str]:
    """Split ``provider:model_id`` on the first colon.

    Model ids may themselves contain colons (e.g. OpenRouter ``:free``
    suffixes), so only the first separator is significant. A ref without a
    recognized separator returns ``(None, ref)`` as a bare model id.
    """
    provider_id, separator, model_id = ref.partition(":")
    if not separator or not provider_id.strip():
        return None, ref.strip()
    return provider_id.strip(), model_id.strip()


@dataclass(frozen=True)
class Usage:
    """Token usage and cost reported for one completion."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    # Provider-reported cost when present (e.g. OpenRouter usage.cost),
    # otherwise computed from known pricing, otherwise None (unknown).
    cost_usd: Decimal | None = None


@dataclass(frozen=True)
class ChatResponse:
    """One completed chat interaction with routing provenance."""

    content: str
    provider_id: str
    model_id: str
    usage: Usage = field(default_factory=Usage)
    finish_reason: str | None = None
    latency_seconds: float = 0.0
    # True when the zero-cost policy verified this model as free (curated
    # free tier, OpenRouter ``:free`` model, or provider-reported $0 pricing).
    verified_free: bool = False
