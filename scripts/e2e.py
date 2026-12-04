"""Uçtan uca test: servisler çalışırken (run_all.py --seed) çalıştırılır.

Resmi MCP Python SDK istemcisiyle gateway'e bağlanır ve şunları doğrular:
  1. Token yoksa 401
  2. tools/list: yalnızca enabled araçlar görünür (add_note görünmez)
  3. tools/call: get_user upstream REST servisinden veri döner
  4. Kimlik upstream'e taşınır (x-caller-sub, x-actor-type, x-on-behalf-of)
  5. Hata yolları: eksik argüman, upstream 404, bilinmeyen araç
  6. Hot reload: registry'de add_note açılır, gateway restart olmadan sunar
  7. Sunucu kapatılınca endpoint 404 olur
"""

import asyncio
import json
import logging
import sys
import time

import httpx
import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client

from mcpgw.common import settings

logging.getLogger("httpx2").setLevel(logging.WARNING)
GW, R, IDP = settings.GATEWAY_URL, settings.REGISTRY_URL, settings.IDP_URL
failures: list[str] = []


def check(cond: bool, label: str) -> None:
    print(f"  {'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        failures.append(label)


def token(**claims) -> str:
    return httpx.post(f"{IDP}/token", json=claims).json()["access_token"]


def mcp_client(server: str, tok: str) -> Client:
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok}"}, timeout=15)
    return Client(streamable_http_client(f"{GW}/{server}/mcp", http_client=http), cache=None)


async def tool_names(server: str, tok: str) -> list[str]:
    async with mcp_client(server, tok) as c:
        return sorted(t.name for t in (await c.list_tools()).tools)


def admin() -> dict[str, str]:
    """Registry'ye yazmak artık kimlik ister; e2e bir platform yöneticisi gibi davranır."""
    from seed import admin_headers
    global _ADMIN
    if not _ADMIN:
        _ADMIN = admin_headers("e2e-admin")
    return _ADMIN


_ADMIN: dict[str, str] = {}


def rpost(url: str, **kw) -> httpx.Response:
    return httpx.post(url, headers={**admin(), **kw.pop("headers", {})}, **kw)


def rput(url: str, **kw) -> httpx.Response:
    return httpx.put(url, headers={**admin(), **kw.pop("headers", {})}, **kw)


def publish_draft(message: str = "e2e change") -> int | None:
    """Draft'taki değişikliği dört göz kuralıyla canlıya çıkarır (Faz 5)."""
    from seed import publish
    with httpx.Client(base_url=R, timeout=10) as c:
        return publish(c, message)


def wait_for_config_change(old_version: int, timeout: float = 10) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if httpx.get(f"{GW}/healthz").json()["config_version"] > old_version:
            return True
        time.sleep(0.3)
    return False


