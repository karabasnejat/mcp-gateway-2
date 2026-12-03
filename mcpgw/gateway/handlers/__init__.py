"""Kaynak türüne göre araç çağrısını upstream'e çeviren handler'lar.

Her handler aynı imzayı taşır:
    async def invoke(client, server: ServerSpec, tool: ToolSpec, args: dict, caller: Caller) -> dict
ve bir MCP CallToolResult (dict) döner.
"""

from mcpgw.gateway.handlers import grpc, http, native_proxy, tchannel, thirdparty

HANDLERS = {
    "http": http.invoke,
    "grpc": grpc.invoke,
    "tchannel": tchannel.invoke,
    "native": native_proxy.invoke,
    "thirdparty": thirdparty.invoke,
}
