"""Mock Identity Provider.

- POST /token: istenen kimlik için RS256 imzalı JWT verir (yalnızca geliştirme amaçlı, doğrulama yok).
- GET  /.well-known/jwks.json: gateway'in imza doğrulaması için public key.

Token claim'leri:
  sub         çağıranın kimliği (kullanıcı, servis veya agent id'si)
  actor_type  human | service | agent
  groups      ABAC için gruplar
  obo         agent bir kullanıcı adına çalışıyorsa o kullanıcının id'si (on-behalf-of)

  app         agent hangi kayıtlı uygulama adına çalışıyor (genai-studio, akbankgpt ...); gateway
              uygulama x araç grant'lerini buna göre uygular

POST /token-exchange: RFC 8693 token exchange (3P sunucular için).
"""

import json
import time
import uuid
from typing import Literal

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm
from pydantic import BaseModel, Field

from mcpgw.common import settings

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_KID = uuid.uuid4().hex[:12]

app = FastAPI(title="mock-idp")


class TokenRequest(BaseModel):
    sub: str
    actor_type: Literal["human", "service", "agent"] = "human"
    groups: list[str] = Field(default_factory=list)
    on_behalf_of: str | None = None
    app: str | None = None  # agent'ın bağlı olduğu kayıtlı uygulama (client application)
    ttl_seconds: int = 3600


@app.post("/token")
def issue_token(req: TokenRequest) -> dict:
    now = int(time.time())
    claims = {
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "sub": req.sub,
        "actor_type": req.actor_type,
        "groups": req.groups,
        "iat": now,
        "exp": now + req.ttl_seconds,
        "jti": uuid.uuid4().hex,
    }
    if req.on_behalf_of:
        claims["obo"] = req.on_behalf_of
    if req.app:
        claims["app"] = req.app
    token = jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": _KID})
    return {"access_token": token, "token_type": "Bearer", "expires_in": req.ttl_seconds}


TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
# Hangi istemci hangi audience için token takası yapabilir (mock: tek istemci, sabit liste)
EXCHANGE_CLIENTS = {"mcp-gateway": {"jira"}}
EXCHANGE_TTL = 900


class ExchangeRequest(BaseModel):
    grant_type: str = TOKEN_EXCHANGE
    subject_token: str
    subject_token_type: str = ACCESS_TOKEN_TYPE
    audience: str
    client_id: str = "mcp-gateway"


@app.post("/token-exchange")
def token_exchange(req: ExchangeRequest) -> dict:
    """RFC 8693 token exchange: iç token -> 3P servis için kısa ömürlü, dar audience'lı token.

    Kimlik (sub, actor_type, groups, obo) korunur; takası yapan istemci `act` claim'ine yazılır.
    Gerçek bir IdP'de istemci kimlik doğrulaması (client secret / mTLS) da gerekir.
    """
    from fastapi import HTTPException

    if req.grant_type != TOKEN_EXCHANGE or req.subject_token_type != ACCESS_TOKEN_TYPE:
        raise HTTPException(400, {"error": "unsupported_grant_type"})
    if req.audience not in EXCHANGE_CLIENTS.get(req.client_id, set()):
        raise HTTPException(403, {"error": "invalid_target", "detail": f"{req.client_id} may not mint {req.audience}"})
    try:
        sub_claims = jwt.decode(req.subject_token, _KEY.public_key(), algorithms=["RS256"],
                                audience=settings.JWT_AUDIENCE, issuer=settings.JWT_ISSUER)
    except jwt.PyJWTError as e:
        raise HTTPException(400, {"error": "invalid_request", "detail": f"subject_token: {e}"}) from e
    now = int(time.time())
    claims = {k: sub_claims[k] for k in ("actor_type", "groups", "app") if k in sub_claims}
    if sub_claims.get("obo"):
        # Delegation: konu (sub) son kullanıcıdır; agent ve gateway aktör zincirinde (act) yer alır
        claims["sub"] = sub_claims["obo"]
        act = {"sub": req.client_id, "act": {"sub": sub_claims["sub"], "actor_type": sub_claims.get("actor_type")}}
    else:
        claims["sub"] = sub_claims["sub"]
        act = {"sub": req.client_id}
    claims.update(iss=settings.JWT_ISSUER, aud=req.audience, iat=now, jti=uuid.uuid4().hex,
                  exp=min(sub_claims["exp"], now + EXCHANGE_TTL), act=act)
    token = jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": _KID})
    return {"access_token": token, "issued_token_type": ACCESS_TOKEN_TYPE, "token_type": "Bearer",
            "expires_in": claims["exp"] - now}


@app.get("/.well-known/jwks.json")
def jwks() -> dict:
    jwk = json.loads(RSAAlgorithm.to_jwk(_KEY.public_key()))
    jwk.update(kid=_KID, use="sig", alg="RS256")
    return {"keys": [jwk]}


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
