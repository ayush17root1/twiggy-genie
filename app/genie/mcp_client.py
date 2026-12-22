"""Async MCP Streamable HTTP client used by Genie to talk to Twiggy's own /mcp."""

import json
import time
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

# Genie's model MUST NEVER see or call place_order; only explicit user approval triggers it.
MODEL_HIDDEN_TOOLS: frozenset[str] = frozenset({"place_order"})


def _parse_mcp_result(result: Any) -> dict[str, Any]:
    if getattr(result, "structured_content", None):
        return dict(result.structured_content)
    if getattr(result, "structuredContent", None):
        return dict(result.structuredContent)
    texts = [getattr(block, "text", "") for block in getattr(result, "content", ())]
    raw = "\n".join(t for t in texts if t).strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
        return {"value": parsed}
    except ValueError:
        return {"message": raw}


def mcp_tools_to_openai(mcp_tools: list[Any]) -> list[dict[str, Any]]:
    """Convert MCP tool definitions to OpenAI function-tool schemas, hiding place_order."""
    converted: list[dict[str, Any]] = []
    for tool in mcp_tools:
        if tool.name in MODEL_HIDDEN_TOOLS:
            continue
        params = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None) or {}
        if not isinstance(params, dict):
            params = {"type": "object", "properties": {}}
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or tool.name,
                    "parameters": params,
                },
            }
        )
    return converted


class LocalMCPClient:
    """Thin async wrapper calling Twiggy's `/mcp` endpoint with a per-session bearer token."""

    def __init__(self, *, mcp_url: str, bearer_token: str) -> None:
        self._mcp_url = mcp_url
        self._bearer_token = bearer_token

    async def list_model_tools(self) -> list[dict[str, Any]]:
        async with (
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {self._bearer_token}"}) as h2,
            streamable_http_client(self._mcp_url, http_client=h2) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            listed = await session.list_tools()
            return mcp_tools_to_openai(list(listed.tools))

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> tuple[bool, dict[str, Any], int]:
        """Invoke an MCP tool over Streamable HTTP and return (is_error, payload, duration_ms)."""
        start = time.monotonic()
        async with (
            httpx2.AsyncClient(headers={"Authorization": f"Bearer {self._bearer_token}"}) as h2,
            streamable_http_client(self._mcp_url, http_client=h2) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            result = await session.call_tool(name, arguments or {})
        duration_ms = int((time.monotonic() - start) * 1000)
        is_error = bool(getattr(result, "is_error", False) or getattr(result, "isError", False))
        payload = _parse_mcp_result(result)
        return is_error, payload, duration_ms
