"""Registry veritabanı modelleri (SQLite; Postgres'e yalnızca URL değiştirerek geçilir)."""

import os
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, Session, SQLModel, create_engine

from mcpgw.common import settings


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Server(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)  # gateway'de /{name}/mcp olur
    kind: str  # http | grpc | native | thirdparty
    upstream: str
    description: str = ""
    owner_team: str = ""
    source: str = "catalog"  # catalog | heartbeat | manual (UI/API ile kaydedilen)
    created_by: str = ""  # kaydı ilk oluşturan kimlik
    tier: int = 2  # servis kritiklik seviyesi (0 = en kritik), katalog/heartbeat/kayıttan gelir
    # Türe özgü runtime config. grpc: {"descriptor_set_b64", "descriptor_hash"}
    config: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    # Erişim / redaction / rate limit politikası (mcpgw.common.models.Policy). Crawler dokunmaz.
    policy: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    enabled: bool = False  # keşfedilen sunucu otomatik açılmaz
    updated_at: datetime = Field(default_factory=_now)


class Tool(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("server_id", "name"),)

    id: int | None = Field(default=None, primary_key=True)
    server_id: int = Field(foreign_key="server.id", index=True)
    name: str
    description: str = ""  # crawler'ın ürettiği (LLM ya da şablon)
    description_source: str = ""  # "llm:<model>" | "template" | "manual"
    description_override: str | None = None  # sahibin yazdığı; crawler buna asla dokunmaz
    input_schema: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    binding: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    source_hash: str = ""  # IDL değişmediyse crawler yeniden üretmez
    enabled: bool = False  # sahibi açana kadar kapalı
    # crawler: IDL/listTools'tan keşfedildi | builder: Tool Builder / OpenAPI içe aktarma ile elle eklendi
    origin: str = "crawler"
    # Sahibin JSON editöründen yaptığı override'lar: {"input_schema": {...}, "binding": {...}}.
    # Crawler bunlara asla dokunmaz; snapshot'ta crawler değerinin üzerine yazılır.
    overrides: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    updated_at: datetime = Field(default_factory=_now)


class Heartbeat(SQLModel, table=True):
    """Native MCP sunucularının (MCPFx) heartbeat metriği. Crawler bunlardan sunucu keşfeder."""

    name: str = Field(primary_key=True)
    url: str
    owner_team: str = ""
    description: str = ""
    tier: int = 2
    framework: str = ""  # ör. mcpfx/1.4.0
    last_seen: datetime = Field(default_factory=_now)


class Application(SQLModel, table=True):
    """MCP araçlarını kullanan kayıtlı uygulama (GenAI Studio, AkbankGPT, Credit Agent ...).

    Agent token'ları 'app' claim'i ile bu uygulamaya bağlanır; erişim uygulama x araç grant'leriyle verilir.
    """

    name: str = Field(primary_key=True)  # slug, token'daki 'app' claim'i
    display_name: str
    owner_team: str = ""
    description: str = ""
    created_by: str = ""
    created_at: datetime = Field(default_factory=_now)


class Grant(SQLModel, table=True):
    """Uygulama x araç izni. tool='*' sunucunun tüm araçları. Varsayılan: izin yok."""

    __table_args__ = (UniqueConstraint("app", "server", "tool"),)

    id: int | None = Field(default=None, primary_key=True)
    app: str = Field(index=True)
    server: str
    tool: str
    granted_by: str = ""
    created_at: datetime = Field(default_factory=_now)


class AccessRequest(SQLModel, table=True):
    """Uygulama sahibinin bir araç için erişim talebi. Platform yöneticisi onaylarsa grant oluşur."""

    id: int | None = Field(default=None, primary_key=True)
    app: str = Field(index=True)
    server: str
    tool: str = "*"
    reason: str = ""
    requested_by: str
    status: str = "pending"  # pending | approved | rejected
    decided_by: str | None = None
    decision_note: str = ""
    created_at: datetime = Field(default_factory=_now)
    decided_at: datetime | None = None


