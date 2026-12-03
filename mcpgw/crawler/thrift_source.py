"""Thrift servis metotlarını MCP araçlarına çevirir (Uber'de TChannel servisleri için IDL-backed keşif).

Eşleme (Thrift -> JSON Schema):
  bool -> boolean, byte/i16/i32/i64 -> integer, double -> number, string -> string, binary -> string (base64)
  enum -> string enum=[...], struct -> object (derinlik sınırı: 6), list/set -> array,
  map<K,V> -> object additionalProperties=V
'required' alanlar JSON Schema'da required olur. Alan doc yorumları açıklamaya taşınır.
"""

from typing import Any

from mcpgw.common.thrift import TMethod, TType, ThriftIDL
from mcpgw.crawler.drafts import ToolDraft, looks_mutating, snake

_MAX_DEPTH = 6
_SCALAR = {"bool": {"type": "boolean"}, "byte": {"type": "integer"}, "i16": {"type": "integer"},
           "i32": {"type": "integer"}, "i64": {"type": "integer"}, "double": {"type": "number"},
           "string": {"type": "string"}, "binary": {"type": "string", "contentEncoding": "base64"}}


def type_schema(idl: ThriftIDL, t: TType, depth: int = 0) -> dict[str, Any]:
    k = t[0]
    if k in _SCALAR:
        return dict(_SCALAR[k])
    if k == "enum":
        return {"type": "string", "enum": list(idl.enums[t[1]])}
    if k in ("list", "set"):
        out = {"type": "array", "items": type_schema(idl, t[1], depth + 1)}
        if k == "set":
            out["uniqueItems"] = True
        return out
    if k == "map":
        return {"type": "object", "additionalProperties": type_schema(idl, t[2], depth + 1)}
    if k == "struct":
        s = idl.structs[t[1]]
        if depth >= _MAX_DEPTH:
            return {"type": "object", "description": f"{s.name} (truncated)"}
        props, req = {}, []
        for f in s.fields:
            props[f.name] = type_schema(idl, f.type, depth + 1)
            if f.doc:
                props[f.name]["description"] = f.doc
            if f.required:
                req.append(f.name)
        out = {"type": "object", "properties": props, "additionalProperties": False}
        if req:
            out["required"] = req
        if s.doc:
            out["description"] = s.doc
        return out
    return {}


def method_schema(idl: ThriftIDL, m: TMethod) -> dict[str, Any]:
    props, req = {}, []
    for f in m.args:
        props[f.name] = type_schema(idl, f.type)
        if f.doc:
            props[f.name]["description"] = f.doc
        if f.required or f.doc.lower().startswith("required"):
            req.append(f.name)
    schema: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if req:
        schema["required"] = req
    return schema


def drafts_from_thrift(idl: ThriftIDL, services: list[str], idl_file: str) -> list[ToolDraft]:
    drafts = []
    for svc_name in services:
        svc = idl.services[svc_name]
        for m in svc.methods.values():
            if m.oneway:
                continue
            doc = m.doc
            if m.throws:
                doc += " Errors: " + ", ".join(f.type[1] for f in m.throws) + "."
            drafts.append(ToolDraft(
                name=snake(m.name), source_doc=doc.strip(), input_schema=method_schema(idl, m),
                binding={"service": svc_name, "method": m.name, "timeout": 10, "idl": idl_file},
                mutating=looks_mutating(m.name),
                output_hint=type_schema(idl, m.returns) if m.returns else {},
            ))
    return drafts
