"""Yönetişim: draft -> öneri -> dört göz onayı -> yayın; ret; rollback.

    GET  /v1/changes                 çalışma kopyası ile canlı release arasındaki diff
    POST /v1/releases                diff'i dondurup öneri oluşturur          (auth: sahip ekip / platform-admins)
    GET  /v1/releases[/{id}]         geçmiş ve ayrıntı
    POST /v1/releases/{id}/approve   yayınlar (yazar onaylayamaz; base değiştiyse 409)
    POST /v1/releases/{id}/reject
    POST /v1/releases/{id}/rollback  o release'in snapshot'ını YENİ bir release olarak hemen yayınlar
                                     (acil durum: tek kişi yeterli, ama sahip/admin olmalı ve kayda geçer)
    GET  /v1/snapshot                gateway'in okuduğu: son yayınlanmış release (ETag = release id)

Yetki: çağıranın token'ındaki gruplar, etkilenen her sunucunun owner_team'ini içermeli
ya da çağıran 'platform-admins' grubunda olmalı.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlmodel import Session, select

from mcpgw.common.models import Policy, ServerSpec, Snapshot, ToolSpec
from mcpgw.registry.authz import ADMIN, principal
from mcpgw.registry.db import Release, Server, Tool, _now, engine
from mcpgw.registry.diff import affected_servers, snapshot_diff

router = APIRouter()
ADMIN_GROUP = ADMIN


def db():
    with Session(engine) as s:
        yield s


# ---------- snapshot üretimi ----------

def working_snapshot(s: Session) -> dict[str, Any]:
    """Registry tablolarından (çalışma kopyası) gateway'in göreceği snapshot'ı üretir."""
    servers = []
    for srv in s.exec(select(Server).where(Server.enabled == True).order_by(Server.name)).all():  # noqa: E712
        tools = s.exec(select(Tool).where(Tool.server_id == srv.id, Tool.enabled == True)  # noqa: E712
                       .order_by(Tool.name)).all()
        servers.append(ServerSpec(
            name=srv.name, kind=srv.kind, upstream=srv.upstream, description=srv.description,
            owner_team=srv.owner_team, config=srv.config or {}, policy=Policy.model_validate(srv.policy or {}),
            tools=[ToolSpec(name=t.name, description=t.description_override or t.description,
                            input_schema=t.input_schema, binding=t.binding) for t in tools],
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


def _authorize(claims: dict, teams: dict[str, str], action: str) -> None:
    groups = set(claims.get("groups", []))
    if ADMIN_GROUP in groups:
        return
    missing = sorted({t or "(no owner)" for t in teams.values() if not t or t not in groups})
    if missing:
        raise HTTPException(403, f"{claims['sub']} may not {action}: requires membership in "
                                 f"{', '.join(missing)} or {ADMIN_GROUP}")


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
    _authorize(claims, _owner_teams(s, affected_servers(rel.diff), [rel.snapshot]), "approve this release")
    live = live_release(s)
    if rel.base_release_id != live.id:
        rel.status, rel.decided_at = "superseded", _now()
        s.add(rel)
        s.commit()
        raise HTTPException(409, f"stale: proposed against release {rel.base_release_id}, live is {live.id}; "
                                 "propose again to review the current diff")
    rel.status, rel.approver, rel.decided_at = "published", claims["sub"], _now()
    s.add(rel)
    s.commit()
    s.refresh(rel)
    return _summary(rel)


@router.post("/v1/releases/{rid}/reject")
def reject(rid: int, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    rel = _get(s, rid)
    if rel.status != "pending":
        raise HTTPException(409, f"release {rid} is {rel.status}")
    _authorize(claims, _owner_teams(s, affected_servers(rel.diff), [rel.snapshot]), "reject this release")
    rel.status, rel.approver, rel.decided_at = "rejected", claims["sub"], _now()
    s.add(rel)
    s.commit()
    s.refresh(rel)
    return _summary(rel)


class RollbackIn(BaseModel):
    message: str = ""


@router.post("/v1/releases/{rid}/rollback", status_code=201)
def rollback(rid: int, body: RollbackIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    target = _get(s, rid)
    if target.status != "published":  # yayınlanmış release'ler yenileri gelse de 'published' kalır
        raise HTTPException(409, f"release {rid} was never published ({target.status})")
    live = live_release(s)
    if target.id == live.id:
        raise HTTPException(409, f"release {rid} is already live")
    diff = snapshot_diff(live.snapshot, target.snapshot)
    _authorize(claims, _owner_teams(s, affected_servers(diff), [live.snapshot, target.snapshot]), "roll back")
    rel = Release(status="published", kind="rollback", rollback_of=target.id, author=claims["sub"],
                  approver=claims["sub"], base_release_id=live.id, snapshot=target.snapshot, diff=diff,
                  message=body.message or f"rollback to release {target.id}", decided_at=_now())
    s.add(rel)
    s.commit()
    s.refresh(rel)
    return _summary(rel, with_body=True)
