"""Demo kimlikleri ve ekipler. Giriş ekranı, playground ve seed/e2e bunları kullanır.

Akbank senaryosu (maker/checker + uygulama grant'leri) ve Uber referans senaryosu birlikte durur.
Yalnızca geliştirme amaçlıdır: mock IdP (SSO yerine) istenen her kimliğe token verir.
Kişi adları kurgusaldır.
"""

TEAMS: dict[str, dict] = {
    "ai-platform": {"name": "AI Platform", "kind": "platform",
                    "about": "MCP Gateway'i işletir: uygulamalar, erişim, güvenlik ve acil müdahale."},
    "customer-team": {"name": "Customer Platform", "kind": "service",
                      "about": "Müşteri profili, segment ve mevduat hesapları (customer-management, REST)."},
    "credit-team": {"name": "Credit Platform", "kind": "service",
                    "about": "Kredi geçmişi, skor ve kredi başvuruları (credit-management, Thrift/TChannel)."},
    "knowledge-team": {"name": "Knowledge Platform", "kind": "service",
                       "about": "Politika ve süreç dokümanları (document-management, native MCP/MCPFx)."},
    "cards-team": {"name": "Kart Platformu", "kind": "service",
                   "about": "Kart envanteri, limit ve işlemler. cards-service henüz gateway'e kayıtlı değil."},
    "treasury-team": {"name": "Hazine & Piyasalar", "kind": "service",
                      "about": "Döviz ve mevduat faizleri. fx-markets MCP sunucusu henüz kayıtlı değil."},
    "genai-studio-team": {"name": "GenAI Studio", "kind": "consumer",
                          "about": "GenAI Studio ve AkbankGPT uygulamalarının sahibi; araçlara erişim talep eder."},
}

