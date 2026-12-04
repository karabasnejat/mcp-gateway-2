"""Yönetim portalının okuma uç noktaları ve geliştirme proxy'leri.

    GET  /v1/tools                  tüm araçlar + yaşam döngüsü durumu (published/draft/pending/disabled)
    GET  /v1/personas               demo kimlikleri (UI'daki kişi değiştirici)
    POST /v1/playground/rpc         seçilen kimlikle gateway'e JSON-RPC (yalnızca geliştirme); trace + audit döner
    GET  /v1/observability          gateway'in son çağrı denetim kayıtları + Muttley istatistikleri
    GET  /v1/platform/health        bileşen sağlığı ve config dağıtım durumu
    GET  /v1/audit                  kontrol düzlemi denetim kayıtları

Playground ve kişi değiştirme REGISTRY_DEV_LOGIN=false ile kapanır; gerçek kurulumda SSO kullanılır.
"""

import asyncio
import os
import time
from datetime import timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from mcpgw.common import settings
from mcpgw.common.personas import BY_KEY, PERSONAS, TEAMS, token_request
from mcpgw.registry.access import grants_by_app
from mcpgw.registry.db import AuditEvent, DiscoveryRun, Release, Server, Tool, _now, engine, get_meta
from mcpgw.registry.diff import snapshot_diff
from mcpgw.registry.releases import effective_tool, live_release, working_snapshot

router = APIRouter()
MUTTLEY_URL = os.environ.get("MUTTLEY_HTTP_URL", settings.MUTTLEY_HTTP_URL)


def db():
    with Session(engine) as s:
        yield s


# ---------- araç yaşam döngüsü ----------

@router.get("/v1/tools")
def list_tools(s: Session = Depends(db)) -> list[dict]:
    """Her araç için durum:
    published  canlıda ve çalışma kopyasıyla aynı
    pending    bekleyen bir değişiklik talebinde
    draft      çalışma kopyasında canlıdan farklı (yeni açılmış, düzenlenmiş ya da kapatılmış)
    disabled   ne canlıda ne çalışma kopyasında açık (keşfedilmiş ama onaylanmamış araçlar dahil)
    """
    live = live_release(s)
    live_tools = {(x["name"], t["name"]) for x in live.snapshot.get("servers", []) for t in x.get("tools", [])}
    changed: set[tuple[str, str]] = set()
    for d in snapshot_diff(live.snapshot, working_snapshot(s)):
        if d.get("tool"):
            changed.add((d["server"], d["tool"]))
        elif d["op"] in ("server_removed", "server_added"):
            view = d.get("before") or d.get("after") or {}
            changed |= {(d["server"], t) for t in view.get("tools", [])}
    pending: dict[tuple[str, str], int] = {}
    for rel in s.exec(select(Release).where(Release.status == "pending")).all():
        for d in rel.diff:
            if d.get("tool"):
                pending[(d["server"], d["tool"])] = rel.id
    grants = grants_by_app(s)
    out = []
    for srv in s.exec(select(Server).order_by(Server.name)).all():
        for t in s.exec(select(Tool).where(Tool.server_id == srv.id).order_by(Tool.name)).all():
            key = (srv.name, t.name)
            # sunucu taslakta kapalıyken açılan araç snapshot'a girmez ama yine de bir taslaktır
            status = ("pending" if key in pending else "draft" if key in changed
                      else "published" if key in live_tools else "draft" if t.enabled else "disabled")
            apps = sorted(a for a, servers in grants.items()
                          if "*" in servers.get(srv.name, []) or t.name in servers.get(srv.name, []))
            out.append({
                "server": srv.name, "server_kind": srv.kind, "owner_team": srv.owner_team, "tier": srv.tier,
                "name": t.name, "status": status, "enabled": t.enabled, "live": key in live_tools,
                "pending_release": pending.get(key), "origin": t.origin, "apps": apps,
                "description_source": t.description_source, **effective_tool(t),
                "has_overrides": bool(t.overrides or t.description_override), "updated_at": t.updated_at,
            })
    return out


# ---------- kimlikler ----------

@router.get("/v1/personas")
def personas() -> list[dict]:
    return PERSONAS if settings.REGISTRY_DEV_LOGIN else []


@router.get("/v1/teams")
def teams(s: Session = Depends(db)) -> list[dict]:
    """Ekipler: sahip oldukları sunucular, araçlar ve üyeleri (demo kimliklerinden)."""
    servers = s.exec(select(Server)).all()
    out = []
    for key, t in TEAMS.items():
        own = [x for x in servers if x.owner_team == key]
        tools = [tl for x in own for tl in s.exec(select(Tool).where(Tool.server_id == x.id)).all()]
        out.append({"key": key, **t, "servers": sorted(x.name for x in own),
                    "tools": len(tools), "tools_enabled": sum(1 for tl in tools if tl.enabled),
                    "members": [{"key": p["key"], "name": p["name"], "title": p["title"], "role": p["role"]}
                                for p in PERSONAS if p["team"] == key and p["actor_type"] == "human"]})
    return out


