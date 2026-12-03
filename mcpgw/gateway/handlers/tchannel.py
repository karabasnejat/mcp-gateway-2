"""Thrift / TChannel upstream handler: MCP JSON argümanları -> Thrift binary -> TChannel -> JSON.

Kod üretimi yok: registry snapshot'ındaki Thrift IDL metninden (server.config.thrift_idl) tipler
runtime'da kurulur ve idl_hash ile önbelleğe alınır. IDL değişince crawler yeni IDL'i yayınlar,
gateway restart olmadan yeni şemayla konuşur.

binding: {"service": "CreditService", "method": "getCreditHistory", "timeout": 10}
Çağrı Muttley'in TChannel dinleyicisine gider; Muttley 'service' alanından (= sunucu adı) hedefi çözer.
Kimlik ve traceparent, TChannel arg2 (uygulama header'ları) içinde taşınır.
IDL'de 'throws' ile tanımlı exception'lar isError sonuç olarak, adıyla birlikte döner.
"""

import asyncio
import json

import httpx

from mcpgw.common import settings
from mcpgw.common import thrift as tc
from mcpgw.common.models import ServerSpec, ToolSpec
from mcpgw.gateway.auth import Caller
from mcpgw.gateway.results import tool_result

_MAX_TEXT = 50_000
_idls: dict[str, tuple[str, tc.ThriftIDL]] = {}  # server -> (idl_hash, idl)


def _idl(server: ServerSpec) -> tc.ThriftIDL:
    h = server.config.get("idl_hash", "")
    cached = _idls.get(server.name)
    if cached and cached[0] == h:
        return cached[1]
    idl = tc.ThriftIDL(server.config["thrift_idl"])
    _idls[server.name] = (h, idl)
    return idl


async def invoke(client: httpx.AsyncClient, server: ServerSpec, tool: ToolSpec, args: dict, caller: Caller) -> dict:
    if "thrift_idl" not in server.config:
        return tool_result(f"server '{server.name}' has no Thrift IDL in registry", is_error=True)
    try:
        idl = _idl(server)
        m = idl.method(tool.binding["service"], tool.binding["method"])
        body = tc.encode(idl, idl.args_struct(m), args)
    except KeyError as e:
        return tool_result(f"tool binding incomplete: {e}", is_error=True)
    except tc.ThriftError as e:
        return tool_result(f"invalid arguments for {tool.binding.get('method')}: {e}", is_error=True)

    timeout = float(tool.binding.get("timeout", 10))
    req = tc.CallReq(
        service=server.name, arg1=f"{tool.binding['service']}::{m.name}".encode(),
        arg2=caller.propagation_headers(), arg3=body,
        transport={"as": "thrift", "cn": "mcp-gateway"}, ttl_ms=int(timeout * 1000),
    )
    address = settings.MUTTLEY_TCHANNEL_ADDR if settings.GW_VIA_MUTTLEY else server.upstream
    try:
        res = await tc.call(address, req, timeout=timeout)
    except tc.TChannelError as e:
        return tool_result(f"upstream TChannel error {tc.error_name(e.code)}: {e}", is_error=True)
    except (OSError, asyncio.TimeoutError) as e:
        return tool_result(f"upstream '{server.name}' unreachable: {type(e).__name__}", is_error=True)

    try:
        result = tc.decode(idl, idl.result_struct(m), res.arg3)
    except tc.ThriftError as e:
        return tool_result(f"cannot decode Thrift response: {e}", is_error=True)
    if res.code != tc.CODE_OK or "success" not in result:
        exc = next(((k, v) for k, v in result.items() if k != "success"), None)
        if exc:
            ename = next((f.type[1] for f in m.throws if f.name == exc[0]), exc[0])
            return tool_result(f"{ename}: {exc[1].get('message', exc[1])}", is_error=True)
        if not m.returns:
            return tool_result("ok", structured={})
        return tool_result("upstream returned no result", is_error=True)
    data = result["success"]
    structured = data if isinstance(data, dict) else {"result": data}
    return tool_result(json.dumps(data, ensure_ascii=False, indent=2)[:_MAX_TEXT], structured=structured)
