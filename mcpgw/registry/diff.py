"""İki snapshot arasındaki farkı incelenebilir değişiklik kayıtlarına çevirir.

Her kayıt: {"server", "tool"?, "op", "field"?, "before"?, "after"?}
op: server_added | server_removed | server_changed | tool_added | tool_removed | tool_changed

Snapshot'ta yalnızca açık sunucu/araçlar olduğu için 'bir aracı açmak' tool_added olarak görünür.
Büyük/opak alanlar (descriptor_set_b64) diff'te hash'leriyle temsil edilir.
"""

from typing import Any

_SERVER_FIELDS = ("kind", "upstream", "description", "owner_team", "tier", "policy", "config")
_TOOL_FIELDS = ("description", "input_schema", "binding")


def _config_view(cfg: dict) -> dict:
    return {k: v for k, v in (cfg or {}).items() if k not in ("descriptor_set_b64", "thrift_idl")}


def _server_view(s: dict) -> dict:
    return {**{f: s.get(f) for f in _SERVER_FIELDS}, "config": _config_view(s.get("config", {})),
            "tools": sorted(t["name"] for t in s.get("tools", []))}


def snapshot_diff(old: dict, new: dict) -> list[dict[str, Any]]:
    o = {s["name"]: s for s in old.get("servers", [])}
    n = {s["name"]: s for s in new.get("servers", [])}
    out: list[dict[str, Any]] = []
    for name in sorted(o.keys() | n.keys()):
        if name not in o:
            out.append({"server": name, "op": "server_added", "after": _server_view(n[name])})
            out += [{"server": name, "tool": t["name"], "op": "tool_added", "after": t} for t in n[name]["tools"]]
            continue
        if name not in n:
            out.append({"server": name, "op": "server_removed", "before": _server_view(o[name])})
            continue
        so, sn = o[name], n[name]
        for f in _SERVER_FIELDS:
            before = _config_view(so.get(f, {})) if f == "config" else so.get(f)
            after = _config_view(sn.get(f, {})) if f == "config" else sn.get(f)
            if before != after:
                out.append({"server": name, "op": "server_changed", "field": f, "before": before, "after": after})
        to = {t["name"]: t for t in so.get("tools", [])}
        tn = {t["name"]: t for t in sn.get("tools", [])}
        for tool in sorted(to.keys() | tn.keys()):
            if tool not in to:
                out.append({"server": name, "tool": tool, "op": "tool_added", "after": tn[tool]})
            elif tool not in tn:
                out.append({"server": name, "tool": tool, "op": "tool_removed", "before": to[tool]})
            else:
                for f in _TOOL_FIELDS:
                    if to[tool].get(f) != tn[tool].get(f):
                        out.append({"server": name, "tool": tool, "op": "tool_changed", "field": f,
                                    "before": to[tool].get(f), "after": tn[tool].get(f)})
    return out


def affected_servers(diff: list[dict]) -> set[str]:
    return {d["server"] for d in diff}