async def _persona_token(client: httpx.AsyncClient, key: str) -> str:
    p = BY_KEY.get(key)
    if p is None:
        raise HTTPException(404, f"unknown persona '{key}'")
    r = await client.post(f"{settings.IDP_URL}/token", json=token_request(p, ttl=600), timeout=5)
    r.raise_for_status()
    return r.json()["access_token"]


# ---------- playground ----------

class RpcIn(BaseModel):
    persona: str
    server: str  # sanal sunucu adı ya da "omni"
    message: dict[str, Any]


@router.post("/v1/playground/rpc")
async def playground_rpc(body: RpcIn) -> dict:
    """Seçilen demo kimliğiyle gateway'e gerçek bir MCP JSON-RPC isteği atar ve izini toplar."""
    if not settings.REGISTRY_DEV_LOGIN:
        raise HTTPException(404, "playground disabled")
    async with httpx.AsyncClient() as client:
        token = await _persona_token(client, body.persona)
        started = time.perf_counter()
        try:
            r = await client.post(f"{settings.GATEWAY_URL}/{body.server}/mcp", json=body.message, timeout=60,
                                  headers={"Authorization": f"Bearer {token}",
                                           "Accept": "application/json, text/event-stream"})
        except httpx.HTTPError as e:
            raise HTTPException(502, f"gateway unreachable: {type(e).__name__}") from e
        elapsed = round((time.perf_counter() - started) * 1000, 1)
        try:
            resp = r.json()
        except ValueError:
            resp = {"raw": r.text}
        trace_id = (((resp.get("result") or {}).get("_meta") or {}).get("io.mcpgw/trace_id")
                    if isinstance(resp, dict) else None)
        spans, audit_rec = [], None
        if trace_id:
            await asyncio.sleep(0.05)  # span'ler bittiğinde işlenir
            spans = (await client.get(f"{settings.GATEWAY_URL}/debug/traces", params={"trace_id": trace_id})).json()
            audit_rec = next((a for a in (await client.get(f"{settings.GATEWAY_URL}/debug/audit",
                                                           params={"limit": 50})).json()
                              if a.get("trace_id") == trace_id), None)
    return {"http_status": r.status_code, "latency_ms": elapsed, "response": resp, "trace_id": trace_id,
            "spans": spans, "audit": audit_rec}


# ---------- gözlemlenebilirlik ----------

async def _get_json(client: httpx.AsyncClient, url: str, **params) -> Any:
    try:
        r = await client.get(url, params=params, timeout=3)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError):
        return None


@router.get("/v1/observability")
async def observability(limit: int = 200) -> dict:
    async with httpx.AsyncClient() as client:
        calls, mesh = await asyncio.gather(_get_json(client, f"{settings.GATEWAY_URL}/debug/audit", limit=limit),
                                           _get_json(client, f"{MUTTLEY_URL}/debug/routes"))
    return {"calls": calls or [], "muttley": mesh}


@router.get("/v1/platform/health")
async def platform_health(s: Session = Depends(db)) -> dict:
    live = live_release(s)
    last_run = s.exec(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())).first()
    async with httpx.AsyncClient() as client:
        idp, gw, mesh = await asyncio.gather(
            _get_json(client, f"{settings.IDP_URL}/healthz"), _get_json(client, f"{settings.GATEWAY_URL}/healthz"),
            _get_json(client, f"{MUTTLEY_URL}/healthz"))
    run_age = None
    if last_run:
        ts = last_run.finished_at or last_run.started_at
        ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        run_age = round((_now() - ts).total_seconds())
    gw_version = (gw or {}).get("config_version")
    return {
        "live_release": live.id, "grants_version": get_meta(s, "grants_version"),
        "components": [
            {"name": "Registry (control plane)", "key": "registry", "ok": True},
            {"name": "Proxy Gateway (data plane)", "key": "gateway", "ok": gw is not None,
             "detail": f"config v{gw_version}" if gw else "unreachable"},
            {"name": "Identity provider", "key": "idp", "ok": idp is not None},
            {"name": "Muttley (service mesh)", "key": "muttley", "ok": mesh is not None},
            {"name": "AutoCrawler (Cadence)", "key": "crawler", "ok": run_age is not None and run_age < 120,
             "detail": f"last run {run_age}s ago" if run_age is not None else "no runs yet"},
        ],
        "gateways": [{"name": "gateway-01", "config_version": gw_version,
                      "access_version": (gw or {}).get("access_version"),
                      "in_sync": gw_version == live.id, "reachable": gw is not None}],
    }


@router.get("/v1/audit")
def audit_log(limit: int = 200, s: Session = Depends(db)) -> list[dict]:
    rows = s.exec(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)).all()
    return [r.model_dump() for r in rows]
