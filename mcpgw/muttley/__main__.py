"""Muttley (Uber'in service mesh sidecar'ı) mock'u.

Gateway IDL-backed çağrıları (REST, gRPC, Thrift/TChannel) doğrudan backend'e değil Muttley'e yapar.
Muttley hedef servisi **servis adından** çözer (service discovery) ve isteği iletir; böylece gateway
mevcut servisler arası yönlendirmeyi ve politikaları miras alır, backend'lerde hiçbir şey değişmez.

Dinleyiciler:
  HTTP      :8300   header 'Rpc-Service: <servis>' -> upstream REST servisi (path ve header'lar aynen)
  gRPC      :8301   metadata 'rpc-service' -> upstream gRPC (ham bayt proxy, şema bilmez)
  TChannel  :8302   call req frame'indeki 'service' alanı -> upstream TChannel

Yönlendirme tablosu servis kataloğundan (idl/catalog.yaml) okunur ve dosya değiştikçe yenilenir.
Native ve 3P MCP sunucuları Muttley'den geçmez (gateway onlara MCP proxy'si olarak bağlanır).

    python -m mcpgw.muttley
"""

import asyncio
import logging
import os
import re
import time
from collections import Counter
from pathlib import Path

import grpc
import httpx
import uvicorn
import yaml
from fastapi import FastAPI, Request, Response

from mcpgw.common import thrift as tc

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s muttley: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("muttley")

ROOT = Path(__file__).resolve().parents[2]
CATALOG = Path(os.environ.get("CRAWLER_CATALOG", ROOT / "idl" / "catalog.yaml"))
HTTP_PORT = int(os.environ.get("MUTTLEY_HTTP_PORT", "8300"))
GRPC_PORT = int(os.environ.get("MUTTLEY_GRPC_PORT", "8301"))
TCHANNEL_PORT = int(os.environ.get("MUTTLEY_TCHANNEL_PORT", "8302"))
MESH_KINDS = {"http", "grpc", "tchannel"}
REGISTRY_URL = os.environ.get("REGISTRY_URL", "http://127.0.0.1:8002")
_ENV = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


class Routes:
    """Servis adı -> (protokol, adres). Katalog dosyası değişince yeniden yüklenir."""

    def __init__(self) -> None:
        self._mtime = 0.0
        self.table: dict[str, tuple[str, str]] = {}
        # Ekiplerin portaldan kaydettiği (katalogda olmayan) servisler: registry'den 3 sn'de bir öğrenilir
        self.registered: dict[str, tuple[str, str]] = {}
        self.stats: Counter = Counter()
        self.errors: Counter = Counter()
        self.started = time.time()

    def _load(self) -> None:
        mtime = CATALOG.stat().st_mtime
        if mtime == self._mtime:
            return
        data = yaml.safe_load(CATALOG.read_text(encoding="utf-8")) or {}
        table = {}
        for svc in data.get("services", []):
            if svc.get("kind") in MESH_KINDS:
                up = _ENV.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), str(svc["upstream"]))
                table[svc["name"]] = (svc["kind"], up)
        self.table, self._mtime = table, mtime
        log.info("routing table: %s", ", ".join(f"{k}->{v[1]}" for k, v in table.items()))

    def resolve(self, service: str, kind: str) -> str | None:
        self._load()
        hit = self.table.get(service) or self.registered.get(service)
        if hit is None or hit[0] != kind:
            self.errors[(service, kind)] += 1
            return None
        self.stats[(service, kind)] += 1
        return hit[1]


routes = Routes()


async def _discover_registered() -> None:
    """Service discovery: registry'ye elle kaydedilmiş IDL-backed servisleri yönlendirme tablosuna ekler."""
    while True:
        try:
            r = await _client.get(f"{REGISTRY_URL}/v1/servers", timeout=3)
            r.raise_for_status()
            new = {s["name"]: (s["kind"], s["upstream"]) for s in r.json()
                   if s.get("source") == "manual" and s["kind"] in MESH_KINDS}
            if new != routes.registered:
                log.info("registered services: %s", ", ".join(f"{k}->{v[1]}" for k, v in new.items()) or "none")
            routes.registered = new
        except (httpx.HTTPError, ValueError):
            pass
        await asyncio.sleep(3)

# ---------------------------------------------------------------- HTTP

