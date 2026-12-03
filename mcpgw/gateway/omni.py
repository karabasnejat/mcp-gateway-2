"""Omni MCP: tek bir endpoint (/omni/mcp) üzerinden artımlı keşif.

Yüzlerce sunucuyu tek tek bağlamak bağlamı (context) doldurur. Omni yalnızca dört araç sunar;
ajan önce arar, sonra ihtiyacı olan aracın şemasını alır ve çağırır:

  discover_servers(query?)          çağıranın erişebildiği sunucular, sorguya göre sıralı
  discover_tools(server, query?)    bir sunucunun (çağıranın görebildiği) araçları, şemasız
  get_tool_schema(server, tool)     tek bir aracın inputSchema'sı
  invoke_tool(server, tool, arguments)

Erişim kontrolü, rate limit, projection, redaction ve audit sıradan çağrılarla birebir aynıdır
(protocol.call_tool). Çağıranın göremediği sunucu/araç hiçbir yanıtta görünmez.
"""

import json
import re
from typing import Any

import httpx

from mcpgw.gateway.auth import Caller
from mcpgw.gateway.config_sync import ConfigStore, VirtualServer
from mcpgw.gateway.protocol import (
    DEFAULT_VERSION, INTERNAL_ERROR, INVALID_PARAMS, INVALID_REQUEST, METHOD_NOT_FOUND, SUPPORTED_VERSIONS,
    _err, _mcp_tool, call_tool, log, visible_tools,
)
from mcpgw.gateway.results import tool_result

NAME = "omni"

