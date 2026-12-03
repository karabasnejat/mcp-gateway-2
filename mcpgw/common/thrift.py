"""Thrift IDL + Thrift Binary protokolü + TChannel çerçeveleme (kütüphanesiz, mock amaçlı).

Uber'de IDL-backed servislerin bir kısmı Thrift'i TChannel üzerinden konuşur. Gateway, MCP'nin JSON
argümanlarını IDL'e göre Thrift binary baytlarına çevirir, TChannel çağrısını (Muttley üzerinden)
yapar ve cevabı yeniden JSON'a çevirir. Bu modül üç parçayı da içerir:

  ThriftIDL          .thrift dosyasını ayrıştırır (enum, struct, exception, service, doc yorumları)
  encode / decode    JSON <-> Thrift Binary (strict) struct kodlaması, IDL'e göre doğrulamalı
  TChannel           çerçeve biçimi: 16 baytlık başlık + init/call req/call res/error payload'ları
                     (as=thrift; arg1 = "Service::method", arg2 = uygulama header'ları, arg3 = struct)

Desteklenen tipler: bool, byte, i16, i32, i64, double, string, binary, list, set, map, enum, struct.
Sadeleştirmeler: fragmentation yok (tek çerçeve, en fazla 64 KiB), checksum tipi 'none'.
"""

from __future__ import annotations

import asyncio
import base64
import re
import struct
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

# ---------------------------------------------------------------- IDL


class ThriftError(ValueError):
    pass


TType = tuple  # ("i32",) | ("list", elem) | ("map", k, v) | ("struct", name) | ("enum", name)

_BASE = {"bool", "byte", "i8", "i16", "i32", "i64", "double", "string", "binary"}


@dataclass
class TField:
    id: int
    name: str
    type: TType
    required: bool = False
    doc: str = ""


@dataclass
class TStruct:
    name: str
    kind: str  # struct | exception | union
    fields: list[TField] = field(default_factory=list)
    doc: str = ""

    def by_name(self) -> dict[str, TField]:
        return {f.name: f for f in self.fields}

    def by_id(self) -> dict[int, TField]:
        return {f.id: f for f in self.fields}


@dataclass
class TMethod:
    name: str
    returns: TType | None  # None = void
    args: list[TField]
    throws: list[TField]
    doc: str = ""
    oneway: bool = False


@dataclass
class TService:
    name: str
    methods: dict[str, TMethod] = field(default_factory=dict)
    doc: str = ""


_TOKEN = re.compile(r"""
    (?P<doc>/\*\*.*?\*/) | (?P<comment>/\*.*?\*/|//[^\n]*|\#[^\n]*) |
    (?P<str>"[^"]*"|'[^']*') | (?P<num>-?\d+) | (?P<ident>[A-Za-z_][\w.]*) |
    (?P<punct>[{}()<>,:;=\[\]]) | (?P<ws>\s+)
""", re.S | re.X)


def _clean_doc(raw: str) -> str:
    lines = raw[3:-2].splitlines()
    out = [re.sub(r"^\s*\*\s?", "", ln).rstrip() for ln in lines]
    return " ".join(x.strip() for x in out if x.strip())


