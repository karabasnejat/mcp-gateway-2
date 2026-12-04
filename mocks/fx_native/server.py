"""Mock 'fx-markets' native MCP sunucusu (Hazine & Piyasalar ekibi).

MCPFx kullanmayan, ekibin kendi yazdığı sade bir MCP sunucusu: heartbeat göndermez, bu yüzden
AutoCrawler onu kendiliğinden bulamaz. Hazine ekibi portaldan kaydeder (Sunucu kaydet → Native MCP,
URL); crawler bir sonraki turda listTools ile araçlarını çeker. Kurlar sentetiktir.

    python -m mocks.fx_native.server [--port 8204]
"""

import argparse
import logging
from typing import Any

import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s fx-native: %(message)s")
log = logging.getLogger("fx")

mcp = MCPServer("fx-markets", instructions="FX rates, deposit rates and market notes of the Treasury team.")

_RATES = {"USDTRY": (41.82, 42.31), "EURTRY": (48.67, 49.25), "GBPTRY": (55.93, 56.70), "XAUTRY": (5320.0, 5395.0)}
_DEPOSIT = {"TRY": [{"term_days": 32, "rate": 44.0}, {"term_days": 92, "rate": 42.5}],
            "USD": [{"term_days": 32, "rate": 1.25}], "EUR": [{"term_days": 32, "rate": 0.75}]}


def _caller(ctx: Context | None) -> str | None:
    return ((ctx.headers or {}) if ctx else {}).get("x-caller-sub")


@mcp.tool(structured_output=True)
async def get_fx_rate(pair: str, ctx: Context | None = None) -> dict[str, Any]:
    """Get the bank's current buy and sell rate for a currency pair, e.g. USDTRY, EURTRY, XAUTRY."""
    p = pair.upper().replace("/", "")
    if p not in _RATES:
        raise ValueError(f"unknown pair {pair}; use one of {', '.join(_RATES)}")
    buy, sell = _RATES[p]
    log.info("get_fx_rate %s caller=%s", p, _caller(ctx))
    return {"pair": p, "buy": buy, "sell": sell, "spread": round(sell - buy, 4), "as_of": "2026-12-04T09:30:00+03:00",
            "served_for": _caller(ctx)}


@mcp.tool(structured_output=True)
async def list_fx_rates() -> dict[str, Any]:
    """List all quoted currency pairs with buy and sell rates."""
    return {"rates": [{"pair": k, "buy": b, "sell": s} for k, (b, s) in _RATES.items()]}


@mcp.tool(structured_output=True)
async def get_deposit_rates(currency: str = "TRY") -> dict[str, Any]:
    """Get time deposit interest rates by term for a currency (TRY, USD, EUR)."""
    c = currency.upper()
    return {"currency": c, "rates": _DEPOSIT.get(c, [])}


app = mcp.streamable_http_app(stateless_http=True, json_response=True,
                              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8204)
    uvicorn.run(app, host="0.0.0.0", port=ap.parse_args().port, log_level="warning")
