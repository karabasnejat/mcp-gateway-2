"""Sahip onayını simüle eder: crawler'ın kapalı olarak kaydettiği araçlardan seçilenleri açar,
politikaları yazar ve tüm bunları tek bir release olarak dört göz kuralıyla yayınlar.

Araç tanımlarını crawler üretir (idl/catalog.yaml). Bu script sadece "enable" yapar.
Yazma işlemi yapan araçlar (add_note, cancel_trip) bilerek kapalı bırakılır.
Crawler henüz koşmadıysa araçların gelmesini bekler. İdempotenttir.
"""

import sys
import time
from pathlib import Path

import httpx
import yaml

from mcpgw.common import settings

APPROVED = {
    "users": ["get_user", "search_users"],
    "trips": ["get_trip", "list_trips"],
    "logs": ["search_logs", "get_log_entry"],  # native, heartbeat ile bulunur
    "issues": ["create_issue", "get_issue"],  # 3P
}


def wait_for_tools(c: httpx.Client, timeout: float = 60) -> None:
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
        if r.status_code == 422:
            sys.exit(f"invalid policy {f.name}: {r.json()['detail']}")
        r.raise_for_status()
        applied.append(f.stem)
    return applied


def admin_headers(sub: str) -> dict[str, str]:
    r = httpx.post(f"{settings.IDP_URL}/token", json={"sub": sub, "actor_type": "human",
                                                     "groups": ["platform-admins"], "ttl_seconds": 600})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def publish(c: httpx.Client, message: str, author: str = "release-bot", approver: str = "platform-oncall") -> int | None:
    """Draft'ı release olarak önerir ve ikinci bir kişiyle onaylar (dört göz). Fark yoksa None."""
    r = c.post("/v1/releases", json={"message": message}, headers=admin_headers(author))
    if r.status_code == 409 and "nothing to publish" in r.text:
        return None
    r.raise_for_status()
    rid = r.json()["id"]
    c.post(f"/v1/releases/{rid}/approve", headers=admin_headers(approver)).raise_for_status()
    return rid


def main() -> None:
    # Seed, bir platform yöneticisi gibi davranır (tüm sunucuları yönetebilir)
    with httpx.Client(base_url=settings.REGISTRY_URL, timeout=10, headers=admin_headers("seed-admin")) as c:
        wait_for_tools(c)
        print(f"policies applied: {', '.join(apply_policies(c))}")
        for srv, tools in APPROVED.items():
            for t in tools:
                c.post(f"/v1/servers/{srv}/tools/{t}/enable").raise_for_status()
            c.post(f"/v1/servers/{srv}/enable").raise_for_status()
        rid = publish(c, "seed: initial catalog, policies and approvals")
        print(f"release #{rid} published (proposed by release-bot, approved by platform-oncall)" if rid
              else "nothing new to publish")
        for srv in APPROVED:
            s = c.get(f"/v1/servers/{srv}").json()
            print(f"approved server '{srv}' ({s['kind']}):")
            for t in s["tools"]:
                print(f"  {'ON ' if t['enabled'] else 'off'}  {t['name']:<14} [{t['description_source']}] "
                      f"{t['effective_description'][:90]}")


if __name__ == "__main__":
    main()
