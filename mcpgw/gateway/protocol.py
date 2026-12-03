"""MCP JSON-RPC dispatcher (sunucu tarafı, stateless Streamable HTTP).

Sanal sunucular registry'den dinamik geldiği için SDK'nın sunucu sınıflarını
kullanmak yerine protokolün gereken alt kümesini burada konuşuyoruz:
initialize, ping, tools/list, tools/call ve bildirimler.

- Oturum (Mcp-Session-Id) tutulmaz; her istek bağımsızdır, gateway yatay ölçeklenir.
- 2026-07-28 "modern" istemciler önce server/discover dener; METHOD_NOT_FOUND
  alınca initialize el sıkışmasına düşerler.
"""

import json
import logging
import time
from typing import Any

import httpx

from collections import deque

from mcpgw.gateway import access
from mcpgw.gateway.auth import Caller
from mcpgw.gateway.config_sync import VirtualServer
from mcpgw.gateway.handlers import HANDLERS
from mcpgw.common import settings
from mcpgw.gateway.policy import Decision, authorize, rate_limit_for, redaction_for
from mcpgw.gateway.projection import FIELD, project_result, with_projection
from mcpgw.gateway.ratelimit import RateLimiter
from mcpgw.gateway.redact import redact_result
from mcpgw.gateway.results import tool_result
from mcpgw.gateway.telemetry import REDACTIONS, TOOL_CALLS, TOOL_LATENCY, current_trace_id, tracer
from opentelemetry.trace import Status, StatusCode

log = logging.getLogger("gateway.mcp")
audit = logging.getLogger("gateway.audit")
limiter = RateLimiter()
# Son çağrıların denetim kayıtları (Observability / Audit ekranları registry üzerinden okur)
recent_audit: deque[dict] = deque(maxlen=1000)

SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_VERSION = SUPPORTED_VERSIONS[0]

INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32600, -32601, -32602, -32603


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _err(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _mcp_tool(t) -> dict:
    schema = with_projection(t.input_schema) if settings.GW_PROJECTION else t.input_schema
    return {"name": t.name, "description": t.description, "inputSchema": schema}


def visible_tools(vs: VirtualServer, caller: Caller) -> list:
    """Çağıranın kullanabileceği araçlar (diğerleri listede hiç görünmez, bağlamı da şişirmez).

    ABAC politikası + (çağıran bir uygulama adına çalışıyorsa) uygulama x araç grant'i.
    """
    return [t for t in vs.tools.values()
            if authorize(vs.spec.policy, t.name, caller, vs.spec.owner_team).allowed
            and (not caller.app or access.store.allowed(caller.app, vs.spec.name, t.name))]


async def dispatch(msg: Any, vs: VirtualServer, caller: Caller, client: httpx.AsyncClient) -> dict | None:
    """Tek bir JSON-RPC mesajını işler. Bildirimler için None döner."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _err(msg.get("id") if isinstance(msg, dict) else None, INVALID_REQUEST, "invalid JSON-RPC request")
    if "id" not in msg:
        return None  # notifications/initialized, notifications/cancelled ...
    mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
    try:
        if method == "initialize":
            result = _initialize(vs, params)
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [_mcp_tool(t) for t in visible_tools(vs, caller)]}
        elif method == "tools/call":
            result = await _call_tool(vs, caller, params, client)
        else:
            raise RpcError(METHOD_NOT_FOUND, f"method not found: {method}")
        return {"jsonrpc": "2.0", "id": mid, "result": result}
    except RpcError as e:
        return _err(mid, e.code, e.message)
    except Exception:  # noqa: BLE001
        log.exception("unhandled error in %s", method)
        return _err(mid, INTERNAL_ERROR, "internal gateway error")


def _initialize(vs: VirtualServer, params: dict) -> dict:
    requested = params.get("protocolVersion")
    version = requested if requested in SUPPORTED_VERSIONS else DEFAULT_VERSION
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": f"mcp-gateway/{vs.spec.name}", "version": "0.1.0"},
        "instructions": vs.spec.description or None,
    }


async def _call_tool(vs: VirtualServer, caller: Caller, params: dict, client: httpx.AsyncClient) -> dict:
    name = params.get("name")
    tool = vs.tools.get(name) if isinstance(name, str) else None
    if tool is None:
        raise RpcError(INVALID_PARAMS, f"unknown tool: {name}")
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "arguments must be an object")
    return await call_tool(vs, tool, dict(args), caller, client)


async def call_tool(vs: VirtualServer, tool, args: dict, caller: Caller, client: httpx.AsyncClient) -> dict:
    """Bir aracı tüm kontrollerden geçirerek çağırır. Hem /{server}/mcp hem Omni MCP bunu kullanır.

    Sıra: projection argümanı ayrıştır -> policy -> rate limit -> zorunlu alanlar -> upstream
    -> projection -> redaction -> metrik + trace + audit.
    """
    started = time.perf_counter()
    with tracer.start_as_current_span("mcp.tools/call", attributes={
        "mcp.server": vs.spec.name, "mcp.tool": tool.name, "mcp.server.kind": vs.spec.kind,
        "enduser.id": caller.sub, "mcpgw.actor_type": caller.actor_type,
    }) as span:
        result, outcome, decision, redactions = await _execute(vs, tool, args, caller, client)
        if outcome == "ok" and result.get("isError"):
            outcome = "error"
        span.set_attribute("mcpgw.outcome", outcome)
        if outcome != "ok":
            span.set_status(Status(StatusCode.ERROR, outcome))
        trace_id = current_trace_id()

    elapsed = time.perf_counter() - started
    TOOL_CALLS.labels(vs.spec.name, tool.name, outcome).inc()
    TOOL_LATENCY.labels(vs.spec.name, tool.name).observe(elapsed)
    for kind, n in redactions.items():
        REDACTIONS.labels(vs.spec.name, kind).inc(n)
    result = {**result, "_meta": {**result.get("_meta", {}), "io.mcpgw/trace_id": trace_id}}

    record = {
        "event": "tool_call", "ts": time.time(), "request_id": caller.request_id, "trace_id": trace_id,
        "caller": caller.sub, "actor_type": caller.actor_type, "obo": caller.obo, "app": caller.app,
        "groups": caller.groups, "server": vs.spec.name, "kind": vs.spec.kind, "tool": tool.name,
        "decision": decision, "outcome": outcome, "redactions": redactions,
        "is_error": result.get("isError", False), "latency_ms": round(elapsed * 1000, 1),
    }
    recent_audit.append(record)
    audit.info(json.dumps(record, ensure_ascii=False))
    return result


async def _execute(vs: VirtualServer, tool, args: dict, caller: Caller,
                   client: httpx.AsyncClient) -> tuple[dict, str, str, dict]:
    fields = args.pop(FIELD, None)
    if fields is not None and not (isinstance(fields, list) and all(isinstance(f, str) for f in fields)):
        return tool_result(f"{FIELD} must be a list of strings", is_error=True), "ok", "-", {}

    policy = vs.spec.policy
    decision = authorize(policy, tool.name, caller, vs.spec.owner_team)
    if not decision.allowed:
        return (tool_result(f"access denied: caller '{caller.sub}' ({caller.actor_type}) may not use "
                            f"{vs.spec.name}.{tool.name}", is_error=True), "denied", decision.reason, {})

    if caller.app:  # uygulama x araç grant'i: her çağrıda canlı kontrol, registry yoksa ret
        ok, why = await access.check_live(client, caller.app, vs.spec.name, tool.name)
        if not ok:
            return (tool_result(f"access denied: application '{caller.app}' has no grant for "
                                f"{vs.spec.name}.{tool.name}", is_error=True), "denied", why, {})
        decision = Decision(True, f"{decision.reason}; {why}")

    scope, limit = rate_limit_for(policy, tool.name)
    ok, retry_after = limiter.acquire((caller.sub, vs.spec.name, scope), limit)
    if not ok:
        return (tool_result(f"rate limit exceeded ({limit.requests_per_minute}/min); "
                            f"retry after {retry_after:.1f}s", is_error=True), "rate_limited", decision.reason, {})
    missing = [k for k in tool.input_schema.get("required", []) if k not in args]
    if missing:
        return tool_result(f"missing required argument(s): {', '.join(missing)}", is_error=True), "ok", decision.reason, {}
    handler = HANDLERS.get(vs.spec.kind)
    if handler is None:
        return tool_result(f"server kind '{vs.spec.kind}' not supported yet", is_error=True), "ok", decision.reason, {}

    with tracer.start_as_current_span(f"upstream.{vs.spec.kind}", attributes={
        "server.address": vs.spec.upstream, "mcp.tool": tool.name,
    }) as span:  # traceparent bu span'in bağlamıyla upstream'e gider (Caller.propagation_headers)
        result = await handler(client, vs.spec, tool, args, caller)
        if result.get("isError"):
            span.set_status(Status(StatusCode.ERROR, "upstream error"))
    redactions: dict = {}
    if fields:  # önce kırp, sonra maskele: daha az veri taranır
        result = project_result(result, fields)
    if redaction_for(policy, tool.name, caller):
        result, counts = redact_result(result)
        redactions = dict(counts)
    return result, "ok", decision.reason, redactions
