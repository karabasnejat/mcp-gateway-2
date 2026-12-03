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
    updated_at: datetime = Field(default_factory=_now)


class Heartbeat(SQLModel, table=True):
    """Native MCP sunucularının canlılık sinyali. Crawler bunlardan sunucu keşfeder."""

    name: str = Field(primary_key=True)
    url: str
    owner_team: str = ""
    description: str = ""
    last_seen: datetime = Field(default_factory=_now)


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


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        if s.get(Meta, "config_version") is None:
            s.add(Meta(key="config_version", value=1))
            s.commit()
        if s.get(Release, 1) is None:
            s.add(Release(id=1, status="published", kind="initial", message="empty initial release",
                          author="system", approver="system", snapshot={"servers": []}, decided_at=_now()))
            s.commit()


def get_version(s: Session) -> int:
    return s.get(Meta, "config_version").value


def bump_version(s: Session) -> int:
    m = s.get(Meta, "config_version")
    m.value += 1
    s.add(m)
    return m.value
