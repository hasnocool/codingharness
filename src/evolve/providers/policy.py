"""Zero-cost model policy: only free models by default. Filename: policy.py."""

from dataclasses import dataclass

import structlog

from evolve.providers.types import ModelSpec

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class PolicyDecision:
    """Verdict for one model under the zero-cost policy."""

    allowed: bool
    verified_free: bool
    # True when the request may proceed only because the operator set the
    # explicit paid-model override; callers must log a warning.
    requires_warning: bool
    reason: str


class ZeroCostPolicy:
    """Admit only verified-free models unless explicitly overridden.

    A model is verified free when any of these hold, in order:
    - OpenRouter only: provider-reported pricing is authoritatively
      checked (exactly $0 admits; > $0 rejects), or the model id ends in
      ``:free`` (that provider's own zero-price designation).
    - It appears in the curated free-tier catalog. For free-quota
      providers (Groq etc.) ``/models`` may report list pricing even
      though the free tier serves the model at $0 within quota, so a
      curated entry wins over list pricing. This trusts the catalog:
      re-verify entries with ``evolve models list --live``.
    - Provider-reported pricing exists and is exactly $0.

    Paid models (known price > $0, non-curated) and pricing-unverified
    models are rejected before any network request. With
    ``allow_paid=True`` they are admitted with ``requires_warning=True``
    so the router logs loudly.
    """

    def __init__(
        self,
        allow_paid: bool = False,
        allowed_providers: frozenset[str] | None = None,
    ) -> None:
        self.allow_paid = allow_paid
        # None or empty means unrestricted (all providers); a non-empty
        # set is a hard allowlist: models from other providers are
        # blocked even if curated free and even under the paid override.
        self.allowed_providers = frozenset(p.strip().lower() for p in allowed_providers or ())

    def allows_provider(self, provider_id: str) -> bool:
        """Return True when ``provider_id`` passes the provider allowlist."""
        return not self.allowed_providers or provider_id in self.allowed_providers

    def check(self, model: ModelSpec) -> PolicyDecision:
        """Return the policy verdict for ``model`` without any I/O."""
        if not self.allows_provider(model.provider_id):
            return PolicyDecision(False, False, False, "provider not in allowed providers")
        if model.provider_id == "openrouter":
            if model.pricing is not None:
                if model.pricing.is_zero_cost:
                    return PolicyDecision(True, True, False, "provider-reported $0 pricing")
                return self._paid(model, "known non-zero pricing")
            if model.model_id.endswith(":free"):
                return PolicyDecision(True, True, False, "openrouter :free model")
        if model.free_tier:
            return PolicyDecision(True, True, False, "curated free-tier catalog entry")
        if model.pricing is not None:
            if model.pricing.is_zero_cost:
                return PolicyDecision(True, True, False, "provider-reported $0 pricing")
            return self._paid(model, "known non-zero pricing")
        return self._paid(model, "pricing not verified as $0")

    def _paid(self, model: ModelSpec, reason: str) -> PolicyDecision:
        if self.allow_paid:
            logger.warning(
                "paid_or_unverified_model_allowed_by_override",
                provider_id=model.provider_id,
                model_id=model.model_id,
                reason=reason,
            )
            return PolicyDecision(
                True, False, True, f"{reason}; allowed by EVOLVE_MODEL_ALLOW_PAID_MODELS"
            )
        return PolicyDecision(False, False, False, reason)