class ThriftIDL:
    """Bir .thrift dosyasının tip sistemi."""

    def __init__(self, text: str) -> None:
        self.enums: dict[str, dict[str, int]] = {}
        self.structs: dict[str, TStruct] = {}
        self.services: dict[str, TService] = {}
        self.typedefs: dict[str, TType] = {}
        self.namespace = ""
        self._parse(text)

    # --- tokenizer / parser
    def _parse(self, text: str) -> None:
        toks: list[tuple[str, str]] = []
        pos = 0
        while pos < len(text):
            m = _TOKEN.match(text, pos)
            if not m:
                raise ThriftError(f"thrift: unexpected character at {pos}: {text[pos:pos + 20]!r}")
            pos = m.end()
            kind = m.lastgroup
            if kind in ("ws", "comment"):
                continue
            toks.append((kind, m.group(kind)))
        self._t, self._i = toks, 0
        pending: list[tuple[str, str, TType | None]] = []
        while self._i < len(self._t):
            doc = self._doc()
            kw = self._ident()
            if kw == "namespace":
                self._ident()
                self.namespace = self._ident()
            elif kw in ("include", "cpp_include"):
                self._next()
            elif kw == "typedef":
                t = self._type()
                self.typedefs[self._ident()] = t
                self._opt(";", ",")
            elif kw == "const":
                self._type()
                self._ident()
                self._expect("=")
                self._skip_value()
                self._opt(";", ",")
            elif kw == "enum":
                self._enum(doc)
            elif kw in ("struct", "exception", "union"):
                self._struct(kw, doc)
            elif kw == "service":
                self._service(doc)
            else:
                raise ThriftError(f"thrift: unexpected keyword {kw!r}")
        for s in self.structs.values():  # isimli tipleri çöz
            for f in s.fields:
                f.type = self.resolve(f.type)
        for svc in self.services.values():
            for m in svc.methods.values():
                m.returns = self.resolve(m.returns) if m.returns else None
                for f in [*m.args, *m.throws]:
                    f.type = self.resolve(f.type)

    def _peek(self) -> tuple[str, str] | None:
        return self._t[self._i] if self._i < len(self._t) else None

    def _next(self) -> tuple[str, str]:
        tok = self._peek()
        if tok is None:
            raise ThriftError("thrift: unexpected end of file")
        self._i += 1
        return tok

    def _doc(self) -> str:
        doc = ""
        while (t := self._peek()) and t[0] == "doc":
            doc = _clean_doc(self._next()[1])
        return doc

    def _ident(self) -> str:
        kind, val = self._next()
        if kind != "ident":
            raise ThriftError(f"thrift: expected identifier, got {val!r}")
        return val

    def _expect(self, p: str) -> None:
        kind, val = self._next()
        if val != p:
            raise ThriftError(f"thrift: expected {p!r}, got {val!r}")

    def _opt(self, *ps: str) -> bool:
        t = self._peek()
        if t and t[1] in ps:
            self._i += 1
            return True
        return False

    def _skip_value(self) -> None:
        depth = 0
        while True:
            _, v = self._next()
            if v in "{[":
                depth += 1
            elif v in "}]":
                depth -= 1
            if depth == 0:
                return

    def _type(self) -> TType:
        name = self._ident()
        if name in ("list", "set"):
            self._expect("<")
            elem = self._type()
            self._expect(">")
            return (name, elem)
        if name == "map":
            self._expect("<")
            k = self._type()
            self._expect(",")
            v = self._type()
            self._expect(">")
            return ("map", k, v)
        if name in _BASE:
            return ("byte",) if name == "i8" else (name,)
        return ("named", name)

    def resolve(self, t: TType) -> TType:
        if t[0] == "named":
            n = t[1].split(".")[-1]
            if n in self.typedefs:
                return self.resolve(self.typedefs[n])
            if n in self.enums:
                return ("enum", n)
            if n in self.structs:
                return ("struct", n)
            raise ThriftError(f"thrift: unknown type {t[1]!r}")
        if t[0] in ("list", "set"):
            return (t[0], self.resolve(t[1]))
        if t[0] == "map":
            return ("map", self.resolve(t[1]), self.resolve(t[2]))
        return t

    def _fields(self, end: str) -> list[TField]:
        out: list[TField] = []
        while not self._opt(end):
            doc = self._doc()
            if self._opt(end):
                break
            kind, fid = self._next()
            if kind != "num":
                raise ThriftError(f"thrift: field id expected, got {fid!r}")
            self._expect(":")
            req = False
            if (t := self._peek()) and t[1] in ("required", "optional"):
                req = self._next()[1] == "required"
            ftype = self._type()
            fname = self._ident()
            if self._opt("="):
                self._skip_value()
            self._opt(",", ";")
            out.append(TField(int(fid), fname, ftype, req, doc))
        return out

    def _enum(self, doc: str) -> None:
        name = self._ident()
        self._expect("{")
        values, nxt = {}, 0
        while not self._opt("}"):
            self._doc()
            if self._opt("}"):
                break
            key = self._ident()
            if self._opt("="):
                nxt = int(self._next()[1])
            values[key] = nxt
            nxt += 1
            self._opt(",", ";")
        self.enums[name] = values

    def _struct(self, kind: str, doc: str) -> None:
        name = self._ident()
        self._expect("{")
        self.structs[name] = TStruct(name, kind, self._fields("}"), doc)

    def _service(self, doc: str) -> None:
        name = self._ident()
        if self._opt("extends"):
            self._ident()
        self._expect("{")
        svc = TService(name, doc=doc)
        while not self._opt("}"):
            mdoc = self._doc()
            if self._opt("}"):
                break
            oneway = self._opt("oneway")
            if (t := self._peek()) and t[1] == "void":
                self._next()
                ret = None
            else:
                ret = self._type()
            mname = self._ident()
            self._expect("(")
            args = self._fields(")")
            throws: list[TField] = []
            if self._opt("throws"):
                self._expect("(")
                throws = self._fields(")")
            self._opt(",", ";")
            svc.methods[mname] = TMethod(mname, ret, args, throws, mdoc, oneway)
        self.services[name] = svc

    # --- yardımcılar
    def method(self, service: str, method: str) -> TMethod:
        try:
            return self.services[service].methods[method]
        except KeyError as e:
            raise ThriftError(f"no method {service}::{method} in IDL") from e

    def args_struct(self, m: TMethod) -> TStruct:
        return TStruct(f"{m.name}_args", "struct", m.args)

    def result_struct(self, m: TMethod) -> TStruct:
        fields = [TField(0, "success", m.returns)] if m.returns else []
        return TStruct(f"{m.name}_result", "struct", fields + m.throws)


