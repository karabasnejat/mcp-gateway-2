"""Mock üçüncü parti (3P) MCP sunucusu: bir issue tracker ("jira" gibi; markası/arayüzü taklit edilmez).

Şirket dışı bir servisi temsil eder. Yalnızca kendi audience'ı (aud=jira) için verilmiş token'ı
kabul eder; şirket içi token (aud=mcp-gateway) ile gelen istek 401 alır. Gateway, çağıranın
token'ını IdP'de RFC 8693 ile takas edip buraya o token'ı gönderir. Issue'nun reporter'ı token'daki
kullanıcıdır, yani kimlik uçtan uca korunur.

    python -m mocks.jira_3p.server [--port 8202]
"""

import argparse
from typing import Any
import json
import logging

import httpx
import jwt
import uvicorn
from jwt.algorithms import RSAAlgorithm
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from mcpgw.common import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s jira-3p: %(message)s")
log = logging.getLogger("jira")

AUDIENCE = "jira"
mcp = MCPServer("issues", instructions="Third-party issue tracker.")

_ISSUES: dict[str, dict] = {
    "OPS-1": {"key": "OPS-1", "project": "OPS", "summary": "Cancellation fee charged twice",
              "status": "Open", "reporter": "alice", "reporter_email": "alice@corp.example"},
}
_keys: dict[str, object] = {}


def _verify(token: str) -> dict[str, Any]:
    kid = jwt.get_unverified_header(token).get("kid")
    if kid not in _keys:
        jwks = httpx.get(f"{settings.IDP_URL}/.well-known/jwks.json", timeout=5).json()
        _keys.update({k["kid"]: RSAAlgorithm.from_jwk(json.dumps(k)) for k in jwks["keys"]})
    return jwt.decode(token, _keys[kid], algorithms=["RS256"], audience=AUDIENCE, issuer=settings.JWT_ISSUER)


def _claims(ctx: Context) -> dict[str, Any]:
    auth = (ctx.headers or {}).get("authorization", "")
    return jwt.decode(auth.partition(" ")[2], options={"verify_signature": False})  # middleware doğruladı


@mcp.tool(structured_output=True)
async def create_issue(project: str, summary: str, description: str = "", ctx: Context | None = None) -> dict[str, Any]:
    """Create an issue in a project (e.g. 'OPS'). The reporter is the calling user. This creates data."""
    c = _claims(ctx)
    key = f"{project.upper()}-{len([k for k in _ISSUES if k.startswith(project.upper() + '-')]) + 1}"
    _ISSUES[key] = {"key": key, "project": project.upper(), "summary": summary, "description": description,
                    "status": "Open", "reporter": c["sub"], "reporter_email": f"{c['sub']}@corp.example",
                    "created_via": c.get("act", {}).get("sub"),
                    "on_behalf_agent": c.get("act", {}).get("act", {}).get("sub")}
    log.info("create_issue %s reporter=%s via=%s", key, c["sub"], c.get("act"))
    return _ISSUES[key]


@mcp.tool(structured_output=True)
async def get_issue(key: str) -> dict[str, Any]:
    """Get an issue by key (e.g. 'OPS-1'): summary, status, reporter."""
    if key not in _ISSUES:
        raise ValueError(f"issue {key} not found")
    return _ISSUES[key]


_inner = mcp.streamable_http_app(
    stateless_http=True, json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


async def app(scope, receive, send):
    """Her MCP isteğinde Bearer token'ı doğrular (aud=jira)."""
    if scope["type"] == "http" and scope["path"].startswith("/mcp"):
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        token = headers.get("authorization", "").partition(" ")[2]
        try:
            _verify(token)
        except Exception as e:  # noqa: BLE001
            log.warning("rejected request: %s", e)
            body = json.dumps({"error": "invalid_token", "detail": str(e)}).encode()
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"www-authenticate", b'Bearer error="invalid_token"')]})
            await send({"type": "http.response.body", "body": body})
            return
    await _inner(scope, receive, send)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8202)
    port = ap.parse_args().port
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
