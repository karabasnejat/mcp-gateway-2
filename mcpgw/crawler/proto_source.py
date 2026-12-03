"""Protobuf servis metotlarını MCP araçlarına çevirir.

Eşleme kuralları (proto3 -> JSON Schema, protobuf JSON mapping ile uyumlu):
  int32/uint32/sint32/fixed32  -> integer
  int64/uint64/...             -> integer (json_format string de kabul eder)
  float/double                 -> number
  bool                         -> boolean
  string                       -> string
  bytes                        -> string (base64)
  enum                         -> string, enum=[...] (UNSPECIFIED hariç)
  message                      -> object (derinlik sınırı: 6)
  repeated                     -> array, map<k,v> -> object additionalProperties
  google.protobuf.Timestamp    -> string date-time; Duration -> string ("3.5s")
  Struct/Value                 -> object / any; wrappers -> alttaki tip

proto3'te 'required' yok. Kural: alan yorumu "Required." ile başlıyorsa required kabul edilir.
"""

from typing import Any

from google.protobuf.descriptor import Descriptor, FieldDescriptor

from mcpgw.common.protos import ProtoBundle
from mcpgw.crawler.drafts import ToolDraft, looks_mutating, snake

_T = FieldDescriptor
_INT = {_T.TYPE_INT32, _T.TYPE_UINT32, _T.TYPE_SINT32, _T.TYPE_FIXED32, _T.TYPE_SFIXED32,
        _T.TYPE_INT64, _T.TYPE_UINT64, _T.TYPE_SINT64, _T.TYPE_FIXED64, _T.TYPE_SFIXED64}
_NUM = {_T.TYPE_FLOAT, _T.TYPE_DOUBLE}
_WRAPPERS = {
    "google.protobuf.StringValue": {"type": "string"}, "google.protobuf.BoolValue": {"type": "boolean"},
    "google.protobuf.Int32Value": {"type": "integer"}, "google.protobuf.Int64Value": {"type": "integer"},
    "google.protobuf.UInt32Value": {"type": "integer"}, "google.protobuf.UInt64Value": {"type": "integer"},
    "google.protobuf.FloatValue": {"type": "number"}, "google.protobuf.DoubleValue": {"type": "number"},
    "google.protobuf.BytesValue": {"type": "string", "contentEncoding": "base64"},
}
_MAX_DEPTH = 6


def message_schema(b: ProtoBundle, desc: Descriptor, depth: int = 0, *, for_input: bool = True) -> dict[str, Any]:
    wk = _well_known(desc.full_name)
    if wk is not None:
        return wk
    if depth >= _MAX_DEPTH:
        return {"type": "object", "description": f"{desc.full_name} (truncated: max depth)"}
    props, required = {}, []
    for f in desc.fields:
        s = _field_schema(b, f, depth)
        doc = b.comments.get(f"{desc.full_name}.{f.name}")
        if doc:
            if doc.lower().startswith("required.") and for_input:
                required.append(f.name)
                doc = doc[len("required."):].strip()
            if doc:
                s["description"] = doc
        props[f.name] = s
    out: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        out["required"] = required
    if for_input:
        out["additionalProperties"] = False
    return out


def _field_schema(b: ProtoBundle, f: FieldDescriptor, depth: int) -> dict[str, Any]:
    if f.message_type is not None and f.message_type.GetOptions().map_entry:
        value_f = f.message_type.fields_by_name["value"]
        return {"type": "object", "additionalProperties": _scalar_or_message(b, value_f, depth + 1)}
    item = _scalar_or_message(b, f, depth + 1)
    if _repeated(f):
        return {"type": "array", "items": item}
    return item


def _scalar_or_message(b: ProtoBundle, f: FieldDescriptor, depth: int) -> dict[str, Any]:
    t = f.type
    if t in _INT:
        return {"type": "integer"}
    if t in _NUM:
        return {"type": "number"}
    if t == _T.TYPE_BOOL:
        return {"type": "boolean"}
    if t == _T.TYPE_STRING:
        return {"type": "string"}
    if t == _T.TYPE_BYTES:
        return {"type": "string", "contentEncoding": "base64"}
    if t == _T.TYPE_ENUM:
        values = [v.name for v in f.enum_type.values if v.number != 0 or not v.name.endswith("UNSPECIFIED")]
        return {"type": "string", "enum": values}
    if t in (_T.TYPE_MESSAGE, _T.TYPE_GROUP):
        return message_schema(b, f.message_type, depth, for_input=True)
    return {}


def _well_known(name: str) -> dict[str, Any] | None:
    if name == "google.protobuf.Timestamp":
        return {"type": "string", "format": "date-time", "description": "RFC 3339, e.g. 2026-01-02T15:04:05Z"}
    if name == "google.protobuf.Duration":
        return {"type": "string", "description": "Duration in seconds with 's' suffix, e.g. '3.5s'"}
    if name == "google.protobuf.Struct":
        return {"type": "object"}
    if name in ("google.protobuf.Value", "google.protobuf.Any"):
        return {}
    if name == "google.protobuf.FieldMask":
        return {"type": "string", "description": "Comma-separated field paths"}
    if name == "google.protobuf.Empty":
        return {"type": "object", "properties": {}}
    return _WRAPPERS.get(name)


def _output_hint(b: ProtoBundle, desc: Descriptor) -> dict[str, Any]:
    """LLM'e verilecek kısa cevap özeti: alan adları ve tipleri (iç içe 2 seviye)."""
    def walk(d: Descriptor, lvl: int) -> dict:
        out = {}
        for f in d.fields:
            if f.message_type is not None and _well_known(f.message_type.full_name) is None and lvl < 2:
                out[f.name] = walk(f.message_type, lvl + 1)
            else:
                out[f.name] = f.enum_type.name if f.enum_type else _scalar_or_message(b, f, 0).get("type", "?")
            if _repeated(f):
                out[f.name] = [out[f.name]]
        return out
    return walk(desc, 0)


def drafts_from_proto(b: ProtoBundle, services: list[str], file_ref: str) -> list[ToolDraft]:
    drafts = []
    for svc_name in services:
        svc = b.service(svc_name)
        for m in svc.methods:
            if m.client_streaming or m.server_streaming:
                continue  # POC: yalnızca unary
            doc = b.comments.get(f"{svc.full_name}.{m.name}", "")
            drafts.append(ToolDraft(
                name=snake(m.name),
                source_doc=doc,
                input_schema=message_schema(b, m.input_type),
                binding={"service": svc.full_name, "method": m.name, "idl": file_ref, "timeout": 10},
                mutating=looks_mutating(m.name),
                output_hint=_output_hint(b, m.output_type),
            ))
    return drafts


def _repeated(f: FieldDescriptor) -> bool:
    # protobuf >= 6 'is_repeated' sunar, eski sürümler 'label'
    rep = getattr(f, "is_repeated", None)
    return bool(rep) if rep is not None else f.label == FieldDescriptor.LABEL_REPEATED
