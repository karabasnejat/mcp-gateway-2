"""RFC 8693 token exchange istemcisi + önbellek.

Aynı (çağıran token'ı, audience) için takas edilmiş token, süresi dolmadan ~30 sn öncesine kadar
yeniden kullanılır; böylece her 3P çağrısı IdP'ye gitmez.
"""

import hashlib
import time

import httpx

from mcpgw.common import settings

_cache: dict[tuple[str, str], tuple[str, float]] = {}
_SKEW = 30


class ExchangeError(Exception):
    pass


async def exchange(client: httpx.AsyncClient, subject_token: str, audience: str,
                   client_id: str = "mcp-gateway") -> str:
    key = (hashlib.sha256(subject_token.encode()).hexdigest(), audience)
    hit = _cache.get(key)
    if hit and hit[1] > time.time():
        return hit[0]
    r = await client.post(f"{settings.IDP_URL}/token-exchange", timeout=5, json={
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "subject_token": subject_token,
        "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "audience": audience, "client_id": client_id,
    })
    if r.status_code != 200:
        raise ExchangeError(f"token exchange for '{audience}' failed: HTTP {r.status_code} {r.text[:200]}")
    body = r.json()
    if len(_cache) > 10_000:
        _cache.clear()
    _cache[key] = (body["access_token"], time.time() + body.get("expires_in", 300) - _SKEW)
    return body["access_token"]
