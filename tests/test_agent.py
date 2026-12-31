"""LangChain adapter + LangGraph loop tests (mock transport, no network)."""

import httpx
import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import SecretStr

from evolve.agent import EvolveFreeChatModel, run_task
from evolve.providers import (
    FreeModelRouter,
    OpenAICompatibleClient,
    ZeroCostPolicy,
)
from evolve.providers.catalog import PROVIDER_BY_ID
from evolve.providers.errors import PaidModelBlockedError

REF = "groq:openai/gpt-oss-120b"


def _chat_json(content: str) -> dict[str, object]:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def _router(handler: httpx.MockTransport | object, provider_id: str = "groq") -> FreeModelRouter:
    client = OpenAICompatibleClient(
        PROVIDER_BY_ID[provider_id],
        api_key=SecretStr("test-key"),
        transport=handler,  # type: ignore[arg-type]
    )
    return FreeModelRouter({provider_id: client}, ZeroCostPolicy(), preferences=(REF,))


@pytest.mark.asyncio
async def test_adapter_ainvoke_returns_metadata() -> None:
    seen_roles: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        seen_roles.extend(m.get("role", "") for m in body.get("messages", []))
        return httpx.Response(200, json=_chat_json("hello from gateway"))

    router = _router(httpx.MockTransport(handler))
    model = EvolveFreeChatModel(router=router, model_ref=REF)
    try:
        response = await model.ainvoke(
            [SystemMessage(content="be brief"), HumanMessage(content="hi")]
        )
    finally:
        await router.aclose()
    assert response.content == "hello from gateway"
    # LangChain human/system types must map to OpenAI-style user/system roles
    assert seen_roles == ["system", "user"]
    metadata = response.response_metadata
    assert metadata["provider_id"] == "groq"
    assert metadata["model_id"] == "openai/gpt-oss-120b"
    assert metadata["verified_free"] is True
    assert metadata["cost_usd"] == "0"
    assert response.usage_metadata is not None
    assert response.usage_metadata["total_tokens"] == 15


@pytest.mark.asyncio
async def test_adapter_blocks_paid_model_before_http() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_chat_json("should not happen"))

    groq = OpenAICompatibleClient(
        PROVIDER_BY_ID["groq"],
        api_key=SecretStr("test-key"),
        transport=httpx.MockTransport(handler),
    )
    deepseek = OpenAICompatibleClient(
        PROVIDER_BY_ID["deepseek"],
        api_key=SecretStr("test-key"),
        transport=httpx.MockTransport(handler),
    )
    router = FreeModelRouter(
        {"groq": groq, "deepseek": deepseek}, ZeroCostPolicy(), preferences=(REF,)
    )
    model = EvolveFreeChatModel(router=router, model_ref="deepseek:deepseek-flash")
    try:
        with pytest.raises(PaidModelBlockedError):
            await model.ainvoke([HumanMessage(content="hi")])
        assert calls == 0
    finally:
        await router.aclose()


def _loop_handler(state: dict[str, int], pass_on: int) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        text = " ".join(m.get("content", "") for m in body.get("messages", []))
        if "strict reviewer" in text:
            state["critiques"] += 1
            verdict = "PASS" if state["critiques"] >= pass_on else "FAIL: missing detail"
            return httpx.Response(200, json=_chat_json(verdict))
        state["drafts"] += 1
        return httpx.Response(200, json=_chat_json(f"draft v{state['drafts']}"))

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_graph_revises_once_then_passes() -> None:
    counts = {"drafts": 0, "critiques": 0}
    router = _router(_loop_handler(counts, pass_on=2))
    model = EvolveFreeChatModel(router=router, model_ref=REF)
    try:
        final = await run_task(model, "explain a hash map", max_rounds=2)
    finally:
        await router.aclose()
    assert final["draft"] == "draft v2"
    assert final["critique"] == "PASS"
    assert final["rounds"] == 2
    assert counts == {"drafts": 2, "critiques": 2}


@pytest.mark.asyncio
async def test_graph_passes_first_time_and_respects_max_rounds() -> None:
    counts = {"drafts": 0, "critiques": 0}
    router = _router(_loop_handler(counts, pass_on=1))
    model = EvolveFreeChatModel(router=router, model_ref=REF)
    try:
        final = await run_task(model, "explain a hash map", max_rounds=2)
    finally:
        await router.aclose()
    assert final["rounds"] == 1
    assert final["critique"] == "PASS"


@pytest.mark.asyncio
async def test_graph_never_exceeds_max_rounds_on_persistent_fail() -> None:
    counts = {"drafts": 0, "critiques": 0}
    router = _router(_loop_handler(counts, pass_on=99))
    model = EvolveFreeChatModel(router=router, model_ref=REF)
    try:
        final = await run_task(model, "explain a hash map", max_rounds=2)
    finally:
        await router.aclose()
    assert final["rounds"] == 2
    assert final["critique"].startswith("FAIL")
