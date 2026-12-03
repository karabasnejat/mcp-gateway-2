"""Mock IdP'den token alır ve ekrana basar.

    python scripts/get_token.py --persona studio.agent        # demo kimliği (mcpgw/common/personas.py)
    python scripts/get_token.py alice
    python scripts/get_token.py support-agent-7 --actor agent --obo alice
    python scripts/get_token.py my-agent --actor agent --app genai-studio
    python scripts/get_token.py alice --groups support,admins
"""

import argparse

import httpx

from mcpgw.common import settings
from mcpgw.common.personas import BY_KEY, token_request

p = argparse.ArgumentParser()
p.add_argument("sub", nargs="?")
p.add_argument("--persona", choices=sorted(BY_KEY), help="demo kimliği; diğer seçenekleri yok sayar")
p.add_argument("--actor", default="human", choices=["human", "service", "agent"])
p.add_argument("--obo", default=None, help="agent kimin adına çalışıyor")
p.add_argument("--app", default=None, help="agent'ın bağlı olduğu uygulama (genai-studio, akbankgpt ...)")
p.add_argument("--groups", default="", help="virgülle ayrılmış")
p.add_argument("--ttl", type=int, default=8 * 3600)
a = p.parse_args()

if a.persona:
    body = token_request(BY_KEY[a.persona], ttl=a.ttl)
elif a.sub:
    body = {"sub": a.sub, "actor_type": a.actor, "on_behalf_of": a.obo, "app": a.app,
            "groups": [g for g in a.groups.split(",") if g], "ttl_seconds": a.ttl}
else:
    p.error("sub or --persona is required")
r = httpx.post(f"{settings.IDP_URL}/token", json=body)
r.raise_for_status()
print(r.json()["access_token"])
