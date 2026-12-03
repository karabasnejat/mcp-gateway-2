"""Servis kimlikleri için token (mock IdP'den, client-credentials benzeri).

Crawler, native sunucuların heartbeat'i ve seed bu token'larla registry'ye yazar.
Gerçek bir kurulumda bu, IdP'de client-credentials akışıdır; burada mock IdP isteneni verir.
"""

import threading
import time

import httpx

from mcpgw.common import settings

_cache: dict[tuple, tuple[str, float]] = {}
_lock = threading.Lock()


def service_token(sub: str, groups: list[str], actor_type: str = "service", ttl: int = 3600) -> str:
    key = (sub, tuple(sorted(groups)), actor_type)
    with _lock:
        hit = _cache.get(key)
        if hit and hit[1] > time.time():
            return hit[0]
    r = httpx.post(f"{settings.IDP_URL}/token", timeout=5,
                   json={"sub": sub, "actor_type": actor_type, "groups": groups, "ttl_seconds": ttl})
    r.raise_for_status()
    tok = r.json()["access_token"]
    with _lock:
        _cache[key] = (tok, time.time() + ttl - 60)
    return tok


def auth_header(sub: str, groups: list[str], actor_type: str = "service") -> dict[str, str]:
    return {"Authorization": f"Bearer {service_token(sub, groups, actor_type)}"}


CRAWLER_GROUPS = ["mcp-crawler"]
