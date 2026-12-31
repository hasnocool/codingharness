"""Async OpenAI-compatible provider client. Filename: client.py.

One adapter serves every catalog provider because they all implement
OpenAI-compatible ``/chat/completions`` and ``/models`` endpoints. Keys
are held only as ``SecretStr`` and never appear in reprs, logs, or error
messages. Multiple keys per provider rotate: a key returning 429/402/401/403
is cooled down and the next key is tried within the same request.
"""

import time
from decimal import Decimal, InvalidOperation

import httpx
from pydantic import SecretStr

from evolve.providers.catalog import ProviderSpec
from evolve.providers.errors import (
    ProviderAuthError,
    ProviderError,
    ProviderRequestError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
)
from evolve.providers.types import ChatResponse, Message, ModelPricing, ModelSpec, Usage


def _error_for_status(provider_id: str, status_code: int) -> Exception:
    """Classify an HTTP failure without echoing response bodies or headers."""
    message = f"{provider_id} returned HTTP {status_code}"
    if status_code == 429:
        return RateLimitedError(message)
    if status_code in (401, 403):
        return ProviderAuthError(message)
    if status_code >= 500:
        return ProviderUnavailableError(message)
    return ProviderRequestError(message)


def _decimal_or_none(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


class OpenAICompatibleClient:
    """Async chat/models client for one OpenAI-compatible provider."""

    def __init__(
        self,
        spec: ProviderSpec,
        api_key: SecretStr | None = None,
        api_keys: tuple[SecretStr, ...] = (),
        timeout_seconds: float = 60.0,
        cooldown_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.spec = spec
        candidates = ((api_key,) if api_key is not None else ()) + api_keys
        seen: set[str] = set()
        self._keys: list[SecretStr] = []
        for key in candidates:
            value = key.get_secret_value().strip()
            if value and value not in seen:
                seen.add(value)
                self._keys.append(key)
        self._cooldown_seconds = cooldown_seconds
        self._key_cooldown_until: list[float] = [0.0] * len(self._keys)
        self._client = httpx.AsyncClient(
            base_url=spec.base_url,
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
            headers={"X-Title": "Project Evolve"},
        )

    async def _send(self, path: str, json_body: dict[str, object] | None = None) -> httpx.Response:
        """Send one request, rotating keys on 429/401/403.

        Raises the classified provider error once every usable key has
        failed (or immediately for timeouts/unreachability/other 4xx).
        """
        now = time.monotonic()
        indexes = [i for i, until in enumerate(self._key_cooldown_until) if until <= now]
        if self._keys and not indexes:
            indexes = list(range(len(self._keys)))
        attempts: list[int | None] = list(indexes) if self._keys else [None]
        last_error: ProviderError | None = None
        for position, index in enumerate(attempts):
            headers: dict[str, str] = {}
            if index is not None:
                headers["Authorization"] = f"Bearer {self._keys[index].get_secret_value()}"
            try:
                if json_body is None:
                    response = await self._client.get(path, headers=headers)
                else:
                    response = await self._client.post(path, json=json_body, headers=headers)
            except httpx.TimeoutException as exc:
                raise ProviderTimeoutError(f"{self.spec.provider_id} timed out") from exc
            except httpx.HTTPError as exc:
                raise ProviderUnavailableError(f"{self.spec.provider_id} unreachable") from exc
            if response.status_code == 200:
                return response
            error = _error_for_status(self.spec.provider_id, response.status_code)
            assert isinstance(error, ProviderError)
            last_error = error
            rotatable = response.status_code in (401, 402, 403, 429)
            if not rotatable or position == len(attempts) - 1:
                raise error
            if index is not None and self._cooldown_seconds > 0:
                self._key_cooldown_until[index] = time.monotonic() + self._cooldown_seconds
        assert last_error is not None  # pragma: no cover - loop always raises or returns
        raise last_error

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()

    async def __aenter__(self) -> "OpenAICompatibleClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def list_models(self) -> tuple[ModelSpec, ...]:
        """Discover models, parsing provider-reported pricing when present."""
        response = await self._send("/models")
        payload = response.json()
        models: list[ModelSpec] = []
        for entry in payload.get("data", []) if isinstance(payload, dict) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                continue
            pricing = self._pricing_from(entry)
            context = entry.get("context_length")
            models.append(
                ModelSpec(
                    provider_id=self.spec.provider_id,
                    model_id=entry["id"],
                    free_tier=pricing.is_zero_cost if pricing is not None else False,
                    context_window_tokens=context if isinstance(context, int) else None,
                    pricing=pricing,
                )
            )
        return tuple(models)

    @staticmethod
    def _pricing_from(entry: dict[str, object]) -> ModelPricing | None:
        raw = entry.get("pricing")
        if not isinstance(raw, dict):
            return None
        prompt = _decimal_or_none(raw.get("prompt"))
        completion = _decimal_or_none(raw.get("completion"))
        if prompt is None or completion is None:
            return None
        return ModelPricing(prompt_per_token=prompt, completion_per_token=completion)

    async def chat(
        self,
        model: ModelSpec,
        messages: tuple[Message, ...],
        temperature: float | None = None,
        max_tokens: int | None = None,
        verified_free: bool = False,
    ) -> ChatResponse:
        """Run one chat completion; cancellation propagates to the caller."""
        body: dict[str, object] = {
            "model": model.model_id,
            "messages": [message.to_dict() for message in messages],
        }
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        started = time.monotonic()
        response = await self._send("/chat/completions", json_body=body)
        payload = response.json()
        content, finish_reason = self._content_from(payload)
        return ChatResponse(
            content=content,
            provider_id=model.provider_id,
            model_id=model.model_id,
            usage=self._usage_from(payload, model, verified_free),
            finish_reason=finish_reason,
            latency_seconds=time.monotonic() - started,
            verified_free=verified_free,
        )

    @staticmethod
    def _content_from(payload: object) -> tuple[str, str | None]:
        if not isinstance(payload, dict):
            return "", None
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return "", None
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, dict) else None
        finish = choices[0].get("finish_reason")
        return (
            content if isinstance(content, str) else "",
            finish if isinstance(finish, str) else None,
        )

    @staticmethod
    def _usage_from(payload: object, model: ModelSpec, verified_free: bool) -> Usage:
        raw_obj = payload.get("usage") if isinstance(payload, dict) else None
        raw: dict[str, object] = raw_obj if isinstance(raw_obj, dict) else {}

        def _int_or_zero(value: object) -> int:
            return value if isinstance(value, int) and not isinstance(value, bool) else 0

        prompt_tokens = _int_or_zero(raw.get("prompt_tokens"))
        completion_tokens = _int_or_zero(raw.get("completion_tokens"))
        total_tokens = _int_or_zero(raw.get("total_tokens"))
        cost = _decimal_or_none(raw.get("cost"))
        if cost is None and verified_free:
            # Free-tier quota serving: $0 regardless of list pricing.
            cost = Decimal("0")
        elif cost is None and model.pricing is not None:
            cost = model.pricing.cost_for(prompt_tokens, completion_tokens)
        return Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=cost,
        )