# ---------------------------------------------------------------- Thrift Binary protokolü

_TT = {"bool": 2, "byte": 3, "double": 4, "i16": 6, "i32": 8, "i64": 10, "string": 11, "binary": 11,
       "struct": 12, "map": 13, "set": 14, "list": 15, "enum": 8}
_STOP = 0


class _W:
    def __init__(self) -> None:
        self.b = bytearray()

    def byte(self, v: int) -> None:
        self.b += struct.pack(">b", v)

    def i16(self, v: int) -> None:
        self.b += struct.pack(">h", v)

    def i32(self, v: int) -> None:
        self.b += struct.pack(">i", v)

    def i64(self, v: int) -> None:
        self.b += struct.pack(">q", v)

    def double(self, v: float) -> None:
        self.b += struct.pack(">d", v)

    def binary(self, v: bytes) -> None:
        self.i32(len(v))
        self.b += v


class _R:
    def __init__(self, data: bytes) -> None:
        self.d, self.p = data, 0

    def _take(self, n: int) -> bytes:
        if self.p + n > len(self.d):
            raise ThriftError("thrift: truncated payload")
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def byte(self) -> int:
        return struct.unpack(">b", self._take(1))[0]

    def i16(self) -> int:
        return struct.unpack(">h", self._take(2))[0]

    def i32(self) -> int:
        return struct.unpack(">i", self._take(4))[0]

    def i64(self) -> int:
        return struct.unpack(">q", self._take(8))[0]

    def double(self) -> float:
        return struct.unpack(">d", self._take(8))[0]

    def binary(self) -> bytes:
        return self._take(self.i32())


def _ttype(t: TType) -> int:
    return _TT[t[0]]


def _int(v: Any, path: str, bits: int) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise ThriftError(f"{path}: expected integer")
    try:
        n = int(v)
    except ValueError as e:
        raise ThriftError(f"{path}: expected integer") from e
    if not -(1 << (bits - 1)) <= n < (1 << (bits - 1)):
        raise ThriftError(f"{path}: out of range for i{bits}")
    return n


def _write(idl: ThriftIDL, w: _W, t: TType, v: Any, path: str) -> None:
    k = t[0]
    if k == "bool":
        if not isinstance(v, bool):
            raise ThriftError(f"{path}: expected boolean")
        w.byte(1 if v else 0)
    elif k == "byte":
        w.byte(_int(v, path, 8))
    elif k == "i16":
        w.i16(_int(v, path, 16))
    elif k == "i32":
        w.i32(_int(v, path, 32))
    elif k == "i64":
        w.i64(_int(v, path, 64))
    elif k == "double":
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ThriftError(f"{path}: expected number")
        w.double(float(v))
    elif k == "string":
        if not isinstance(v, str):
            raise ThriftError(f"{path}: expected string")
        w.binary(v.encode("utf-8"))
    elif k == "binary":
        try:
            w.binary(base64.b64decode(v, validate=True))
        except Exception as e:  # noqa: BLE001
            raise ThriftError(f"{path}: expected base64 string") from e
    elif k == "enum":
        values = idl.enums[t[1]]
        if isinstance(v, str) and v in values:
            w.i32(values[v])
        elif isinstance(v, int) and not isinstance(v, bool) and v in values.values():
            w.i32(v)
        else:
            raise ThriftError(f"{path}: expected one of {sorted(values)}")
    elif k in ("list", "set"):
        if not isinstance(v, list):
            raise ThriftError(f"{path}: expected array")
        w.byte(_ttype(t[1]))
        w.i32(len(v))
        for i, x in enumerate(v):
            _write(idl, w, t[1], x, f"{path}[{i}]")
    elif k == "map":
        if not isinstance(v, dict):
            raise ThriftError(f"{path}: expected object")
        w.byte(_ttype(t[1]))
        w.byte(_ttype(t[2]))
        w.i32(len(v))
        for key, x in v.items():
            kv: Any = key
            if t[1][0] in ("i16", "i32", "i64", "byte"):
                kv = _int(key, f"{path}.<key>", 64)
            _write(idl, w, t[1], kv, f"{path}.<key>")
            _write(idl, w, t[2], x, f"{path}.{key}")
    elif k == "struct":
        write_struct(idl, w, idl.structs[t[1]], v, path)
    else:  # pragma: no cover
        raise ThriftError(f"{path}: unsupported type {t}")


