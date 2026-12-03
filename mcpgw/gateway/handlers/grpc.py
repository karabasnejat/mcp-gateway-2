"""gRPC upstream handler: MCP JSON argümanları -> protobuf -> gRPC unary çağrı -> JSON.

Kod üretimi yok: registry snapshot'ındaki descriptor set'ten (server.config.descriptor_set_b64)
runtime'da mesaj sınıfları kurulur ve descriptor_hash ile önbelleğe alınır. IDL değişince
crawler yeni descriptor yayınlar, gateway restart olmadan yeni şemayla konuşur.

binding: {"service": "trips.v1.TripService", "method": "GetTrip", "timeout": 10}
Kimlik, gRPC metadata olarak taşınır (x-caller-sub, x-actor-type, x-on-behalf-of, x-request-id).
"""

import json

import grpc
import httpx
from google.protobuf import json_format

from mcpgw.common import settings
from mcpgw.common.models import ServerSpec, ToolSpec
from mcpgw.common.protos import ProtoBundle
from mcpgw.gateway.auth import Caller
from mcpgw.gateway.results import tool_result

_MAX_TEXT = 50_000
_bundles: dict[str, tuple[str, ProtoBundle]] = {}  # server -> (descriptor_hash, bundle)
_channels: dict[str, grpc.aio.Channel] = {}


def _bundle(server: ServerSpec) -> ProtoBundle:
    h = server.config.get("descriptor_hash", "")
    cached = _bundles.get(server.name)
    if cached and cached[0] == h:
        return cached[1]
    b = ProtoBundle.from_b64(server.config["descriptor_set_b64"])
    _bundles[server.name] = (h, b)
    return b


def _channel(target: str) -> grpc.aio.Channel:
    ch = _channels.get(target)
    if ch is None:
        ch = _channels[target] = grpc.aio.insecure_channel(target)
    return ch


async def invoke(client: httpx.AsyncClient, server: ServerSpec, tool: ToolSpec, args: dict, caller: Caller) -> dict:
    if "descriptor_set_b64" not in server.config:
        return tool_result(f"server '{server.name}' has no protobuf descriptors in registry", is_error=True)
    try:
        b = _bundle(server)
        m = b.method(tool.binding["service"], tool.binding["method"])
    except (KeyError, ValueError) as e:
        return tool_result(f"tool binding not found in descriptors: {e}", is_error=True)

    req_cls = b.message_class(m.input_type.full_name)
    resp_cls = b.message_class(m.output_type.full_name)
    try:
        req = json_format.ParseDict(args, req_cls())
    except json_format.ParseError as e:
        return tool_result(f"invalid arguments for {m.input_type.name}: {e}", is_error=True)

    metadata = caller.propagation_headers()
    if settings.GW_VIA_MUTTLEY:  # service mesh üzerinden; Muttley hedefi servis adından çözer
        target = settings.MUTTLEY_GRPC_ADDR
        metadata.update({"rpc-service": server.name, "rpc-caller": "mcp-gateway"})
    else:
        target = server.upstream
    call = _channel(target).unary_unary(
        f"/{m.containing_service.full_name}/{m.name}",
        request_serializer=lambda msg: msg.SerializeToString(),
        response_deserializer=resp_cls.FromString,
    )
    try:
        resp = await call(req, timeout=tool.binding.get("timeout", 10), metadata=tuple(metadata.items()))
    except grpc.aio.AioRpcError as e:
        return tool_result(f"upstream gRPC error {e.code().name}: {e.details()}", is_error=True)

    data = json_format.MessageToDict(resp, preserving_proto_field_name=True,
                                     always_print_fields_with_no_presence=True)
    return tool_result(json.dumps(data, ensure_ascii=False, indent=2)[:_MAX_TEXT], structured=data)
