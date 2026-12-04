"""AutoCrawler: IDL registry'yi ve servis sinyallerini tarar, registry'yi günceller.

Uber'deki gibi bir Cadence cron workflow'u olarak çalışır (mcpgw/crawler/cadence.py). Her çalıştırma:
  1. ScanIDLRegistry           servis kataloğu (idl/catalog.yaml: proto, thrift, openapi, 3P mcp)
  2. QueryHeartbeatMetrics     MCPFx heartbeat metriği taze olan native sunucular
  3. ListManualRegistrations   UI/API ile elle kaydedilmiş sunucular
  4. Her servis için:
       FetchIDL                proto derle / Thrift ayrıştır / OpenAPI çek / listTools
       UpsertVirtualServer     sanal MCP sunucusu (gRPC: descriptor set, TChannel: Thrift IDL config'te)
       EnrichAndUpsertTools    değişen araçların açıklamasını LLM ile zenginleştir, upsert (yeni araç KAPALI)
       RetireRemovedTools      IDL'den kalkan araçları kapat (Tool Builder araçlarına dokunmaz)
  5. Geçmiş registry'ye yazılır (Auto Discovery ekranı)

Tetikleyiciler: cron (CRAWLER_INTERVAL sn) ve 'Scan now' sinyali (registry'de istenir, 1 sn'de bir sorulur).
    python -m mcpgw.crawler.job            # cron + sinyal döngüsü
    python -m mcpgw.crawler.job --once
"""

import argparse
import asyncio
import base64
import hashlib
import logging
import os
import re
import time
from pathlib import Path

import httpx
import yaml

from mcpgw.common import settings
from mcpgw.common.mcp_client import list_tools
from mcpgw.common.protos import ProtoBundle, compile_proto
from mcpgw.common.service_token import CRAWLER_GROUPS, auth_header
from mcpgw.common.thrift import ThriftIDL
from mcpgw.crawler.cadence import WorkflowRun
from mcpgw.crawler.drafts import ToolDraft
from mcpgw.crawler.enrich import Enricher, template_description
from mcpgw.crawler.mcp_source import drafts_from_mcp
from mcpgw.crawler.openapi_source import drafts_from_openapi
from mcpgw.crawler.proto_source import drafts_from_proto
from mcpgw.crawler.thrift_source import drafts_from_thrift

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)  # MCP istemcisinin istek logları
log = logging.getLogger("crawler")

ROOT = Path(__file__).resolve().parents[2]
IDL_DIR = Path(os.environ.get("IDL_DIR", ROOT / "idl"))
CATALOG = Path(os.environ.get("CRAWLER_CATALOG", IDL_DIR / "catalog.yaml"))
INTERVAL = float(os.environ.get("CRAWLER_INTERVAL", "30"))

_ENV = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


def _expand(value):
    if isinstance(value, str):
        return _ENV.sub(lambda m: os.environ.get(m.group(1), m.group(2) or ""), value)
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


def load_catalog() -> list[dict]:
    return _expand(yaml.safe_load(CATALOG.read_text(encoding="utf-8")))["services"]


def discover(svc: dict, http: httpx.Client) -> tuple[list[ToolDraft], dict]:
    idl = svc["idl"]
    if idl["type"] == "proto":
        data = compile_proto(str(IDL_DIR / idl["file"]), str(IDL_DIR))
        bundle = ProtoBundle.from_bytes(data)
        config = {"descriptor_set_b64": base64.b64encode(data).decode(),
                  "descriptor_hash": hashlib.sha256(data).hexdigest()[:16]}
        return drafts_from_proto(bundle, idl["services"], idl["file"]), config
    if idl["type"] == "thrift":
        text = (IDL_DIR / idl["file"]).read_text(encoding="utf-8")
        config = {"thrift_idl": text, "idl_hash": hashlib.sha256(text.encode()).hexdigest()[:16],
                  "idl_file": idl["file"]}
        return drafts_from_thrift(ThriftIDL(text), idl["services"], idl["file"]), config
    if idl["type"] == "openapi":
        r = http.get(idl["url"], timeout=10)
        r.raise_for_status()
        return drafts_from_openapi(r.json()), {}
    if idl["type"] == "native":  # MCPFx heartbeat ile bulunan, ekibin kendi MCP sunucusu
        tools = asyncio.run(list_tools(svc["upstream"], CRAWLER_IDENTITY))
        return drafts_from_mcp(tools), {}
    if idl["type"] == "mcp":  # 3P MCP sunucusu: crawler da kendi kimliğini takas ederek bağlanır
        audience = idl.get("audience")
        headers = dict(CRAWLER_IDENTITY)
        if audience:
            headers["Authorization"] = f"Bearer {_crawler_3p_token(audience)}"
        tools = asyncio.run(list_tools(svc["upstream"], headers))
        return drafts_from_mcp(tools), ({"audience": audience} if audience else {})
    raise ValueError(f"unknown idl type {idl['type']}")


