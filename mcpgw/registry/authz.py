"""Registry yazma yetkileri (rol + sahiplik).

Kimlik IdP JWT'sinden gelir; roller ve ekipler token'daki `groups` claim'indedir.

  platform-admins   her şey
  mcp-registrar     yeni MCP sunucusu kaydedebilir, ama yalnızca ÜYESİ olduğu bir ekip adına
                    (owner_team); native heartbeat'i de bu rol gönderir
  mcp-crawler       keşfedilen sunucu/araçları upsert eder, IDL'den kalkan aracı kapatır;
                    açma, override, policy, sahiplik değiştirme YAPAMAZ
  <owner_team>      o ekibin sunucularını yönetir: aç/kapat, açıklama, policy, release öner/onayla

Okuma endpoint'leri (katalog, diff, release geçmişi) POC'ta açıktır.
"""

from fastapi import Header, HTTPException

from mcpgw.common.jwt_verify import SyncVerifier, TokenError

ADMIN = "platform-admins"
REGISTRAR = "mcp-registrar"
CRAWLER = "mcp-crawler"

verifier = SyncVerifier()


def principal(authorization: str | None = Header(None)) -> dict:
    try:
        return verifier.verify(authorization)
    except TokenError as e:
        raise HTTPException(401, f"authentication required: {e}") from e


def groups(claims: dict) -> set[str]:
    return set(claims.get("groups", []))


def is_admin(claims: dict) -> bool:
    return ADMIN in groups(claims)


def is_crawler(claims: dict) -> bool:
    return CRAWLER in groups(claims)


def can_manage(claims: dict, owner_team: str) -> bool:
    return is_admin(claims) or bool(owner_team) and owner_team in groups(claims)


def require_manage(claims: dict, owner_team: str, what: str) -> None:
    if not can_manage(claims, owner_team):
        raise HTTPException(403, f"{claims['sub']} may not {what}: requires membership in "
                                 f"'{owner_team or '(no owner)'}' or {ADMIN}")


def require_register(claims: dict, owner_team: str) -> None:
    if is_admin(claims):
        return
    if REGISTRAR not in groups(claims):
        raise HTTPException(403, f"{claims['sub']} may not register MCP servers: requires role {REGISTRAR}")
    if owner_team not in groups(claims):
        raise HTTPException(403, f"{claims['sub']} may only register servers for a team they belong to "
                                 f"(not '{owner_team}')")


def capabilities(claims: dict) -> dict:
    g = groups(claims)
    return {"sub": claims["sub"], "actor_type": claims.get("actor_type"), "groups": sorted(g),
            "is_admin": ADMIN in g, "can_register": ADMIN in g or REGISTRAR in g,
            "teams": sorted(x for x in g if x.endswith("-team"))}
