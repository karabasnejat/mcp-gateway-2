"""Demo başlangıç durumu: sahip onayını, uygulamaları ve grant'leri simüle eder.

1. Crawler'ın kapalı olarak kaydettiği araçlardan seçilenleri açar ve policies/*.yaml'ı yazar (maker)
2. Hepsini tek bir değişiklik talebi olarak sahip ekiplerin onayıyla (checker, dört göz) yayınlar
3. Kayıtlı uygulamaları (GenAI Studio, AkbankGPT, Credit Agent, Other Team) ve grant'lerini oluşturur

Araç tanımlarını crawler üretir (idl/catalog.yaml, MCPFx heartbeat). Bu script sadece "enable" yapar.
Yazma işlemi yapan araçlar (add_note, cancel_trip, add_customer_note, submit_loan_application) bilerek
kapalı bırakılır. Crawler henüz koşmadıysa araçların gelmesini bekler. İdempotenttir.
"""

import sys
import time
from pathlib import Path

import httpx
import yaml

from mcpgw.common import settings

APPROVED = {
    # Akbank senaryosu
    "customer-management": ["get_customer_profile", "search_customers", "list_accounts"],  # REST (OpenAPI)
    "credit-management": ["get_credit_history", "get_credit_score", "list_loans"],  # Thrift / TChannel
    "document-management": ["search_documents", "get_document"],  # native, MCPFx heartbeat
    # Uber referans senaryosu
    "users": ["get_user", "search_users"],
    "trips": ["get_trip", "list_trips"],
    "logs": ["search_logs", "get_log_entry"],  # native, MCPFx heartbeat
    "issues": ["create_issue", "get_issue"],  # 3P
}

APPLICATIONS = [
    {"name": "genai-studio", "display_name": "GenAI Studio", "owner_team": "genai-studio-team",
     "description": "Kurum içi agent geliştirme stüdyosu.",
     "grants": {"customer-management": ["get_customer_profile", "search_customers", "list_accounts"],
                "credit-management": ["get_credit_history"], "document-management": ["*"]}},
    {"name": "akbankgpt", "display_name": "AkbankGPT", "owner_team": "genai-studio-team",
     "description": "Çalışan asistanı.", "grants": {"document-management": ["search_documents"]}},
    {"name": "credit-agent", "display_name": "Credit Agent", "owner_team": "credit-team",
     "description": "Kredi değerlendirme agent'ı.",
     "grants": {"credit-management": ["get_credit_history", "get_credit_score", "list_loans"],
                "customer-management": ["get_customer_profile"]}},
    {"name": "other-app", "display_name": "Other Team App", "owner_team": "other-team",
     "description": "Negatif yetki testi: grant'i yok.", "grants": {}},
]


def wait_for_tools(c: httpx.Client, timeout: float = 90) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = c.get("/v1/servers")
        have = {s["name"]: {t["name"] for t in s["tools"]} for s in r.json()} if r.status_code == 200 else {}
        if all(set(tools) <= have.get(srv, set()) for srv, tools in APPROVED.items()):
            return
        time.sleep(0.5)
    sys.exit(f"crawler did not register expected tools within {timeout}s: {APPROVED}")


POLICY_DIR = Path(__file__).resolve().parent.parent / "policies"


def apply_policies(c: httpx.Client) -> list[str]:
    """policies/<server>.yaml dosyalarını registry'ye yazar (policy-as-code)."""
    applied = []
    for f in sorted(POLICY_DIR.glob("*.yaml")):
        body = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        r = c.put(f"/v1/servers/{f.stem}/policy", json=body)
        if r.status_code == 404:
            continue  # sunucu henüz keşfedilmedi
        if r.status_code == 422:
            sys.exit(f"invalid policy {f.name}: {r.json()['detail']}")
        r.raise_for_status()
        applied.append(f.stem)
    return applied


def _token_headers(sub: str, groups: list[str]) -> dict[str, str]:
    r = httpx.post(f"{settings.IDP_URL}/token", json={"sub": sub, "actor_type": "human",
                                                     "groups": groups, "ttl_seconds": 600})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def admin_headers(sub: str) -> dict[str, str]:
    return _token_headers(sub, ["platform-admins"])


def owner_headers(sub: str, teams: list[str]) -> dict[str, str]:
    """Checker kimliği: ilgili ekiplerde mcp-owner rolü."""
    return _token_headers(sub, [*teams, "mcp-owner"])


def publish(c: httpx.Client, message: str, author: str = "release-bot", approver: str = "release-owner") -> int | None:
    """Draft'ı talep olarak önerir (maker) ve sahip ekiplerden ikinci bir kişiyle onaylar (checker). Fark yoksa None."""
    r = c.post("/v1/releases", json={"message": message}, headers=admin_headers(author))
    if r.status_code == 409 and "nothing to publish" in r.text:
        return None
    r.raise_for_status()
    rel = r.json()
    owners = {s["name"]: s["owner_team"] for s in c.get("/v1/servers").json()}
    teams = sorted({owners.get(x, "") for x in rel["servers"]} - {""})
    c.post(f"/v1/releases/{rel['id']}/approve", headers=owner_headers(approver, teams)).raise_for_status()
    return rel["id"]


def ensure_applications(c: httpx.Client) -> None:
    existing = {a["name"] for a in c.get("/v1/applications").json()}
    for app in APPLICATIONS:
        if app["name"] not in existing:
            body = {k: v for k, v in app.items() if k != "grants"}
            c.post("/v1/applications", json=body).raise_for_status()
            for server, tools in app["grants"].items():
                for tool in tools:
                    c.put(f"/v1/applications/{app['name']}/grants",
                          json={"server": server, "tool": tool, "allowed": True}).raise_for_status()


def main() -> None:
    # Seed, bir platform yöneticisi gibi davranır (maker işleri + uygulama/grant yönetimi)
    with httpx.Client(base_url=settings.REGISTRY_URL, timeout=10, headers=admin_headers("seed-admin")) as c:
        wait_for_tools(c)
        print(f"policies applied: {', '.join(apply_policies(c))}")
        for srv, tools in APPROVED.items():
            for t in tools:
                c.post(f"/v1/servers/{srv}/tools/{t}/enable").raise_for_status()
            c.post(f"/v1/servers/{srv}/enable").raise_for_status()
        rid = publish(c, "seed: initial catalog, policies and approvals")
        print(f"release #{rid} published (proposed by release-bot, approved by release-owner)" if rid
              else "nothing new to publish")
        ensure_applications(c)
        print("applications: " + ", ".join(a["display_name"] for a in APPLICATIONS))
        for srv in APPROVED:
            s = c.get(f"/v1/servers/{srv}").json()
            print(f"approved server '{srv}' ({s['kind']}, tier {s.get('tier')}):")
            for t in s["tools"]:
                print(f"  {'ON ' if t['enabled'] else 'off'}  {t['name']:<24} [{t['description_source']}] "
                      f"{t['effective_description'][:80]}")


if __name__ == "__main__":
    main()
