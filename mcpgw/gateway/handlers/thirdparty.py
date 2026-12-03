"""Üçüncü parti MCP sunucuları: native proxy + kimlik takası.

Çağıranın şirket içi token'ı (aud=mcp-gateway) dışarı asla gönderilmez. Bunun yerine IdP'de
RFC 8693 token exchange ile aynı kullanıcı için, yalnızca o 3P audience'ında geçerli, kısa ömürlü
bir token alınır ve upstream'e o gönderilir. Audience, registry'de server.config.audience'tadır.
"""

import httpx

from mcpgw.common.models import ServerSpec, ToolSpec
from mcpgw.common.token_exchange import ExchangeError, exchange
from mcpgw.gateway.auth import Caller
from mcpgw.gateway.handlers import native_proxy
from mcpgw.gateway.results import tool_result


async def invoke(client: httpx.AsyncClient, server: ServerSpec, tool: ToolSpec, args: dict, caller: Caller) -> dict:
    audience = server.config.get("audience")
    if not audience:
        return tool_result(f"third-party server '{server.name}' has no audience configured", is_error=True)
    if not caller.token:
        return tool_result("third-party tools require an authenticated user token", is_error=True)
    try:
        token = await exchange(client, caller.token, audience)
    except (ExchangeError, httpx.HTTPError) as e:
        return tool_result(f"could not obtain credentials for '{server.name}': {e}", is_error=True)
    return await native_proxy.invoke(client, server, tool, args, caller,
                                     extra_headers={"Authorization": f"Bearer {token}"})
