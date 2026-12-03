"""Mock 'trips' gRPC servisi (trips.v1.TripService).

MCP'den habersiz, sıradan bir gRPC servisi. Gateway buna protobuf wire formatında konuşur.
Kod üretimi yerine idl/ altındaki .proto runtime'da derlenir.

    python -m mocks.trips_grpc.server [--port 50051]
"""

import argparse
import asyncio
import logging
from pathlib import Path

import grpc
from datetime import datetime, timezone

from mcpgw.common.protos import ProtoBundle, compile_proto

ROOT = Path(__file__).resolve().parents[2]
IDL = ROOT / "idl"
SERVICE = "trips.v1.TripService"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s trips-grpc: %(message)s")
log = logging.getLogger("trips")

bundle = ProtoBundle.from_bytes(compile_proto(str(IDL / "proto/trips/v1/trips.proto"), str(IDL)))
Trip = bundle.message_class("trips.v1.Trip")
ListTripsResponse = bundle.message_class("trips.v1.ListTripsResponse")


def _ts(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


_TRIPS = {
    "t-42": dict(trip_id="t-42", rider_id="u-1001", status="ON_TRIP",
                 driver=dict(driver_id="d-7", name="Kemal Arslan", phone="+90 532 999 00 11", rating=4.92,
                             vehicle_plate="34 ABC 123"),
                 pickup=dict(lat=41.0369, lng=28.9850, address="Taksim Meydanı, Beyoğlu"),
                 dropoff=dict(lat=40.9909, lng=29.0303, address="Kadıköy İskelesi"),
                 fare=dict(amount_minor=18750, currency="TRY"), requested_at=_ts(1795000000), tags=["airport"]),
    "t-41": dict(trip_id="t-41", rider_id="u-1001", status="COMPLETED",
                 driver=dict(driver_id="d-3", name="Selin Öz", phone="+90 533 222 33 44", rating=4.75,
                             vehicle_plate="34 XYZ 987"),
                 pickup=dict(lat=41.0082, lng=28.9784, address="Sultanahmet"),
                 dropoff=dict(lat=41.0422, lng=29.0083, address="Beşiktaş"),
                 fare=dict(amount_minor=9500, currency="TRY"), requested_at=_ts(1794900000)),
    "t-40": dict(trip_id="t-40", rider_id="u-1002", status="COMPLETED",
                 driver=dict(driver_id="d-3", name="Selin Öz", phone="+90 533 222 33 44", rating=4.75,
                             vehicle_plate="34 XYZ 987"),
                 pickup=dict(lat=39.9208, lng=32.8541, address="Kızılay, Ankara"),
                 dropoff=dict(lat=39.9334, lng=32.8597, address="Ulus, Ankara"),
                 fare=dict(amount_minor=6200, currency="TRY"), requested_at=_ts(1794800000)),
}


def _trip_msg(d: dict):
    return Trip(**d)


def _log_caller(context: grpc.aio.ServicerContext, method: str) -> None:
    md = {k: v for k, v in context.invocation_metadata() if k.startswith("x-")}
    log.info("%s caller=%s actor=%s obo=%s", method, md.get("x-caller-sub"), md.get("x-actor-type"),
             md.get("x-on-behalf-of"))


async def get_trip(request, context):
    _log_caller(context, "GetTrip")
    if not request.trip_id:
        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "trip_id is required")
    d = _TRIPS.get(request.trip_id)
    if d is None:
        await context.abort(grpc.StatusCode.NOT_FOUND, f"trip {request.trip_id} not found")
    return _trip_msg(d)


async def list_trips(request, context):
    _log_caller(context, "ListTrips")
    if not request.rider_id:
        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "rider_id is required")
    status_name = bundle.pool.FindEnumTypeByName("trips.v1.TripStatus").values_by_number[request.status].name
    items = [d for d in _TRIPS.values() if d["rider_id"] == request.rider_id
             and (request.status == 0 or d["status"] == status_name)]
    items.sort(key=lambda d: d["requested_at"], reverse=True)
    limit = request.limit or 10
    return ListTripsResponse(trips=[_trip_msg(d) for d in items[:limit]], total=len(items))


async def cancel_trip(request, context):
    _log_caller(context, "CancelTrip")
    d = _TRIPS.get(request.trip_id)
    if d is None:
        await context.abort(grpc.StatusCode.NOT_FOUND, f"trip {request.trip_id} not found")
    if d["status"] in ("COMPLETED", "CANCELLED"):
        await context.abort(grpc.StatusCode.FAILED_PRECONDITION, f"trip is already {d['status']}")
    d["status"] = "CANCELLED"
    if request.reason:
        d["tags"] = [*d.get("tags", []), f"cancel:{request.reason}"]
    return _trip_msg(d)


def _handler(fn, method: str):
    m = bundle.method(SERVICE, method)
    req_cls = bundle.message_class(m.input_type.full_name)
    return grpc.unary_unary_rpc_method_handler(fn, request_deserializer=req_cls.FromString,
                                               response_serializer=lambda msg: msg.SerializeToString())


async def serve(port: int) -> None:
    server = grpc.aio.server()
    server.add_generic_rpc_handlers([grpc.method_handlers_generic_handler(SERVICE, {
        "GetTrip": _handler(get_trip, "GetTrip"),
        "ListTrips": _handler(list_trips, "ListTrips"),
        "CancelTrip": _handler(cancel_trip, "CancelTrip"),
    })])
    server.add_insecure_port(f"0.0.0.0:{port}")
    await server.start()
    log.info("listening on :%d", port)
    await server.wait_for_termination()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=50051)
    asyncio.run(serve(ap.parse_args().port))
