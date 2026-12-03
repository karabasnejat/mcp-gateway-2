"""Control plane -> data plane sözleşmesi: registry'nin yayınladığı snapshot.

Gateway yalnızca bu modeli bilir; registry'nin veritabanı şemasından bağımsızdır.
Snapshot'ta yalnızca *enabled* sunucular ve *enabled* araçlar bulunur.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ServerKind = Literal["http", "grpc", "tchannel", "native", "thirdparty"]


class ToolSpec(BaseModel):
    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    # Kaynağa özgü çağrı bilgisi. http için: method, path, query_params, body_params, timeout
    binding: dict[str, Any] = Field(default_factory=dict)


class Rule(BaseModel):
    """ABAC kuralı. Verilen tüm koşullar sağlanmalı; verilmeyen koşul her şeyle eşleşir."""

    model_config = ConfigDict(extra="forbid")

    actor_types: list[Literal["human", "service", "agent"]] | None = None
    groups: list[str] | None = None  # çağıranın gruplarından en az biri
    subjects: list[str] | None = None  # açık sub listesi
    has_obo: bool | None = None  # agent bir kullanıcı adına mı çalışıyor
    has_app: bool | None = None  # çağıran kayıtlı bir uygulama (GenAI Studio, AkbankGPT ...) adına mı


class RateLimit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests_per_minute: int = Field(gt=0)
    burst: int | None = Field(default=None, gt=0)  # varsayılan: requests_per_minute


class Redaction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    exempt_groups: list[str] = Field(default_factory=list)  # ör. pii-readers ham veriyi görür


class ToolPolicy(BaseModel):
    """Araç seviyesinde override. allow verilirse sunucunun allow'unu DEĞİŞTİRİR; deny EKLENİR."""

    model_config = ConfigDict(extra="forbid")

    allow: list[Rule] | None = None
    deny: list[Rule] = Field(default_factory=list)
    rate_limit: RateLimit | None = None
    redaction: Redaction | None = None


class Policy(BaseModel):
    """Sunucu seviyesinde erişim politikası (Uber'deki "charter policy" karşılığı).

    allow=None -> kimliği doğrulanmış herkes. allow=[] -> kimse.
    Önce deny kuralları, sonra allow kuralları değerlendirilir.
    """

    model_config = ConfigDict(extra="forbid")

    allow: list[Rule] | None = None
    deny: list[Rule] = Field(default_factory=list)
    tools: dict[str, ToolPolicy] = Field(default_factory=dict)
    rate_limit: RateLimit | None = None
    redaction: Redaction = Field(default_factory=Redaction)


class ServerSpec(BaseModel):
    name: str
    kind: ServerKind
    upstream: str
    description: str = ""
    owner_team: str = ""
    tier: int = 2  # servis kritiklik seviyesi (0 = en kritik)
    # Türe özgü runtime config. grpc: descriptor_set_b64 + descriptor_hash, tchannel: thrift_idl + idl_hash
    config: dict[str, Any] = Field(default_factory=dict)
    policy: Policy = Field(default_factory=Policy)
    tools: list[ToolSpec] = Field(default_factory=list)


class Snapshot(BaseModel):
    version: int
    servers: list[ServerSpec] = Field(default_factory=list)
