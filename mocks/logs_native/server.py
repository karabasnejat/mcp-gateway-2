"""Mock 'logs' native MCP sunucusu (bir ekibin kendi yazdığı MCP sunucusu; Uber'deki MCPFx karşılığı).

Gateway'e kendini kaydettirmez; sadece registry'ye düzenli heartbeat gönderir. Crawler heartbeat'i
görünce listTools ile araçları çeker ve sanal bir proxy sunucusu oluşturur (kapalı başlar).

    python -m mocks.logs_native.server [--port 8201]
"""

import argparse
from typing import Any
import logging
import os
import threading
import time

import httpx
import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from mcpgw.common import settings
from mcpgw.common.service_token import auth_header

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s logs-native: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # 5 sn'lik heartbeat'ler logu boğmasın
log = logging.getLogger("logs")

PUBLIC_URL = os.environ.get("LOGS_NATIVE_URL", "http://127.0.0.1:8201")
HEARTBEAT_INTERVAL = float(os.environ.get("HEARTBEAT_INTERVAL", "5"))

mcp = MCPServer("logs", instructions="Search application logs of platform services.")

_LOGS = [
    {"id": "l-1", "service": "trips", "level": "ERROR", "ts": "2026-11-22T09:12:03Z",
     "message": "CancelTrip failed for t-41: trip is already COMPLETED"},
    {"id": "l-2", "service": "trips", "level": "WARN", "ts": "2026-11-22T09:13:44Z",
     "message": "slow upstream pricing call (812 ms)"},
    {"id": "l-3", "service": "users", "level": "INFO", "ts": "2026-11-22T09:15:10Z",
     "message": "profile updated by support for ayse@example.com (+90 532 111 22 33)"},
    {"id": "l-4", "service": "users", "level": "ERROR", "ts": "2026-11-22T09:20:55Z",
     "message": "notes write timeout for u-1002"},
]


def _caller(ctx: Context) -> str | None:
    return (ctx.headers or {}).get("x-caller-sub")


@mcp.tool(structured_output=True)
async def search_logs(service: str, query: str = "", level: str | None = None, limit: int = 20,
                      ctx: Context | None = None) -> dict[str, Any]:
    """Search recent log lines of a platform service (e.g. 'trips', 'users').

    Filter by free-text query (case-insensitive substring) and level (ERROR, WARN, INFO).
    Returns newest first.
    """
    items = [e for e in _LOGS if e["service"] == service
             and (not query or query.lower() in e["message"].lower())
             and (not level or e["level"] == level.upper())]
    items.sort(key=lambda e: e["ts"], reverse=True)
    log.info("search_logs service=%s caller=%s", service, _caller(ctx) if ctx else None)
    return {"total": len(items), "items": items[:limit], "served_for": _caller(ctx) if ctx else None}


@mcp.tool(structured_output=True)
async def get_log_entry(entry_id: str) -> dict[str, Any]:
    """Get a single log entry by its id (e.g. 'l-3')."""
    for e in _LOGS:
        if e["id"] == entry_id:
            return e
    raise ValueError(f"log entry {entry_id} not found")


app = mcp.streamable_http_app(
    stateless_http=True, json_response=True,
    # Docker'da Host header servis adıdır; mock için DNS rebinding korumasını kapatıyoruz
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def _heartbeat_loop() -> None:
    body = {"name": "logs", "url": f"{PUBLIC_URL}/mcp", "owner_team": "observability-team",
            "description": "Search application logs of platform services."}
    failing = False
    while True:
        try:
            # heartbeat bir kayıttır: servis kimliği mcp-registrar rolü + sahip ekip üyeliği taşımalı
            headers = auth_header("svc-logs-native", ["observability-team", "mcp-registrar"])
            httpx.post(f"{settings.REGISTRY_URL}/v1/heartbeats", json=body, headers=headers,
                       timeout=3).raise_for_status()
            if failing:
                log.info("heartbeat ok again")
            failing = False
        except httpx.HTTPError as e:
            if not failing:
                log.warning("heartbeat failed: %s", e)
            failing = True
        time.sleep(HEARTBEAT_INTERVAL)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8201)
    port = ap.parse_args().port
    threading.Thread(target=_heartbeat_loop, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
