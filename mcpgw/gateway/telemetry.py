"""Gözlemlenebilirlik: Prometheus metrikleri + OpenTelemetry trace'leri.

Metrikler  GET /metrics (Prometheus formatı)
  mcpgw_tool_calls_total{server,tool,outcome}         outcome: ok | error | denied | rate_limited
  mcpgw_tool_call_duration_seconds{server,tool}       histogram
  mcpgw_redactions_total{server,kind}
  mcpgw_auth_failures_total
  mcpgw_config_version                                gateway'in sunduğu release numarası

Trace'ler
  Her tools/call bir 'mcp.tools/call' span'i, upstream çağrısı bir 'upstream.<kind>' alt span'idir.
  W3C traceparent upstream'e (HTTP header, gRPC metadata, MCP header) taşınır; böylece gateway ve
  backend aynı trace'te görünür. OTEL_EXPORTER_OTLP_ENDPOINT verilirse (ör. Jaeger) OTLP/HTTP ile
  gönderilir; ayrıca son span'ler /debug/traces'te tutulur (POC görünürlüğü ve testler için).
"""

import os
from collections import deque

from opentelemetry import propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

TOOL_CALLS = Counter("mcpgw_tool_calls_total", "MCP tool calls through the gateway", ["server", "tool", "outcome"])
TOOL_LATENCY = Histogram("mcpgw_tool_call_duration_seconds", "End-to-end tool call latency", ["server", "tool"],
                         buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
REDACTIONS = Counter("mcpgw_redactions_total", "PII values masked in responses", ["server", "kind"])
AUTH_FAILURES = Counter("mcpgw_auth_failures_total", "Rejected requests (missing/invalid token)")
CONFIG_VERSION = Gauge("mcpgw_config_version", "Release number currently served by the gateway")


class RecentSpans(SpanProcessor):
    """Son N bitmiş span'i bellekte tutar (/debug/traces)."""

    def __init__(self, size: int = 500) -> None:
        self.spans: deque[dict] = deque(maxlen=size)

    def on_end(self, span: ReadableSpan) -> None:
        ctx = span.get_span_context()
        self.spans.append({
            "name": span.name,
            "trace_id": format(ctx.trace_id, "032x"),
            "span_id": format(ctx.span_id, "016x"),
            "parent_id": format(span.parent.span_id, "016x") if span.parent else None,
            "duration_ms": round((span.end_time - span.start_time) / 1e6, 2),
            "status": span.status.status_code.name,
            "attributes": dict(span.attributes or {}),
        })


recent = RecentSpans()
_provider = TracerProvider(resource=Resource.create({"service.name": os.environ.get("OTEL_SERVICE_NAME", "mcp-gateway")}))
_provider.add_span_processor(recent)
if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(_provider)
tracer = trace.get_tracer("mcpgw.gateway")


def inject_headers(headers: dict[str, str]) -> dict[str, str]:
    """Geçerli trace bağlamını (traceparent/tracestate) header sözlüğüne ekler."""
    propagate.inject(headers)
    return headers


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def metrics_payload() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
