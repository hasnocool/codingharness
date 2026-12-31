"""Model-gateway error taxonomy. Filename: errors.py."""


class ProviderError(Exception):
    """Base class for model-gateway failures. Messages never contain secrets."""


class PaidModelBlockedError(ProviderError):
    """The zero-cost policy rejected a paid or unverified model."""

    def __init__(self, model_ref: str, reason: str) -> None:
        super().__init__(f"model {model_ref!r} blocked by zero-cost policy: {reason}")
        self.model_ref = model_ref
        self.reason = reason


class ModelNotConfiguredError(ProviderError):
    """No configured provider can serve the requested model."""


class ConfigurationError(ProviderError):
    """No provider API keys are configured at all."""


class RateLimitedError(ProviderError):
    """The provider returned HTTP 429 (quota/rate limit)."""


class ProviderUnavailableError(ProviderError):
    """The provider returned HTTP 5xx or could not be reached."""


class ProviderTimeoutError(ProviderError):
    """The provider request exceeded its deadline."""


class ProviderAuthError(ProviderError):
    """The provider rejected the configured credentials (HTTP 401/403)."""


class ProviderRequestError(ProviderError):
    """The provider rejected the request itself (other HTTP 4xx)."""


class AllProvidersUnavailableError(ProviderError):
    """Every candidate model failed; ``errors`` preserves each failure."""

    def __init__(self, errors: tuple[tuple[str, ProviderError], ...]) -> None:
        summary = "; ".join(f"{ref}: {error}" for ref, error in errors)
        super().__init__(f"all model candidates failed ({summary})")
        self.errors = errors
