"""Access Management: uygulamalar ve uygulama x araç grant'leri.

    GET  /v1/applications                     uygulamalar + grant'leri
    POST /v1/applications                     yeni uygulama               (platform-admins)
    PUT  /v1/applications/{app}/grants        {server, tool, allowed}     (platform-admins)
    GET  /v1/access/snapshot                  gateway'in senkronladığı grant tablosu (ETag = grants_version)
    POST /v1/access/check                     {app, server, tool} -> {allowed, reason}; gateway her çağrıda sorar

Varsayılan KAPALI: grant'i olmayan uygulama hiçbir aracı göremez ve çağıramaz. Grant değişiklikleri
release beklemeden etkilidir (erişimi daraltmak hızlı olmalı) ve denetim kaydına geçer.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from mcpgw.registry import authz
from mcpgw.registry.authz import principal
from mcpgw.registry.db import Application, Grant, Server, audit, bump_version, engine, get_meta

router = APIRouter()


def db():
    with Session(engine) as s:
        yield s


def grants_by_app(s: Session) -> dict[str, dict[str, list[str]]]:
    out: dict[str, dict[str, list[str]]] = {}
    for g in s.exec(select(Grant).order_by(Grant.app, Grant.server, Grant.tool)).all():
        out.setdefault(g.app, {}).setdefault(g.server, []).append(g.tool)
    return out


def apps_for_server(s: Session, server: str) -> list[str]:
    return sorted({g.app for g in s.exec(select(Grant).where(Grant.server == server)).all()})


@router.get("/v1/applications")
def list_applications(s: Session = Depends(db)) -> list[dict]:
    grants = grants_by_app(s)
    return [{**a.model_dump(), "grants": grants.get(a.name, {})}
            for a in s.exec(select(Application).order_by(Application.display_name)).all()]


class AppIn(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{1,40}$")
    display_name: str
    owner_team: str = ""
    description: str = ""


@router.post("/v1/applications", status_code=201)
def create_application(body: AppIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    authz.require_admin(claims, "register applications")
    if s.get(Application, body.name):
        raise HTTPException(409, f"application '{body.name}' already exists")
    app = Application(**body.model_dump(), created_by=claims["sub"])
    s.add(app)
    audit(s, claims["sub"], "APPLICATION_REGISTERED", body.name, display_name=body.display_name)
    s.commit()
    return {**app.model_dump(), "grants": {}}


class GrantIn(BaseModel):
    server: str
    tool: str = "*"
    allowed: bool = True


@router.put("/v1/applications/{app}/grants")
def set_grant(app: str, body: GrantIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    authz.require_admin(claims, "change application grants")
    if not s.get(Application, app):
        raise HTTPException(404, f"application '{app}' not found")
    if not s.exec(select(Server).where(Server.name == body.server)).first():
        raise HTTPException(404, f"server '{body.server}' not found")
    g = s.exec(select(Grant).where(Grant.app == app, Grant.server == body.server, Grant.tool == body.tool)).first()
    changed = False
    if body.allowed and g is None:
        s.add(Grant(app=app, server=body.server, tool=body.tool, granted_by=claims["sub"]))
        changed = True
    elif not body.allowed and g is not None:
        s.delete(g)
        changed = True
    if changed:
        bump_version(s, "grants_version")
        audit(s, claims["sub"], "GRANT" if body.allowed else "REVOKE", f"{app} / {body.server}.{body.tool}")
    s.commit()
    return {"app": app, "grants": grants_by_app(s).get(app, {}), "version": get_meta(s, "grants_version")}


@router.get("/v1/access/snapshot")
def access_snapshot(request: Request, response: Response, s: Session = Depends(db)):
    version = get_meta(s, "grants_version")
    etag = f'"{version}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return {"version": version, "apps": grants_by_app(s)}


class CheckIn(BaseModel):
    app: str
    server: str
    tool: str


@router.post("/v1/access/check")
def access_check(body: CheckIn, s: Session = Depends(db)) -> dict:
    """Gateway'in çağrı anındaki yetki sorusu (POC'ta iç ağ uç noktası; üretimde mTLS ile korunur)."""
    if not s.get(Application, body.app):
        return {"allowed": False, "reason": f"unknown application '{body.app}'"}
    hit = s.exec(select(Grant).where(Grant.app == body.app, Grant.server == body.server,
                                     Grant.tool.in_(["*", body.tool]))).first()
    if hit is None:
        return {"allowed": False, "reason": f"no grant for {body.app} on {body.server}.{body.tool} (default deny)"}
    return {"allowed": True, "reason": f"grant {body.app} -> {body.server}.{hit.tool} by {hit.granted_by}"}
