"""Mock IdP'den token alır ve ekrana basar.

    python scripts/get_token.py alice
    python scripts/get_token.py support-agent-7 --actor agent --obo alice
    python scripts/get_token.py alice --groups support,admins
"""

import argparse

import httpx

from mcpgw.common import settings

p = argparse.ArgumentParser()
p.add_argument("sub")
p.add_argument("--actor", default="human", choices=["human", "service", "agent"])
p.add_argument("--obo", default=None, help="agent kimin adına çalışıyor")
p.add_argument("--groups", default="", help="virgülle ayrılmış")
p.add_argument("--ttl", type=int, default=8 * 3600)
a = p.parse_args()

r = httpx.post(f"{settings.IDP_URL}/token", json={
    "sub": a.sub, "actor_type": a.actor, "on_behalf_of": a.obo,
    "groups": [g for g in a.groups.split(",") if g], "ttl_seconds": a.ttl,
})
r.raise_for_status()
print(r.json()["access_token"])
