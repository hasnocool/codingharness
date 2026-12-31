"""Free-model router with fallback and rate-limit cooldowns. Filename: router.py."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import structlog

from evolve.config import Settings
from evolve.providers.catalog import CATALOG, CATALOG_BY_REF, PROVIDER_BY_ID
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
from evolve.providers.policy import ZeroCostPolicy
from evolve.providers.types import ChatRequest, ChatResponse, ModelSpec, parse_model_ref

logger = structlog.get_logger(__name__)

_RETRYABLE = (RateLimitedError, ProviderUnavailableError, ProviderTimeoutError)


class FreeModelRouter:
    """Route chat requests across configured free-tier providers.

    Candidates are tried in preference order. Rate-limit/unavailability
    failures cool the model down and fall through to the next candidate,
    bounded by ``max_fallback_attempts`` and one overall attempt semaphore.
    The zero-cost policy is checked before any request is sent; a blocked
    model is never contacted.
    """

    def __init__(
        self,
        clients: dict[str, OpenAICompatibleClient],
        policy: ZeroCostPolicy,
        preferences: Sequence[str] = (),
        cooldown_seconds: float = 60.0,
        max_fallback_attempts: int = 3,
        max_concurrent_requests: int = 4,
        clock: Callable[[], float] = time.monotonic,
        on_trace: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        max_output_tokens: int | None = None,
    ) -> None:
        self._clients = clients
        self._policy = policy
        self._preferences = tuple(preferences)
        self._cooldown_seconds = cooldown_seconds
        self._max_fallback_attempts = max_fallback_attempts
        self._clock = clock
        self._on_trace = on_trace
        self._max_output_tokens = max_output_tokens
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)
        self._cooldown_until: dict[str, float] = {}

    def set_on_trace(self, on_trace: Callable[[dict[str, Any]], Awaitable[None]] | None) -> None:
        """Swap the trace callback (e.g. per-instance recorders in bench runs)."""
        self._on_trace = on_trace

    async def _emit(self, event: dict[str, Any]) -> None:
        """Send a trace event; tracing failures never break a model call."""
        if self._on_trace is None:
            return
        try:
            await self._on_trace(event)
        except Exception:
            logger.warning("trace_emit_failed", event_type=event.get("event_type"))

    @property
    def configured_provider_ids(self) -> tuple[str, ...]:
        """Providers with a configured client (hence an API key)."""
        return tuple(self._clients)

    @property
    def policy(self) -> ZeroCostPolicy:
        return self._policy

    async def aclose(self) -> None:
        """Close every provider client."""
        for client in self._clients.values():
            await client.aclose()

    async def __aenter__(self) -> "FreeModelRouter":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    def _resolve(self, ref: str) -> ModelSpec:
        """Resolve a preference/request reference to a registry record."""
        provider_id, model_id = parse_model_ref(ref)
        if provider_id is not None:
            known = CATALOG_BY_REF.get(ref)
            if known is not None:
                return known
            return ModelSpec(provider_id=provider_id, model_id=model_id)
        for spec in CATALOG:
            if spec.model_id == model_id and spec.provider_id in self._clients:
                return spec
        return ModelSpec(provider_id="", model_id=model_id)

    def _candidates(self, request: ChatRequest) -> tuple[ModelSpec, ...]:
        if request.model_ref:
            return (self._resolve(request.model_ref),)
        ordered: list[ModelSpec] = []
        seen: set[str] = set()
        for ref in self._preferences:
            spec = self._resolve(ref)
            if spec.ref not in seen:
                seen.add(spec.ref)
                ordered.append(spec)
        for spec in CATALOG:
            if (
                spec.provider_id in self._clients
                and self._policy.allows_provider(spec.provider_id)
                and spec.ref not in seen
            ):
                seen.add(spec.ref)
                ordered.append(spec)
        return tuple(ordered)

    def _in_cooldown(self, ref: str) -> bool:
        until = self._cooldown_until.get(ref)
        return until is not None and self._clock() < until

    def _cool_down(self, ref: str) -> None:
        if self._cooldown_seconds > 0:
            self._cooldown_until[ref] = self._clock() + self._cooldown_seconds

    async def complete(self, request: ChatRequest) -> ChatResponse:
        """Complete a chat request, falling back across free candidates."""
        if not self._clients:
            raise ConfigurationError(
                "no model provider API keys configured "
                "(set e.g. EVOLVE_GROQ_API_KEY); see .env.example"
            )
        raw_candidates = self._candidates(request)
        if not raw_candidates:
            allowed = (
                ", ".join(sorted(self._policy.allowed_providers))
                if self._policy.allowed_providers
                else "(unrestricted)"
            )
            raise ModelNotConfiguredError(
                f"no allowed configured provider serves any candidate model (allowed: {allowed})"
            )
        candidates = [spec for spec in raw_candidates if not self._in_cooldown(spec.ref)]
        if not candidates:
            raise ProviderUnavailableError("all candidate models are cooling down")
        errors: list[tuple[str, ProviderError]] = []
        attempts = 0
        for spec in candidates:
            if attempts >= self._max_fallback_attempts:
                break
            client = self._clients.get(spec.provider_id)
            if client is None:
                errors.append(
                    (
                        spec.ref,
                        ModelNotConfiguredError(
                            f"provider {spec.provider_id!r} has no configured API key"
                        ),
                    )
                )
                continue
            decision = self._policy.check(spec)
            if not decision.allowed:
                await self._emit(
                    {
                        "event_type": "model_blocked",
                        "model_ref": spec.ref,
                        "reason": decision.reason,
                    }
                )
                raise PaidModelBlockedError(spec.ref, decision.reason)
            attempts += 1
            await self._emit(
                {
                    "event_type": "model_request",
                    "model_ref": spec.ref,
                    "provider_id": spec.provider_id,
                    "model_id": spec.model_id,
                    "verified_free": decision.verified_free,
                    "messages": [m.to_dict() for m in request.messages],
                    "temperature": request.temperature,
                    "max_tokens": request.max_tokens,
                }
            )
            try:
                async with self._semaphore:
                    response = await client.chat(
                        spec,
                        request.messages,
                        temperature=request.temperature,
                        max_tokens=request.max_tokens or self._max_output_tokens,
                        verified_free=decision.verified_free,
                    )
            except _RETRYABLE as exc:
                await self._emit(
                    {
                        "event_type": "model_error",
                        "model_ref": spec.ref,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                self._cool_down(spec.ref)
                errors.append((spec.ref, exc))
                logger.warning(
                    "model_candidate_failed",
                    model_ref=spec.ref,
                    error_type=type(exc).__name__,
                )
                continue
            except ProviderAuthError as exc:
                await self._emit(
                    {
                        "event_type": "model_error",
                        "model_ref": spec.ref,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                self._cool_down(spec.ref)
                errors.append((spec.ref, exc))
                logger.warning(
                    "model_candidate_auth_failed",
                    model_ref=spec.ref,
                    error_type=type(exc).__name__,
                )
                continue
            except ProviderRequestError as exc:
                await self._emit(
                    {
                        "event_type": "model_error",
                        "model_ref": spec.ref,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    }
                )
                raise
            await self._emit(
                {
                    "event_type": "model_response",
                    "model_ref": spec.ref,
                    "provider_id": response.provider_id,
                    "model_id": response.model_id,
                    "content": response.content,
                    "finish_reason": response.finish_reason,
                    "verified_free": response.verified_free,
                    "latency_seconds": response.latency_seconds,
                    "usage": {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "total_tokens": response.usage.total_tokens,
                        "cost_usd": (
                            str(response.usage.cost_usd)
                            if response.usage.cost_usd is not None
                            else None
                        ),
                    },
                }
            )
            logger.info(
                "model_call_completed",
                provider_id=spec.provider_id,
                model_id=spec.model_id,
                verified_free=decision.verified_free,
                latency_seconds=round(response.latency_seconds, 3),
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                cost_usd=(
                    str(response.usage.cost_usd) if response.usage.cost_usd is not None else None
                ),
            )
            return response
        if errors and all(isinstance(error, ModelNotConfiguredError) for _, error in errors):
            raise ModelNotConfiguredError("no configured provider serves any candidate model")
        raise AllProvidersUnavailableError(tuple(errors))

    async def discover(self, provider_id: str) -> tuple[ModelSpec, ...]:
        """List a provider's live models (pricing included when reported).

        Discovered models are merged with the curated catalog: for
        free-quota providers a curated entry marks the model free-tier
        even when ``/models`` reports list pricing; for OpenRouter the
        reported pricing stays authoritative.
        """
        client = self._clients.get(provider_id)
        if client is None:
            raise ModelNotConfiguredError(f"provider {provider_id!r} is not configured")
        discovered = await client.list_models()
        merged: list[ModelSpec] = []
        for spec in discovered:
            curated = CATALOG_BY_REF.get(spec.ref)
            if curated is not None and (spec.pricing is None or spec.provider_id != "openrouter"):
                spec = ModelSpec(
                    provider_id=spec.provider_id,
                    model_id=spec.model_id,
                    free_tier=curated.free_tier,
                    context_window_tokens=spec.context_window_tokens
                    or curated.context_window_tokens,
                    pricing=spec.pricing,
                )
            merged.append(spec)
        return tuple(merged)


def build_router(settings: Settings, trace: Any = None) -> FreeModelRouter:
    """Build a router from settings; providers without keys are skipped.

    ``trace`` may be a ``TraceRecorder``; its ``record_event`` receives
    model_request/model_response/model_error/model_blocked events.
    """
    clients: dict[str, OpenAICompatibleClient] = {}
    for provider_id, spec in PROVIDER_BY_ID.items():
        keys = settings.provider_api_keys(provider_id)
        if keys:
            clients[provider_id] = OpenAICompatibleClient(
                spec,
                api_keys=keys,
                timeout_seconds=settings.model_request_timeout_seconds,
                cooldown_seconds=settings.model_cooldown_seconds,
            )
    return FreeModelRouter(
        clients,
        ZeroCostPolicy(
            allow_paid=settings.model_allow_paid_models,
            allowed_providers=frozenset(settings.model_allowed_providers),
        ),
        preferences=settings.model_preferences,
        cooldown_seconds=settings.model_cooldown_seconds,
        max_fallback_attempts=settings.model_max_fallback_attempts,
        max_concurrent_requests=settings.model_max_concurrent_requests,
        on_trace=trace.record_event if trace is not None else None,
        max_output_tokens=settings.model_max_output_tokens or None,
    )
