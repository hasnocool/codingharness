"""Free-model gateway tests: policy guardrail, client, router fallback."""

from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from evolve.config import Settings
from evolve.providers import (
    ChatRequest,
    FreeModelRouter,
    Message,
    ModelPricing,
    ModelSpec,
    OpenAICompatibleClient,
    PaidModelBlockedError,
    ZeroCostPolicy,
    build_router,
)
from evolve.providers.catalog import PROVIDER_BY_ID
from evolve.providers.errors import ConfigurationError, RateLimitedError

PAID = ModelSpec(
    "openrouter",
    "openai/gpt-5",
    pricing=ModelPricing(Decimal("0.000001"), Decimal("0.000002")),
)
ZERO = ModelSpec(
    "openrouter",
    "vendor/some-model:free",
    pricing=ModelPricing(Decimal("0"), Decimal("0")),
)
UNVERIFIED = ModelSpec("groq", "some-unlisted-model")


def test_policy_admits_curated_free_and_zero_priced() -> None:
    policy = ZeroCostPolicy()
    assert policy.check(ModelSpec("groq", "llama-3.3-70b-versatile", free_tier=True)).allowed
    assert policy.check(ZERO).allowed
    assert policy.check(ZERO).verified_free
    assert policy.check(ModelSpec("openrouter", "x/y:free")).verified_free


def test_policy_curated_free_entry_wins_over_list_pricing_except_openrouter() -> None:
    policy = ZeroCostPolicy()
    groq_curated = ModelSpec(
        "groq",
        "openai/gpt-oss-120b",
        free_tier=True,
        pricing=ModelPricing(Decimal("0.00000033"), Decimal("0.00000071")),
    )
    assert policy.check(groq_curated).allowed
    openrouter_curated = ModelSpec(
        "openrouter",
        "x/y:free",
        free_tier=True,
        pricing=ModelPricing(Decimal("0.000001"), Decimal("0.000001")),
    )
    assert not policy.check(openrouter_curated).allowed


def test_policy_provider_allowlist_blocks_even_curated_free_and_override() -> None:
    groq_free = ModelSpec("groq", "openai/gpt-oss-120b", free_tier=True)
    restricted = ZeroCostPolicy(allowed_providers=frozenset({"openrouter", "nvidia"}))
    decision = restricted.check(groq_free)
    assert not decision.allowed and "not in allowed" in decision.reason
    assert not restricted.allows_provider("groq")
    assert restricted.allows_provider("nvidia")
    # Paid override does NOT bypass the provider allowlist
    override = ZeroCostPolicy(allow_paid=True, allowed_providers=frozenset({"nvidia"}))
    assert not override.check(groq_free).allowed
    # Unrestricted by default (direct construction in unit tests)
    assert ZeroCostPolicy().allows_provider("groq")


def test_settings_default_allowed_providers_are_quota_backed() -> None:
    settings = Settings(_env_file=None)
    assert settings.model_allowed_providers == ["openrouter", "nvidia"]


@pytest.mark.asyncio
async def test_router_default_candidates_skip_disallowed_providers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    def client(provider_id: str) -> OpenAICompatibleClient:
        return OpenAICompatibleClient(
            PROVIDER_BY_ID[provider_id],
            api_key=SecretStr("test-key"),
            transport=httpx.MockTransport(handler),
        )

    router = FreeModelRouter(
        {"groq": client("groq"), "nvidia": client("nvidia")},
        ZeroCostPolicy(allowed_providers=frozenset({"nvidia"})),
    )
    try:
        response = await router.complete(ChatRequest(messages=(Message("user", "hi"),)))
        assert response.provider_id == "nvidia"
        with pytest.raises(PaidModelBlockedError):
            await router.complete(
                ChatRequest(
                    messages=(Message("user", "hi"),),
                    model_ref="groq:openai/gpt-oss-120b",
                )
            )
    finally:
        await router.aclose()


def test_policy_blocks_paid_and_unverified_by_default() -> None:
    policy = ZeroCostPolicy()
    paid = policy.check(PAID)
    assert not paid.allowed and not paid.verified_free
    unverified = policy.check(UNVERIFIED)
    assert not unverified.allowed and "not verified" in unverified.reason


def test_policy_override_admits_paid_with_warning_flag() -> None:
    decision = ZeroCostPolicy(allow_paid=True).check(PAID)
    assert decision.allowed and decision.requires_warning and not decision.verified_free


