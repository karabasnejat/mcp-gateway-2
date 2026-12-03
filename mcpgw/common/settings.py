"""Tüm servislerin ortak ayarları. Hepsi env ile ezilebilir (docker-compose bunu kullanır)."""

import os


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


IDP_URL = _env("IDP_URL", "http://127.0.0.1:8001")
REGISTRY_URL = _env("REGISTRY_URL", "http://127.0.0.1:8002")
GATEWAY_URL = _env("GATEWAY_URL", "http://127.0.0.1:8080")
USERS_HTTP_URL = _env("USERS_HTTP_URL", "http://127.0.0.1:8101")
CUSTOMER_HTTP_URL = _env("CUSTOMER_HTTP_URL", "http://127.0.0.1:8103")

# Muttley (service mesh sidecar): IDL-backed çağrılar (http, grpc, tchannel) bunun üzerinden gider
GW_VIA_MUTTLEY = _env("GW_VIA_MUTTLEY", "true").lower() == "true"
MUTTLEY_HTTP_URL = _env("MUTTLEY_HTTP_URL", "http://127.0.0.1:8300")
MUTTLEY_GRPC_ADDR = _env("MUTTLEY_GRPC_ADDR", "127.0.0.1:8301")
MUTTLEY_TCHANNEL_ADDR = _env("MUTTLEY_TCHANNEL_ADDR", "127.0.0.1:8302")

JWT_ISSUER = _env("JWT_ISSUER", "mcpgw-poc-idp")
JWT_AUDIENCE = _env("JWT_AUDIENCE", "mcp-gateway")

REGISTRY_DB = _env("REGISTRY_DB", "./data/registry.db")

# Gateway'in registry'den config çekme aralığı (saniye)
GW_SYNC_INTERVAL = float(_env("GW_SYNC_INTERVAL", "2"))
GW_AUTH_REQUIRED = _env("GW_AUTH_REQUIRED", "true").lower() == "true"
# Politikada rate_limit yoksa çağıran+sunucu başına dakikalık limit
GW_DEFAULT_RPM = int(_env("GW_DEFAULT_RPM", "600"))
# UI'daki "kişi değiştir" için mock IdP proxy'si (yalnızca geliştirme)
REGISTRY_DEV_LOGIN = _env("REGISTRY_DEV_LOGIN", "true").lower() == "true"
# Her araca opsiyonel `_fields` (response projection) parametresi eklensin mi
GW_PROJECTION = _env("GW_PROJECTION", "true").lower() == "true"