def write_struct(idl: ThriftIDL, w: _W, s: TStruct, v: Any, path: str = "") -> None:
    if not isinstance(v, dict):
        raise ThriftError(f"{path or s.name}: expected object")
    fields = s.by_name()
    unknown = sorted(set(v) - set(fields))
    if unknown:
        raise ThriftError(f"{path or s.name}: unknown field(s) {', '.join(unknown)}")
    for f in s.fields:
        if v.get(f.name) is None:
            if f.required:
                raise ThriftError(f"{path + '.' if path else ''}{f.name}: required")
            continue
        w.byte(_ttype(f.type))
        w.i16(f.id)
        _write(idl, w, f.type, v[f.name], f"{path + '.' if path else ''}{f.name}")
    w.byte(_STOP)


def _skip(r: _R, tt: int) -> None:
    if tt in (2, 3):
        r.byte()
    elif tt == 6:
        r.i16()
    elif tt == 8:
        r.i32()
    elif tt in (4, 10):
        r.i64()
    elif tt == 11:
        r.binary()
    elif tt == 12:
        while (ft := r.byte()) != _STOP:
            r.i16()
            _skip(r, ft)
    elif tt == 13:
        kt, vt, n = r.byte(), r.byte(), r.i32()
        for _ in range(n):
            _skip(r, kt)
            _skip(r, vt)
    elif tt in (14, 15):
        et, n = r.byte(), r.i32()
        for _ in range(n):
            _skip(r, et)
    else:
        raise ThriftError(f"thrift: unknown wire type {tt}")


def _read(idl: ThriftIDL, r: _R, t: TType) -> Any:
    k = t[0]
    if k == "bool":
        return r.byte() != 0
    if k == "byte":
        return r.byte()
    if k == "i16":
        return r.i16()
    if k == "i32":
        return r.i32()
    if k == "i64":
        return r.i64()
    if k == "double":
        return r.double()
    if k == "string":
        return r.binary().decode("utf-8")
    if k == "binary":
        return base64.b64encode(r.binary()).decode()
    if k == "enum":
        n = r.i32()
        names = {v: name for name, v in idl.enums[t[1]].items()}
        return names.get(n, n)
    if k in ("list", "set"):
        r.byte()
        return [_read(idl, r, t[1]) for _ in range(r.i32())]
    if k == "map":
        r.byte()
        r.byte()
        out = {}
        for _ in range(r.i32()):
            key = _read(idl, r, t[1])
            out[str(key)] = _read(idl, r, t[2])
        return out
    if k == "struct":
        return read_struct(idl, r, idl.structs[t[1]])
    raise ThriftError(f"unsupported type {t}")  # pragma: no cover


def read_struct(idl: ThriftIDL, r: _R, s: TStruct) -> dict[str, Any]:
    by_id = s.by_id()
    out: dict[str, Any] = {}
    while (tt := r.byte()) != _STOP:
        fid = r.i16()
        f = by_id.get(fid)
        if f is None or _ttype(f.type) != tt:
            _skip(r, tt)
            continue
        out[f.name] = _read(idl, r, f.type)
    return out


def encode(idl: ThriftIDL, s: TStruct, value: dict) -> bytes:
    w = _W()
    write_struct(idl, w, s, value)
    return bytes(w.b)


def decode(idl: ThriftIDL, s: TStruct, data: bytes) -> dict[str, Any]:
    return read_struct(idl, _R(data), s)


# ---------------------------------------------------------------- TChannel çerçeveleme

