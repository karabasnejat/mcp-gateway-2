"""Protobuf yardımcıları: .proto -> FileDescriptorSet -> dinamik mesaj sınıfları.

Kod üretimi yok: hem crawler, hem gateway, hem de mock gRPC servisi aynı
descriptor set'ten runtime'da mesaj sınıfı üretir.
"""

import base64
import os
import tempfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
from google.protobuf.descriptor import MethodDescriptor, ServiceDescriptor


def compile_proto(proto_file: str, include_dir: str) -> bytes:
    """protoc ile serileştirilmiş FileDescriptorSet üretir (yorumlar dahil)."""
    from grpc_tools import protoc

    well_known = str(resources.files("grpc_tools") / "_proto")
    fd, out = tempfile.mkstemp(suffix=".pb")
    os.close(fd)
    try:
        rel = os.path.relpath(proto_file, include_dir).replace("\\", "/")
        rc = protoc.main(["protoc", f"-I{include_dir}", f"-I{well_known}", f"--descriptor_set_out={out}",
                          "--include_imports", "--include_source_info", rel])
        if rc != 0:
            raise RuntimeError(f"protoc failed for {proto_file} (exit {rc})")
        return Path(out).read_bytes()
    finally:
        os.unlink(out)


@dataclass
class ProtoBundle:
    """Bir descriptor set'ten oluşturulmuş havuz + yorum haritası."""

    pool: descriptor_pool.DescriptorPool
    fds: descriptor_pb2.FileDescriptorSet
    comments: dict[str, str]  # tam ad -> leading comment (mesaj, alan, servis, metot)

    @classmethod
    def from_bytes(cls, data: bytes) -> "ProtoBundle":
        fds = descriptor_pb2.FileDescriptorSet.FromString(data)
        pool = descriptor_pool.DescriptorPool()
        for f in fds.file:
            pool.Add(f)
        return cls(pool=pool, fds=fds, comments=_collect_comments(fds))

    @classmethod
    def from_b64(cls, b64: str) -> "ProtoBundle":
        return cls.from_bytes(base64.b64decode(b64))

    def service(self, full_name: str) -> ServiceDescriptor:
        return self.pool.FindServiceByName(full_name)

    def method(self, service: str, method: str) -> MethodDescriptor:
        return self.service(service).methods_by_name[method]

    def message_class(self, full_name: str):
        return message_factory.GetMessageClass(self.pool.FindMessageTypeByName(full_name))


def _clean(c: str) -> str:
    return " ".join(line.strip() for line in c.strip().splitlines()).strip()


def _collect_comments(fds: descriptor_pb2.FileDescriptorSet) -> dict[str, str]:
    """source_code_info'daki yorumları tam adlara eşler.

    Path kodları (descriptor.proto): FileDescriptorProto.message_type=4, service=6, enum_type=5;
    DescriptorProto.field=2, nested_type=3; ServiceDescriptorProto.method=2.
    """
    out: dict[str, str] = {}
    for f in fds.file:
        locs = {tuple(loc.path): loc.leading_comments for loc in f.source_code_info.location
                if loc.leading_comments.strip()}
        pkg = f"{f.package}." if f.package else ""

        def walk_msg(msg, path, prefix):
            name = f"{prefix}{msg.name}"
            if path in locs:
                out[name] = _clean(locs[path])
            for i, fld in enumerate(msg.field):
                p = path + (2, i)
                if p in locs:
                    out[f"{name}.{fld.name}"] = _clean(locs[p])
            for j, nested in enumerate(msg.nested_type):
                walk_msg(nested, path + (3, j), f"{name}.")

        for i, m in enumerate(f.message_type):
            walk_msg(m, (4, i), pkg)
        for i, e in enumerate(f.enum_type):
            if (5, i) in locs:
                out[f"{pkg}{e.name}"] = _clean(locs[(5, i)])
        for i, s in enumerate(f.service):
            sname = f"{pkg}{s.name}"
            if (6, i) in locs:
                out[sname] = _clean(locs[(6, i)])
            for j, m in enumerate(s.method):
                if (6, i, 2, j) in locs:
                    out[f"{sname}.{m.name}"] = _clean(locs[(6, i, 2, j)])
    return out
