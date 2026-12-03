"""Upstream MCP sunucularıyla konuşmak için ince istemci (resmi SDK üzerinden).

Gateway (native/3P proxy) ve crawler (listTools ile keşif) bunu kullanır.
POC'ta her çağrı yeni bir bağlantı açar. SDK'nın Client'ı anyio task group'ları tuttuğu için,
istekler arasında paylaşmak için ayrı bir bağlantı havuzu görevi gerekir (üretim iyileştirmesi).
"""

from typing import Any

import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client


def _client(url: str, headers: dict[str, str], timeout: float) -> Client:
    http = httpx2.AsyncClient(headers=headers, timeout=timeout)
    return Client(streamable_http_client(url, http_client=http), cache=None)


async def list_tools(url: str, headers: dict[str, str] | None = None, timeout: float = 10) -> list[dict[str, Any]]:
    async with _client(url, headers or {}, timeout) as c:
        tools = (await c.list_tools()).tools
    return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema or {},
             "output_schema": t.output_schema or {}} for t in tools]


async def call_tool(url: str, name: str, args: dict, headers: dict[str, str] | None = None,
                    timeout: float = 30) -> dict[str, Any]:
    """MCP CallToolResult'ı dict olarak döner (camelCase alanlarla, gateway'in diliyle aynı)."""
    async with _client(url, headers or {}, timeout) as c:
        res = await c.call_tool(name, args)
    out = res.model_dump(by_alias=True, mode="json", exclude_none=True)
    out.pop("resultType", None)
    out.setdefault("isError", False)
    return out
