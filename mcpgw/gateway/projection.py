"""Response projection: LLM cevaptan yalnızca istediği alanları alır (GraphQL benzeri).

Gateway her aracın inputSchema'sına opsiyonel bir `_fields` parametresi ekler. LLM nokta
ile ayrılmış yollar verir, ör. ["status", "driver.name", "trips[].fare.amount_minor"].
Listeler şeffaftır: "trips.status" ile "trips[].status" aynı şeydir.

`_fields` upstream'e hiç gönderilmez; cevap, upstream'den döndükten sonra ve redaction'dan
ÖNCE kırpılır (daha az veri taranır). Büyük cevaplarda bağlam ve maliyet tasarrufu sağlar.
"""

import json
from typing import Any

FIELD = "_fields"

SCHEMA = {
    "type": "array",
    "items": {"type": "string"},
    "description": (
        "Optional. Return only these fields of the result, as dot paths "
        "(use [] for list items), e.g. [\"status\", \"driver.name\", \"items[].id\"]. "
        "Omit to get the full response."
    ),
}


def with_projection(schema: dict) -> dict:
    props = dict(schema.get("properties") or {})
    if FIELD in props:
        return schema
    props[FIELD] = SCHEMA
    return {**schema, "type": schema.get("type", "object"), "properties": props}


def _tree(paths: list[str]) -> dict:
    root: dict = {}
    for p in paths:
        node = root
        for part in p.replace("[]", "").split("."):
            if not part:
                continue
            node = node.setdefault(part, {})
    return root


def _apply(data: Any, tree: dict) -> Any:
    if not tree:  # yaprak: değerin tamamı
        return data
    if isinstance(data, list):
        return [_apply(x, tree) for x in data]
    if isinstance(data, dict):
        return {k: _apply(data[k], sub) for k, sub in tree.items() if k in data}
    return data


def project_result(result: dict, fields: list[str]) -> dict:
    sc = result.get("structuredContent")
    if result.get("isError") or not isinstance(sc, dict) or not fields:
        return result
    before = len(json.dumps(sc, ensure_ascii=False))
    projected = _apply(sc, _tree(fields))
    after = len(json.dumps(projected, ensure_ascii=False))
    out = {**result, "structuredContent": projected,
           "content": [{"type": "text", "text": json.dumps(projected, ensure_ascii=False, indent=2)}]}
    out["_meta"] = {**result.get("_meta", {}),
                    "io.mcpgw/projection": {"fields": fields, "bytes_before": before, "bytes_after": after}}
    return out
