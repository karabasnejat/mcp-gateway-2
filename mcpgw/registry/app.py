"""MCP Registry (control plane).

Sunucu ve araç kataloğunun tek doğru kaynağı. Crawler ve sahipler buraya yazar,
gateway yalnızca GET /v1/snapshot ile okur.

Kurallar:
- Tablolar ÇALIŞMA KOPYASIDIR (draft). Buradaki değişiklikler canlıya kendiliğinden çıkmaz;
  bir release olarak önerilip sahip ekipten başka biri tarafından onaylanmalıdır (releases.py).
- Her yazma işlemi kimlik ister; kim neyi yapabilir authz.py'de (roller + sahip ekip).
- Elle kaydedilen bir sunucu varsayılan olarak YALNIZCA sahip ekibine açıktır.
- Upsert (PUT) mevcut bir kaydın `enabled` durumuna dokunmaz; yeni kayıt kapalı başlar.
"""

from contextlib import asynccontextmanager
from datetime import timezone
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from mcpgw.common import settings
from mcpgw.common.models import Policy, ServerKind
from mcpgw.registry import authz
from mcpgw.registry.authz import principal
from mcpgw.common.personas import BY_KEY, BY_SUB, TEAMS, token_request
from mcpgw.registry.db import Application, Grant
from mcpgw.registry.access import apps_for_server
from mcpgw.registry.access import router as access_router
from mcpgw.registry.console import router as console_router
from mcpgw.registry.db import Heartbeat, Server, Tool, _now, audit, bump_version, engine, init_db
from mcpgw.registry.discovery import router as discovery_router
from mcpgw.registry.releases import effective_tool, live_release
from mcpgw.registry.releases import router as releases_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="mcp-registry", lifespan=lifespan)

NAME_PATTERN = r"^[a-z][a-z0-9-]{1,40}$"
RESERVED = {"omni", "healthz", "debug", "metrics"}  # gateway'de ayrılmış yollar


def db():
    with Session(engine) as s:
        yield s


# ---------- şemalar ----------

class ServerUpsert(BaseModel):
    kind: ServerKind
    upstream: str
    description: str = ""
    owner_team: str = ""
    tier: int = Field(default=2, ge=0, le=5)
    config: dict[str, Any] = Field(default_factory=dict)
    source: Literal["catalog", "heartbeat", "manual"] = "catalog"


class RegisterIn(BaseModel):
    """UI/API'den elle sunucu kaydı: ekibin REST servisi (OpenAPI), native MCP ya da 3P MCP sunucusu."""

    name: str = Field(pattern=NAME_PATTERN)
    kind: Literal["http", "native", "thirdparty"]
    upstream: str = Field(pattern=r"^https?://")  # http: servis taban adresi, MCP: /mcp endpoint'i
    owner_team: str
    description: str = ""
    tier: int = Field(default=3, ge=0, le=5)
    openapi_url: str | None = Field(default=None, pattern=r"^https?://")  # http: varsayılan <upstream>/openapi.json
    audience: str | None = None  # thirdparty için token exchange audience'ı
    allowed_groups: list[str] | None = None  # varsayılan: yalnızca owner_team
    # True: kayıtlı uygulamaların agent'ları da (Erişim yönetimindeki grant'lerle sınırlı) çağırabilir
    allow_apps: bool = False


class ToolUpsert(BaseModel):
    description: str = ""
    description_source: str = "manual"
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    binding: dict[str, Any] = Field(default_factory=dict)
    source_hash: str = ""


class OverrideIn(BaseModel):
    description: str | None = None  # None -> override'ı kaldır


def _tool_out(t: Tool) -> dict:
    out = t.model_dump(exclude={"server_id"})
    eff = effective_tool(t)
    out["effective_description"] = eff["description"]
    out["effective_input_schema"] = eff["input_schema"]
    out["effective_binding"] = eff["binding"]
    return out


