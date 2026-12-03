"""Yönetişim: draft -> değişiklik talebi -> maker/checker onayı -> yayın; ret; rollback; acil kapatma.

    GET  /v1/changes                    çalışma kopyası ile canlı release arasındaki diff
    POST /v1/releases                   diff'i dondurup talep oluşturur        (maker: sahip ekip / admin)
    GET  /v1/releases[/{id}]            geçmiş ve ayrıntı
    POST /v1/releases/{id}/approve      yayınlar   (checker: sahip ekipte mcp-owner; yazar onaylayamaz;
                                                    base değiştiyse 409 stale)
    POST /v1/releases/{id}/reject                  (checker)
    POST /v1/releases/{id}/rollback     o release'in snapshot'ını hedefleyen YENİ bir talep açar (checker);
                                        yayınlanması için başka bir sahibin onayı gerekir
    POST /v1/servers/{name}/emergency-disable
                                        sunucuyu canlıdan HEMEN çıkarır (admin ya da sahip), kayda geçer
    GET  /v1/snapshot                   gateway'in okuduğu: son yayınlanmış release (ETag = release id)

Talep, öneri anındaki snapshot'ı dondurur; onaylanan şey tam olarak incelenen şeydir.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select

from mcpgw.common.models import Policy, ServerSpec, Snapshot, ToolSpec
from mcpgw.registry import authz
from mcpgw.registry.authz import ADMIN, OWNER, principal
from mcpgw.registry.db import Release, Server, Tool, _now, audit, engine
from mcpgw.registry.diff import affected_servers, snapshot_diff

router = APIRouter()


def db():
    with Session(engine) as s:
        yield s


# ---------- snapshot üretimi ----------

def effective_tool(t: Tool) -> dict[str, Any]:
    """Crawler'ın değerleri + sahibin override'ları (açıklama ve JSON editörü)."""
    ov = t.overrides or {}
    return {"description": t.description_override or t.description,
            "input_schema": ov.get("input_schema") or t.input_schema,
            "binding": {**(t.binding or {}), **(ov.get("binding") or {})}}


def working_snapshot(s: Session) -> dict[str, Any]:
    """Registry tablolarından (çalışma kopyası) gateway'in göreceği snapshot'ı üretir."""
    servers = []
    for srv in s.exec(select(Server).where(Server.enabled == True).order_by(Server.name)).all():  # noqa: E712
        tools = s.exec(select(Tool).where(Tool.server_id == srv.id, Tool.enabled == True)  # noqa: E712
                       .order_by(Tool.name)).all()
        servers.append(ServerSpec(
            name=srv.name, kind=srv.kind, upstream=srv.upstream, description=srv.description,
            owner_team=srv.owner_team, tier=srv.tier, config=srv.config or {},
            policy=Policy.model_validate(srv.policy or {}),
            tools=[ToolSpec(name=t.name, **effective_tool(t)) for t in tools],
        ).model_dump(mode="json"))
    return {"servers": servers}


def live_release(s: Session) -> Release:
    return s.exec(select(Release).where(Release.status == "published").order_by(Release.id.desc())).first()


def _owner_teams(s: Session, servers: set[str], snapshots: list[dict]) -> dict[str, str]:
    teams = {}
    for name in servers:
        srv = s.exec(select(Server).where(Server.name == name)).first()
        team = srv.owner_team if srv else None
        if not team:  # silinmiş sunucu: snapshot'lardan bul
            team = next((x.get("owner_team") for snap in snapshots for x in snap.get("servers", [])
                         if x["name"] == name), "")
        teams[name] = team or ""
    return teams


def _authorize(claims: dict, teams: dict[str, str], action: str, *, decide: bool = False) -> None:
    """decide=False: maker (sahip ekip üyesi ya da admin). decide=True: checker (sahip ekipte mcp-owner)."""
    if decide:
        bad = sorted({t or "(no owner)" for t in teams.values() if not authz.can_decide(claims, t)})
        if bad:
            raise HTTPException(403, f"{claims['sub']} may not {action}: requires role {OWNER} in "
                                     f"{', '.join(bad)} (platform admins cannot bypass owner approval)")
        return
    if ADMIN in authz.groups(claims):
        return
    missing = sorted({t or "(no owner)" for t in teams.values() if not authz.can_manage(claims, t)})
    if missing:
        raise HTTPException(403, f"{claims['sub']} may not {action}: requires membership in "
                                 f"{', '.join(missing)} or {ADMIN}")


def _summary(r: Release, with_body: bool = False) -> dict:
    out = r.model_dump(exclude={"snapshot", "diff"})
    out["servers"] = sorted(affected_servers(r.diff))
    out["changes"] = len(r.diff)
    if with_body:
        out["diff"] = r.diff
    return out


# ---------- endpoint'ler ----------

@router.get("/v1/snapshot", response_model=Snapshot)
def snapshot(request: Request, response: Response, s: Session = Depends(db)):
    rel = live_release(s)
    etag = f'"{rel.id}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return Snapshot(version=rel.id, **rel.snapshot)


@router.get("/v1/changes")
def pending_changes(s: Session = Depends(db)) -> dict:
    live = live_release(s)
    diff = snapshot_diff(live.snapshot, working_snapshot(s))
    return {"live_release": live.id, "changes": diff, "servers": sorted(affected_servers(diff))}


class ProposeIn(BaseModel):
    message: str = ""


@router.post("/v1/releases", status_code=201)
def propose(body: ProposeIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    live = live_release(s)
    snap = working_snapshot(s)
    diff = snapshot_diff(live.snapshot, snap)
    if not diff:
        raise HTTPException(409, "nothing to publish: working copy equals the live release")
    _authorize(claims, _owner_teams(s, affected_servers(diff), [live.snapshot, snap]), "propose this change")
    rel = Release(status="pending", kind="change", message=body.message, author=claims["sub"],
                  base_release_id=live.id, snapshot=snap, diff=diff)
    s.add(rel)
    s.flush()
    audit(s, claims["sub"], "CHANGE_REQUESTED", f"release #{rel.id}", message=body.message,
          servers=sorted(affected_servers(diff)), changes=len(diff))
    s.commit()
    s.refresh(rel)
    return _summary(rel, with_body=True)


@router.get("/v1/releases")
def list_releases(s: Session = Depends(db)) -> list[dict]:
    return [_summary(r) for r in s.exec(select(Release).order_by(Release.id.desc())).all()]


def _get(s: Session, rid: int) -> Release:
    rel = s.get(Release, rid)
    if rel is None:
        raise HTTPException(404, f"release {rid} not found")
    return rel


@router.get("/v1/releases/{rid}")
def get_release(rid: int, s: Session = Depends(db)) -> dict:
    return _summary(_get(s, rid), with_body=True)


@router.post("/v1/releases/{rid}/approve")
def approve(rid: int, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    rel = _get(s, rid)
    if rel.status != "pending":
        raise HTTPException(409, f"release {rid} is {rel.status}")
    if claims["sub"] == rel.author:
        raise HTTPException(403, "four-eyes rule: the author cannot approve their own release")
    _authorize(claims, _owner_teams(s, affected_servers(rel.diff), [rel.snapshot]), "approve this release",
               decide=True)
    live = live_release(s)
    if rel.base_release_id != live.id:
        rel.status, rel.decided_at = "superseded", _now()
        s.add(rel)
        audit(s, claims["sub"], "CHANGE_STALE", f"release #{rid}", base=rel.base_release_id, live=live.id)
        s.commit()
        raise HTTPException(409, f"stale: proposed against release {rel.base_release_id}, live is {live.id}; "
                                 "propose again to review the current diff")
    rel.status, rel.approver, rel.decided_at = "published", claims["sub"], _now()
    s.add(rel)
    audit(s, claims["sub"], "RELEASE_PUBLISHED", f"release #{rid}", kind=rel.kind, author=rel.author,
          servers=sorted(affected_servers(rel.diff)))
    s.commit()
    s.refresh(rel)
    return _summary(rel)


class DecisionIn(BaseModel):
    reason: str = ""


@router.post("/v1/releases/{rid}/reject")
def reject(rid: int, body: DecisionIn | None = None, claims: dict = Depends(principal),
           s: Session = Depends(db)) -> dict:
    rel = _get(s, rid)
    if rel.status != "pending":
        raise HTTPException(409, f"release {rid} is {rel.status}")
    _authorize(claims, _owner_teams(s, affected_servers(rel.diff), [rel.snapshot]), "reject this release",
               decide=True)
    rel.status, rel.approver, rel.decided_at = "rejected", claims["sub"], _now()
    s.add(rel)
    audit(s, claims["sub"], "CHANGE_REJECTED", f"release #{rid}", reason=(body.reason if body else ""))
    s.commit()
    s.refresh(rel)
    return _summary(rel)


class RollbackIn(BaseModel):
    message: str = ""


@router.post("/v1/releases/{rid}/rollback", status_code=201)
def rollback(rid: int, body: RollbackIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    """Eski bir yayını hedefleyen yeni bir talep açar. Yayın için başka bir sahibin onayı gerekir."""
    target = _get(s, rid)
    if target.status != "published":  # yayınlanmış release'ler yenileri gelse de 'published' kalır
        raise HTTPException(409, f"release {rid} was never published ({target.status})")
    live = live_release(s)
    if target.id == live.id:
        raise HTTPException(409, f"release {rid} is already live")
    diff = snapshot_diff(live.snapshot, target.snapshot)
    _authorize(claims, _owner_teams(s, affected_servers(diff), [live.snapshot, target.snapshot]),
               "request a rollback", decide=True)
    rel = Release(status="pending", kind="rollback", rollback_of=target.id, author=claims["sub"],
                  base_release_id=live.id, snapshot=target.snapshot, diff=diff,
                  message=body.message or f"rollback to release {target.id}")
    s.add(rel)
    s.flush()
    audit(s, claims["sub"], "ROLLBACK_REQUESTED", f"release #{rel.id}", rollback_of=target.id)
    s.commit()
    s.refresh(rel)
    return _summary(rel, with_body=True)


class EmergencyIn(BaseModel):
    reason: str = ""


@router.post("/v1/servers/{name}/emergency-disable", status_code=201)
def emergency_disable(name: str, body: EmergencyIn, claims: dict = Depends(principal),
                      s: Session = Depends(db)) -> dict:
    """Acil kapatma: sunucuyu canlı config'ten hemen çıkarır (dört göz beklemez) ve çalışma kopyasında kapatır.

    Yalnızca platform yöneticisi ya da sahip ekipteki mcp-owner. Yeniden açmak normal talep/onay akışıyla olur.
    """
    srv = s.exec(select(Server).where(Server.name == name)).first()
    team = srv.owner_team if srv else ""
    if not (authz.is_admin(claims) or authz.can_decide(claims, team)):
        raise HTTPException(403, f"{claims['sub']} may not emergency-disable '{name}'")
    live = live_release(s)
    snap = {**live.snapshot, "servers": [x for x in live.snapshot.get("servers", []) if x["name"] != name]}
    diff = snapshot_diff(live.snapshot, snap)
    if not diff:
        raise HTTPException(409, f"server '{name}' is not live")
    rel = Release(status="published", kind="emergency", author=claims["sub"], approver=claims["sub"],
                  base_release_id=live.id, snapshot=snap, diff=diff, decided_at=_now(),
                  message=body.reason or f"emergency disable of {name}")
    s.add(rel)
    if srv:
        srv.enabled = False
        s.add(srv)
    s.flush()
    audit(s, claims["sub"], "EMERGENCY_DISABLE", name, release=rel.id, reason=body.reason)
    s.commit()
    s.refresh(rel)
    return _summary(rel, with_body=True)
