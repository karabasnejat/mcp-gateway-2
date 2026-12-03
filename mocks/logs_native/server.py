"""Mock 'logs' native MCP sunucusu (Observability ekibi), MCPFx çerçevesiyle yazılmış.

Gateway'e kendini kaydettirmez; MCPFx düzenli heartbeat metriği yayar. AutoCrawler metriği görünce
listTools ile araçları çeker ve sanal bir proxy sunucusu oluşturur (kapalı başlar).

    python -m mocks.logs_native.server [--port 8201]
"""

import argparse
import os
from typing import Any

from mcp.server.mcpserver import Context

from mcpgw.mcpfx import MCPFxService, caller_of

fx = MCPFxService("logs", owner_team="observability-team", tier=3,
                  description="Search application logs of platform services.",
                  public_url=os.environ.get("LOGS_NATIVE_URL"))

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


@fx.tool()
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
    fx.log.info("search_logs service=%s caller=%s", service, caller_of(ctx))
    return {"total": len(items), "items": items[:limit], "served_for": caller_of(ctx)}


@fx.tool()
async def get_log_entry(entry_id: str) -> dict[str, Any]:
    """Get a single log entry by its id (e.g. 'l-3')."""
    for e in _LOGS:
        if e["id"] == entry_id:
            return e
    raise ValueError(f"log entry {entry_id} not found")


app = fx.app()

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8201)
    fx.run(ap.parse_args().port)
