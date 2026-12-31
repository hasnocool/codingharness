"""LangChain chat-model adapter over the free-model gateway. Filename: chat_model.py.

LangChain/LangGraph sit *above* ``evolve.providers``: every generation is
delegated to ``FreeModelRouter.complete``, so the zero-cost policy,
per-provider key rotation, fallback and cooldowns are enforced below
LangChain and cannot be bypassed by a LangChain caller. No vendor SDK
(LangChain OpenAI etc.) is used, keeping the hosted-free-tier
specialization intact.
"""

import asyncio
from collections.abc import Sequence
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict, Field

from evolve.providers import ChatRequest, FreeModelRouter, Message


def _content_to_text(content: Any) -> str:
    """Flatten LangChain message content (str or block list) to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(str(block["text"]))
        return "\n".join(parts)
    return str(content)


_ROLE_MAP = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}


def _to_gateway_messages(messages: Sequence[BaseMessage]) -> tuple[Message, ...]:
    converted: list[Message] = []
    for message in messages:
        # LangChain types are human/ai/system/tool; providers expect
        # OpenAI-style user/assistant/system/tool roles.
        role = _ROLE_MAP.get(str(getattr(message, "type", "user")), "user")
        converted.append(Message(role=role, content=_content_to_text(message.content)))
    return tuple(converted)


class EvolveFreeChatModel(BaseChatModel):
    """Async-first LangChain chat model backed by the free-tier gateway."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    router: FreeModelRouter = Field(exclude=True)
    # Optional default "provider:model_id" (or bare model id). Per-call
    # "model" kwarg overrides it. None uses router preference/catalog order.
    model_ref: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None

    @property
    def _llm_type(self) -> str:
        return "evolve-free-gateway"

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        del stop, run_manager  # gateway has no stop-sequence support yet
        model_ref = kwargs.get("model") or self.model_ref
        temperature = kwargs.get("temperature", self.temperature)
        max_tokens = kwargs.get("max_tokens", self.max_tokens)
        response = await self.router.complete(
            ChatRequest(
                messages=_to_gateway_messages(messages),
                model_ref=str(model_ref) if model_ref is not None else None,
                temperature=float(temperature) if temperature is not None else None,
                max_tokens=int(max_tokens) if max_tokens is not None else None,
            )
        )
        message = AIMessage(
            content=response.content,
            response_metadata={
                "provider_id": response.provider_id,
                "model_id": response.model_id,
                "model_ref": f"{response.provider_id}:{response.model_id}",
                "finish_reason": response.finish_reason,
                "verified_free": response.verified_free,
                "cost_usd": (
                    str(response.usage.cost_usd) if response.usage.cost_usd is not None else None
                ),
                "latency_seconds": response.latency_seconds,
            },
            usage_metadata={
                "input_tokens": response.usage.prompt_tokens,
                "output_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens,
            },
        )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Synchronous shim; the gateway is async-first.

        Raises inside a running event loop instead of blocking it — use
        ``ainvoke`` there or from LangGraph async nodes.
        """
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self._agenerate(messages, stop=stop, **kwargs))
        raise RuntimeError(
            "EvolveFreeChatModel._generate cannot block a running event loop; use ainvoke() instead"
        )
