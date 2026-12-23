"""LLM provider abstraction: OpenAI-compatible (Gemini/Groq/OpenRouter) + FakeLLM."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, RateLimitError

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

PROVIDER_BASE_URLS: dict[str, str] = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}


@dataclass(frozen=True)
class LLMToolCall:
    id: str
    name: str
    arguments_json: str
    # Preserve Gemini 3+ extra_content (thought_signature) verbatim on follow-up turns.
    extra_content: dict[str, Any] | None = None

    def to_openai_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": self.arguments_json},
        }
        if self.extra_content is not None:
            payload["extra_content"] = self.extra_content
        return payload


@dataclass(frozen=True)
class LLMResponse:
    content: str | None = None
    tool_calls: tuple[LLMToolCall, ...] = ()
    raw_assistant_message: dict[str, Any] | None = None
    usage: dict[str, int] = field(default_factory=dict)
    provider: str = "fake"
    model: str = "fake"

    def to_assistant_message(self) -> dict[str, Any]:
        """Return exact assistant dict to append to history (preserving extra_content)."""
        if self.raw_assistant_message is not None:
            return dict(self.raw_assistant_message)
        msg: dict[str, Any] = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = [tc.to_openai_dict() for tc in self.tool_calls]
        return msg


class LLMProvider(Protocol):
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


def _extract_extra_content(raw_tc: Any) -> dict[str, Any] | None:
    if isinstance(raw_tc, dict):
        extra = raw_tc.get("extra_content")
        return dict(extra) if isinstance(extra, dict) else None
    extra = getattr(raw_tc, "extra_content", None)
    if isinstance(extra, dict):
        return dict(extra)
    model_extra = getattr(raw_tc, "model_extra", None)
    if isinstance(model_extra, dict) and isinstance(model_extra.get("extra_content"), dict):
        return dict(model_extra["extra_content"])
    return None


def assemble_stream_tool_calls(deltas: list[dict[str, Any]]) -> tuple[LLMToolCall, ...]:
    """Assemble streamed OpenAI-compatible tool-call deltas, preserving Gemini extra_content."""
    by_index: dict[int, dict[str, Any]] = {}
    for chunk in deltas:
        idx = int(chunk.get("index", 0))
        slot = by_index.setdefault(
            idx,
            {"id": "", "name": "", "arguments": "", "extra_content": None},
        )
        if chunk.get("id"):
            slot["id"] = str(chunk["id"])
        fn = chunk.get("function") or {}
        if isinstance(fn, dict):
            if fn.get("name"):
                slot["name"] += str(fn["name"])
            if fn.get("arguments"):
                slot["arguments"] += str(fn["arguments"])
        extra = _extract_extra_content(chunk)
        if extra is not None:
            slot["extra_content"] = extra

    calls: list[LLMToolCall] = []
    for idx in sorted(by_index):
        slot = by_index[idx]
        calls.append(
            LLMToolCall(
                id=slot["id"] or f"stream_call_{idx}",
                name=slot["name"],
                arguments_json=slot["arguments"] or "{}",
                extra_content=slot["extra_content"],
            )
        )
    return tuple(calls)


class OpenAICompatibleProvider:
    """Async OpenAI-compatible client supporting Gemini, Groq, OpenRouter, or custom endpoints."""

    def __init__(
        self,
        *,
        provider_name: str,
        api_key: str,
        model: str,
        base_url: str,
        max_retries: int = 2,
    ) -> None:
        self.provider_name = provider_name
        self.model = model.strip()
        self.max_retries = max_retries
        self._client = AsyncOpenAI(
            api_key=api_key.strip(),
            base_url=base_url.strip(),
            max_retries=0,  # Handle 429/backoff explicitly so fallback triggers fast.
            timeout=45.0,
        )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = await self._client.chat.completions.create(**kwargs)
                choice = resp.choices[0].message
                raw_dict = choice.model_dump(exclude_none=True)
                parsed_calls: list[LLMToolCall] = []
                raw_tcs = getattr(choice, "tool_calls", None) or []
                for tc in raw_tcs:
                    extra = _extract_extra_content(tc)
                    parsed_calls.append(
                        LLMToolCall(
                            id=tc.id,
                            name=tc.function.name,
                            arguments_json=tc.function.arguments or "{}",
                            extra_content=extra,
                        )
                    )
                if parsed_calls:
                    raw_dict["tool_calls"] = [tc.to_openai_dict() for tc in parsed_calls]
                usage_obj = getattr(resp, "usage", None)
                usage = (
                    {
                        "prompt_tokens": int(getattr(usage_obj, "prompt_tokens", 0) or 0),
                        "completion_tokens": int(getattr(usage_obj, "completion_tokens", 0) or 0),
                        "total_tokens": int(getattr(usage_obj, "total_tokens", 0) or 0),
                    }
                    if usage_obj is not None
                    else {}
                )
                return LLMResponse(
                    content=choice.content,
                    tool_calls=tuple(parsed_calls),
                    raw_assistant_message=raw_dict,
                    usage=usage,
                    provider=self.provider_name,
                    model=self.model,
                )
            except (RateLimitError, APIConnectionError, APIStatusError) as exc:
                last_exc = exc
                status = getattr(exc, "status_code", None)
                retryable = isinstance(exc, (RateLimitError, APIConnectionError)) or status in (
                    429,
                    500,
                    502,
                    503,
                    504,
                )
                if not retryable or attempt >= self.max_retries:
                    raise
                await asyncio.sleep(4.0 * (2**attempt))

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"Provider {self.provider_name} failed without exception.")


class FallbackLLMChain:
    """Tries providers in order, falling back on 429 or transient provider errors."""

    def __init__(self, providers: list[LLMProvider]) -> None:
        if not providers:
            raise ValueError("FallbackLLMChain requires at least one provider.")
        self._providers = providers

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        last_exc: Exception | None = None
        for idx, provider in enumerate(self._providers):
            try:
                return await provider.complete(messages, tools)
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "LLM provider %d/%d (%s) failed: %s",
                    idx + 1,
                    len(self._providers),
                    type(provider).__name__,
                    exc,
                )
        assert last_exc is not None
        raise last_exc


ScriptedResponder = Callable[[list[dict[str, Any]], list[dict[str, Any]]], LLMResponse]


class FakeLLM:
    """Deterministic offline LLM for tests and zero-quota local demos."""

    def __init__(
        self,
        scripted: list[LLMResponse | ScriptedResponder] | None = None,
    ) -> None:
        self._scripted = list(scripted) if scripted is not None else None
        self.calls: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        self.calls.append((list(messages), list(tools)))
        if self._scripted is not None:
            if not self._scripted:
                return LLMResponse(content="Done.", provider="fake", model="fake-scripted")
            item = self._scripted.pop(0)
            if callable(item):
                return item(messages, tools)
            return item

        # Default lightweight heuristic for offline manual demos.
        last_msg = messages[-1]
        if last_msg.get("role") == "user":
            text = (last_msg.get("content") or "").strip().lower()
            if text in ("something nice", "order something", "surprise me", "food"):
                return LLMResponse(
                    content=(
                        "What cuisine or dish are you in the mood for, and do you have a budget?"
                    )
                )
            if "my usual" in text or text == "usual":
                sys_text = next(
                    (str(m.get("content") or "") for m in messages if m.get("role") == "system"),
                    "",
                )
                if "Past favourites" not in sys_text:
                    return LLMResponse(
                        content=(
                            "You don't have any past orders yet — what dish or cuisine "
                            "would you like today?"
                        )
                    )
            if text in ("make it two", "make it 2") and not any(
                m.get("role") == "tool" for m in messages
            ):
                return LLMResponse(content="Which dish would you like me to update to quantity 2?")
            return LLMResponse(
                tool_calls=(
                    LLMToolCall(
                        id="fake_call_1",
                        name="search_restaurants",
                        arguments_json=json.dumps({"query": text[:60], "open_now": True}),
                    ),
                )
            )
        return LLMResponse(
            content=(
                "Here are the matching safe options I found. Tell me which dish you'd like to add!"
            )
        )


def build_llm(settings: Settings | None = None) -> LLMProvider:
    """Build configured LLM provider (or fallback chain), defaulting to FakeLLM."""
    cfg = settings or get_settings()
    primary = cfg.llm_provider.strip().lower()
    if primary == "fake":
        return FakeLLM()

    candidates: list[LLMProvider] = []
    specs = [
        ("gemini", cfg.gemini_api_key, cfg.gemini_model, PROVIDER_BASE_URLS["gemini"]),
        ("groq", cfg.groq_api_key, cfg.groq_model, PROVIDER_BASE_URLS["groq"]),
        (
            "openrouter",
            cfg.openrouter_api_key,
            cfg.openrouter_model,
            PROVIDER_BASE_URLS["openrouter"],
        ),
    ]
    if cfg.llm_api_key and cfg.llm_base_url and cfg.llm_model:
        candidates.append(
            OpenAICompatibleProvider(
                provider_name=primary,
                api_key=cfg.llm_api_key,
                model=cfg.llm_model,
                base_url=cfg.llm_base_url,
            )
        )

    # Put selected primary provider first, remaining configured providers as fallbacks.
    ordered = sorted(specs, key=lambda s: 0 if s[0] == primary else 1)
    for name, key, model, base_url in ordered:
        if key:
            candidates.append(
                OpenAICompatibleProvider(
                    provider_name=name,
                    api_key=key,
                    model=model,
                    base_url=base_url,
                )
            )

    if not candidates:
        logger.warning("LLM_PROVIDER=%s has no API key configured; using FakeLLM.", primary)
        return FakeLLM()
    if len(candidates) == 1:
        return candidates[0]
    return FallbackLLMChain(candidates)
