"""Auto Discovery: AutoCrawler (Cadence workflow) çalıştırmaları, 'Scan now' sinyali, OpenAPI önizleme.

    POST /v1/discovery/runs             crawler workflow geçmişini yazar         (mcp-crawler)
    GET  /v1/discovery/runs             son çalıştırmalar (Cadence olay geçmişiyle)
    POST /v1/discovery/scan             'Scan now' sinyali                       (maker / admin)
    POST /v1/discovery/claim            crawler sinyali alır ve sıfırlar        (mcp-crawler)
    POST /v1/discovery/openapi/preview  yapıştırılan OpenAPI belgesinden aday araçlar (kayıt yapmaz)

Keşif asla yayın değildir: bulunan araçlar kapalı başlar, sahibi açıp talep açmalıdır.
"""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from mcpgw.crawler.openapi_source import drafts_from_openapi
from mcpgw.crawler.enrich import template_description
from mcpgw.registry import authz
from mcpgw.registry.authz import principal
from mcpgw.registry.db import DiscoveryRun, audit, engine, get_meta, set_meta

router = APIRouter()


def db():
    with Session(engine) as s:
        yield s


class RunIn(BaseModel):
    workflow_id: str
    run_id: str
    trigger: str = "cron"
    status: str = "completed"
    started_at: datetime
    finished_at: datetime | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)
    results: dict[str, Any] = Field(default_factory=dict)


@router.post("/v1/discovery/runs", status_code=201)
def record_run(body: RunIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    if not authz.is_crawler(claims):
        raise HTTPException(403, "only the crawler records discovery runs")
    run = DiscoveryRun(**body.model_dump())
    s.add(run)
    new = sum(r.get("new", 0) for r in body.results.values() if isinstance(r, dict))
    if new or body.status != "completed" or body.trigger != "cron":
        audit(s, claims["sub"], "DISCOVERY_RUN", body.run_id, trigger=body.trigger, status=body.status, new_tools=new)
    # eski çalıştırmaları buda (son 200)
    old = s.exec(select(DiscoveryRun).order_by(DiscoveryRun.id.desc()).offset(200)).all()
    for r in old:
        s.delete(r)
    s.commit()
    return {"id": run.id}


@router.get("/v1/discovery/runs")
def list_runs(limit: int = 20, s: Session = Depends(db)) -> dict:
    runs = s.exec(select(DiscoveryRun).order_by(DiscoveryRun.id.desc()).limit(limit)).all()
    return {"scan_requested": bool(get_meta(s, "scan_requested")), "runs": [r.model_dump() for r in runs]}


@router.post("/v1/discovery/scan", status_code=202)
def request_scan(claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    caps = authz.capabilities(claims)
    if not (caps["is_admin"] or caps["teams"]):
        raise HTTPException(403, f"{claims['sub']} may not trigger discovery (team member or admin)")
    set_meta(s, "scan_requested", 1)
    audit(s, claims["sub"], "DISCOVERY_SCAN_REQUESTED", "AutoCrawlerWorkflow")
    s.commit()
    return {"signal": "scan_now", "status": "queued"}


@router.post("/v1/discovery/claim")
def claim_scan(claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    if not authz.is_crawler(claims):
        raise HTTPException(403, "only the crawler can claim scan signals")
    requested = bool(get_meta(s, "scan_requested"))
    if requested:
        set_meta(s, "scan_requested", 0)
        s.commit()
    return {"scan": requested}


class PreviewIn(BaseModel):
    spec: dict[str, Any]


@router.post("/v1/discovery/openapi/preview")
def openapi_preview(body: PreviewIn, claims: dict = Depends(principal)) -> dict:
    try:
        drafts = drafts_from_openapi(body.spec)
    except Exception as e:  # noqa: BLE001 - kullanıcının yapıştırdığı belge
        raise HTTPException(422, f"cannot parse OpenAPI document: {type(e).__name__}: {e}") from e
    return {"candidates": [{
        "name": d.name, "method": d.binding.get("method"), "path": d.binding.get("path"),
        "description": template_description(d), "input_schema": d.input_schema, "binding": d.binding,
        "mutating": d.mutating,
    } for d in drafts]}
