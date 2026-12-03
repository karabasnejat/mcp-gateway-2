"""MCPFx: ekiplerin native MCP sunucusu yazdığı çerçeve (Uber'deki MCPFx'in mock karşılığı).

Bir ekip yalnızca araçlarını yazar; çerçeve şunları kendisi yapar:
  - Streamable HTTP (stateless, JSON) MCP endpoint'i: /mcp
  - Varlık ve hazır olma sinyali: periyodik **heartbeat metriği** (mcpfx_heartbeat). Metrik
    platformun metrik deposuna (mock: registry'nin /v1/heartbeats ingest'i) gönderilir.
    AutoCrawler bu metriği izler; yeni bir sunucu görünce listTools ile araçlarını çeker ve
    registry'de sanal bir proxy sunucusu oluşturur (kapalı başlar).
  - Prometheus /metrics: mcpfx_heartbeat_timestamp_seconds, mcpfx_tools, mcpfx_tool_calls_total

Sunucu kendini gateway'e kaydettirmez; keşif tamamen heartbeat ile olur.

    fx = MCPFxService("documents", owner_team="knowledge-team", description="...", tier=2)
    @fx.tool()
    async def search_documents(query: str) -> dict: ...
    fx.run(port=8203)
"""

import functools
import logging
import os
import threading
import time
from collections import Counter
from typing import Any, Callable

import httpx
import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from mcpgw.common import settings
from mcpgw.common.service_token import auth_header

FRAMEWORK_VERSION = "mcpfx/1.4.0"


def caller_of(ctx: Context | None) -> str | None:
    """Gateway'in taşıdığı çağıran kimliği (x-caller-sub)."""
    return ((ctx.headers or {}) if ctx else {}).get("x-caller-sub")


class MCPFxService:
    def __init__(self, name: str, *, owner_team: str, description: str, tier: int = 2,
                 public_url: str | None = None, heartbeat_interval: float | None = None) -> None:
        self.name, self.owner_team, self.description, self.tier = name, owner_team, description, tier
        self.public_url = public_url
        self.interval = heartbeat_interval or float(os.environ.get("HEARTBEAT_INTERVAL", "5"))
        self.mcp = MCPServer(name, instructions=description)
        self.calls: Counter = Counter()
        self.last_beat = 0.0
        self.log = logging.getLogger(f"mcpfx.{name}")

    def tool(self, **kw: Any) -> Callable:
        """@fx.tool(): MCPServer.tool + çağrı sayacı."""
        kw.setdefault("structured_output", True)

        def deco(fn: Callable) -> Callable:
            @functools.wraps(fn)
            async def counted(*a, **k):
                self.calls[fn.__name__] += 1
                return await fn(*a, **k)

            return self.mcp.tool(**kw)(counted)

        return deco

    def app(self):
        app = self.mcp.streamable_http_app(
            stateless_http=True, json_response=True,
            # Docker'da Host header servis adıdır; mock için DNS rebinding korumasını kapatıyoruz
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
        app.router.routes.append(Route("/metrics", self._metrics))
        app.router.routes.append(Route("/healthz", lambda r: PlainTextResponse("ok")))
        return app

    async def _metrics(self, _: Request) -> PlainTextResponse:
        try:
            tools = len(await self.mcp.list_tools())
        except Exception:  # noqa: BLE001 - metrik uç noktası asla düşmemeli
            tools = 0
        lines = [
            "# TYPE mcpfx_heartbeat_timestamp_seconds gauge",
            f'mcpfx_heartbeat_timestamp_seconds{{server="{self.name}",owner_team="{self.owner_team}"}} {self.last_beat}',
            "# TYPE mcpfx_tools gauge",
            f'mcpfx_tools{{server="{self.name}"}} {tools}',
            "# TYPE mcpfx_tool_calls_total counter",
            *[f'mcpfx_tool_calls_total{{server="{self.name}",tool="{t}"}} {n}' for t, n in self.calls.items()],
        ]
        return PlainTextResponse("\n".join(lines) + "\n")

    # --- heartbeat metriği
    def _beat_forever(self, url: str) -> None:
        body = {"name": self.name, "url": f"{url}/mcp", "owner_team": self.owner_team,
                "description": self.description, "tier": self.tier, "framework": FRAMEWORK_VERSION}
        failing = False
        while True:
            try:
                # metrik ingest de bir kayıttır: servis kimliği mcp-registrar rolü + sahip ekip üyeliği taşır
                headers = auth_header(f"svc-{self.name}", [self.owner_team, "mcp-registrar"])
                httpx.post(f"{settings.REGISTRY_URL}/v1/heartbeats", json=body, headers=headers,
                           timeout=3).raise_for_status()
                self.last_beat = time.time()
                if failing:
                    self.log.info("heartbeat ok again")
                failing = False
            except httpx.HTTPError as e:
                if not failing:
                    self.log.warning("heartbeat failed: %s", e)
                failing = True
            time.sleep(self.interval)

    def run(self, port: int) -> None:
        logging.basicConfig(level=logging.INFO, format=f"%(asctime)s %(levelname)s {self.name}-native: %(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)  # periyodik heartbeat'ler logu boğmasın
        url = self.public_url or f"http://127.0.0.1:{port}"
        threading.Thread(target=self._beat_forever, args=(url,), daemon=True).start()
        uvicorn.run(self.app(), host="0.0.0.0", port=port, log_level="warning")