INIT_REQ, INIT_RES, CALL_REQ, CALL_RES, ERROR = 0x01, 0x02, 0x03, 0x04, 0xFF
CODE_OK, CODE_APP_ERROR = 0x00, 0x01
ERR_BAD_REQUEST, ERR_UNEXPECTED, ERR_DECLINED = 0x06, 0x05, 0x03
_NO_TRACE = b"\x00" * 25
_HDR = struct.Struct(">HBBI8x")  # size, type, reserved, id, reserved(8)


@dataclass
class Frame:
    type: int
    id: int
    payload: bytes

    def pack(self) -> bytes:
        size = _HDR.size + len(self.payload)
        if size > 0xFFFF:
            raise ThriftError("tchannel: frame larger than 64 KiB (fragmentation not supported)")
        return _HDR.pack(size, self.type, 0, self.id) + self.payload


async def read_frame(reader: asyncio.StreamReader) -> Frame:
    head = await reader.readexactly(_HDR.size)
    size, ftype, _, fid = _HDR.unpack(head)
    return Frame(ftype, fid, await reader.readexactly(size - _HDR.size))


def _s1(b: bytes) -> bytes:
    return struct.pack(">B", len(b)) + b


def _s2(b: bytes) -> bytes:
    return struct.pack(">H", len(b)) + b


class _P:
    def __init__(self, data: bytes) -> None:
        self.d, self.p = data, 0

    def take(self, n: int) -> bytes:
        out = self.d[self.p:self.p + n]
        if len(out) != n:
            raise ThriftError("tchannel: truncated frame")
        self.p += n
        return out

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def s1(self) -> bytes:
        return self.take(self.u8())

    def s2(self) -> bytes:
        return self.take(self.u16())


def _pack_kv1(h: dict[str, str]) -> bytes:
    return struct.pack(">B", len(h)) + b"".join(_s1(k.encode()) + _s1(v.encode()) for k, v in h.items())


def _pack_kv2(h: dict[str, str]) -> bytes:
    return struct.pack(">H", len(h)) + b"".join(_s2(k.encode()) + _s2(v.encode()) for k, v in h.items())


def _unpack_kv2(b: bytes) -> dict[str, str]:
    if not b:
        return {}
    p = _P(b)
    return {p.s2().decode(): p.s2().decode() for _ in range(p.u16())}


def init_frame(ftype: int, fid: int = 0, host_port: str = "0.0.0.0:0", process: str = "mcpgw") -> Frame:
    return Frame(ftype, fid, struct.pack(">H", 2) + _pack_kv2({"host_port": host_port, "process_name": process}))


@dataclass
class CallReq:
    service: str
    arg1: bytes  # "Service::method"
    arg2: dict[str, str]  # uygulama header'ları (kimlik, traceparent)
    arg3: bytes  # thrift args struct
    transport: dict[str, str] = field(default_factory=lambda: {"as": "thrift"})
    ttl_ms: int = 10_000

    def pack(self, fid: int) -> Frame:
        payload = (struct.pack(">BI", 0, self.ttl_ms) + _NO_TRACE + _s1(self.service.encode())
                   + _pack_kv1(self.transport) + b"\x00"
                   + _s2(self.arg1) + _s2(_pack_kv2(self.arg2)) + _s2(self.arg3))
        return Frame(CALL_REQ, fid, payload)

    @classmethod
    def parse(cls, payload: bytes) -> CallReq:
        p = _P(payload)
        p.u8()
        ttl = struct.unpack(">I", p.take(4))[0]
        p.take(25)
        service = p.s1().decode()
        transport = {p.s1().decode(): p.s1().decode() for _ in range(p.u8())}
        if p.u8() != 0:
            p.take(4)
        return cls(service, p.s2(), _unpack_kv2(p.s2()), p.s2(), transport, ttl)


@dataclass
class CallRes:
    code: int
    arg2: dict[str, str]
    arg3: bytes

    def pack(self, fid: int) -> Frame:
        payload = (struct.pack(">BB", 0, self.code) + _NO_TRACE + _pack_kv1({"as": "thrift"}) + b"\x00"
                   + _s2(b"") + _s2(_pack_kv2(self.arg2)) + _s2(self.arg3))
        return Frame(CALL_RES, fid, payload)

    @classmethod
    def parse(cls, payload: bytes) -> CallRes:
        p = _P(payload)
        p.u8()
        code = p.u8()
        p.take(25)
        for _ in range(p.u8()):
            p.s1()
            p.s1()
        if p.u8() != 0:
            p.take(4)
        p.s2()
        return cls(code, _unpack_kv2(p.s2()), p.s2())


