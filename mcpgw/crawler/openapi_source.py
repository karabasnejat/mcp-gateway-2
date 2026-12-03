"""OpenAPI 3.x operasyonlarını MCP araçlarına çevirir.

- path ve query parametreleri -> input_schema property'leri (path olanlar required)
- application/json requestBody (object) -> property'leri düzleştirilir, binding.body_params
- $ref'ler çözülür; OpenAPI 3.1'in `anyOf: [X, {type: null}]` kalıbı X'e sadeleştirilir
- Araç adı: operationId temizse o, değilse method + path'ten türetilir
"""

import re
from typing import Any

from mcpgw.crawler.drafts import ToolDraft, snake

_METHODS = ("get", "post", "put", "patch", "delete")
_CLEAN_OPID = re.compile(r"^[a-z][a-z0-9_]{0,48}$")


def _resolve(spec: dict, node: Any, seen: frozenset = frozenset()) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            ref = node["$ref"]
            if ref in seen:
                return {"type": "object", "description": "(recursive)"}
            target = spec
            for part in ref.lstrip("#/").split("/"):
                target = target[part]
            return _resolve(spec, target, seen | {ref})
        return {k: _resolve(spec, v, seen) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(spec, v, seen) for v in node]
    return node


def _simplify(s: Any) -> Any:
    if isinstance(s, list):
        return [_simplify(v) for v in s]
    if not isinstance(s, dict):
        return s
    s = {k: _simplify(v) for k, v in s.items() if k != "title"}
    for key in ("anyOf", "oneOf"):
        opts = s.get(key)
        if isinstance(opts, list):
            non_null = [o for o in opts if o.get("type") != "null"]
            if len(non_null) == 1 and len(non_null) < len(opts):
                s.pop(key)
                s = {**non_null[0], **s}
    return s


def _tool_name(op: dict, method: str, path: str) -> str:
    op_id = op.get("operationId", "")
    if _CLEAN_OPID.match(op_id) and "__" not in op_id:
        return op_id
    parts = [p.strip("{}") if not p.startswith("{") else f"by_{p.strip('{}')}" for p in path.split("/") if p]
    return snake("_".join([method, *parts]))[:64]


def drafts_from_openapi(spec: dict) -> list[ToolDraft]:
    drafts = []
    for path, item in spec.get("paths", {}).items():
        shared_params = item.get("parameters", [])
        for method in _METHODS:
            op = item.get(method)
            if not op or op.get("deprecated"):
                continue
            op = _resolve(spec, op)
            props: dict[str, Any] = {}
            required: list[str] = []
            query: list[str] = []
            for p in [*_resolve(spec, shared_params), *op.get("parameters", [])]:
                if p.get("in") not in ("path", "query"):
                    continue  # header/cookie parametreleri ajana açılmaz
                schema = _simplify(p.get("schema", {"type": "string"}))
                if p.get("description"):
                    schema["description"] = p["description"]
                props[p["name"]] = schema
                if p["in"] == "path" or p.get("required"):
                    required.append(p["name"])
                if p["in"] == "query":
                    query.append(p["name"])

            binding: dict[str, Any] = {"method": method.upper(), "path": path, "query_params": query, "timeout": 10}
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            if body:
                body = _simplify(body)
                body_props = body.get("properties", {})
                for k, v in body_props.items():
                    props.setdefault(k, v)
                required += [k for k in body.get("required", []) if k not in required]
                binding["body_params"] = list(body_props)

            schema: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
            if required:
                schema["required"] = required
            summary = op.get("summary", "").strip()
            if summary and summary[-1] not in ".!?":
                summary += "."
            doc = " ".join(x for x in (summary, op.get("description", "").strip()) if x)
            ok = op.get("responses", {}).get("200") or op.get("responses", {}).get("201") or {}
            out_schema = _simplify(ok.get("content", {}).get("application/json", {}).get("schema", {}))
            drafts.append(ToolDraft(
                name=_tool_name(op, method, path), source_doc=doc, input_schema=schema, binding=binding,
                mutating=method != "get", output_hint=out_schema,
            ))
    return drafts