CRAWLER_IDENTITY = {"x-caller-sub": "mcp-crawler", "x-actor-type": "service"}
HEARTBEAT_MAX_AGE = float(os.environ.get("CRAWLER_HEARTBEAT_MAX_AGE", "30"))
UPSTREAM_DESCRIBED = {"native", "thirdparty"}  # açıklamayı sahibi yazmış; LLM ile yeniden yazılmaz


def _crawler_3p_token(audience: str) -> str:
    """Crawler'ın servis kimliği -> (RFC 8693) -> 3P audience token'ı."""
    own = httpx.post(f"{settings.IDP_URL}/token", json={"sub": "mcp-crawler", "actor_type": "service",
                                                      "ttl_seconds": 300}, timeout=5)
    own.raise_for_status()
    r = httpx.post(f"{settings.IDP_URL}/token-exchange", timeout=5, json={
        "subject_token": own.json()["access_token"], "audience": audience, "client_id": "mcp-gateway"})
    r.raise_for_status()
    return r.json()["access_token"]


def heartbeat_services(http: httpx.Client) -> list[dict]:
    """MCPFx heartbeat metriği taze olan native sunucuları katalog kaydı biçimine çevirir."""
    r = http.get("/v1/heartbeats", params={"max_age": HEARTBEAT_MAX_AGE})
    r.raise_for_status()
    return [{"name": hb["name"], "kind": "native", "upstream": hb["url"], "owner_team": hb["owner_team"],
             "description": hb["description"], "tier": hb.get("tier", 2), "idl": {"type": "native"},
             "source": "heartbeat"} for hb in r.json()]


def manual_services(http: httpx.Client) -> list[dict]:
    """UI/API ile elle kaydedilmiş (source=manual) MCP sunucuları: araçlarını listTools ile çekeriz."""
    r = http.get("/v1/servers")
    r.raise_for_status()
    out = []
    for srv in r.json():
        if srv.get("source") != "manual":
            continue
        if srv["kind"] == "http":  # ekibin REST servisi: kayıttaki OpenAPI adresinden
            idl = {"type": "openapi", "url": srv.get("openapi_url") or srv["upstream"].rstrip("/") + "/openapi.json"}
        elif srv["kind"] == "thirdparty":
            idl = {"type": "mcp", "audience": srv.get("audience")}
        else:
            idl = {"type": "native"}
        keep = {"openapi_url": srv["openapi_url"]} if srv.get("openapi_url") else {}  # kayıttaki config korunur
        out.append({"name": srv["name"], "kind": srv["kind"], "upstream": srv["upstream"], "owner_team": srv["owner_team"],
                    "description": srv["description"], "tier": srv.get("tier", 3), "idl": idl, "source": "manual",
                    "config_extra": keep})
    return out


