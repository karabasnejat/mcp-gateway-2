"""Access Management: uygulamalar ve uygulama x araç grant'leri.

    GET  /v1/applications                     uygulamalar + grant'leri
    POST /v1/applications                     yeni uygulama               (platform-admins)
    PUT  /v1/applications/{app}/grants        {server, tool, allowed}     (platform-admins)
    GET  /v1/access/snapshot                  gateway'in senkronladığı grant tablosu (ETag = grants_version)
    POST /v1/access/check                     {app, server, tool} -> {allowed, reason}; gateway her çağrıda sorar
    GET  /v1/access/requests                  erişim talepleri
    POST /v1/access/requests                  {app, server, tool, reason}  (uygulamanın sahip ekibi)
    POST /v1/access/requests/{id}/approve|reject                          (platform-admins, talep eden değil)

Varsayılan KAPALI: grant'i olmayan uygulama hiçbir aracı göremez ve çağıramaz. Grant değişiklikleri
release beklemeden etkilidir (erişimi daraltmak hızlı olmalı) ve denetim kaydına geçer.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from mcpgw.registry import authz
from mcpgw.registry.authz import principal
from mcpgw.registry.db import (
    AccessRequest, Application, Grant, Server, _now, audit, bump_version, engine, get_meta,
)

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


def _add_grant(s: Session, app: str, server: str, tool: str, actor: str) -> bool:
    if s.exec(select(Grant).where(Grant.app == app, Grant.server == server, Grant.tool == tool)).first():
        return False
    s.add(Grant(app=app, server=server, tool=tool, granted_by=actor))
    bump_version(s, "grants_version")
    audit(s, actor, "GRANT", f"{app} / {server}.{tool}")
    return True


# ---------- erişim talepleri: uygulama sahibi ister, platform yöneticisi karar verir ----------

class AccessRequestIn(BaseModel):
    app: str
    server: str
    tool: str = "*"
    reason: str = ""


@router.get("/v1/access/requests")
def list_access_requests(s: Session = Depends(db)) -> list[dict]:
    return [r.model_dump() for r in s.exec(select(AccessRequest).order_by(AccessRequest.id.desc()).limit(200)).all()]


@router.post("/v1/access/requests", status_code=201)
def request_access(body: AccessRequestIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    app = s.get(Application, body.app)
    if app is None:
        raise HTTPException(404, f"application '{body.app}' not found")
    if not (authz.is_admin(claims) or (app.owner_team and app.owner_team in authz.groups(claims))):
        raise HTTPException(403, f"{claims['sub']} may not request access for '{body.app}': "
                                 f"requires membership in '{app.owner_team}'")
    if not s.exec(select(Server).where(Server.name == body.server)).first():
        raise HTTPException(404, f"server '{body.server}' not found")
    dup = s.exec(select(AccessRequest).where(AccessRequest.app == body.app, AccessRequest.server == body.server,
                                             AccessRequest.tool == body.tool, AccessRequest.status == "pending")).first()
    if dup:
        raise HTTPException(409, f"a pending request already exists (#{dup.id})")
    req = AccessRequest(**body.model_dump(), requested_by=claims["sub"])
    s.add(req)
    s.flush()
    audit(s, claims["sub"], "ACCESS_REQUESTED", f"{body.app} / {body.server}.{body.tool}", request=req.id,
          reason=body.reason)
    s.commit()
    s.refresh(req)
    return req.model_dump()


class DecideIn(BaseModel):
    note: str = ""


@router.post("/v1/access/requests/{rid}/{decision}")
def decide_access(rid: int, decision: str, body: DecideIn | None = None, claims: dict = Depends(principal),
                  s: Session = Depends(db)) -> dict:
    if decision not in ("approve", "reject"):
        raise HTTPException(404, "unknown decision")
    authz.require_admin(claims, "decide access requests")
    req = s.get(AccessRequest, rid)
    if req is None:
        raise HTTPException(404, f"access request {rid} not found")
    if req.status != "pending":
        raise HTTPException(409, f"access request {rid} is {req.status}")
    if req.requested_by == claims["sub"]:
        raise HTTPException(403, "four-eyes rule: the requester cannot decide their own access request")
    req.status = "approved" if decision == "approve" else "rejected"
    req.decided_by, req.decided_at, req.decision_note = claims["sub"], _now(), (body.note if body else "")
    s.add(req)
    if req.status == "approved":
        _add_grant(s, req.app, req.server, req.tool, claims["sub"])
    audit(s, claims["sub"], "ACCESS_APPROVED" if req.status == "approved" else "ACCESS_REJECTED",
          f"{req.app} / {req.server}.{req.tool}", request=rid)
    s.commit()
    s.refresh(req)
    return req.model_dump()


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