class AuditEvent(SQLModel, table=True):
    """Kontrol düzlemindeki her yazma işleminin kaydı (kim, ne, neye). Ham PII tutulmaz."""

    id: int | None = Field(default=None, primary_key=True)
    ts: datetime = Field(default_factory=_now, index=True)
    actor: str
    action: str
    target: str = ""
    detail: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))


class DiscoveryRun(SQLModel, table=True):
    """AutoCrawler'ın bir Cadence workflow çalıştırması ve olay geçmişi."""

    id: int | None = Field(default=None, primary_key=True)
    workflow_id: str
    run_id: str
    trigger: str = "cron"  # cron | signal (Scan now)
    status: str = "completed"  # completed | failed
    started_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    history: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    results: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))


class Release(SQLModel, table=True):
    """Gateway'e yayınlanan, değişmez config sürümü.

    Registry tabloları 'çalışma kopyası'dır (draft). Bir değişikliğin canlıya çıkması için
    birinin onu release olarak önermesi (propose), sahibi ekipten BAŞKA birinin onaylaması gerekir.
    Önerilen release'in snapshot'ı öneri anında dondurulur; onaylanan şey tam olarak incelenen şeydir.
    """

    id: int | None = Field(default=None, primary_key=True)  # release numarası = gateway'deki config_version
    status: str = "pending"  # pending | published | rejected | superseded
    kind: str = "change"  # change | rollback | initial
    message: str = ""
    author: str = ""
    approver: str | None = None
    base_release_id: int | None = None  # öneri hangi canlı release'e göre hazırlandı
    rollback_of: int | None = None
    snapshot: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    diff: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)
    decided_at: datetime | None = None


class Meta(SQLModel, table=True):
    """Tek satırlık sayaç: config_version. Her değişiklikte artar, gateway buna bakar."""

    key: str = Field(primary_key=True)
    value: int = 0


_db_url = settings.REGISTRY_DB
if "://" not in _db_url:
    os.makedirs(os.path.dirname(os.path.abspath(_db_url)), exist_ok=True)
    _db_url = f"sqlite:///{_db_url}"

engine = create_engine(_db_url, connect_args={"check_same_thread": False} if _db_url.startswith("sqlite") else {})


_MIGRATIONS = {  # eski bir registry.db'ye eklenen kolonlar (create_all mevcut tabloyu değiştirmez)
    "server": {"tier": "INTEGER DEFAULT 2"},
    "tool": {"origin": "VARCHAR DEFAULT 'crawler'", "overrides": "JSON DEFAULT '{}'"},
    "heartbeat": {"tier": "INTEGER DEFAULT 2", "framework": "VARCHAR DEFAULT ''"},
}


def _migrate() -> None:
    if not _db_url.startswith("sqlite"):
        return
    with engine.begin() as conn:
        for table, cols in _MIGRATIONS.items():
            have = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for col, ddl in cols.items():
                if have and col not in have:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    _migrate()
    with Session(engine) as s:
        for key in ("config_version", "grants_version"):
            if s.get(Meta, key) is None:
                s.add(Meta(key=key, value=1))
        if s.get(Meta, "scan_requested") is None:
            s.add(Meta(key="scan_requested", value=0))
        s.commit()
        if s.get(Release, 1) is None:
            s.add(Release(id=1, status="published", kind="initial", message="empty initial release",
                          author="system", approver="system", snapshot={"servers": []}, decided_at=_now()))
            s.commit()


def get_version(s: Session) -> int:
    return s.get(Meta, "config_version").value


def bump_version(s: Session, key: str = "config_version") -> int:
    m = s.get(Meta, key)
    m.value += 1
    s.add(m)
    return m.value


def get_meta(s: Session, key: str) -> int:
    m = s.get(Meta, key)
    return m.value if m else 0


def set_meta(s: Session, key: str, value: int) -> None:
    m = s.get(Meta, key) or Meta(key=key)
    m.value = value
    s.add(m)


def audit(s: Session, actor: str, action: str, target: str = "", **detail: Any) -> None:
    """Denetim kaydı ekler (commit çağıranındır)."""
    s.add(AuditEvent(actor=actor, action=action, target=target, detail=detail))
