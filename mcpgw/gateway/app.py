"""MCP Gateway (data plane).

Registry'deki her enabled sunucu için bir sanal MCP endpoint'i sunar:
    POST /{server}/mcp   (Streamable HTTP, stateless, JSON cevap)

İstek akışı: AuthN -> sanal sunucuyu bul -> JSON-RPC dispatch -> handler -> upstream
"""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from mcpgw.gateway.auth import Authenticator, AuthError
from mcpgw.gateway.config_sync import ConfigStore, sync_forever, sync_once
from mcpgw.gateway import access, omni, telemetry
from mcpgw.gateway.protocol import recent_audit
from mcpgw.gateway.telemetry import AUTH_FAILURES, CONFIG_VERSION, metrics_payload
from mcpgw.gateway.protocol import dispatch

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # 2 sn'lik snapshot poll'ları logu boğmasın
log = logging.getLogger("gateway")

store = ConfigStore()


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = httpx.AsyncClient()
    app.state.client = client
    app.state.auth = Authenticator(client)
    try:
        await sync_once(client, store)
        await access.sync_once(client)
    except Exception as e:  # noqa: BLE001
        log.warning("initial registry sync failed (will retry): %s", e)
    tasks = [asyncio.create_task(sync_forever(client, store)), asyncio.create_task(access.sync_forever(client))]
    yield
    for t in tasks:
        t.cancel()
    await client.aclose()


app = FastAPI(title="mcp-gateway", lifespan=lifespan)


def _unauthorized(msg: str) -> JSONResponse:
    return JSONResponse({"error": "unauthorized", "detail": msg}, status_code=401,
                        headers={"WWW-Authenticate": 'Bearer realm="mcp-gateway"'})


@app.post("/{server}/mcp")
async def mcp_endpoint(server: str, request: Request):
    try:
        caller = await request.app.state.auth.authenticate(request.headers.get("authorization"))
    except AuthError as e:
        AUTH_FAILURES.inc()
        return _unauthorized(str(e))

    client = request.app.state.client
    if server == omni.NAME:  # tüm sunucular için tek endpoint, artımlı keşif
        handle = lambda m: omni.dispatch(m, store, caller, client)  # noqa: E731
    else:
        vs = store.get(server)
        if vs is None:
            return JSONResponse({"error": "not_found", "detail": f"no enabled MCP server '{server}'"}, status_code=404)
        handle = lambda m: dispatch(m, vs, caller, client)  # noqa: E731

    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
                            status_code=400)

    if isinstance(body, list):  # eski istemciler için batch desteği
        out = [r for m in body if (r := await handle(m)) is not None]
        return JSONResponse(out) if out else Response(status_code=202)
    resp = await handle(body)
    return Response(status_code=202) if resp is None else JSONResponse(resp)


@app.get("/{server}/mcp")
async def mcp_get(server: str):
    # Sunucudan istemciye SSE akışı sunmuyoruz (stateless). Spec buna 405 ile izin verir.
    return Response(status_code=405, headers={"Allow": "POST"})


@app.delete("/{server}/mcp")
async def mcp_delete(server: str):
    return Response(status_code=405, headers={"Allow": "POST"})


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    CONFIG_VERSION.set(store.version)
    body, ctype = metrics_payload()
    return Response(body, media_type=ctype)


@app.get("/debug/traces")
def debug_traces(trace_id: str | None = None, limit: int = 50) -> list[dict]:
    spans = [s for s in telemetry.recent.spans if trace_id is None or s["trace_id"] == trace_id]
    return spans[-limit:]


@app.get("/debug/audit")
def debug_audit(limit: int = 200) -> list[dict]:
    """Son araç çağrılarının denetim kayıtları (en yeni önce)."""
    return list(recent_audit)[-limit:][::-1]


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True, "config_version": store.version, "access_version": access.store.version}


@app.get("/debug/servers")
def debug_servers() -> dict:
    return {"config_version": store.version,
            "servers": {s.spec.name: sorted(s.tools) for s in store.servers()}}