def test_settings_default_is_free_only_and_blank_keys_unset() -> None:
    settings = Settings(_env_file=None, groq_api_key="")
    assert settings.model_allow_paid_models is False
    assert settings.provider_api_key("groq") is None
    assert settings.provider_api_key("openrouter") is None


def test_settings_merge_singular_and_plural_keys_deduped() -> None:
    settings = Settings(
        _env_file=None,
        groq_api_key="k1",
        groq_api_keys=[SecretStr("k1"), SecretStr("k2"), SecretStr("  ")],
        nvidia_api_keys=[SecretStr("n1"), SecretStr("n2")],
    )
    assert [k.get_secret_value() for k in settings.provider_api_keys("groq")] == ["k1", "k2"]
    assert settings.provider_api_key("groq").get_secret_value() == "k1"  # type: ignore[union-attr]
    assert [k.get_secret_value() for k in settings.provider_api_keys("nvidia")] == ["n1", "n2"]
    assert settings.provider_api_keys("agnes") == ()


@pytest.mark.asyncio
async def test_client_rotates_key_after_429() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") == "Bearer bad-key":
            return httpx.Response(429, json={})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "rotated"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    client = OpenAICompatibleClient(
        PROVIDER_BY_ID["groq"],
        api_keys=(SecretStr("bad-key"), SecretStr("good-key")),
        transport=httpx.MockTransport(handler),
    )
    try:
        response = await client.chat(
            ModelSpec("groq", "llama-3.3-70b-versatile", free_tier=True),
            (Message("user", "hi"),),
            verified_free=True,
        )
        assert response.content == "rotated"
        # bad key is now cooling down: a second request goes straight to good key
        again = await client.chat(
            ModelSpec("groq", "llama-3.3-70b-versatile", free_tier=True),
            (Message("user", "hi"),),
            verified_free=True,
        )
        assert again.content == "rotated"
    finally:
        await client.aclose()


def _client(handler, provider_id: str = "groq") -> OpenAICompatibleClient:
    return OpenAICompatibleClient(
        PROVIDER_BY_ID[provider_id],
        api_key=SecretStr("test-key"),
        transport=httpx.MockTransport(handler),
    )


def test_client_parses_chat_and_sends_auth_header() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization", "")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        )

    import asyncio

    async def run() -> None:
        client = _client(handler)
        try:
            response = await client.chat(
                ModelSpec("groq", "llama-3.3-70b-versatile", free_tier=True),
                (Message("user", "hi"),),
                verified_free=True,
            )
        finally:
            await client.aclose()
        assert response.content == "hello"
        assert response.usage.total_tokens == 5
        assert response.usage.cost_usd == Decimal("0")
        assert seen["auth"] == "Bearer test-key"

    asyncio.run(run())


def test_client_classifies_rate_limit_without_leaking_key() -> None:
    import asyncio

    async def run() -> None:
        client = _client(lambda request: httpx.Response(429, json={"error": "slow down"}))
        try:
            with pytest.raises(RateLimitedError) as excinfo:
                await client.chat(
                    ModelSpec("groq", "llama-3.3-70b-versatile", free_tier=True),
                    (Message("user", "hi"),),
                )
        finally:
            await client.aclose()
        assert "test-key" not in str(excinfo.value)

    asyncio.run(run())


@pytest.mark.asyncio
async def test_client_rotates_key_after_402() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") == "Bearer broke-key":
            return httpx.Response(402, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": "paid-for"}}]})

    client = OpenAICompatibleClient(
        PROVIDER_BY_ID["groq"],
        api_keys=(SecretStr("broke-key"), SecretStr("funded-key")),
        transport=httpx.MockTransport(handler),
    )
    try:
        response = await client.chat(
            ModelSpec("groq", "openai/gpt-oss-120b", free_tier=True),
            (Message("user", "hi"),),
        )
        assert response.content == "paid-for"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_router_blocks_paid_model_before_any_http_call() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})

    client = _client(handler, provider_id="openrouter")
    router = FreeModelRouter({"openrouter": client}, ZeroCostPolicy())
    try:
        with pytest.raises(PaidModelBlockedError):
            await router.complete(
                ChatRequest(messages=(Message("user", "hi"),), model_ref=PAID.ref)
            )
        assert calls == 0
    finally:
        await router.aclose()


