"""Uygulama x araç erişim grant'leri (Access Management).

Bir agent token'ı 'app' claim'i taşıyorsa (GenAI Studio, AkbankGPT, Credit Agent ...) ABAC politikasına
ek olarak o uygulamanın ilgili araç için açık bir grant'i olmalıdır. Varsayılan KAPALI.

İki yol:
  - Keşif (tools/list, Omni discover_*): registry'den ETag ile 2 sn'de bir senkronlanan grant tablosu
  - Çağrı (tools/call): her çağrıda registry'ye canlı sorulur (POST /v1/access/check). Böylece bir grant
    geri alındığında bir SONRAKİ çağrı reddedilir. Registry erişilemezse çağrı reddedilir (fail-closed).
"""

import asyncio
import logging

import httpx

from mcpgw.common import settings

log = logging.getLogger("gateway.access")


class AccessStore:
    def __init__(self) -> None:
        self.version = 0
        self.apps: dict[str, dict[str, list[str]]] = {}

    def allowed(self, app: str, server: str, tool: str) -> bool:
        tools = self.apps.get(app, {}).get(server, [])
        return "*" in tools or tool in tools


store = AccessStore()


async def sync_once(client: httpx.AsyncClient) -> bool:
    headers = {"If-None-Match": f'"{store.version}"'} if store.version else {}
    r = await client.get(f"{settings.REGISTRY_URL}/v1/access/snapshot", headers=headers, timeout=5)
    if r.status_code == 304:
        return False
    r.raise_for_status()
    body = r.json()
    store.apps, store.version = body["apps"], body["version"]
    log.info("access grants v%d applied: %s", store.version,
             ", ".join(f"{a}({sum(len(t) for t in s.values())})" for a, s in store.apps.items()) or "none")
    return True


async def sync_forever(client: httpx.AsyncClient) -> None:
    failing = False
    while True:
        try:
            await sync_once(client)
            failing = False
        except Exception as e:  # noqa: BLE001
            if not failing:
                log.warning("access sync failed (calls stay fail-closed): %s", e)
            failing = True
        await asyncio.sleep(settings.GW_SYNC_INTERVAL)


async def check_live(client: httpx.AsyncClient, app: str, server: str, tool: str) -> tuple[bool, str]:
    """Çağrı anında yetki kararı. Registry'ye ulaşılamazsa reddeder."""
    try:
        r = await client.post(f"{settings.REGISTRY_URL}/v1/access/check", timeout=3,
                              json={"app": app, "server": server, "tool": tool})
        r.raise_for_status()
        body = r.json()
        return bool(body["allowed"]), body.get("reason", "")
    except (httpx.HTTPError, ValueError, KeyError) as e:
        return False, f"access check unavailable, failing closed ({type(e).__name__})"