app = FastAPI(title="muttley")
_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "rpc-service", "accept-encoding"}
_client: httpx.AsyncClient | None = None


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.get("/debug/routes")
def debug_routes() -> dict:
    routes._load()
    return {
        "listeners": {"http": HTTP_PORT, "grpc": GRPC_PORT, "tchannel": TCHANNEL_PORT},
        "routes": [{"service": k, "protocol": v[0], "upstream": v[1], "source": "catalog"} for k, v in sorted(routes.table.items())]
                  + [{"service": k, "protocol": v[0], "upstream": v[1], "source": "registry"}
                     for k, v in sorted(routes.registered.items()) if k not in routes.table],
        "requests": [{"service": s, "protocol": k, "count": n} for (s, k), n in sorted(routes.stats.items())],
        "errors": [{"service": s, "protocol": k, "count": n} for (s, k), n in sorted(routes.errors.items())],
        "uptime_seconds": round(time.time() - routes.started),
    }


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def proxy(path: str, request: Request) -> Response:
    service = request.headers.get("rpc-service")
    if not service:
        return Response("missing Rpc-Service header", status_code=400)
    upstream = routes.resolve(service, "http")
    if upstream is None:
        return Response(f"muttley: no HTTP route for service '{service}'", status_code=503)
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
    headers["rpc-caller"] = request.headers.get("rpc-caller", "unknown")
    try:
        r = await _client.request(request.method, f"{upstream.rstrip('/')}/{path}", params=request.query_params,
                                  content=await request.body(), headers=headers, timeout=30)
    except httpx.HTTPError as e:
        return Response(f"muttley: upstream '{service}' unreachable: {type(e).__name__}", status_code=503)
    out_headers = {k: v for k, v in r.headers.items() if k.lower() not in _HOP | {"content-encoding"}}
    return Response(r.content, status_code=r.status_code, headers=out_headers)


# ---------------------------------------------------------------- gRPC (ham bayt proxy)

_channels: dict[str, grpc.aio.Channel] = {}


class _GrpcProxy(grpc.GenericRpcHandler):
    def service(self, details: grpc.HandlerCallDetails):
        method = details.method

        async def unary(request: bytes, context: grpc.aio.ServicerContext) -> bytes:
            md = {k: v for k, v in (context.invocation_metadata() or ())}
            service = md.get("rpc-service", "")
            upstream = routes.resolve(service, "grpc")
            if upstream is None:
                await context.abort(grpc.StatusCode.UNAVAILABLE, f"muttley: no gRPC route for service '{service}'")
            ch = _channels.get(upstream) or _channels.setdefault(upstream, grpc.aio.insecure_channel(upstream))
            fwd = tuple((k, v) for k, v in md.items()
                        if not k.startswith((":", "grpc-")) and k not in ("user-agent", "rpc-service"))
            call = ch.unary_unary(method, request_serializer=None, response_deserializer=None)
            try:
                return await call(request, metadata=fwd + (("rpc-caller", md.get("rpc-caller", "unknown")),),
                                  timeout=context.time_remaining() or 30)
            except grpc.aio.AioRpcError as e:
                await context.abort(e.code(), e.details() or "")

        return grpc.unary_unary_rpc_method_handler(unary)


# ---------------------------------------------------------------- TChannel

async def _tchannel_conn(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            fr = await tc.read_frame(reader)
            if fr.type == tc.INIT_REQ:
                writer.write(tc.init_frame(tc.INIT_RES, fr.id, f"0.0.0.0:{TCHANNEL_PORT}", "muttley").pack())
            elif fr.type == tc.CALL_REQ:
                writer.write((await _tchannel_forward(fr)).pack())
            else:
                writer.write(tc.error_frame(fr.id, tc.ERR_BAD_REQUEST, f"unsupported frame {fr.type}").pack())
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()


async def _tchannel_forward(fr: tc.Frame) -> tc.Frame:
    try:
        req = tc.CallReq.parse(fr.payload)
    except tc.ThriftError as e:
        return tc.error_frame(fr.id, tc.ERR_BAD_REQUEST, str(e))
    upstream = routes.resolve(req.service, "tchannel")
    if upstream is None:
        return tc.error_frame(fr.id, tc.ERR_DECLINED, f"muttley: no TChannel route for service '{req.service}'")
    req.arg2 = {**req.arg2, "rpc-caller": req.transport.get("cn", "unknown")}
    try:
        res = await tc.call(upstream, req, timeout=req.ttl_ms / 1000)
    except tc.TChannelError as e:
        return tc.error_frame(fr.id, e.code, str(e))
    except (OSError, asyncio.TimeoutError) as e:
        return tc.error_frame(fr.id, 0x07, f"muttley: upstream '{req.service}' unreachable: {type(e).__name__}")
    return res.pack(fr.id)


# ---------------------------------------------------------------- main

async def main() -> None:
    global _client
    _client = httpx.AsyncClient()
    gserver = grpc.aio.server()
    gserver.add_generic_rpc_handlers((_GrpcProxy(),))
    gserver.add_insecure_port(f"0.0.0.0:{GRPC_PORT}")
    await gserver.start()
    tserver = await asyncio.start_server(_tchannel_conn, "0.0.0.0", TCHANNEL_PORT)
    discovery = asyncio.create_task(_discover_registered())
    log.info("listening: http :%d, grpc :%d, tchannel :%d", HTTP_PORT, GRPC_PORT, TCHANNEL_PORT)
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=HTTP_PORT, log_level="warning"))
    try:
        await server.serve()
    finally:
        discovery.cancel()
        tserver.close()
        await gserver.stop(1)
        await _client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
