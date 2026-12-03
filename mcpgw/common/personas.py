"""Demo kimlikleri. UI'daki kişi değiştirici, playground ve seed/e2e bunları kullanır.

Akbank senaryosu (maker/checker + uygulama grant'leri) ve Uber referans senaryosu birlikte durur.
Yalnızca geliştirme amaçlıdır: mock IdP istenen her kimliğe token verir.
"""

PERSONAS: list[dict] = [
    # ---- Akbank: Customer Platform
    {"key": "customer.dev", "label": "Customer Developer", "team": "customer-team", "role": "developer",
     "sub": "customer.dev", "actor_type": "human",
     "groups": ["customer-team", "mcp-developer", "mcp-registrar"],
     "note": "Sunucu kaydı, tarama, araç düzenleme, değişiklik talebi. Kendi talebini onaylayamaz."},
    {"key": "customer.owner", "label": "Customer Owner", "team": "customer-team", "role": "owner",
     "sub": "customer.owner", "actor_type": "human", "groups": ["customer-team", "mcp-owner"],
     "note": "Diff inceleme, onay/ret, yayın, rollback. Kendi talebini onaylayamaz."},
    {"key": "credit.dev", "label": "Credit Developer", "team": "credit-team", "role": "developer",
     "sub": "credit.dev", "actor_type": "human", "groups": ["credit-team", "mcp-developer", "mcp-registrar"],
     "note": "Credit Platform maker."},
    {"key": "credit.owner", "label": "Credit Owner", "team": "credit-team", "role": "owner",
     "sub": "credit.owner", "actor_type": "human", "groups": ["credit-team", "mcp-owner"],
     "note": "Credit Platform checker."},
    {"key": "knowledge.owner", "label": "Knowledge Owner", "team": "knowledge-team", "role": "owner",
     "sub": "knowledge.owner", "actor_type": "human", "groups": ["knowledge-team", "mcp-owner"],
     "note": "Knowledge Platform checker (document-management)."},
    {"key": "platform.admin", "label": "Platform Admin", "team": "ai-platform", "role": "admin",
     "sub": "platform.admin", "actor_type": "human", "groups": ["platform-admins", "ai-platform"],
     "note": "Uygulama ve grant yönetimi, acil kapatma. Sahip onayını atlayamaz."},
    # ---- Akbank: agent uygulamaları
    {"key": "studio.agent", "label": "GenAI Studio agent", "team": "genai-studio", "role": "agent",
     "sub": "studio.agent", "actor_type": "agent", "app": "genai-studio", "groups": [],
     "note": "İzinli yayınlanmış araçları keşfeder ve çağırır."},
    {"key": "gpt.agent", "label": "AkbankGPT agent", "team": "akbankgpt", "role": "agent",
     "sub": "gpt.agent", "actor_type": "agent", "app": "akbankgpt", "groups": [],
     "note": "Yalnızca doküman aramasına izni var."},
    {"key": "credit.agent", "label": "Credit Agent", "team": "credit-agent", "role": "agent",
     "sub": "credit.agent", "actor_type": "agent", "app": "credit-agent", "groups": [],
     "note": "Kredi geçmişi ve skor araçlarına izni var."},
    {"key": "other.agent", "label": "Other Team agent", "team": "other-team", "role": "agent",
     "sub": "other.agent", "actor_type": "agent", "app": "other-app", "groups": ["other-team"],
     "note": "Negatif yetki testi: hiçbir grant'i yok, varsayılan ret."},
    # ---- Uber referans senaryosu
    {"key": "alice", "label": "Alice (support)", "team": "support", "role": "user", "sub": "alice",
     "actor_type": "human", "groups": ["support"], "note": "Destek ekibi kullanıcısı (Uber örneği)."},
    {"key": "maya", "label": "Maya (identity dev)", "team": "identity-team", "role": "developer", "sub": "maya",
     "actor_type": "human", "groups": ["identity-team", "mcp-developer"], "note": "users sunucusunun maker'ı."},
    {"key": "omer", "label": "Ömer (identity owner)", "team": "identity-team", "role": "owner", "sub": "omer",
     "actor_type": "human", "groups": ["identity-team", "mcp-owner"], "note": "users sunucusunun checker'ı."},
]

BY_KEY = {p["key"]: p for p in PERSONAS}


def token_request(p: dict, ttl: int = 8 * 3600) -> dict:
    """Mock IdP /token gövdesi."""
    body = {"sub": p["sub"], "actor_type": p["actor_type"], "groups": p.get("groups", []), "ttl_seconds": ttl}
    if p.get("app"):
        body["app"] = p["app"]
    if p.get("obo"):
        body["on_behalf_of"] = p["obo"]
    return body