def error_frame(fid: int, code: int, message: str) -> Frame:
    return Frame(ERROR, fid, struct.pack(">B", code) + _NO_TRACE + _s2(message.encode()[:4000]))


def parse_error(payload: bytes) -> tuple[int, str]:
    p = _P(payload)
    code = p.u8()
    p.take(25)
    return code, p.s2().decode(errors="replace")


class TChannelError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


_ERR_NAMES = {0x01: "TIMEOUT", 0x02: "CANCELLED", 0x03: "BUSY", 0x04: "DECLINED", 0x05: "UNEXPECTED",
              0x06: "BAD_REQUEST", 0x07: "NETWORK", 0x08: "UNHEALTHY"}


def error_name(code: int) -> str:
    return _ERR_NAMES.get(code, f"0x{code:02x}")


async def call(address: str, req: CallReq, timeout: float = 10) -> CallRes:
    """Tek bir TChannel çağrısı: bağlan, init el sıkışması, call req -> call res."""
    host, _, port = address.rpartition(":")

    async def _do() -> CallRes:
        reader, writer = await asyncio.open_connection(host, int(port))
        try:
            writer.write(init_frame(INIT_REQ).pack())
            await writer.drain()
            init = await read_frame(reader)
            if init.type != INIT_RES:
                raise TChannelError(ERR_UNEXPECTED, "tchannel: init handshake failed")
            writer.write(req.pack(1).pack())
            await writer.drain()
            fr = await read_frame(reader)
            if fr.type == ERROR:
                raise TChannelError(*parse_error(fr.payload))
            if fr.type != CALL_RES:
                raise TChannelError(ERR_UNEXPECTED, f"tchannel: unexpected frame type {fr.type}")
            return CallRes.parse(fr.payload)
        finally:
            writer.close()

    return await asyncio.wait_for(_do(), timeout)


# ---------------------------------------------------------------- sunucu (mock servisler için)

class ThriftAppError(Exception):
    """IDL'de 'throws' ile tanımlı bir exception: field adı + değer."""

    def __init__(self, field_name: str, value: dict) -> None:
        super().__init__(f"{field_name}: {value}")
        self.field_name, self.value = field_name, value


Handler = Callable[[dict[str, Any], dict[str, str]], Awaitable[Any]]


async def serve(host: str, port: int, idl: ThriftIDL, service: str, handlers: dict[str, Handler],
                *, service_name: str, on_call: Callable[[str, dict[str, str]], None] | None = None) -> asyncio.Server:
    """Bir Thrift servisini TChannel üzerinden sunar. handlers: method adı -> async fn(args, headers)."""
    svc = idl.services[service]

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                fr = await read_frame(reader)
                if fr.type == INIT_REQ:
                    writer.write(init_frame(INIT_RES, fr.id, f"{host}:{port}", service_name).pack())
                elif fr.type == CALL_REQ:
                    writer.write((await _dispatch(fr)).pack())
                else:
                    writer.write(error_frame(fr.id, ERR_BAD_REQUEST, f"unsupported frame type {fr.type}").pack())
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    async def _dispatch(fr: Frame) -> Frame:
        try:
            req = CallReq.parse(fr.payload)
        except ThriftError as e:
            return error_frame(fr.id, ERR_BAD_REQUEST, str(e))
        if req.service != service_name:
            return error_frame(fr.id, ERR_DECLINED, f"this is '{service_name}', not '{req.service}'")
        svc_name, _, mname = req.arg1.decode().partition("::")
        m = svc.methods.get(mname)
        if svc_name != service or m is None or mname not in handlers:
            return error_frame(fr.id, ERR_BAD_REQUEST, f"unknown procedure {req.arg1.decode()}")
        if on_call:
            on_call(mname, req.arg2)
        try:
            args = decode(idl, idl.args_struct(m), req.arg3)
            result = await handlers[mname](args, req.arg2)
            body = encode(idl, idl.result_struct(m), {"success": result} if m.returns else {})
            return CallRes(CODE_OK, {}, body).pack(fr.id)
        except ThriftAppError as e:
            body = encode(idl, idl.result_struct(m), {e.field_name: e.value})
            return CallRes(CODE_APP_ERROR, {}, body).pack(fr.id)
        except ThriftError as e:
            return error_frame(fr.id, ERR_BAD_REQUEST, str(e))
        except Exception as e:  # noqa: BLE001
            return error_frame(fr.id, ERR_UNEXPECTED, f"{type(e).__name__}: {e}")

    return await asyncio.start_server(handle, host, port)
