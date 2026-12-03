"""Native MCP sunucularına şeffaf proxy.

Gateway upstream'e bir MCP istemcisi olarak bağlanır ve tools/call'ı iletir. tools/list ise
upstream'den değil registry'den gelir: böylece owner override'ları, policy filtrelemesi ve
'kapalı başlar' kuralı native sunucular için de geçerli olur. Policy, rate limit ve redaction
protokol katmanında, diğer türlerle aynı şekilde uygulanır.

Kimlik HTTP header'ları ile taşınır; çağıranın JWT'si upstream'e İLETİLMEZ.
"""

import httpx

from mcpgw.common.mcp_client import call_tool
from mcpgw.common.models import ServerSpec, ToolSpec
from mcpgw.gateway.auth import Caller
from mcpgw.gateway.results import tool_result


def _error_text(e: BaseException) -> str:
    if isinstance(e, BaseExceptionGroup) and e.exceptions:
        return _error_text(e.exceptions[0])
    return f"{type(e).__name__}: {e}"[:300]


async def invoke(client: httpx.AsyncClient, server: ServerSpec, tool: ToolSpec, args: dict, caller: Caller,
                 *, extra_headers: dict[str, str] | None = None) -> dict:
    headers = {**caller.propagation_headers(), **(extra_headers or {})}
    try:
        return await call_tool(server.upstream, tool.binding.get("tool", tool.name), args, headers,
                               timeout=tool.binding.get("timeout", 30))
    except Exception as e:  # noqa: BLE001 - bağlantı, protokol ya da upstream JSON-RPC hatası
        return tool_result(f"upstream MCP server '{server.name}' failed: {_error_text(e)}", is_error=True)