TOOLS = [
    {"name": "discover_servers",
     "description": "Search the MCP servers you can use. Returns server names, what they do and how many tools "
                    "they have. Start here, then call discover_tools on the best match.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "What you want to do, e.g. 'cancel a ride' or 'search logs'"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10}}}},
    {"name": "discover_tools",
     "description": "List the tools of one server (names and descriptions, no schemas). "
                    "Then call get_tool_schema for the one you need.",
     "inputSchema": {"type": "object", "required": ["server"], "properties": {
         "server": {"type": "string"}, "query": {"type": "string", "description": "Optional filter"}}}},
    {"name": "get_tool_schema",
     "description": "Get the input JSON schema of one tool, so you can call it with invoke_tool.",
     "inputSchema": {"type": "object", "required": ["server", "tool"], "properties": {
         "server": {"type": "string"}, "tool": {"type": "string"}}}},
    {"name": "invoke_tool",
     "description": "Call a tool of a server. 'arguments' must match get_tool_schema. Add '_fields' to the "
                    "arguments to get only some fields of the result.",
     "inputSchema": {"type": "object", "required": ["server", "tool"], "properties": {
         "server": {"type": "string"}, "tool": {"type": "string"},
         "arguments": {"type": "object", "default": {}}}}},
]


def _tokens(s: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", s.lower()) if len(t) > 1]


def _score(vs: VirtualServer, tools: list, q: list[str]) -> float:
    if not q:
        return 0.0
    name, desc = _tokens(vs.spec.name), _tokens(vs.spec.description)
    tnames = [w for t in tools for w in _tokens(t.name)]
    tdescs = [w for t in tools for w in _tokens(t.description)]
    score = 0.0
    for w in q:
        score += 3 * sum(x.startswith(w) for x in name) + 2 * sum(x.startswith(w) for x in tnames)
        score += 1 * sum(x.startswith(w) for x in desc) + 0.5 * sum(x.startswith(w) for x in tdescs)
    return score


def _ok(data: dict) -> dict:
    return tool_result(json.dumps(data, ensure_ascii=False, indent=2), structured=data)


def _server(store: ConfigStore, caller: Caller, name: Any) -> tuple[VirtualServer | None, list]:
    vs = store.get(name) if isinstance(name, str) else None
    tools = visible_tools(vs, caller) if vs else []
    return (vs, tools) if tools else (None, [])  # erişemediği sunucu "yok" sayılır


async def _call(store: ConfigStore, caller: Caller, name: str, args: dict, client: httpx.AsyncClient) -> dict:
    if name == "discover_servers":
        q = _tokens(str(args.get("query") or ""))
        rows = []
        for vs in store.servers():
            tools = visible_tools(vs, caller)
            if tools:
                rows.append((_score(vs, tools, q), vs, tools))
        if q:
            rows = [r for r in rows if r[0] > 0]
        rows.sort(key=lambda r: (-r[0], r[1].spec.name))
        limit = int(args.get("limit") or 10)
        return _ok({"servers": [{"name": vs.spec.name, "description": vs.spec.description, "kind": vs.spec.kind,
                                 "tools": len(tools)} for _, vs, tools in rows[:limit]], "total": len(rows)})
    if name == "discover_tools":
        vs, tools = _server(store, caller, args.get("server"))
        if not vs:
            return tool_result(f"unknown server: {args.get('server')} (use discover_servers)", is_error=True)
        q = _tokens(str(args.get("query") or ""))
        if q:
            tools = [t for t in tools if any(w in _tokens(t.name + " " + t.description) for w in q)]
        return _ok({"server": vs.spec.name, "tools": [{"name": t.name, "description": t.description} for t in tools]})
    if name == "get_tool_schema":
        vs, tools = _server(store, caller, args.get("server"))
        tool = next((t for t in tools if t.name == args.get("tool")), None)
        if not tool:
            return tool_result(f"unknown tool: {args.get('server')}.{args.get('tool')}", is_error=True)
        return _ok({"server": vs.spec.name, **_mcp_tool(tool)})
    if name == "invoke_tool":
        vs, tools = _server(store, caller, args.get("server"))
        tool = next((t for t in tools if t.name == args.get("tool")), None) if vs else None
        if not tool:
            # Var ama çağıranın erişimi yoksa: doğrudan endpoint ile tutarlı olarak policy'den geçir;
            # reddedilir ve ret audit log'a yazılır (keşif araçları ise onu hiç göstermez)
            vs_any = store.get(args.get("server")) if isinstance(args.get("server"), str) else None
            if vs_any and args.get("tool") in vs_any.tools:
                return await call_tool(vs_any, vs_any.tools[args["tool"]], dict(args.get("arguments") or {}), caller, client)
            return tool_result(f"unknown tool: {args.get('server')}.{args.get('tool')}", is_error=True)
        arguments = args.get("arguments") or {}
        if not isinstance(arguments, dict):
            return tool_result("arguments must be an object", is_error=True)
        return await call_tool(vs, tool, dict(arguments), caller, client)
    raise ValueError(name)


async def dispatch(msg: Any, store: ConfigStore, caller: Caller, client: httpx.AsyncClient) -> dict | None:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _err(msg.get("id") if isinstance(msg, dict) else None, INVALID_REQUEST, "invalid JSON-RPC request")
    if "id" not in msg:
        return None
    mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
    try:
        if method == "initialize":
            v = params.get("protocolVersion")
            result = {"protocolVersion": v if v in SUPPORTED_VERSIONS else DEFAULT_VERSION,
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "mcp-gateway/omni", "version": "0.1.0"},
                      "instructions": "One endpoint for every MCP server you are allowed to use. "
                                      "discover_servers -> discover_tools -> get_tool_schema -> invoke_tool."}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = params.get("name")
            if name not in {t["name"] for t in TOOLS}:
                return _err(mid, INVALID_PARAMS, f"unknown tool: {name}")
            args = params.get("arguments") or {}
            result = await _call(store, caller, name, args if isinstance(args, dict) else {}, client)
        else:
            return _err(mid, METHOD_NOT_FOUND, f"method not found: {method}")
        return {"jsonrpc": "2.0", "id": mid, "result": result}
    except Exception:  # noqa: BLE001
        log.exception("omni error in %s", method)
        return _err(mid, INTERNAL_ERROR, "internal gateway error")