PERSONAS: list[dict] = [
    # ---- AI Platform
    {"key": "platform.admin", "name": "Elif Şahin", "title": "Platform Yöneticisi", "label": "Platform Admin",
     "team": "ai-platform", "role": "admin", "sub": "platform.admin", "actor_type": "human",
     "groups": ["platform-admins", "ai-platform"],
     "note": "Uygulama ve erişim yönetimi, erişim taleplerine karar, acil kapatma. Sahip onayını atlayamaz."},
    # ---- Customer Platform
    {"key": "customer.dev", "name": "Burak Yıldız", "title": "Yazılım Geliştirici", "label": "Customer Developer",
     "team": "customer-team", "role": "developer", "sub": "customer.dev", "actor_type": "human",
     "groups": ["customer-team", "mcp-developer", "mcp-registrar"],
     "note": "Sunucu kaydı, tarama, araç düzenleme, değişiklik talebi. Kendi talebini onaylayamaz."},
    {"key": "customer.owner", "name": "Ayşe Kara", "title": "Servis Sahibi", "label": "Customer Owner",
     "team": "customer-team", "role": "owner", "sub": "customer.owner", "actor_type": "human",
     "groups": ["customer-team", "mcp-owner"],
     "note": "Diff inceleme, onay/ret, yayın, rollback. Kendi talebini onaylayamaz."},
    # ---- Credit Platform
    {"key": "credit.dev", "name": "Can Öztürk", "title": "Yazılım Geliştirici", "label": "Credit Developer",
     "team": "credit-team", "role": "developer", "sub": "credit.dev", "actor_type": "human",
     "groups": ["credit-team", "mcp-developer", "mcp-registrar"], "note": "Credit Platform maker."},
    {"key": "credit.owner", "name": "Zehra Aksoy", "title": "Servis Sahibi", "label": "Credit Owner",
     "team": "credit-team", "role": "owner", "sub": "credit.owner", "actor_type": "human",
     "groups": ["credit-team", "mcp-owner"], "note": "Credit Platform checker."},
    # ---- Knowledge Platform
    {"key": "knowledge.owner", "name": "Murat Çelik", "title": "Servis Sahibi", "label": "Knowledge Owner",
     "team": "knowledge-team", "role": "owner", "sub": "knowledge.owner", "actor_type": "human",
     "groups": ["knowledge-team", "mcp-owner"], "note": "document-management sahibi (checker)."},
    # ---- Kart Platformu (servisini henüz kaydetmemiş ekip)
    {"key": "cards.dev", "name": "Ece Demir", "title": "Yazılım Geliştirici", "label": "Cards Developer",
     "team": "cards-team", "role": "developer", "sub": "cards.dev", "actor_type": "human",
     "groups": ["cards-team", "mcp-developer", "mcp-registrar"],
     "note": "cards-service REST servisini (http://127.0.0.1:8105) gateway'e kaydeder."},
    {"key": "cards.owner", "name": "Kerem Aydın", "title": "Servis Sahibi", "label": "Cards Owner",
     "team": "cards-team", "role": "owner", "sub": "cards.owner", "actor_type": "human",
     "groups": ["cards-team", "mcp-owner"], "note": "Kart Platformu checker."},
    # ---- Hazine & Piyasalar (native MCP sunucusunu henüz kaydetmemiş ekip)
    {"key": "treasury.dev", "name": "Selin Koç", "title": "Yazılım Geliştirici", "label": "Treasury Developer",
     "team": "treasury-team", "role": "developer", "sub": "treasury.dev", "actor_type": "human",
     "groups": ["treasury-team", "mcp-developer", "mcp-registrar"],
     "note": "fx-markets MCP sunucusunu (http://127.0.0.1:8204/mcp) gateway'e kaydeder."},
    {"key": "treasury.owner", "name": "Onur Polat", "title": "Servis Sahibi", "label": "Treasury Owner",
     "team": "treasury-team", "role": "owner", "sub": "treasury.owner", "actor_type": "human",
     "groups": ["treasury-team", "mcp-owner"], "note": "Hazine checker."},
    # ---- Uygulama sahibi (tüketici ekip)
    {"key": "studio.lead", "name": "Deniz Arslan", "title": "Ürün Sahibi", "label": "GenAI Studio Lead",
     "team": "genai-studio-team", "role": "app_owner", "sub": "studio.lead", "actor_type": "human",
     "groups": ["genai-studio-team"],
     "note": "GenAI Studio ve AkbankGPT için araçlara erişim talep eder, kullanımı izler."},
    # ---- Akbank: agent uygulamaları (makine kimlikleri; girişte değil playground'da)
    {"key": "studio.agent", "name": "GenAI Studio agent", "title": "Agent", "label": "GenAI Studio agent",
     "team": "genai-studio-team", "role": "agent", "sub": "studio.agent", "actor_type": "agent",
     "app": "genai-studio", "groups": [], "note": "İzinli yayınlanmış araçları keşfeder ve çağırır."},
    {"key": "gpt.agent", "name": "AkbankGPT agent", "title": "Agent", "label": "AkbankGPT agent",
     "team": "genai-studio-team", "role": "agent", "sub": "gpt.agent", "actor_type": "agent", "app": "akbankgpt",
     "groups": [], "note": "Yalnızca doküman aramasına izni var."},
    {"key": "credit.agent", "name": "Credit Agent", "title": "Agent", "label": "Credit Agent",
     "team": "credit-team", "role": "agent", "sub": "credit.agent", "actor_type": "agent", "app": "credit-agent",
     "groups": [], "note": "Kredi geçmişi ve skor araçlarına izni var."},
    {"key": "other.agent", "name": "Other Team agent", "title": "Agent", "label": "Other Team agent",
     "team": "other-team", "role": "agent", "sub": "other.agent", "actor_type": "agent", "app": "other-app",
     "groups": ["other-team"], "note": "Negatif yetki testi: hiçbir grant'i yok, varsayılan ret."},
    # ---- Uber referans senaryosu
    {"key": "alice", "name": "Alice", "title": "Destek uzmanı", "label": "Alice (support)", "team": "support",
     "role": "user", "sub": "alice", "actor_type": "human", "groups": ["support"],
     "note": "Destek ekibi kullanıcısı (Uber örneği)."},
    {"key": "maya", "name": "Maya", "title": "Geliştirici", "label": "Maya (identity dev)", "team": "identity-team",
     "role": "developer", "sub": "maya", "actor_type": "human", "groups": ["identity-team", "mcp-developer"],
     "note": "users sunucusunun maker'ı (Uber örneği)."},
    {"key": "omer", "name": "Ömer", "title": "Servis Sahibi", "label": "Ömer (identity owner)", "team": "identity-team",
     "role": "owner", "sub": "omer", "actor_type": "human", "groups": ["identity-team", "mcp-owner"],
     "note": "users sunucusunun checker'ı (Uber örneği)."},
]

BY_KEY = {p["key"]: p for p in PERSONAS}
BY_SUB = {p["sub"]: p for p in PERSONAS}


def token_request(p: dict, ttl: int = 8 * 3600) -> dict:
    """Mock IdP /token gövdesi."""
    body = {"sub": p["sub"], "actor_type": p["actor_type"], "groups": p.get("groups", []), "ttl_seconds": ttl}
    if p.get("app"):
        body["app"] = p["app"]
    if p.get("obo"):
        body["on_behalf_of"] = p["obo"]
    return body
