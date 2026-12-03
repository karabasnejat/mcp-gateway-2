"""Registry yazma yetkileri: maker/checker rolleri + ekip sahipliği.

Kimlik IdP JWT'sinden gelir; roller ve ekipler token'daki `groups` claim'indedir.

  <owner_team>       o ekibin sunucuları üzerinde MAKER işleri: kayıt (mcp-registrar ile), tarama,
                     araç açma/kapama, açıklama/şema düzenleme, policy, değişiklik talebi (release önerisi)
  mcp-owner          (CHECKER) ekip üyeliğiyle birlikte: diff inceleme, onay/ret, rollback talebi.
                     Kendi oluşturduğu talebi onaylayamaz (dört göz).
  mcp-developer      maker rolü (bilgilendirici; maker işleri için ekip üyeliği yeterlidir)
  mcp-registrar      yeni MCP sunucusu kaydı / heartbeat, yalnızca üyesi olduğu ekip adına
  mcp-crawler        keşfedilen sunucu/araçları upsert eder, IDL'den kalkan aracı kapatır;
                     açma, override, policy, sahiplik değiştirme YAPAMAZ
  platform-admins    (AI Platform) ekip ve uygulama yönetimi, uygulama x araç grant'leri, acil kapatma,
                     her ekip adına maker işleri. Sahip ekibin ONAYINI ATLAYAMAZ (release onaylayamaz).

Okuma endpoint'leri (katalog, diff, release geçmişi) POC'ta açıktır.
"""

from fastapi import Header, HTTPException

from mcpgw.common.jwt_verify import SyncVerifier, TokenError

ADMIN = "platform-admins"
REGISTRAR = "mcp-registrar"
CRAWLER = "mcp-crawler"
OWNER = "mcp-owner"
DEVELOPER = "mcp-developer"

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
    """Maker: sahip ekip üyesi ya da platform yöneticisi."""
    return is_admin(claims) or bool(owner_team) and owner_team in groups(claims)


def can_decide(claims: dict, owner_team: str) -> bool:
    """Checker: sahip ekipte mcp-owner rolü. Platform yöneticisi sahip onayını atlayamaz."""
    g = groups(claims)
    return OWNER in g and bool(owner_team) and owner_team in g


def require_manage(claims: dict, owner_team: str, what: str) -> None:
    if not can_manage(claims, owner_team):
        raise HTTPException(403, f"{claims['sub']} may not {what}: requires membership in "
                                 f"'{owner_team or '(no owner)'}' or {ADMIN}")


def require_admin(claims: dict, what: str) -> None:
    if not is_admin(claims):
        raise HTTPException(403, f"{claims['sub']} may not {what}: requires {ADMIN}")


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
    teams = sorted(x for x in g if x.endswith("-team"))
    return {"sub": claims["sub"], "actor_type": claims.get("actor_type"), "app": claims.get("app"),
            "groups": sorted(g), "is_admin": ADMIN in g, "can_register": ADMIN in g or REGISTRAR in g,
            "is_owner": OWNER in g, "teams": teams,
            "role": "admin" if ADMIN in g else "owner" if OWNER in g else "developer" if teams else
                    "agent" if claims.get("actor_type") == "agent" else "viewer"}