def sync_service(svc: dict, http: httpx.Client, enricher: Enricher, wf: WorkflowRun | None = None) -> dict:
    wf = wf or WorkflowRun(trigger="adhoc")
    stats = {"new": 0, "updated": 0, "unchanged": 0, "retired": 0}
    name = svc["name"]
    drafts, config = wf.activity("FetchIDL", lambda: discover(svc, http), max_attempts=2,
                                 service=name, idl=svc["idl"]["type"])
    config = {**svc.get("config_extra", {}), **config}

    def upsert_server() -> dict:
        r = http.put(f"/v1/servers/{name}", json={
            "kind": svc["kind"], "upstream": svc["upstream"], "description": svc.get("description", ""),
            "owner_team": svc.get("owner_team", ""), "tier": svc.get("tier", 2), "config": config,
            "source": svc.get("source", "catalog"),
        })
        r.raise_for_status()
        return {"server": name, "kind": svc["kind"]}

    wf.activity("UpsertVirtualServer", upsert_server, service=name)
    existing = {t["name"]: t for t in http.get(f"/v1/servers/{name}").json()["tools"]}

    def upsert_tools() -> dict:
        for d in drafts:
            cur = existing.get(d.name)
            upstream_desc = svc["kind"] in UPSTREAM_DESCRIBED
            upgrade = not upstream_desc and enricher.llm_available and (cur or {}).get("description_source") == "template"
            if cur and cur.get("source_hash") == d.source_hash and not upgrade:
                stats["unchanged"] += 1
                continue
            if upstream_desc:
                desc, source = d.source_doc or template_description(d), "upstream"
            else:
                desc, source = enricher.describe(svc, d)
            http.put(f"/v1/servers/{name}/tools/{d.name}", json={
                "description": desc, "description_source": source, "input_schema": d.input_schema,
                "binding": d.binding, "source_hash": d.source_hash,
            }).raise_for_status()
            stats["updated" if cur else "new"] += 1
            log.info("%s %s.%s (%s)%s", "updated" if cur else "discovered", name, d.name, source,
                     "" if cur else " -> disabled until owner enables it")
        return dict(stats)

    wf.activity("EnrichAndUpsertTools", upsert_tools, service=name, candidates=len(drafts))

    def retire() -> int:
        for gone in set(existing) - {d.name for d in drafts}:
            if existing[gone].get("origin") == "builder":
                continue  # Tool Builder ile eklenen araç IDL'de yoktur; crawler'ın değil sahibinin
            if existing[gone]["enabled"]:
                http.post(f"/v1/servers/{name}/tools/{gone}/disable").raise_for_status()
                stats["retired"] += 1
                log.warning("%s.%s no longer in IDL -> disabled", name, gone)
        return stats["retired"]

    wf.activity("RetireRemovedTools", retire, service=name)
    return stats


def run_once(enricher: Enricher | None = None, trigger: str = "cron") -> dict[str, dict]:
    enricher = enricher or Enricher()
    wf = WorkflowRun(trigger=trigger, cron=f"@every {int(INTERVAL)}s")
    if trigger == "signal":
        wf.signal("scan_now")
    results: dict[str, dict] = {}
    # Crawler registry'ye kendi servis kimliğiyle yazar (rol: mcp-crawler)
    headers = auth_header("mcp-crawler", CRAWLER_GROUPS)
    with httpx.Client(base_url=settings.REGISTRY_URL, timeout=15, headers=headers) as http:
        try:
            services = wf.activity("ScanIDLRegistry", load_catalog, catalog=str(CATALOG.name))
            for act, source in (("QueryHeartbeatMetrics", heartbeat_services), ("ListManualRegistrations", manual_services)):
                try:
                    found = wf.activity(act, lambda src=source: src(http), max_attempts=1)
                    known = {s["name"] for s in services}
                    services += [s for s in found if s["name"] not in known]
                except httpx.HTTPError as e:
                    log.warning("%s failed: %s", source.__name__, e)
            for svc in services:
                with wf.child(svc["name"], kind=svc["kind"], source=svc.get("source", "catalog")):
                    try:
                        results[svc["name"]] = sync_service(svc, http, enricher, wf)
                    except Exception as e:  # noqa: BLE001 - bir servis bozuksa diğerleri devam etsin
                        log.error("crawl failed for %s: %s", svc.get("name"), e)
                        results[svc.get("name", "?")] = {"error": str(e)[:300]}
            wf.complete(results)
        except Exception as e:  # noqa: BLE001
            wf.fail(f"{type(e).__name__}: {e}")
            log.error("workflow failed: %s", e)
        try:
            http.post("/v1/discovery/runs", json=wf.record(results)).raise_for_status()
        except httpx.HTTPError as e:
            log.warning("could not record workflow history: %s", e)
    log.info("crawl done (%s, run %s): %s", trigger, wf.run_id, results)
    return results


def _scan_requested() -> bool:
    try:
        r = httpx.post(f"{settings.REGISTRY_URL}/v1/discovery/claim", timeout=3,
                       headers=auth_header("mcp-crawler", CRAWLER_GROUPS))
        return r.status_code == 200 and r.json().get("scan", False)
    except httpx.HTTPError:
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    enricher = Enricher()
    trigger = "cron"
    while True:
        run_once(enricher, trigger)
        if args.once:
            return
        deadline = time.time() + INTERVAL
        trigger = "cron"
        while time.time() < deadline:  # cron aralığında 'Scan now' sinyalini dinle
            time.sleep(1)
            if _scan_requested():
                trigger = "signal"
                break


if __name__ == "__main__":
    main()
