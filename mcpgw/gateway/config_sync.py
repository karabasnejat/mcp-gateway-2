"""Registry'den config çekip bellekteki durumu atomik olarak değiştirir.

- ETag (config_version) ile değişmediyse 304 alır, hiçbir şey yapmaz.
- Registry erişilemezse son geçerli snapshot ile çalışmaya devam eder.
- Değişiklikler restart/redeploy olmadan etkili olur.
"""

import asyncio
import logging
from dataclasses import dataclass

import httpx

from mcpgw.common import settings
from mcpgw.common.models import ServerSpec, Snapshot, ToolSpec

log = logging.getLogger("gateway.sync")


@dataclass(frozen=True)
class VirtualServer:
    spec: ServerSpec
    tools: dict[str, ToolSpec]


class ConfigStore:
    def __init__(self) -> None:
        self.version = 0
        self._servers: dict[str, VirtualServer] = {}

    def get(self, name: str) -> VirtualServer | None:
        return self._servers.get(name)

    def servers(self) -> list[VirtualServer]:
        return list(self._servers.values())

    def apply(self, snap: Snapshot) -> None:
        new = {s.name: VirtualServer(spec=s, tools={t.name: t for t in s.tools}) for s in snap.servers}
        self._servers = new  # tek atama: devam eden istekler eski görünümü kullanmaya devam eder
        self.version = snap.version
        log.info("config v%d applied: %s", snap.version,
                 ", ".join(f"{n}({len(v.tools)} tools)" for n, v in new.items()) or "no servers")


async def sync_once(client: httpx.AsyncClient, store: ConfigStore) -> bool:
    headers = {"If-None-Match": f'"{store.version}"'} if store.version else {}
    r = await client.get(f"{settings.REGISTRY_URL}/v1/snapshot", headers=headers, timeout=5)
    if r.status_code == 304:
        return False
    r.raise_for_status()
    store.apply(Snapshot.model_validate(r.json()))
    return True


async def sync_forever(client: httpx.AsyncClient, store: ConfigStore) -> None:
    failing = False
    while True:
        try:
            await sync_once(client, store)
            if failing:
                log.info("registry reachable again")
            failing = False
        except Exception as e:  # noqa: BLE001 - gateway asla config yüzünden düşmemeli
            if not failing:
                log.warning("registry sync failed, serving last known config v%d: %s", store.version, e)
            failing = True
        await asyncio.sleep(settings.GW_SYNC_INTERVAL)