@pytest.mark.asyncio
async def test_router_falls_back_after_rate_limit() -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "from cerebras"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={})

    groq = _client(limited, provider_id="groq")
    cerebras = _client(ok, provider_id="cerebras")
    router = FreeModelRouter(
        {"groq": groq, "cerebras": cerebras},
        ZeroCostPolicy(),
        preferences=("groq:openai/gpt-oss-120b", "cerebras:llama-3.3-70b"),
        cooldown_seconds=60,
    )
    try:
        response = await router.complete(ChatRequest(messages=(Message("user", "hi"),)))
        assert response.content == "from cerebras"
        assert response.provider_id == "cerebras"
        assert response.verified_free
    finally:
        await router.aclose()


@pytest.mark.asyncio
async def test_discover_merges_catalog_when_pricing_absent() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "openai/gpt-oss-120b",
                        "pricing": {"prompt": "0.00000033", "completion": "0.00000071"},
                    },
                    {"id": "some-paid-model"},
                ]
            },
        )

    client = _client(handler, provider_id="groq")
    router = FreeModelRouter({"groq": client}, ZeroCostPolicy())
    try:
        discovered = await router.discover("groq")
        by_id = {m.model_id: m for m in discovered}
        assert router.policy.check(by_id["openai/gpt-oss-120b"]).verified_free
        assert not router.policy.check(by_id["some-paid-model"]).allowed
    finally:
        await router.aclose()


@pytest.mark.asyncio
async def test_router_applies_output_token_cap() -> None:
    import json as _json

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(_json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})

    client = OpenAICompatibleClient(
        PROVIDER_BY_ID["groq"],
        api_key=SecretStr("test-key"),
        transport=httpx.MockTransport(handler),
    )
    router = FreeModelRouter(
        {"groq": client},
        ZeroCostPolicy(),
        preferences=("groq:openai/gpt-oss-120b",),
        max_output_tokens=8192,
    )
    try:
        await router.complete(
            ChatRequest(messages=(Message("user", "hi"),), model_ref="groq:openai/gpt-oss-120b")
        )
        assert seen.get("max_tokens") == 8192
    finally:
        await router.aclose()


@pytest.mark.asyncio
async def test_router_skips_unconfigured_preference() -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    cerebras = _client(ok, provider_id="cerebras")
    router = FreeModelRouter(
        {"cerebras": cerebras},
        ZeroCostPolicy(),
        preferences=("groq:openai/gpt-oss-120b", "cerebras:llama-3.3-70b"),
    )
    try:
        response = await router.complete(ChatRequest(messages=(Message("user", "hi"),)))
        assert response.provider_id == "cerebras"
    finally:
        await router.aclose()


@pytest.mark.asyncio
async def test_router_without_keys_is_configuration_error() -> None:
    router = build_router(Settings(_env_file=None))
    try:
        with pytest.raises(ConfigurationError):
            await router.complete(ChatRequest(messages=(Message("user", "hi"),)))
    finally:
        await router.aclose()


@pytest.mark.asyncio
async def test_models_endpoint_never_leaks_keys(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/models")
    assert response.status_code == 200
    body = response.json()
    assert body["policy"] == {
        "mode": "free_only",
        "allow_paid_models": False,
        "allowed_providers": ["openrouter", "nvidia"],
    }
    allowed_ids = {p["id"] for p in body["providers"] if p["allowed"]}
    assert allowed_ids == {"openrouter", "nvidia"}
    assert {p["id"] for p in body["providers"]} == {
        "groq",
        "openrouter",
        "gemini",
        "cerebras",
        "nvidia",
        "huggingface",
        "zai",
        "llm7",
        "agnes",
        "deepseek",
        "opencode",
    }
    assert all("api_key" not in str(p).lower() for p in body["providers"])


@pytest.mark.asyncio
async def test_models_endpoint_reports_configured_without_leaking_secret(tmp_path) -> None:
    from asgi_lifespan import LifespanManager
    from httpx import ASGITransport, AsyncClient

    from evolve.app import create_app

    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'models.db'}",
        groq_api_key="super-secret-value",
    )
    async with LifespanManager(create_app(settings)) as manager:
        async with AsyncClient(
            transport=ASGITransport(app=manager.app), base_url="http://test"
        ) as http_client:
            response = await http_client.get("/api/v1/models")
    assert response.status_code == 200
    assert "super-secret-value" not in response.text
    groq = next(p for p in response.json()["providers"] if p["id"] == "groq")
    assert groq["configured"] is True