async def main() -> None:
    alice = token(sub="alice", actor_type="human", groups=["support"])
    agent = token(sub="support-agent-7", actor_type="agent", on_behalf_of="alice", groups=["support"])

    print("1) authentication")
    r = httpx.post(f"{GW}/users/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    check(r.status_code == 401, f"no token -> 401 (got {r.status_code})")
    r = httpx.post(f"{GW}/users/mcp", headers={"Authorization": "Bearer garbage"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    check(r.status_code == 401, f"bad token -> 401 (got {r.status_code})")

    print("2) tools/list via official MCP SDK client")
    async with mcp_client("users", alice) as c:
        check(c.server_info is not None and c.server_info.name == "mcp-gateway/users",
              f"initialize ok, protocol {c.protocol_version}")
        names = sorted(t.name for t in (await c.list_tools()).tools)
        check(names == ["get_user", "search_users"], f"only enabled tools listed: {names}")

        print("3) tools/call")
        res = await c.call_tool("get_user", {"user_id": "u-1001"})
        check(not res.is_error and "Ayşe Yılmaz" in res.content[0].text, "get_user returns upstream data")
        res = await c.call_tool("search_users", {"city": "istanbul"})
        check(not res.is_error and (res.structured_content or {}).get("total") == 2,
              "search_users maps query params")

        print("5) error paths")
        res = await c.call_tool("get_user", {})
        check(res.is_error and "missing required" in res.content[0].text, "missing arg -> isError")
        res = await c.call_tool("get_user", {"user_id": "u-9999"})
        check(res.is_error and "404" in res.content[0].text, "upstream 404 -> isError")
        try:
            await c.call_tool("add_note", {"user_id": "u-1001", "note": "x"})
            check(False, "disabled tool must be rejected")
        except Exception as e:  # noqa: BLE001
            check("unknown tool" in str(e), f"disabled tool rejected ({type(e).__name__})")

    print("4) identity propagation (agent acting on behalf of alice)")
    async with mcp_client("users", agent) as c:
        await c.call_tool("get_user", {"user_id": "u-1002"})
    seen = httpx.get(f"{settings.USERS_HTTP_URL}/debug/last-caller").json()
    check(seen.get("x-caller-sub") == "support-agent-7" and seen.get("x-actor-type") == "agent"
          and seen.get("x-on-behalf-of") == "alice", f"upstream saw {seen}")

    print("6) hot reload: enable add_note in registry, no gateway restart")
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    rpost(f"{R}/v1/servers/users/tools/add_note/enable").raise_for_status(); publish_draft()
    check(wait_for_config_change(v), "gateway picked up new config version")
    check("add_note" in await tool_names("users", alice), "add_note now listed")
    async with mcp_client("users", alice) as c:
        res = await c.call_tool("add_note", {"user_id": "u-1001", "note": "called about refund"})
        check(not res.is_error and "called about refund" in res.content[0].text, "add_note body mapping works")
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    rpost(f"{R}/v1/servers/users/tools/add_note/disable").raise_for_status(); publish_draft()
    wait_for_config_change(v)

    print("7) disabling the server removes its endpoint")
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    rpost(f"{R}/v1/servers/users/disable").raise_for_status(); publish_draft()
    wait_for_config_change(v)
    r = httpx.post(f"{GW}/users/mcp", headers={"Authorization": f"Bearer {alice}"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    check(r.status_code == 404, f"disabled server -> 404 (got {r.status_code})")
    rpost(f"{R}/v1/servers/users/enable").raise_for_status(); publish_draft()

    await phase2(alice)
    await phase3(alice)
    await phase4(alice)
    await phase5(alice)
    await phase_access(alice)
    await phase6(alice)
    await phase7(alice)
    await phase_akbank()
    await phase_teams()

    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)


async def phase2(alice: str) -> None:
    print("8) crawler discovered gRPC + OpenAPI services (disabled by default)")
    trips = httpx.get(f"{R}/v1/servers/trips").json()
    tools = {t["name"]: t for t in trips["tools"]}
    check(trips["kind"] == "grpc" and "descriptor_set_b64" in trips["config_keys"],
          "trips registered as grpc with descriptors")
    check(set(tools) == {"get_trip", "list_trips", "cancel_trip"}, f"trips tools from proto: {sorted(tools)}")
    check(not tools["cancel_trip"]["enabled"], "cancel_trip (not approved) stays disabled")
    check(all(t["description"] and t["description_source"] for t in tools.values()),
          f"descriptions generated ({tools['get_trip']['description_source']})")
    check(tools["list_trips"]["input_schema"]["properties"]["status"].get("enum") ==
          ["REQUESTED", "ON_TRIP", "COMPLETED", "CANCELLED"], "proto enum -> JSON Schema enum")
    users = {t["name"]: t for t in httpx.get(f"{R}/v1/servers/users").json()["tools"]}
    check(users["add_note"]["binding"].get("body_params") == ["note"], "OpenAPI requestBody -> body_params")

    print("9) gRPC tool calls through the gateway (JSON <-> protobuf)")
    async with mcp_client("trips", alice) as c:
        names = sorted(t.name for t in (await c.list_tools()).tools)
        check(names == ["get_trip", "list_trips"], f"trips tools listed: {names}")
        res = await c.call_tool("get_trip", {"trip_id": "t-42"})
        d = res.structured_content or {}
        check(not res.is_error and d.get("status") == "ON_TRIP" and d.get("driver", {}).get("name") == "Kemal Arslan",
              "get_trip returns nested message + enum name")
        check(str(d.get("requested_at", "")).endswith("Z") and d.get("fare", {}).get("amount_minor") == "18750",
              f"Timestamp -> RFC3339, int64 -> string ({d.get('requested_at')}, {d.get('fare')})")
        res = await c.call_tool("list_trips", {"rider_id": "u-1001", "status": "COMPLETED"})
        d = res.structured_content or {}
        check(not res.is_error and d.get("total") == 1 and d["trips"][0]["trip_id"] == "t-41",
              "list_trips enum filter works")

        print("10) gRPC error paths")
        res = await c.call_tool("get_trip", {"trip_id": "t-999"})
        check(res.is_error and "NOT_FOUND" in res.content[0].text, "gRPC NOT_FOUND -> isError")
        res = await c.call_tool("list_trips", {"rider_id": "u-1001", "status": "BOGUS"})
        check(res.is_error and "invalid arguments" in res.content[0].text, "bad enum value -> isError")
        res = await c.call_tool("list_trips", {"rider_id": "u-1001", "nope": 1})
        check(res.is_error and "invalid arguments" in res.content[0].text, "unknown field -> isError")

    print("11) owner override survives re-crawl")
    import os
    os.environ["CRAWLER_LLM"] = "off"  # test, LLM'e para harcamasın; açıklamalar zaten üretildi
    from mcpgw.crawler.enrich import Enricher
    from mcpgw.crawler.job import run_once

    custom = "Look up one trip by id (e.g. t-42): status, driver, pickup/dropoff, fare."
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    rput(f"{R}/v1/servers/trips/tools/get_trip/override", json={"description": custom}).raise_for_status(); publish_draft()
    check(wait_for_config_change(v), "override published")
    async with mcp_client("trips", alice) as c:
        listed = {t.name: t.description for t in (await c.list_tools()).tools}
    check(listed.get("get_trip") == custom, "gateway serves overridden description")
    stats = await asyncio.to_thread(run_once, Enricher())  # crawler senkron, kendi event loop'unu açar
    check(stats.get("trips", {}).get("unchanged") == 3, f"re-crawl is a no-op when IDL unchanged {stats.get('trips')}")
    t = {t["name"]: t for t in httpx.get(f"{R}/v1/servers/trips").json()["tools"]}["get_trip"]
    check(t["effective_description"] == custom, "crawler did not clobber the override")
    rput(f"{R}/v1/servers/trips/tools/get_trip/override", json={"description": None}).raise_for_status(); publish_draft()


def registry_change(method: str, path: str, **kw) -> bool:
    """Registry'de değişiklik yapar ve gateway'in yeni config'i almasını bekler."""
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    httpx.request(method, f"{R}{path}", headers=admin(), **kw).raise_for_status()
    publish_draft()
    return wait_for_config_change(v)


async def call(server: str, tok: str, tool: str, args: dict):
    async with mcp_client(server, tok) as c:
        return await c.call_tool(tool, args)


async def phase3(alice: str) -> None:
    bob = token(sub="bob", actor_type="human")  # grubu yok
    rogue = token(sub="rogue-agent", actor_type="agent", groups=["support"])  # kimin adına çalıştığı yok
    agent = token(sub="support-agent-7", actor_type="agent", on_behalf_of="alice", groups=["support"])
    dpo = token(sub="dpo", actor_type="human", groups=["support", "pii-readers"])
    lead = token(sub="lead", actor_type="human", groups=["support", "support-leads"])

    print("12) ABAC policy (server rules + tool overrides)")
    check(await tool_names("users", bob) == [], "human without 'support' group sees no users tools")
    res = await call("users", bob, "get_user", {"user_id": "u-1001"})
    check(res.is_error and "access denied" in res.content[0].text, "...and calling one is denied")
    check(await tool_names("trips", rogue) == [], "agent without on-behalf-of sees no trips tools")
    check(await tool_names("trips", agent) == ["get_trip", "list_trips"], "agent acting for a user sees read tools")

    registry_change("POST", "/v1/servers/users/tools/add_note/enable")
    registry_change("POST", "/v1/servers/trips/tools/cancel_trip/enable")
    check("add_note" in await tool_names("users", alice) and "add_note" not in await tool_names("users", agent),
          "add_note override: humans only (agent hidden)")
    check("cancel_trip" not in await tool_names("trips", alice) and "cancel_trip" in await tool_names("trips", lead),
          "cancel_trip override: support-leads only")
    res = await call("trips", agent, "cancel_trip", {"trip_id": "t-42"})
    check(res.is_error and "access denied" in res.content[0].text, "agent cancel denied by tool-level deny")
    res = await call("trips", lead, "cancel_trip", {"trip_id": "t-999"})
    check(res.is_error and "NOT_FOUND" in res.content[0].text, "support-lead passes policy (reaches upstream)")
    registry_change("POST", "/v1/servers/users/tools/add_note/disable")
    registry_change("POST", "/v1/servers/trips/tools/cancel_trip/disable")

    print("13) PII redaction on responses")
    res = await call("users", alice, "get_user", {"user_id": "u-1001"})
    sc, text = res.structured_content or {}, res.content[0].text
    check(sc.get("email") == "[REDACTED:email]" and sc.get("phone") == "[REDACTED:phone]"
          and sc.get("name") == "Ayşe Yılmaz", "email/phone masked, other fields intact")
    check("ayse@example.com" not in text and "[REDACTED:email]" in text, "text block consistent with structured")
    check((res.meta or {}).get("io.mcpgw/redactions") == {"email": 1, "phone": 1}, f"_meta reports redactions {res.meta}")
    res = await call("users", dpo, "get_user", {"user_id": "u-1001"})
    check((res.structured_content or {}).get("email") == "ayse@example.com", "pii-readers group sees raw data")
    res = await call("trips", alice, "get_trip", {"trip_id": "t-41"})
    check((res.structured_content or {}).get("driver", {}).get("phone") == "[REDACTED:phone]",
          "nested gRPC field (driver.phone) masked")
    res = await call("users", agent, "search_users", {"city": "Istanbul"})
    check(not res.is_error and "@example.com" not in res.content[0].text and "+90" not in res.content[0].text,
          "list results masked for agent")

    print("14) rate limiting (token bucket per caller+server)")
    from seed import apply_policies, publish

    import yaml
    from pathlib import Path
    pol = yaml.safe_load((Path(__file__).resolve().parent.parent / "policies/users.yaml").read_text(encoding="utf-8"))
    pol["rate_limit"] = {"requests_per_minute": 60, "burst": 3}
    check(registry_change("PUT", "/v1/servers/users/policy", json=pol), "tight limit published (burst 3)")
    carol = token(sub="carol", actor_type="human", groups=["support"])
    outcomes = []
    async with mcp_client("users", carol) as c:
        for _ in range(5):
            r = await c.call_tool("get_user", {"user_id": "u-1002"})
            outcomes.append("limited" if r.is_error and "rate limit" in r.content[0].text else
                            "error" if r.is_error else "ok")
    check(outcomes[:3] == ["ok"] * 3 and outcomes[3] == "limited", f"4th call within burst is limited {outcomes}")
    res = await call("users", alice, "get_user", {"user_id": "u-1002"})
    check(not res.is_error, "other callers have their own bucket")
    with httpx.Client(base_url=R) as c:
        v = httpx.get(f"{GW}/healthz").json()["config_version"]
        c.headers.update(admin())
        apply_policies(c)
        publish(c, "e2e: restore policies")
        wait_for_config_change(v)


async def phase4(alice: str) -> None:
    agent = token(sub="support-agent-7", actor_type="agent", on_behalf_of="alice", groups=["support"])
    svc = token(sub="billing-svc", actor_type="service")

    print("15) native MCP server discovered via heartbeat")
    hbs = {h["name"]: h for h in httpx.get(f"{R}/v1/heartbeats", params={"max_age": 30}).json()}
    check("logs" in hbs, f"logs heartbeat fresh (age {hbs.get('logs', {}).get('age_seconds')}s)")
    logs = httpx.get(f"{R}/v1/servers/logs").json()
    tools = {t["name"]: t for t in logs["tools"]}
    check(logs["kind"] == "native" and logs["upstream"].endswith("/mcp"), "registered as native proxy server")
    check(set(tools) == {"search_logs", "get_log_entry"} and
          all(t["description_source"] == "upstream" for t in tools.values()),
          "tools + owner-written descriptions taken from listTools (not rewritten)")

    print("16) native proxy: policy, identity and redaction still apply")
    res = await call("logs", alice, "search_logs", {"service": "users"})
    sc = res.structured_content or {}
    msgs = " ".join(i["message"] for i in sc.get("items", []))
    check(not res.is_error and sc.get("total") == 2, "search_logs proxied to upstream")
    check("ayse@example.com" not in msgs and "[REDACTED:email] ([REDACTED:phone])" in msgs,
          "free-text PII in upstream response masked (surrounding text intact)")
    check(sc.get("served_for") == "alice", "caller identity reached native server (x-caller-sub)")
    res = await call("logs", alice, "get_log_entry", {"entry_id": "l-999"})
    # SDK, upstream exception mesajını sızdırmaz; genel bir hata metniyle isError döner
    check(res.is_error and "get_log_entry" in res.content[0].text, "upstream tool error -> isError")
    bob = token(sub="bob", actor_type="human")
    check(await tool_names("logs", bob) == [], "policy filters native tools too")

    print("17) third-party server via RFC 8693 token exchange")
    issues = httpx.get(f"{R}/v1/servers/issues").json()
    check(issues["kind"] == "thirdparty" and {t["name"] for t in issues["tools"]} == {"create_issue", "get_issue"},
          "3P tools discovered (crawler used an exchanged token)")
    r = httpx.post("http://127.0.0.1:8202/mcp", headers={"Authorization": f"Bearer {alice}",
                   "Accept": "application/json, text/event-stream"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    check(r.status_code == 401, f"3P rejects internal token directly (got {r.status_code})")
    res = await call("issues", agent, "create_issue", {"project": "ops", "summary": "Refund for t-41"})
    sc = res.structured_content or {}
    check(not res.is_error and sc.get("reporter") == "alice",
          f"agent-created issue {sc.get('key')} is reported by the end user (sub=obo)")
    check(sc.get("created_via") == "mcp-gateway" and sc.get("on_behalf_agent") == "support-agent-7",
          "actor chain preserved: act=mcp-gateway -> act=support-agent-7")
    check(sc.get("reporter_email") == "[REDACTED:email]", "3P response redacted before reaching the agent")
    res = await call("issues", alice, "get_issue", {"key": "OPS-1"})
    check(not res.is_error and (res.structured_content or {}).get("status") == "Open", "get_issue works")
    res = await call("issues", svc, "get_issue", {"key": "OPS-1"})
    check(res.is_error and "access denied" in res.content[0].text, "service accounts denied for 3P")
    r = httpx.post(f"{IDP}/token-exchange", json={"subject_token": alice, "audience": "payroll"})
    check(r.status_code == 403, f"IdP refuses exchange for audience not allowed for gateway ({r.status_code})")


def hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


async def tool_descs(server: str, tok: str) -> dict[str, str]:
    async with mcp_client(server, tok) as c:
        return {t.name: t.description for t in (await c.list_tools()).tools}


async def phase5(alice: str) -> None:
    maya = token(sub="maya", actor_type="human", groups=["identity-team", "mcp-developer"])  # users sahibi ekip
    omer = token(sub="omer", actor_type="human", groups=["identity-team", "mcp-owner"])  # aynı ekipten ikinci kişi
    gw_version = lambda: httpx.get(f"{GW}/healthz").json()["config_version"]  # noqa: E731

    print("18) draft changes are not live until approved")
    live0 = httpx.get(f"{R}/v1/changes").json()["live_release"]
    orig = (await tool_descs("users", alice))["get_user"]
    new_desc = "Look up one customer profile by id (e.g. u-1001): name, contact, city, tier, notes."
    rput(f"{R}/v1/servers/users/tools/get_user/override", json={"description": new_desc}).raise_for_status()
    time.sleep(3)
    check((await tool_descs("users", alice))["get_user"] == orig, "gateway still serves the live description")
    ch = httpx.get(f"{R}/v1/changes").json()["changes"]
    check(any(d.get("tool") == "get_user" and d.get("field") == "description" and d["after"] == new_desc for d in ch),
          "draft diff shows users.get_user.description before -> after")

    print("19) four-eyes approval by the owning team")
    r = httpx.post(f"{R}/v1/releases", json={"message": "x"})
    check(r.status_code == 401, f"proposing needs a token ({r.status_code})")
    r = httpx.post(f"{R}/v1/releases", json={"message": "x"}, headers=hdr(alice))
    check(r.status_code == 403, f"non-owner cannot propose ({r.status_code})")
    r = httpx.post(f"{R}/v1/releases", json={"message": "better get_user description"}, headers=hdr(maya))
    pid = r.json().get("id")
    check(r.status_code == 201 and r.json()["status"] == "pending" and r.json()["servers"] == ["users"],
          f"owner proposes release #{pid}")
    r = httpx.post(f"{R}/v1/releases/{pid}/approve", headers=hdr(maya))
    check(r.status_code == 403 and "four-eyes" in r.text, "author cannot approve own release")
    r = httpx.post(f"{R}/v1/releases/{pid}/approve", headers=hdr(alice))
    check(r.status_code == 403, "non-owner cannot approve")
    v = gw_version()
    r = httpx.post(f"{R}/v1/releases/{pid}/approve", headers=hdr(omer))
    check(r.status_code == 200 and r.json()["approver"] == "omer", "second owner approves -> published")
    check(wait_for_config_change(v) and gw_version() == pid, f"gateway now on release #{pid}")
    check((await tool_descs("users", alice))["get_user"] == new_desc, "gateway serves the approved description")

    print("20) stale proposals and rejection")
    rput(f"{R}/v1/servers/users/tools/search_users/override", json={"description": "Search v2."}).raise_for_status()
    p1 = httpx.post(f"{R}/v1/releases", json={"message": "p1"}, headers=hdr(maya)).json()["id"]
    p2 = httpx.post(f"{R}/v1/releases", json={"message": "p2"}, headers=hdr(maya)).json()["id"]
    check(httpx.post(f"{R}/v1/releases/{p2}/approve", headers=hdr(omer)).status_code == 200, f"#{p2} published")
    r = httpx.post(f"{R}/v1/releases/{p1}/approve", headers=hdr(omer))
    check(r.status_code == 409 and "stale" in r.text, "older proposal against a previous base is refused")
    check(httpx.get(f"{R}/v1/releases/{p1}").json()["status"] == "superseded", f"#{p1} marked superseded")
    rput(f"{R}/v1/servers/users/tools/search_users/override", json={"description": "Search v3 (bad)."})
    p3 = httpx.post(f"{R}/v1/releases", json={"message": "p3"}, headers=hdr(maya)).json()["id"]
    r = httpx.post(f"{R}/v1/releases/{p3}/reject", headers=hdr(omer))
    check(r.status_code == 200 and r.json()["status"] == "rejected", f"#{p3} rejected")
    check((await tool_descs("users", alice))["search_users"] == "Search v2.", "rejected change never went live")

    print("21) rollback is a reviewed request too")
    selin = token(sub="selin", actor_type="human", groups=["identity-team", "mcp-owner"])
    r = httpx.post(f"{R}/v1/releases/{live0}/rollback", json={"message": "e2e rollback"}, headers=hdr(maya))
    check(r.status_code == 403, f"a developer (no mcp-owner role) cannot request a rollback ({r.status_code})")
    r = httpx.post(f"{R}/v1/releases/{live0}/rollback", json={"message": "e2e rollback"}, headers=hdr(omer))
    body = r.json()
    check(r.status_code == 201 and body["kind"] == "rollback" and body["rollback_of"] == live0
          and body["status"] == "pending", f"rollback to #{live0} requested as #{body.get('id')} (pending)")
    r = httpx.post(f"{R}/v1/releases/{body['id']}/approve", headers=hdr(omer))
    check(r.status_code == 403 and "four-eyes" in r.text, "requester cannot approve their own rollback")
    v = gw_version()
    r = httpx.post(f"{R}/v1/releases/{body['id']}/approve", headers=hdr(selin))
    check(r.status_code == 200 and wait_for_config_change(v), "another owner approves -> gateway picked up the rollback")
    d = await tool_descs("users", alice)
    check(d["get_user"] == orig and d["search_users"] != "Search v2.", "descriptions are back to the old release")
    rels = {x["id"]: x for x in httpx.get(f"{R}/v1/releases").json()}
    check(rels[pid]["status"] == "published" and rels[body["id"]]["author"] == "omer", "history is kept (audit)")
    # Çalışma kopyasını da eski hale getir: rollback sonrası draft ile canlı aynı olmalı
    for tool in ("get_user", "search_users"):
        rput(f"{R}/v1/servers/users/tools/{tool}/override", json={"description": None}).raise_for_status()
    check(httpx.get(f"{R}/v1/changes").json()["changes"] == [], "working copy matches live after cleanup")


async def phase_access(alice: str) -> None:
    """Kim MCP sunucusu kaydedebilir, kim yönetebilir, kim kullanabilir."""
    maya = token(sub="maya", actor_type="human", groups=["identity-team", "mcp-owner"])
    dev = token(sub="deniz", actor_type="human", groups=["payments-team"])  # rolü yok
    deniz = token(sub="deniz", actor_type="human", groups=["payments-team", "mcp-registrar"])
    ece = token(sub="ece", actor_type="human", groups=["payments-team", "mcp-owner"])
    logs_url = "http://127.0.0.1:8201/mcp"

    print("22) registry writes require identity, role and ownership")
    r = httpx.put(f"{R}/v1/servers/users/tools/get_user/override", json={"description": "x"})
    check(r.status_code == 401, f"anonymous draft edit rejected ({r.status_code})")
    r = httpx.post(f"{R}/v1/servers/trips/tools/cancel_trip/enable", headers=hdr(maya))
    check(r.status_code == 403, "identity-team cannot touch mobility-team's server")
    reg = {"name": "pay-logs", "kind": "native", "upstream": logs_url, "owner_team": "payments-team",
           "description": "Payments team's log search"}
    r = httpx.post(f"{R}/v1/servers", json=reg, headers=hdr(dev))
    check(r.status_code == 403 and "mcp-registrar" in r.text, "registering needs the mcp-registrar role")
    r = httpx.post(f"{R}/v1/servers", json={**reg, "owner_team": "identity-team"}, headers=hdr(deniz))
    check(r.status_code == 403, "registrar can only register for their own team")
    r = httpx.post(f"{R}/v1/servers", json=reg, headers=hdr(deniz))
    if r.status_code == 409:  # testin tekrar çalıştırılması
        r = httpx.get(f"{R}/v1/servers/pay-logs")
    body = r.json()
    check(body.get("source") == "manual" and body.get("created_by") == "deniz" and not body.get("enabled"),
          "registered by deniz, disabled, source=manual")
    check(body.get("policy", {}).get("allow") == [{"groups": ["payments-team"]}], "default policy: owner team only")
    r = httpx.post(f"{R}/v1/heartbeats", headers=hdr(deniz),
                   json={"name": "logs", "url": logs_url, "owner_team": "payments-team"})
    check(r.status_code == 403, "cannot hijack another team's server via heartbeat")

    print("23) crawler discovers the manually registered server")
    from mcpgw.crawler.job import run_once
    from mcpgw.crawler.enrich import Enricher
    await asyncio.to_thread(run_once, Enricher())
    tools = {t["name"] for t in httpx.get(f"{R}/v1/servers/pay-logs").json()["tools"]}
    check(tools == {"search_logs", "get_log_entry"}, f"tools listed from upstream: {sorted(tools)}")

    print("24) only the owner team can enable and publish it")
    r = httpx.post(f"{R}/v1/servers/pay-logs/enable", headers=hdr(maya))
    check(r.status_code == 403, "other team cannot enable it")
    for t in sorted(tools):
        httpx.post(f"{R}/v1/servers/pay-logs/tools/{t}/enable", headers=hdr(deniz)).raise_for_status()
    httpx.post(f"{R}/v1/servers/pay-logs/enable", headers=hdr(deniz)).raise_for_status()
    rel = httpx.post(f"{R}/v1/releases", json={"message": "pay-logs"}, headers=hdr(deniz))
    check(rel.status_code == 201, f"deniz proposes #{rel.json().get('id')}")
    r = httpx.post(f"{R}/v1/releases/{rel.json()['id']}/approve", headers=hdr(maya))
    check(r.status_code == 403, "identity-team cannot approve payments-team's release")
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    r = httpx.post(f"{R}/v1/releases/{rel.json()['id']}/approve", headers=hdr(ece))
    check(r.status_code == 200 and wait_for_config_change(v), "teammate ece approves -> live")

    print("25) gateway: other teams cannot see or call it")
    check(await tool_names("pay-logs", alice) == [], "alice (support) sees no tools")
    res = await call("pay-logs", alice, "search_logs", {"service": "trips"})
    check(res.is_error and "access denied" in res.content[0].text, "alice's call denied")
    check(await tool_names("pay-logs", ece) == ["get_log_entry", "search_logs"], "payments-team sees the tools")
    res = await call("pay-logs", ece, "search_logs", {"service": "trips"})
    check(not res.is_error and (res.structured_content or {}).get("total") == 2, "payments-team can call them")
    # politika tamamen silinse bile varsayılan kapalı: yine yalnızca sahip ekip
    httpx.put(f"{R}/v1/servers/pay-logs/policy", json={}, headers=hdr(deniz)).raise_for_status()
    p = httpx.post(f"{R}/v1/releases", json={"message": "drop policy"}, headers=hdr(deniz)).json()["id"]
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(ece)).raise_for_status()
    wait_for_config_change(v)
    check(await tool_names("pay-logs", alice) == [] and len(await tool_names("pay-logs", ece)) == 2,
          "no policy at all -> default is owner team only")
    # politikayı geri yükle (sunucu Faz 6 testlerinde kullanılır, sonunda kapatılır)
    httpx.put(f"{R}/v1/servers/pay-logs/policy", json={"allow": [{"groups": ["payments-team"]}]},
              headers=hdr(deniz)).raise_for_status()
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    p = httpx.post(f"{R}/v1/releases", json={"message": "restore policy"}, headers=hdr(deniz)).json()["id"]
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(ece)).raise_for_status()
    wait_for_config_change(v)


async def phase6(alice: str) -> None:
    ece = token(sub="ece", actor_type="human", groups=["payments-team", "mcp-owner"])

    print("26) Omni MCP: one endpoint, incremental discovery, filtered by access")
    async with mcp_client("omni", alice) as c:
        names = sorted(t.name for t in (await c.list_tools()).tools)
        check(names == ["discover_servers", "discover_tools", "get_tool_schema", "invoke_tool"],
              "omni exposes only 4 meta tools (context stays small)")
        res = await c.call_tool("discover_servers", {})
        visible = {s["name"] for s in (res.structured_content or {}).get("servers", [])}
        check({"trips", "users", "logs", "issues"} <= visible and "pay-logs" not in visible,
              f"alice discovers only servers she may use: {sorted(visible)}")
        res = await c.call_tool("discover_servers", {"query": "cancel ride trip"})
        top = (res.structured_content or {}).get("servers", [{}])[0].get("name")
        check(top == "trips", f"query ranks the right server first ({top})")
        res = await c.call_tool("discover_tools", {"server": "trips"})
        tools = [t["name"] for t in (res.structured_content or {}).get("tools", [])]
        check(tools == ["get_trip", "list_trips"], f"tools filtered by policy (no cancel_trip): {tools}")
        res = await c.call_tool("get_tool_schema", {"server": "trips", "tool": "get_trip"})
        props = (res.structured_content or {}).get("inputSchema", {}).get("properties", {})
        check("trip_id" in props and "_fields" in props, "schema includes projection parameter _fields")
        res = await c.call_tool("invoke_tool", {"server": "trips", "tool": "get_trip",
                                                "arguments": {"trip_id": "t-42", "_fields": ["status", "driver.name"]}})
        check(res.structured_content == {"status": "ON_TRIP", "driver": {"name": "Kemal Arslan"}},
              f"invoke_tool + projection: {res.structured_content}")
        res = await c.call_tool("invoke_tool", {"server": "pay-logs", "tool": "search_logs", "arguments": {"service": "x"}})
        check(res.is_error and "access denied" in res.content[0].text, "invoke on another team's server is denied")
        res = await c.call_tool("discover_tools", {"server": "pay-logs"})
        check(res.is_error and "unknown server" in res.content[0].text, "...and it is invisible in discovery")
    async with mcp_client("omni", ece) as c:
        res = await c.call_tool("discover_servers", {"query": "logs"})
        vis = {s["name"] for s in (res.structured_content or {}).get("servers", [])}
        check("pay-logs" in vis and "users" not in vis, f"payments-team sees its own server: {sorted(vis)}")

    print("27) response projection on a regular endpoint")
    async with mcp_client("users", alice) as c:
        full = await c.call_tool("search_users", {"city": "Istanbul"})
        res = await c.call_tool("search_users", {"city": "Istanbul", "_fields": ["total", "items[].name"]})
    sc = res.structured_content or {}
    check(sc.get("total") == 2 and all(set(i) == {"name"} for i in sc.get("items", [])), f"only requested fields: {sc}")
    meta = (res.meta or {}).get("io.mcpgw/projection", {})
    check(meta.get("bytes_after", 1e9) < meta.get("bytes_before", 0) and len(res.content[0].text) < len(full.content[0].text),
          f"response shrank {meta.get('bytes_before')} -> {meta.get('bytes_after')} bytes")
    check(not (res.meta or {}).get("io.mcpgw/redactions"), "projected-away PII is never even scanned")

    print("28) aifx CLI (Code Mode)")
    import os
    import subprocess
    import tempfile
    env = {**os.environ, "MCPGW_TOKEN": alice, "PYTHONUTF8": "1"}
    cli = [sys.executable, "-m", "mcpgw.aifx"]
    out = subprocess.run([*cli, "mcp", "list"], capture_output=True, text=True, env=env, timeout=60)
    check(out.returncode == 0 and "trips" in out.stdout and "pay-logs" not in out.stdout, "aifx mcp list")
    out = subprocess.run([*cli, "mcp", "search", "user profile"], capture_output=True, text=True, env=env, timeout=60)
    check(out.returncode == 0 and "users.get_user" in out.stdout, "aifx mcp search finds users.get_user")
    path = os.path.join(tempfile.mkdtemp(), "trip.json")
    out = subprocess.run([*cli, "mcp", "call", "trips.get_trip", "--args", '{"trip_id":"t-41"}',
                          "--fields", "status,fare", "--out", path], capture_output=True, text=True, env=env, timeout=60)
    saved = json.loads(open(path, encoding="utf-8").read()) if out.returncode == 0 else {}
    check(saved == {"status": "COMPLETED", "fare": {"amount_minor": "9500", "currency": "TRY"}},
          f"aifx mcp call --fields --out writes a greppable file: {saved}")
    out = subprocess.run([*cli, "mcp", "call", "trips.cancel_trip", "--args", '{"trip_id":"t-42"}'],
                         capture_output=True, text=True, env=env, timeout=60)
    check(out.returncode != 0 and ("denied" in out.stderr or "unknown" in out.stderr), "CLI obeys the same policy")

    # temizlik: tekrar çalıştırılabilsin diye pay-logs'u kapat
    deniz = token(sub="deniz", actor_type="human", groups=["payments-team", "mcp-registrar"])
    httpx.post(f"{R}/v1/servers/pay-logs/disable", headers=hdr(deniz)).raise_for_status()
    p = httpx.post(f"{R}/v1/releases", json={"message": "cleanup"}, headers=hdr(deniz)).json()["id"]
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(ece)).raise_for_status()


async def phase7(alice: str) -> None:
    print("29) Prometheus metrics")
    import re
    samples = []
    for line in httpx.get(f"{GW}/metrics").text.splitlines():
        mm = re.match(r'^([a-zA-Z_:]+)(?:\{(.*)\})? ([0-9.eE+-]+)$', line)
        if mm:
            labels = dict(re.findall(r'(\w+)="([^"]*)"', mm.group(2) or ""))
            samples.append((mm.group(1), labels, float(mm.group(3))))

    def metric(name: str, **labels) -> float:
        return sum(v for n, lb, v in samples if n == name and all(lb.get(k) == x for k, x in labels.items()))

    check(metric("mcpgw_tool_calls_total", server="trips", tool="get_trip", outcome="ok") >= 1,
          "tool call counter by server/tool/outcome")
    check(metric("mcpgw_tool_calls_total", outcome="denied") >= 1 and metric("mcpgw_tool_calls_total", outcome="rate_limited") >= 1,
          "denied and rate_limited outcomes are counted")
    check(metric("mcpgw_tool_call_duration_seconds_count", server="users") >= 1, "latency histogram")
    check(metric("mcpgw_redactions_total", kind="email") >= 1, "redaction counter")
    check(metric("mcpgw_auth_failures_total") >= 2 and metric("mcpgw_config_version") >= 2, "auth failures + config version")

    print("30) distributed tracing (W3C traceparent)")
    res = await call("users", alice, "get_user", {"user_id": "u-1003"})
    tid = (res.meta or {}).get("io.mcpgw/trace_id")
    seen = httpx.get(f"{settings.USERS_HTTP_URL}/debug/last-caller").json()
    check(bool(tid) and seen.get("traceparent", "").split("-")[1:2] == [tid],
          f"upstream received traceparent of the same trace ({tid})")
    spans = httpx.get(f"{GW}/debug/traces", params={"trace_id": tid}).json()
    by_name = {s["name"]: s for s in spans}
    root, up = by_name.get("mcp.tools/call"), by_name.get("upstream.http")
    check(bool(root and up) and up["parent_id"] == root["span_id"], "span tree: mcp.tools/call -> upstream.http")
    check(root and root["attributes"].get("mcp.server") == "users" and root["attributes"].get("enduser.id") == "alice",
          "span carries server, tool and caller attributes")
    res = await call("trips", alice, "get_trip", {"trip_id": "t-42"})
    tid = (res.meta or {}).get("io.mcpgw/trace_id")
    names = {s["name"] for s in httpx.get(f"{GW}/debug/traces", params={"trace_id": tid}).json()}
    check({"POST /{server}/mcp", "mcp.tools/call", "upstream.grpc"} <= names,
          f"gRPC path traced too, under the HTTP request span: {sorted(names)}")


def persona(key: str) -> str:
    from mcpgw.common.personas import BY_KEY, token_request
    return token(**token_request(BY_KEY[key], ttl=900))


def wait_access_change(old: int, timeout: float = 10) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if httpx.get(f"{GW}/healthz").json().get("access_version", 0) > old:
            return True
        time.sleep(0.3)
    return False


async def phase_akbank() -> None:
    studio, gpt, credit_agent, other = (persona(k) for k in ("studio.agent", "gpt.agent", "credit.agent", "other.agent"))
    dev, owner, admin_tok = persona("customer.dev"), persona("customer.owner"), persona("platform.admin")
    gw_version = lambda: httpx.get(f"{GW}/healthz").json()["config_version"]  # noqa: E731

    print("31) customer-management (REST) through Muttley, DLP masks TCKN/phone/e-mail/IBAN")
    check(await tool_names("customer-management", studio) == ["get_customer_profile", "list_accounts", "search_customers"],
          "GenAI Studio sees exactly its granted customer tools")
    res = await call("customer-management", studio, "get_customer_profile", {"customer_id": "C001"})
    sc = res.structured_content or {}
    check(not res.is_error and sc.get("name") == "Ayşe Yılmaz" and sc.get("national_id") == "[REDACTED:national_id]"
          and sc.get("phone") == "[REDACTED:phone]" and sc.get("email") == "[REDACTED:email]", "profile masked")
    seen = httpx.get(f"{settings.CUSTOMER_HTTP_URL}/debug/last-caller").json()
    check(seen.get("rpc-caller") == "mcp-gateway" and seen.get("x-caller-app") == "genai-studio"
          and seen.get("x-caller-sub") == "studio.agent", f"backend saw the call via Muttley with identity {seen}")
    res = await call("customer-management", studio, "list_accounts", {"customer_id": "C001"})
    check("TR33" not in res.content[0].text and "[REDACTED:iban]" in res.content[0].text, "IBAN masked")
    mesh = httpx.get("http://127.0.0.1:8300/debug/routes").json()
    hits = {(x["service"], x["protocol"]): x["count"] for x in mesh["requests"]}
    check(hits.get(("customer-management", "http"), 0) >= 2 and hits.get(("trips", "grpc"), 0) >= 1,
          f"Muttley routed REST and gRPC by service name {hits}")

    print("32) credit-management: Thrift IDL -> tools, JSON <-> Thrift binary over TChannel")
    srv = httpx.get(f"{R}/v1/servers/credit-management").json()
    tools = {t["name"]: t for t in srv["tools"]}
    check(srv["kind"] == "tchannel" and "thrift_idl" in srv["config_keys"] and srv["tier"] == 1,
          "registered as tchannel with Thrift IDL, tier 1")
    check(set(tools) == {"get_credit_history", "get_credit_score", "list_loans", "submit_loan_application"}
          and not tools["submit_loan_application"]["enabled"], "4 tools from IDL, mutating one stays disabled")
    check(tools["list_loans"]["input_schema"]["properties"]["status"].get("enum") == ["ACTIVE", "CLOSED", "OVERDUE"],
          "Thrift enum -> JSON Schema enum")
    res = await call("credit-management", credit_agent, "get_credit_history", {"customerId": "C002"})
    sc = res.structured_content or {}
    check(not res.is_error and sc.get("totalOutstanding", {}).get("amountMinor") == 4800000
          and sc["records"][1]["status"] == "OVERDUE", "get_credit_history decoded (i64, enum names, nested lists)")
    res = await call("credit-management", credit_agent, "get_credit_score", {"customerId": "C999"})
    check(res.is_error and "NotFound" in res.content[0].text, "Thrift exception -> isError with its IDL name")
    res = await call("credit-management", credit_agent, "list_loans", {"customerId": "C001", "status": "BOGUS"})
    check(res.is_error and "invalid arguments" in res.content[0].text, "bad enum value rejected before the wire")
    res = await call("credit-management", credit_agent, "get_credit_history",
                     {"customerId": "C001", "_fields": ["customerName", "records[].loanId"]})
    check(res.structured_content == {"customerName": "Ayşe Yılmaz", "records": [{"loanId": "L-10021"}, {"loanId": "L-10022"}]},
          f"projection works on Thrift results too: {res.structured_content}")

    print("33) document-management: native MCP via MCPFx heartbeat metric")
    hbs = {h["name"]: h for h in httpx.get(f"{R}/v1/heartbeats", params={"max_age": 30}).json()}
    check(hbs.get("document-management", {}).get("framework", "").startswith("mcpfx/"), "MCPFx heartbeat metric is fresh")
    doc = httpx.get(f"{R}/v1/servers/document-management").json()
    check(doc["kind"] == "native" and doc["source"] == "heartbeat", "discovered as native proxy server")
    res = await call("document-management", gpt, "search_documents", {"query": "kvkk maskeleme"})
    sc = res.structured_content or {}
    check(not res.is_error and sc.get("items", [{}])[0].get("doc_id") == "DOC-103" and sc.get("served_for") == "gpt.agent",
          "AkbankGPT searches documents, identity reaches the native server")
    res = await call("document-management", studio, "get_document", {"doc_id": "DOC-103"})
    check("10000000146" not in res.content[0].text and "[REDACTED:national_id]" in res.content[0].text,
          "free-text TCKN in a document is masked")

    print("34) application x tool grants (default deny, revoke takes effect on the next call)")
    check(await tool_names("customer-management", other) == [], "Other Team agent sees no tools")
    res = await call("customer-management", other, "get_customer_profile", {"customer_id": "C001"})
    check(res.is_error and "no grant" in res.content[0].text, "...and its call is denied (no grant)")
    res = await call("customer-management", gpt, "get_customer_profile", {"customer_id": "C001"})
    check(res.is_error and "access denied" in res.content[0].text, "AkbankGPT has no customer grant -> denied")
    r = httpx.put(f"{R}/v1/applications/genai-studio/grants", headers=hdr(dev),
                  json={"server": "customer-management", "tool": "list_accounts", "allowed": False})
    check(r.status_code == 403, "only platform admins change grants")
    av = httpx.get(f"{GW}/healthz").json()["access_version"]
    httpx.put(f"{R}/v1/applications/genai-studio/grants", headers=hdr(admin_tok),
              json={"server": "customer-management", "tool": "list_accounts", "allowed": False}).raise_for_status()
    res = await call("customer-management", studio, "list_accounts", {"customer_id": "C001"})
    check(res.is_error and "no grant" in res.content[0].text, "revoked grant: the very next call is denied")
    check(wait_access_change(av) and "list_accounts" not in await tool_names("customer-management", studio),
          "...and the tool disappears from tools/list")
    httpx.put(f"{R}/v1/applications/genai-studio/grants", headers=hdr(admin_tok),
              json={"server": "customer-management", "tool": "list_accounts", "allowed": True}).raise_for_status()
    res = await call("customer-management", studio, "list_accounts", {"customer_id": "C002"})
    check(not res.is_error, "re-granted -> allowed again")

    print("35) maker / checker on the Customer Team")
    new_desc = "Retrieve a customer's profile by customer number (e.g. C001): segment, branch, contact (masked)."
    rput(f"{R}/v1/servers/customer-management/tools/get_customer_profile/override",
         json={"description": new_desc}, headers=hdr(dev)).raise_for_status()
    r = httpx.post(f"{R}/v1/releases", json={"message": "better description"}, headers=hdr(dev))
    pid = r.json().get("id")
    check(r.status_code == 201 and r.json()["servers"] == ["customer-management"], f"customer.dev opens change #{pid}")
    r = httpx.post(f"{R}/v1/releases/{pid}/approve", headers=hdr(dev))
    check(r.status_code == 403, "developer cannot approve (own request, no owner role)")
    r = httpx.post(f"{R}/v1/releases/{pid}/approve", headers=hdr(admin_tok))
    check(r.status_code == 403 and "cannot bypass" in r.text, "platform admin cannot bypass owner approval")
    v = gw_version()
    r = httpx.post(f"{R}/v1/releases/{pid}/approve", headers=hdr(owner))
    check(r.status_code == 200 and wait_for_config_change(v), "customer.owner approves -> live without restart")
    check((await tool_descs("customer-management", studio)).get("get_customer_profile") == new_desc,
          "gateway serves the approved v2 description")
    rput(f"{R}/v1/servers/customer-management/tools/get_customer_profile/override",
         json={"description": None}, headers=hdr(dev)).raise_for_status()
    p = httpx.post(f"{R}/v1/releases", json={"message": "revert"}, headers=hdr(dev)).json()["id"]
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(owner)).raise_for_status()

    print("36) Tool Builder + lifecycle status (disabled -> draft -> pending -> published)")
    status = lambda name: next((t["status"] for t in httpx.get(f"{R}/v1/tools").json()  # noqa: E731
                                if t["server"] == "customer-management" and t["name"] == name), None)
    tb = {"name": "get_customer_segment", "description": "Get the segment of a customer (Retail, Private, SME).",
          "method": "GET", "path": "/customers/{customer_id}",
          "input_schema": {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"]}}
    r = httpx.post(f"{R}/v1/servers/customer-management/tools", json=tb, headers=hdr(dev))
    if r.status_code == 409:  # tekrar çalıştırma
        r = httpx.get(f"{R}/v1/servers/customer-management")
    check(r.status_code in (200, 201) and status("get_customer_segment") == "disabled", "builder tool created disabled")
    httpx.post(f"{R}/v1/servers/customer-management/tools/get_customer_segment/enable", headers=hdr(dev)).raise_for_status()
    check(status("get_customer_segment") == "draft", "enabled in draft -> status draft")
    p = httpx.post(f"{R}/v1/releases", json={"message": "new tool"}, headers=hdr(dev)).json()["id"]
    check(status("get_customer_segment") == "pending", f"change request #{p} -> status pending")
    v = gw_version()
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(owner)).raise_for_status()
    wait_for_config_change(v)
    check(status("get_customer_segment") == "published", "approved -> status published")
    from mcpgw.crawler.enrich import Enricher
    from mcpgw.crawler.job import run_once
    await asyncio.to_thread(run_once, Enricher())
    t = next(t for t in httpx.get(f"{R}/v1/servers/customer-management").json()["tools"] if t["name"] == "get_customer_segment")
    check(t["enabled"] and t["origin"] == "builder", "re-crawl does not retire a builder tool")
    httpx.post(f"{R}/v1/servers/customer-management/tools/get_customer_segment/disable", headers=hdr(dev)).raise_for_status()
    p = httpx.post(f"{R}/v1/releases", json={"message": "remove builder tool"}, headers=hdr(dev)).json()["id"]
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(owner)).raise_for_status()

    print("37) emergency disable (immediate) and re-enable through review")
    v = gw_version()
    r = httpx.post(f"{R}/v1/servers/document-management/emergency-disable", json={"reason": "e2e drill"}, headers=hdr(dev))
    check(r.status_code == 403, "a developer of another team cannot emergency-disable")
    r = httpx.post(f"{R}/v1/servers/document-management/emergency-disable", json={"reason": "e2e drill"},
                   headers=hdr(admin_tok))
    check(r.status_code == 201 and r.json()["kind"] == "emergency" and wait_for_config_change(v),
          "platform admin pulls document-management out of the live config")
    r = httpx.post(f"{GW}/document-management/mcp", headers=hdr(gpt), json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    check(r.status_code == 404, f"endpoint gone right away ({r.status_code})")
    httpx.post(f"{R}/v1/servers/document-management/enable", headers=hdr(admin_tok)).raise_for_status()
    p = httpx.post(f"{R}/v1/releases", json={"message": "re-enable"}, headers=hdr(admin_tok)).json()["id"]
    v = gw_version()
    r = httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(persona("knowledge.owner")))
    check(r.status_code == 200 and wait_for_config_change(v), "re-enabled after the owning team approved")

    print("38) AutoCrawler as a Cadence workflow ('Scan now' signal)")
    runs = httpx.get(f"{R}/v1/discovery/runs").json()["runs"]
    types = {e["type"] for e in runs[0]["history"]} if runs else set()
    check(runs and {"WorkflowExecutionStarted", "ActivityTaskCompleted", "WorkflowExecutionCompleted"} <= types,
          f"workflow history recorded ({len(runs[0]['history']) if runs else 0} events)")
    acts = {e.get("activity") for e in runs[0]["history"]} if runs else set()
    check({"ScanIDLRegistry", "QueryHeartbeatMetrics", "FetchIDL", "EnrichAndUpsertTools"} <= acts, "Uber's activities")
    last = runs[0]["id"] if runs else 0
    httpx.post(f"{R}/v1/discovery/scan", headers=hdr(dev)).raise_for_status()
    deadline, got = time.time() + 40, None
    while time.time() < deadline and not got:
        got = next((x for x in httpx.get(f"{R}/v1/discovery/runs").json()["runs"]
                    if x["id"] > last and x["trigger"] == "signal"), None)
        time.sleep(0.5)
    check(got is not None and got["history"][1]["type"] == "WorkflowExecutionSignaled",
          "'Scan now' signal started a new run")

    print("39) audit trail")
    actions = {a["action"] for a in httpx.get(f"{R}/v1/audit", params={"limit": 500}).json()}
    check({"GRANT", "REVOKE", "CHANGE_REQUESTED", "RELEASE_PUBLISHED", "EMERGENCY_DISABLE", "TOOL_CREATED_DRAFT",
           "DISCOVERY_SCAN_REQUESTED"} <= actions, "control-plane actions are audited")
    calls = httpx.get(f"{GW}/debug/audit", params={"limit": 100}).json()
    check(any(c["app"] == "other-app" and c["outcome"] == "denied" for c in calls)
          and all("latency_ms" in c for c in calls), "data-plane calls audited with application, outcome and latency")

    print("40) aifx as an application agent")
    import os
    import subprocess
    env = {**os.environ, "AIFX_TOKEN": credit_agent, "PYTHONUTF8": "1"}
    out = subprocess.run([sys.executable, "-m", "mcpgw.aifx", "mcp", "search", "credit history"],
                         capture_output=True, text=True, env=env, timeout=60)
    check(out.returncode == 0 and "credit-management.get_credit_history" in out.stdout
          and "document-management" not in out.stdout, "aifx search only shows granted tools")


def _publish_as(maker: str, checker: str, message: str) -> bool:
    """maker talep açar, checker onaylar. Fark yoksa False."""
    r = httpx.post(f"{R}/v1/releases", json={"message": message}, headers=hdr(maker))
    if r.status_code == 409 and "nothing to publish" in r.text:
        return False
    r.raise_for_status()
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    httpx.post(f"{R}/v1/releases/{r.json()['id']}/approve", headers=hdr(checker)).raise_for_status()
    return wait_for_config_change(v)


def _decommission(name: str, dev_: str, own_: str) -> int:
    """Sunucuyu taslakta kapatır, bu değişikliği yayınlar ve kaydı siler. DELETE durum kodunu döner."""
    httpx.post(f"{R}/v1/servers/{name}/disable", headers=hdr(dev_)).raise_for_status()
    _publish_as(dev_, own_, f"decommission {name}")
    return httpx.delete(f"{R}/v1/servers/{name}", headers=hdr(dev_)).status_code


async def phase_teams() -> None:
    from mcpgw.crawler.enrich import Enricher
    from mcpgw.crawler.job import run_once
    cdev, cown, tdev, town = (persona(k) for k in ("cards.dev", "cards.owner", "treasury.dev", "treasury.owner"))
    lead, admin_tok, studio, gpt = (persona(k) for k in ("studio.lead", "platform.admin", "studio.agent", "gpt.agent"))

    # Demo ortamında ekipler bu sunucuları portaldan zaten kaydetmiş olabilir: önce temiz duruma getir
    for name, dev_, own_ in (("cards-service", cdev, cown), ("fx-markets", tdev, town)):
        if httpx.get(f"{R}/v1/servers/{name}").status_code == 200:
            _decommission(name, dev_, own_)

    print("41) Kart Platformu registers its own REST service (not in the IDL catalog)")
    reg = {"name": "cards-service", "kind": "http", "upstream": "http://127.0.0.1:8105", "owner_team": "cards-team",
           "description": "Card inventory, limits and transactions (Cards Platform).", "tier": 2, "allow_apps": True}
    r = httpx.post(f"{R}/v1/servers", json={**reg, "owner_team": "customer-team"}, headers=hdr(cdev))
    check(r.status_code == 403, "cards.dev cannot register for another team")
    r = httpx.post(f"{R}/v1/servers", json=reg, headers=hdr(cdev))
    check(r.status_code == 201 and r.json()["openapi_url"].endswith("/openapi.json") and not r.json()["enabled"],
          "cards-service registered (REST, disabled, OpenAPI URL defaulted)")
    await asyncio.to_thread(run_once, Enricher())
    tools = {t["name"]: t for t in httpx.get(f"{R}/v1/servers/cards-service").json()["tools"]}
    check(set(tools) == {"list_cards", "get_card", "list_card_transactions", "block_card"}
          and not any(t["enabled"] for t in tools.values()), f"crawler found the tools from OpenAPI: {sorted(tools)}")
    for t in ("list_cards", "get_card", "list_card_transactions"):
        httpx.post(f"{R}/v1/servers/cards-service/tools/{t}/enable", headers=hdr(cdev)).raise_for_status()
    httpx.post(f"{R}/v1/servers/cards-service/enable", headers=hdr(cdev)).raise_for_status()
    p = httpx.post(f"{R}/v1/releases", json={"message": "onboard cards-service"}, headers=hdr(cdev)).json()["id"]
    check(httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(cdev)).status_code == 403, "maker cannot approve")
    v = httpx.get(f"{GW}/healthz").json()["config_version"]
    httpx.post(f"{R}/v1/releases/{p}/approve", headers=hdr(cown)).raise_for_status()
    check(wait_for_config_change(v), "cards.owner approves -> /cards-service/mcp is live")
    deadline, routed = time.time() + 8, False
    while time.time() < deadline and not routed:
        routed = any(x["service"] == "cards-service" and x["source"] == "registry"
                     for x in httpx.get("http://127.0.0.1:8300/debug/routes").json()["routes"])
        time.sleep(0.5)
    check(routed, "Muttley learned the new service from the registry (service discovery)")

    print("42) GenAI Studio requests access, platform admin approves")
    r = httpx.post(f"{R}/v1/access/requests", headers=hdr(cdev),
                   json={"app": "genai-studio", "server": "cards-service", "tool": "list_cards", "reason": "x"})
    check(r.status_code == 403, "only the application's own team can request access")
    res = await call("cards-service", studio, "list_cards", {"customer_id": "C001"})
    check(res.is_error and "no grant" in res.content[0].text, "before approval: denied (default deny)")
    r = httpx.post(f"{R}/v1/access/requests", headers=hdr(lead),
                   json={"app": "genai-studio", "server": "cards-service", "tool": "list_cards",
                         "reason": "Kart asistanı: müşterinin kartlarını listeler"})
    rid = r.json().get("id")
    check(r.status_code == 201 and r.json()["status"] == "pending", f"studio.lead opened access request #{rid}")
    check(httpx.post(f"{R}/v1/access/requests/{rid}/approve", headers=hdr(lead)).status_code == 403,
          "the requester cannot approve")
    r = httpx.post(f"{R}/v1/access/requests/{rid}/approve", headers=hdr(admin_tok), json={"note": "ok"})
    check(r.status_code == 200 and r.json()["status"] == "approved", "platform admin approved -> grant created")
    res = await call("cards-service", studio, "list_cards", {"customer_id": "C001"})
    sc = res.structured_content or {}
    check(not res.is_error and sc.get("total") == 2 and sc["cards"][0]["card_number"] == "[REDACTED:card]",
          "GenAI Studio lists cards; PAN masked by DLP")
    seen = httpx.get("http://127.0.0.1:8105/debug/last-caller").json()
    check(seen.get("rpc-caller") == "mcp-gateway" and seen.get("x-caller-app") == "genai-studio",
          "call reached cards-service through Muttley")
    res = await call("cards-service", gpt, "list_cards", {"customer_id": "C001"})
    check(res.is_error and "access denied" in res.content[0].text, "AkbankGPT (no request, no grant) is denied")

    print("43) Hazine registers its native MCP server (no MCPFx heartbeat)")
    reg = {"name": "fx-markets", "kind": "native", "upstream": "http://127.0.0.1:8204/mcp", "owner_team": "treasury-team",
           "description": "FX and deposit rates (Treasury).", "tier": 2, "allow_apps": True}
    r = httpx.post(f"{R}/v1/servers", json=reg, headers=hdr(tdev))
    check(r.status_code == 201 and r.json()["kind"] == "native", "fx-markets registered")
    await asyncio.to_thread(run_once, Enricher())
    tools = {t["name"] for t in httpx.get(f"{R}/v1/servers/fx-markets").json()["tools"]}
    check(tools == {"get_fx_rate", "list_fx_rates", "get_deposit_rates"}, f"tools from listTools: {sorted(tools)}")
    for t in sorted(tools):
        httpx.post(f"{R}/v1/servers/fx-markets/tools/{t}/enable", headers=hdr(tdev)).raise_for_status()
    httpx.post(f"{R}/v1/servers/fx-markets/enable", headers=hdr(tdev)).raise_for_status()
    check(_publish_as(tdev, town, "onboard fx-markets"), "treasury.owner approved -> live")
    res = await call("fx-markets", tdev, "get_fx_rate", {"pair": "USDTRY"})
    sc = res.structured_content or {}
    check(not res.is_error and sc.get("buy") == 41.82 and sc.get("served_for") == "treasury.dev",
          "team member calls get_fx_rate through the native proxy")
    check(await tool_names("fx-markets", studio) == [], "applications see nothing until a grant exists")

    print("44) decommission: disable, publish, deregister (demo can be replayed)")
    r = httpx.delete(f"{R}/v1/servers/fx-markets", headers=hdr(tdev))
    check(r.status_code == 409, "a live server cannot be deregistered")
    for name, dev_, own_ in (("cards-service", cdev, cown), ("fx-markets", tdev, town)):
        check(_decommission(name, dev_, own_) == 204, f"{name} deregistered by its team")
    grants = {a["name"]: a["grants"] for a in httpx.get(f"{R}/v1/applications").json()}
    check("cards-service" not in grants["genai-studio"], "its grants are removed too")


if __name__ == "__main__":
    asyncio.run(main())