def _server_out(s: Session, srv: Server, *, include_config: bool = False) -> dict:
    tools = s.exec(select(Tool).where(Tool.server_id == srv.id).order_by(Tool.name)).all()
    out = srv.model_dump(exclude=set() if include_config else {"config"})
    if not include_config:
        out["config_keys"] = sorted(srv.config or {})  # base64 descriptor'ı listede taşımayalım
        out["audience"] = (srv.config or {}).get("audience")
        out["openapi_url"] = (srv.config or {}).get("openapi_url")
        out["idl_hash"] = (srv.config or {}).get("idl_hash") or (srv.config or {}).get("descriptor_hash")
    live = live_release(s)
    out["live"] = any(x["name"] == srv.name for x in live.snapshot.get("servers", []))
    out["agents"] = apps_for_server(s, srv.name)
    return {**out, "tools": [_tool_out(t) for t in tools]}


def _get_server(s: Session, name: str) -> Server:
    srv = s.exec(select(Server).where(Server.name == name)).first()
    if not srv:
        raise HTTPException(404, f"server '{name}' not found")
    return srv


def _get_tool(s: Session, srv: Server, tool: str) -> Tool:
    t = s.exec(select(Tool).where(Tool.server_id == srv.id, Tool.name == tool)).first()
    if not t:
        raise HTTPException(404, f"tool '{srv.name}.{tool}' not found")
    return t


def _apply(obj, data: dict) -> bool:
    """Alanları günceller; gerçekten değişiklik olduysa True döner."""
    changed = False
    for k, v in data.items():
        if getattr(obj, k) != v:
            setattr(obj, k, v)
            changed = True
    if changed:
        obj.updated_at = _now()
    return changed


def _save(s: Session, obj, changed: bool) -> None:
    s.add(obj)
    if changed:
        bump_version(s)
    s.commit()
    s.refresh(obj)


def owner_only_policy(teams: list[str]) -> dict:
    return Policy(allow=[{"groups": teams}]).model_dump(exclude_none=True)


# ---------- kimlik ----------

@app.get("/v1/me")
def me(claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    caps = authz.capabilities(claims)
    g = authz.groups(claims)
    caps["apps_owned"] = sorted(a.name for a in s.exec(select(Application)).all() if a.owner_team in g)
    service_teams = [t for t in caps["teams"] if TEAMS.get(t, {}).get("kind") != "consumer"]
    if caps["apps_owned"] and not caps["is_admin"] and not caps["is_owner"] and not service_teams:
        caps["role"] = "app_owner"  # tüketici ekip: araç sahibi değil, uygulama sahibi
    p = BY_SUB.get(claims["sub"])
    caps["name"], caps["title"] = (p["name"], p["title"]) if p else (claims["sub"], "")
    caps["team_names"] = {t: TEAMS[t]["name"] for t in caps["teams"] + [x for x in g if x in TEAMS] if t in TEAMS}
    return caps


class DevLoginIn(BaseModel):
    persona: str | None = None  # /v1/personas'taki bir anahtar; verilirse diğer alanlar yok sayılır
    sub: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9._-]{1,40}$")
    groups: list[str] = Field(default_factory=list)
    actor_type: Literal["human", "service", "agent"] = "human"
    app: str | None = None


@app.post("/v1/dev/token")
def dev_token(body: DevLoginIn) -> dict:
    """YALNIZCA GELİŞTİRME: UI'dan demo kişileri arasında geçiş için mock IdP'ye proxy.

    Mock IdP zaten istenen her kimliği verir; bu endpoint sadece tarayıcıdan (CORS olmadan) erişimi
    kolaylaştırır. REGISTRY_DEV_LOGIN=false ile kapatılır; gerçek kurulumda SSO kullanılır.
    """
    if not settings.REGISTRY_DEV_LOGIN:
        raise HTTPException(404, "dev login disabled")
    if body.persona:
        p = BY_KEY.get(body.persona)
        if p is None:
            raise HTTPException(404, f"unknown persona '{body.persona}'")
        req = token_request(p)
    elif body.sub:
        req = {**body.model_dump(exclude={"persona"}, exclude_none=True), "ttl_seconds": 8 * 3600}
    else:
        raise HTTPException(422, "persona or sub is required")
    r = httpx.post(f"{settings.IDP_URL}/token", timeout=5, json=req)
    r.raise_for_status()
    return {"access_token": r.json()["access_token"]}


