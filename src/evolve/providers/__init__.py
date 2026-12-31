"""Hosted free-tier model gateway: policy, catalog, client, router."""

from evolve.providers.catalog import CATALOG, PROVIDERS, ProviderSpec, catalog_for_provider
from evolve.providers.client import OpenAICompatibleClient
from evolve.providers.errors import (
    AllProvidersUnavailableError,
    ConfigurationError,
    ModelNotConfiguredError,
    PaidModelBlockedError,
    ProviderAuthError,
    ProviderError,
    ProviderRequestError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
)
from evolve.providers.policy import PolicyDecision, ZeroCostPolicy
from evolve.providers.router import FreeModelRouter, build_router
from evolve.providers.types import (
    ChatRequest,
    ChatResponse,
    Message,
    ModelPricing,
    ModelSpec,
    Usage,
    parse_model_ref,
)

__all__ = [
    "CATALOG",
    "PROVIDERS",
    "AllProvidersUnavailableError",
    "ChatRequest",
    "ChatResponse",
    "ConfigurationError",
    "FreeModelRouter",
    "Message",
    "ModelNotConfiguredError",
    "ModelPricing",
    "ModelSpec",
    "OpenAICompatibleClient",
    "PaidModelBlockedError",
    "PolicyDecision",
    "ProviderAuthError",
    "ProviderError",
    "ProviderRequestError",
    "ProviderSpec",
    "ProviderTimeoutError",
    "ProviderUnavailableError",
    "RateLimitedError",
    "Usage",
    "ZeroCostPolicy",
    "build_router",
    "catalog_for_provider",
    "parse_model_ref",
]
