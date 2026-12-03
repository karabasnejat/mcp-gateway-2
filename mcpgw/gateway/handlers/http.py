"""HTTP (REST) upstream handler: MCP argümanları -> path / query / body.

binding örneği:
    {"method": "POST", "path": "/users/{user_id}/notes",
     "query_params": [], "body_params": ["note"], "timeout": 10}

- path_params, path'teki {placeholder}'lardan çıkarılır.
- body_params verilmezse POST/PUT/PATCH için kalan tüm argümanlar body olur.
"""

import json
import re
from urllib.parse import quote

import httpx

from mcpgw.common import settings
from mcpgw.common.models import ServerSpec, ToolSpec
from mcpgw.gateway.auth import Caller
from mcpgw.gateway.results import tool_result

_MAX_TEXT = 50_000


async def invoke(client: httpx.AsyncClient, server: ServerSpec, tool: ToolSpec, args: dict, caller: Caller) -> dict:
    b = tool.binding
    method = b.get("method", "GET").upper()
    path: str = b["path"]
    path_params = re.findall(r"{(\w+)}", path)
    query_params: list[str] = b.get("query_params", [])

    missing = [p for p in path_params if args.get(p) in (None, "")]
    if missing:
        return tool_result(f"missing required argument(s): {', '.join(missing)}", is_error=True)
    for p in path_params:
        path = path.replace("{" + p + "}", quote(str(args[p]), safe=""))

    query = {k: args[k] for k in query_params if args.get(k) is not None}
    rest = {k: v for k, v in args.items() if k not in path_params and k not in query_params}
    body = None
    if "body_params" in b:
        body = {k: args[k] for k in b["body_params"] if k in args} or None
    elif method in ("POST", "PUT", "PATCH"):
        body = rest or None

    headers = caller.propagation_headers()
    if settings.GW_VIA_MUTTLEY:
        # Uber'deki gibi: backend'e doğrudan değil, service mesh (Muttley) üzerinden; hedef servis adından çözülür
        base = settings.MUTTLEY_HTTP_URL
        headers.update({"Rpc-Service": server.name, "Rpc-Caller": "mcp-gateway", "Rpc-Procedure": f"{method} {b['path']}"})
    else:
        base = server.upstream
    try:
        r = await client.request(method, base.rstrip("/") + path, params=query, json=body,
                                 headers=headers, timeout=b.get("timeout", 10))
    except httpx.HTTPError as e:
        return tool_result(f"upstream '{server.name}' unreachable: {type(e).__name__}", is_error=True)

    try:
        data = r.json()
        text = json.dumps(data, ensure_ascii=False, indent=2)
    except ValueError:
        data, text = None, r.text
    text = text[:_MAX_TEXT]

    if r.status_code >= 400:
        return tool_result(f"upstream returned HTTP {r.status_code}: {text}", is_error=True)
    return tool_result(text, structured=data if isinstance(data, dict) else None)