# ---------- servers ----------

@app.get("/v1/servers")
def list_servers(s: Session = Depends(db)) -> list[dict]:
    return [_server_out(s, srv) for srv in s.exec(select(Server).order_by(Server.name)).all()]


@app.get("/v1/servers/{name}")
def get_server(name: str, s: Session = Depends(db)) -> dict:
    return _server_out(s, _get_server(s, name))


@app.post("/v1/servers", status_code=201)
def register_server(body: RegisterIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    """Elle MCP sunucusu kaydı. Yalnızca mcp-registrar rolü, yalnızca kendi ekibi adına.

    Sunucu kapalı başlar ve politikası 'yalnızca sahip ekip' (ya da verilen gruplar) olur.
    Araçları crawler bir sonraki turda listTools ile çeker.
    """
    authz.require_register(claims, body.owner_team)
    if body.name in RESERVED:
        raise HTTPException(422, f"'{body.name}' is a reserved name")
    if s.exec(select(Server).where(Server.name == body.name)).first():
        raise HTTPException(409, f"server '{body.name}' already exists")
    if body.kind == "thirdparty" and not body.audience:
        raise HTTPException(422, "thirdparty servers need an 'audience' for token exchange")
    config: dict[str, Any] = {}
    if body.audience:
        config["audience"] = body.audience
    if body.kind == "http":
        config["openapi_url"] = body.openapi_url or body.upstream.rstrip("/") + "/openapi.json"
    policy = owner_only_policy(body.allowed_groups or [body.owner_team])
    if body.allow_apps:
        policy["allow"].append({"actor_types": ["agent"], "has_app": True})
    srv = Server(name=body.name, kind=body.kind, upstream=body.upstream.rstrip("/") if body.kind == "http" else body.upstream,
                 description=body.description, owner_team=body.owner_team, source="manual", created_by=claims["sub"],
                 tier=body.tier, config=config, policy=policy)
    audit(s, claims["sub"], "SERVER_REGISTERED", body.name, kind=body.kind, owner_team=body.owner_team)
    _save(s, srv, True)
    return _server_out(s, srv)


@app.delete("/v1/servers/{name}", status_code=204)
def deregister_server(name: str, claims: dict = Depends(principal), s: Session = Depends(db)) -> Response:
    """Elle kaydedilmiş bir sunucunun kaydını siler (araçları ve grant'leriyle).

    Yalnızca canlı release'te olmayan sunucular: önce taslakta kapatılıp yayından kaldırılmalıdır.
    """
    srv = _get_server(s, name)
    authz.require_manage(claims, srv.owner_team, f"deregister '{name}'")
    if srv.source != "manual":
        raise HTTPException(409, f"'{name}' comes from the {srv.source}; it cannot be deregistered here")
    live = live_release(s)
    if any(x["name"] == name for x in live.snapshot.get("servers", [])):
        raise HTTPException(409, f"'{name}' is live; disable it and publish that change first")
    for t in s.exec(select(Tool).where(Tool.server_id == srv.id)).all():
        s.delete(t)
    for g in s.exec(select(Grant).where(Grant.server == name)).all():
        s.delete(g)
    s.delete(srv)
    bump_version(s, "grants_version")
    audit(s, claims["sub"], "SERVER_DEREGISTERED", name)
    s.commit()
    return Response(status_code=204)


@app.put("/v1/servers/{name}")
def upsert_server(name: str, body: ServerUpsert, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    """Crawler'ın keşif upsert'i (katalog / heartbeat / elle kaydedilenlerin yenilenmesi)."""
    srv = s.exec(select(Server).where(Server.name == name)).first()
    if srv is None:
        if not (authz.is_crawler(claims) or authz.is_admin(claims)):
            raise HTTPException(403, "new servers come from the catalog/heartbeat (crawler) or POST /v1/servers")
        if body.source == "manual":
            # elle kaydedilen sunucu yalnızca POST /v1/servers ile doğar; kaydı silinmişse crawler'ın
            # eski bir listeye dayanarak onu yeniden yaratmasına izin verme
            raise HTTPException(404, f"manually registered server '{name}' no longer exists")
        if name in RESERVED:
            raise HTTPException(422, f"'{name}' is a reserved name")
        srv = Server(name=name, created_by=claims["sub"], **body.model_dump())
        if not body.owner_team:
            raise HTTPException(422, "owner_team is required")
        _save(s, srv, True)
        return _server_out(s, srv)
    if not authz.is_crawler(claims):
        authz.require_manage(claims, srv.owner_team, f"modify server '{name}'")
    if body.owner_team != srv.owner_team and not authz.is_admin(claims):
        raise HTTPException(403, f"ownership of '{name}' can only be changed by {authz.ADMIN}")
    _save(s, srv, _apply(srv, body.model_dump()))
    return _server_out(s, srv)


def _set_server_enabled(name: str, enabled: bool, claims: dict, s: Session) -> dict:
    srv = _get_server(s, name)
    authz.require_manage(claims, srv.owner_team, f"{'enable' if enabled else 'disable'} '{name}'")
    changed = _apply(srv, {"enabled": enabled})
    if changed:
        audit(s, claims["sub"], "SERVER_ENABLED_DRAFT" if enabled else "SERVER_DISABLED_DRAFT", name)
    _save(s, srv, changed)
    return _server_out(s, srv)


@app.put("/v1/servers/{name}/policy")
def put_policy(name: str, body: Policy, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    """Sunucunun erişim/redaction/rate-limit politikasını yazar (şema Policy ile doğrulanır)."""
    srv = _get_server(s, name)
    authz.require_manage(claims, srv.owner_team, f"change the policy of '{name}'")
    changed = _apply(srv, {"policy": body.model_dump(exclude_none=True)})
    if changed:
        audit(s, claims["sub"], "POLICY_CHANGED_DRAFT", name)
    _save(s, srv, changed)
    return _server_out(s, srv)


@app.post("/v1/servers/{name}/enable")
def enable_server(name: str, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    return _set_server_enabled(name, True, claims, s)


@app.post("/v1/servers/{name}/disable")
def disable_server(name: str, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    return _set_server_enabled(name, False, claims, s)


# ---------- tools ----------

@app.put("/v1/servers/{name}/tools/{tool}")
def upsert_tool(name: str, tool: str, body: ToolUpsert, claims: dict = Depends(principal),
                s: Session = Depends(db)) -> dict:
    srv = _get_server(s, name)
    if not authz.is_crawler(claims):
        authz.require_manage(claims, srv.owner_team, f"modify tools of '{name}'")
    t = s.exec(select(Tool).where(Tool.server_id == srv.id, Tool.name == tool)).first()
    if t is None:
        t = Tool(server_id=srv.id, name=tool, **body.model_dump())
        changed = True
    else:
        changed = _apply(t, body.model_dump())
    _save(s, t, changed)
    return _tool_out(t)


@app.put("/v1/servers/{name}/tools/{tool}/override")
def override_description(name: str, tool: str, body: OverrideIn, claims: dict = Depends(principal),
                         s: Session = Depends(db)) -> dict:
    """Sahibin açıklama düzeltmesi. Crawler bunu ezmez."""
    srv = _get_server(s, name)
    authz.require_manage(claims, srv.owner_team, f"edit descriptions of '{name}'")
    t = _get_tool(s, srv, tool)
    changed = _apply(t, {"description_override": body.description or None})
    if changed:
        audit(s, claims["sub"], "DESCRIPTION_EDITED_DRAFT", f"{name}.{tool}")
    _save(s, t, changed)
    return _tool_out(t)


class ToolConfigIn(BaseModel):
    """Araç yapılandırması JSON editörü (Uber Figure 4). None alanlar override'ı kaldırır."""

    description: str | None = None
    input_schema: dict[str, Any] | None = None
    binding: dict[str, Any] | None = None


@app.put("/v1/servers/{name}/tools/{tool}/config")
def edit_tool_config(name: str, tool: str, body: ToolConfigIn, claims: dict = Depends(principal),
                     s: Session = Depends(db)) -> dict:
    """Sahibin araç tanımı düzenlemesi (açıklama, giriş şeması, binding). Draft'a yazılır, crawler ezmez."""
    srv = _get_server(s, name)
    authz.require_manage(claims, srv.owner_team, f"edit tools of '{name}'")
    t = _get_tool(s, srv, tool)
    if body.input_schema is not None and body.input_schema.get("type") != "object":
        raise HTTPException(422, "input_schema must be a JSON Schema with type 'object'")
    overrides = {k: v for k, v in {"input_schema": body.input_schema, "binding": body.binding}.items() if v}
    changed = _apply(t, {"description_override": body.description or None, "overrides": overrides})
    if changed:
        audit(s, claims["sub"], "TOOL_CONFIG_EDITED_DRAFT", f"{name}.{tool}", fields=sorted(
            k for k, v in body.model_dump().items() if v is not None))
    _save(s, t, changed)
    return _tool_out(t)


class BuilderIn(BaseModel):
    """Tool Builder: mevcut bir REST API operasyonunu kod yazmadan MCP aracına çevirir."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    description: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(pattern=r"^/")
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    query_params: list[str] = Field(default_factory=list)
    body_params: list[str] | None = None


@app.post("/v1/servers/{name}/tools", status_code=201)
def build_tool(name: str, body: BuilderIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    srv = _get_server(s, name)
    authz.require_manage(claims, srv.owner_team, f"add tools to '{name}'")
    if srv.kind != "http":
        raise HTTPException(422, f"Tool Builder maps REST operations; '{name}' is a {srv.kind} server")
    if s.exec(select(Tool).where(Tool.server_id == srv.id, Tool.name == body.name)).first():
        raise HTTPException(409, f"tool '{name}.{body.name}' already exists")
    if body.input_schema.get("type") != "object":
        raise HTTPException(422, "input_schema must be a JSON Schema with type 'object'")
    binding: dict[str, Any] = {"method": body.method, "path": body.path, "query_params": body.query_params,
                               "timeout": 10}
    if body.body_params is not None:
        binding["body_params"] = body.body_params
    t = Tool(server_id=srv.id, name=body.name, description=body.description, description_source="builder",
             input_schema=body.input_schema, binding=binding, origin="builder", enabled=False)
    audit(s, claims["sub"], "TOOL_CREATED_DRAFT", f"{name}.{body.name}", method=body.method, path=body.path)
    _save(s, t, True)
    return _tool_out(t)


def _set_tool_enabled(name: str, tool: str, enabled: bool, claims: dict, s: Session) -> dict:
    srv = _get_server(s, name)
    # crawler yalnızca IDL'den kalkan aracı KAPATABİLİR
    if not (not enabled and authz.is_crawler(claims)):
        authz.require_manage(claims, srv.owner_team, f"{'enable' if enabled else 'disable'} tools of '{name}'")
    t = _get_tool(s, srv, tool)
    changed = _apply(t, {"enabled": enabled})
    if changed:
        audit(s, claims["sub"], "TOOL_ENABLED_DRAFT" if enabled else
              ("TOOL_RETIRED" if authz.is_crawler(claims) else "TOOL_DISABLED_DRAFT"), f"{name}.{tool}")
    _save(s, t, changed)
    return _tool_out(t)


@app.post("/v1/servers/{name}/tools/{tool}/enable")
def enable_tool(name: str, tool: str, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    return _set_tool_enabled(name, tool, True, claims, s)


@app.post("/v1/servers/{name}/tools/{tool}/disable")
def disable_tool(name: str, tool: str, claims: dict = Depends(principal), s: Session = Depends(db)) -> dict:
    return _set_tool_enabled(name, tool, False, claims, s)


# ---------- heartbeat (native MCP sunucuları) ----------

class HeartbeatIn(BaseModel):
    """MCPFx heartbeat metriği."""

    name: str = Field(pattern=NAME_PATTERN)
    url: str
    owner_team: str = ""
    description: str = ""
    tier: int = Field(default=2, ge=0, le=5)
    framework: str = ""


@app.post("/v1/heartbeats", status_code=204)
def heartbeat(body: HeartbeatIn, claims: dict = Depends(principal), s: Session = Depends(db)) -> Response:
    """Native sunucu 'buradayım' der. Config versiyonunu ARTIRMAZ; keşfi crawler yapar.

    Heartbeat de bir kayıttır: mcp-registrar rolü ve owner_team üyeliği gerekir. Başka bir ekibin
    sunucusunun adını kullanarak heartbeat göndermek (ele geçirme) reddedilir.
    """
    authz.require_register(claims, body.owner_team)
    existing = s.exec(select(Server).where(Server.name == body.name)).first()
    if existing and existing.owner_team != body.owner_team:
        raise HTTPException(403, f"server '{body.name}' belongs to '{existing.owner_team}'")
    hb = s.get(Heartbeat, body.name)
    if hb and hb.owner_team != body.owner_team and not authz.is_admin(claims):
        raise HTTPException(403, f"heartbeat '{body.name}' belongs to '{hb.owner_team}'")
    if hb is None:
        hb = Heartbeat(**body.model_dump())
    else:
        for k, v in body.model_dump().items():
            setattr(hb, k, v)
        hb.last_seen = _now()
    s.add(hb)
    s.commit()
    return Response(status_code=204)


@app.get("/v1/heartbeats")
def list_heartbeats(max_age: float | None = None, s: Session = Depends(db)) -> list[dict]:
    now = _now()
    out = []
    for hb in s.exec(select(Heartbeat).order_by(Heartbeat.name)).all():
        seen = hb.last_seen if hb.last_seen.tzinfo else hb.last_seen.replace(tzinfo=timezone.utc)
        age = (now - seen).total_seconds()
        if max_age is None or age <= max_age:
            out.append({**hb.model_dump(), "age_seconds": round(age, 1)})
    return out


# ---------- yönetişim + data plane'e yayın (mcpgw/registry/releases.py) ----------

app.include_router(releases_router)
app.include_router(access_router)
app.include_router(discovery_router)
app.include_router(console_router)


# ---------- yönetim UI'ı (ui/ altındaki React uygulamasının build çıktısı) ----------

UI_DIST = Path(__file__).resolve().parents[2] / "ui" / "dist"

if (UI_DIST / "assets").is_dir():
    app.mount("/ui/assets", StaticFiles(directory=UI_DIST / "assets"), name="ui-assets")


@app.get("/ui", include_in_schema=False)
@app.get("/ui/{path:path}", include_in_schema=False)
def ui(path: str = ""):
    index = UI_DIST / "index.html"
    if not index.exists():
        return HTMLResponse("<p>UI build bulunamadı. <code>cd ui; npm install; npm run build</code></p>", 503)
    target = UI_DIST / path
    if path and target.is_file() and UI_DIST in target.resolve().parents:
        return FileResponse(target)
    return FileResponse(index, media_type="text/html")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
