"""Gelen isteğin kimliğini doğrular ve Caller'a çevirir.

JWKS, IdP'den async çekilir ve önbelleğe alınır; bilinmeyen bir `kid` görülürse
(ör. IdP yeniden başladı) en fazla 10 sn'de bir yeniden çekilir.
"""

import json
import logging
import time
import uuid
from dataclasses import dataclass, field

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

from mcpgw.common import settings
from mcpgw.gateway.telemetry import inject_headers

log = logging.getLogger("gateway.auth")


@dataclass
class Caller:
    sub: str
    actor_type: str  # human | service | agent
    groups: list[str] = field(default_factory=list)
    obo: str | None = None  # agent kimin adına çalışıyor
    app: str | None = None  # agent hangi kayıtlı uygulama adına (genai-studio, akbankgpt ...)
    token: str | None = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def propagation_headers(self) -> dict[str, str]:
        """Upstream'e taşınan kimlik header'ları (Uber'de Muttley bu işi yapıyor)."""
        h = {"x-caller-sub": self.sub, "x-actor-type": self.actor_type, "x-request-id": self.request_id}
        if self.obo:
            h["x-on-behalf-of"] = self.obo
        if self.app:
            h["x-caller-app"] = self.app
        if self.groups:
            h["x-caller-groups"] = ",".join(self.groups)
        return inject_headers(h)  # W3C traceparent: gateway ve backend aynı trace'te


ANONYMOUS = Caller(sub="anonymous", actor_type="human")


class AuthError(Exception):
    pass


class Authenticator:
    def __init__(self, client: httpx.AsyncClient):
        self._client = client
        self._keys: dict[str, object] = {}
        self._last_fetch = 0.0

    async def _refresh_jwks(self) -> None:
        if time.monotonic() - self._last_fetch < 10 and self._keys:
            return
        self._last_fetch = time.monotonic()
        r = await self._client.get(f"{settings.IDP_URL}/.well-known/jwks.json", timeout=5)
        r.raise_for_status()
        self._keys = {k["kid"]: RSAAlgorithm.from_jwk(json.dumps(k)) for k in r.json()["keys"]}
        log.info("JWKS refreshed: %d key(s)", len(self._keys))

    async def authenticate(self, authorization: str | None) -> Caller:
        if not authorization:
            if settings.GW_AUTH_REQUIRED:
                raise AuthError("missing bearer token")
            return ANONYMOUS
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise AuthError("expected 'Authorization: Bearer <token>'")
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError as e:
            raise AuthError(f"malformed token: {e}") from e
        if kid not in self._keys:
            try:
                await self._refresh_jwks()
            except httpx.HTTPError as e:
                raise AuthError(f"cannot fetch JWKS: {e}") from e
        key = self._keys.get(kid)
        if key is None:
            raise AuthError("unknown signing key")
        try:
            claims = jwt.decode(token, key, algorithms=["RS256"], audience=settings.JWT_AUDIENCE,
                                issuer=settings.JWT_ISSUER)
        except jwt.PyJWTError as e:
            raise AuthError(f"invalid token: {e}") from e
        return Caller(sub=claims["sub"], actor_type=claims.get("actor_type", "human"),
                      groups=list(claims.get("groups", [])), obo=claims.get("obo"), app=claims.get("app"),
                      token=token)
