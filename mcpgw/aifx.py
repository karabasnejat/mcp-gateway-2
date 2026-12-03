"""aifx: agentic operations CLI, MCP gateway için Code Mode (Uber'deki aifx'in mock karşılığı).

Kodlama ajanları MCP sunucusu kurmadan araçları kabuk komutlarıyla kullanır; çıktı dosyaya yazılıp
grep'lenebilir, komutlar zincirlenebilir. Her şey gateway'in Omni MCP endpoint'i üzerinden gider,
yani policy, uygulama grant'leri, rate limit, projection ve redaction aynen uygulanır.

    python -m mcpgw.aifx login x --persona studio.agent         # (geliştirme) demo kimliği
    python -m mcpgw.aifx mcp search "credit history"
    python -m mcpgw.aifx mcp call credit-management.get_credit_history --args '{"customerId":"C001"}' \\
        --fields records[].loanId,totalOutstanding --out credit.json
    python -m mcpgw.aifx login alice --groups support          # (geliştirme) token al ve sakla
    python -m mcpgw.aifx mcp list                               # erişebildiğin sunucular
    python -m mcpgw.aifx mcp search "cancel ride"               # sunucu + araç arama
    python -m mcpgw.aifx mcp schema trips.get_trip
    python -m mcpgw.aifx mcp call trips.get_trip --args '{"trip_id":"t-42"}' --fields status,driver.name
    python -m mcpgw.aifx mcp call users.search_users --args '{"city":"Istanbul"}' --out users.json

Token sırası: --token, AIFX_TOKEN (ya da MCPGW_TOKEN) env, ~/.aifx/token.
`python -m mcpgw.cli` eski adıyla aynı komutu çalıştırır.
"""

import argparse
import itertools
import json
import os
import sys
from pathlib import Path

import httpx

from mcpgw.common import settings

TOKEN_FILE = Path.home() / ".aifx" / "token"
_ids = itertools.count(1)


def _token(args) -> str:
    tok = args.token or os.environ.get("AIFX_TOKEN") or os.environ.get("MCPGW_TOKEN") or (TOKEN_FILE.read_text().strip() if TOKEN_FILE.exists() else "")
    if not tok:
        sys.exit("no token: run `aifx login <user>` (or --persona) or set AIFX_TOKEN")
    return tok


def _omni(args, tool: str, arguments: dict) -> dict:
    r = httpx.post(f"{args.gateway}/omni/mcp", timeout=60, headers={"Authorization": f"Bearer {_token(args)}"},
                   json={"jsonrpc": "2.0", "id": next(_ids), "method": "tools/call",
                         "params": {"name": tool, "arguments": arguments}})
    if r.status_code == 401:
        sys.exit(f"unauthorized: {r.json().get('detail')}")
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        sys.exit(f"error: {body['error']['message']}")
    res = body["result"]
    if res.get("isError"):
        sys.exit("tool error: " + " ".join(c.get("text", "") for c in res.get("content", [])))
    return res.get("structuredContent") or {"text": " ".join(c.get("text", "") for c in res.get("content", []))}


def _split(ref: str) -> tuple[str, str]:
    if "." not in ref:
        sys.exit("use <server>.<tool>, e.g. trips.get_trip")
    return tuple(ref.split(".", 1))  # type: ignore[return-value]


def cmd_login(args) -> None:
    r = httpx.post(f"{args.registry}/v1/dev/token", timeout=10,
                   json={"persona": args.persona} if args.persona else
                   {"sub": args.user, "groups": [g for g in args.groups.split(",") if g], "actor_type": args.actor})
    r.raise_for_status()
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(r.json()["access_token"])
    print(f"logged in as {args.user} ({args.groups or 'no groups'}); token saved to {TOKEN_FILE}")


def cmd_list(args) -> None:
    data = _omni(args, "discover_servers", {"limit": 50})
    for s in data["servers"]:
        print(f"{s['name']:<14} {s['kind']:<10} {s['tools']:>2} tools  {s['description']}")


def cmd_search(args) -> None:
    data = _omni(args, "discover_servers", {"query": args.query, "limit": 5})
    if not data["servers"]:
        print("no matching servers you can access")
    for s in data["servers"]:
        tools = _omni(args, "discover_tools", {"server": s["name"]})["tools"]
        print(f"{s['name']}  — {s['description']}")
        for t in tools:
            print(f"  {s['name']}.{t['name']:<18} {t['description'][:90]}")


def cmd_schema(args) -> None:
    server, tool = _split(args.tool)
    print(json.dumps(_omni(args, "get_tool_schema", {"server": server, "tool": tool})["inputSchema"], indent=2))


def cmd_call(args) -> None:
    server, tool = _split(args.tool)
    arguments = json.loads(args.args) if args.args else {}
    if args.fields:
        arguments["_fields"] = [f.strip() for f in args.fields.split(",") if f.strip()]
    data = _omni(args, "invoke_tool", {"server": server, "tool": tool, "arguments": arguments})
    out = json.dumps(data, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"wrote {len(out)} bytes to {args.out}")
    else:
        print(out)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="aifx", description="aifx: agentic operations CLI, Code Mode for the MCP gateway")
    p.add_argument("--gateway", default=os.environ.get("MCPGW_GATEWAY", settings.GATEWAY_URL))
    p.add_argument("--registry", default=os.environ.get("MCPGW_REGISTRY", settings.REGISTRY_URL))
    p.add_argument("--token")
    sub = p.add_subparsers(dest="cmd", required=True)

    lg = sub.add_parser("login", help="(dev) get a token from the mock IdP and store it")
    lg.add_argument("user")
    lg.add_argument("--groups", default="")
    lg.add_argument("--actor", default="human", choices=["human", "service", "agent"])
    lg.add_argument("--persona", help="demo persona key, e.g. studio.agent (ignores --groups/--actor)")
    lg.set_defaults(func=cmd_login)

    mcp = sub.add_parser("mcp").add_subparsers(dest="mcp_cmd", required=True)
    mcp.add_parser("list", help="servers you can use").set_defaults(func=cmd_list)
    s = mcp.add_parser("search", help="find servers and tools")
    s.add_argument("query")
    s.set_defaults(func=cmd_search)
    sc = mcp.add_parser("schema", help="input schema of <server>.<tool>")
    sc.add_argument("tool")
    sc.set_defaults(func=cmd_schema)
    c = mcp.add_parser("call", help="call <server>.<tool>")
    c.add_argument("tool")
    c.add_argument("--args", help="JSON object of arguments")
    c.add_argument("--fields", help="comma-separated projection, e.g. status,driver.name")
    c.add_argument("--out", help="write JSON result to this file")
    c.set_defaults(func=cmd_call)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
