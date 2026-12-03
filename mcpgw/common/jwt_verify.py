"""Senkron JWT doğrulayıcı (registry gibi senkron servisler için). JWKS önbelleğe alınır."""

import json
import threading
import time

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

from mcpgw.common import settings


class TokenError(Exception):
    pass


class SyncVerifier:
    def __init__(self, audience: str = settings.JWT_AUDIENCE) -> None:
        self.audience = audience
        self._keys: dict[str, object] = {}
        self._last = 0.0
        self._lock = threading.Lock()

    def _refresh(self) -> None:
        with self._lock:
            if self._keys and time.monotonic() - self._last < 10:
                return
            self._last = time.monotonic()
            r = httpx.get(f"{settings.IDP_URL}/.well-known/jwks.json", timeout=5)
            r.raise_for_status()
            self._keys = {k["kid"]: RSAAlgorithm.from_jwk(json.dumps(k)) for k in r.json()["keys"]}

    def verify(self, authorization: str | None) -> dict:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise TokenError("missing bearer token")
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            if kid not in self._keys:
                self._refresh()
            key = self._keys.get(kid)
            if key is None:
                raise TokenError("unknown signing key")
            return jwt.decode(token, key, algorithms=["RS256"], audience=self.audience, issuer=settings.JWT_ISSUER)
        except (jwt.PyJWTError, httpx.HTTPError) as e:
            raise TokenError(str(e)) from e
