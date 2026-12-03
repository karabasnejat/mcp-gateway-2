"""AutoCrawler: servis kataloğunu tarar ve registry'yi günceller.

Her servis için:
  1. IDL'i oku (proto derle / OpenAPI çek) -> ToolDraft listesi
  2. Sanal MCP sunucusunu upsert et (gRPC için descriptor set config'e konur)
  3. Değişen araçların açıklamasını zenginleştir ve upsert et (yeni araçlar KAPALI başlar)
  4. IDL'den kalkan araçları kapat (kayıt silinmez)

Uber bunu Cadence cron workflow'u olarak çalıştırıyor; burada basit bir döngü:
    python -m mcpgw.crawler.job            # her CRAWLER_INTERVAL sn'de bir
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
from mcpgw.common.protos import ProtoBundle, compile_proto
from mcpgw.common.service_token import CRAWLER_GROUPS, auth_header
from mcpgw.crawler.drafts import ToolDraft
from mcpgw.common.mcp_client import list_tools
from mcpgw.crawler.enrich import Enricher, template_description
from mcpgw.crawler.mcp_source import drafts_from_mcp
from mcpgw.crawler.openapi_source import drafts_from_openapi
from mcpgw.crawler.proto_source import drafts_from_proto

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
    if idl["type"] == "openapi":
        r = http.get(idl["url"], timeout=10)
        r.raise_for_status()
        return drafts_from_openapi(r.json()), {}
    if idl["type"] == "native":  # heartbeat ile bulunan, ekibin kendi MCP sunucusu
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
    """Taze heartbeat'i olan native sunucuları katalog kaydı biçimine çevirir."""
    r = http.get("/v1/heartbeats", params={"max_age": HEARTBEAT_MAX_AGE})
    r.raise_for_status()
    return [{"name": hb["name"], "kind": "native", "upstream": hb["url"], "owner_team": hb["owner_team"],
             "description": hb["description"], "idl": {"type": "native"}, "source": "heartbeat"} for hb in r.json()]


def manual_services(http: httpx.Client) -> list[dict]:
    """UI/API ile elle kaydedilmiş (source=manual) MCP sunucuları: araçlarını listTools ile çekeriz."""
    r = http.get("/v1/servers")
    r.raise_for_status()
    out = []
    for srv in r.json():
        if srv.get("source") != "manual":
            continue
        idl = {"type": "mcp", "audience": srv.get("audience")} if srv["kind"] == "thirdparty" else {"type": "native"}
        out.append({"name": srv["name"], "kind": srv["kind"], "upstream": srv["upstream"], "owner_team": srv["owner_team"],
                    "description": srv["description"], "idl": idl, "source": "manual"})
    return out


def sync_service(svc: dict, http: httpx.Client, enricher: Enricher) -> dict:
    stats = {"new": 0, "updated": 0, "unchanged": 0, "retired": 0}
    drafts, config = discover(svc, http)
    name = svc["name"]
    http.put(f"/v1/servers/{name}", json={
        "kind": svc["kind"], "upstream": svc["upstream"], "description": svc.get("description", ""),
        "owner_team": svc.get("owner_team", ""), "config": config, "source": svc.get("source", "catalog"),
    }).raise_for_status()
    existing = {t["name"]: t for t in http.get(f"/v1/servers/{name}").json()["tools"]}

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

    for gone in set(existing) - {d.name for d in drafts}:
        if existing[gone]["enabled"]:
            http.post(f"/v1/servers/{name}/tools/{gone}/disable").raise_for_status()
            stats["retired"] += 1
            log.warning("%s.%s no longer in IDL -> disabled", name, gone)
    return stats


def run_once(enricher: Enricher | None = None) -> dict[str, dict]:
    enricher = enricher or Enricher()
    results = {}
    # Crawler registry'ye kendi servis kimliğiyle yazar (rol: mcp-crawler)
    headers = auth_header("mcp-crawler", CRAWLER_GROUPS)
    with httpx.Client(base_url=settings.REGISTRY_URL, timeout=15, headers=headers) as http:
        services = load_catalog()
        for source in (heartbeat_services, manual_services):
            try:
                known = {s["name"] for s in services}
                services += [s for s in source(http) if s["name"] not in known]
            except httpx.HTTPError as e:
                log.warning("%s failed: %s", source.__name__, e)
        for svc in services:
            try:
                results[svc["name"]] = sync_service(svc, http, enricher)
            except Exception as e:  # noqa: BLE001 - bir servis bozuksa diğerleri devam etsin
                log.error("crawl failed for %s: %s", svc.get("name"), e)
                results[svc.get("name", "?")] = {"error": str(e)}
    log.info("crawl done: %s", results)
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    enricher = Enricher()
    while True:
        run_once(enricher)
        if args.once:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
