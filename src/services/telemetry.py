"""Prometheus metrics and OpenTelemetry tracing helpers for the trading bot."""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Span, Status, StatusCode
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from src.config import settings

logger = logging.getLogger(__name__)

DEFAULT_MAX_IN_MEMORY_SPANS = 256

TELEMETRY_REGISTRY = CollectorRegistry(auto_describe=True)

bot_http_requests_total = Counter(
    "bot_http_requests_total",
    "Total HTTP requests handled by the trading bot API.",
    labelnames=("method", "route", "status_code"),
    registry=TELEMETRY_REGISTRY,
)

bot_http_request_duration_seconds = Histogram(
    "bot_http_request_duration_seconds",
    "HTTP request latency in seconds.",
    labelnames=("method", "route"),
    registry=TELEMETRY_REGISTRY,
)

bot_order_executions_total = Counter(
    "bot_order_executions_total",
    "Total spot order executions attempted by symbol, side, order type, and status.",
    labelnames=("symbol", "side", "order_type", "status"),
    registry=TELEMETRY_REGISTRY,
)

bot_order_latency_seconds = Histogram(
    "bot_order_latency_seconds",
    "Order execution latency in seconds.",
    labelnames=("order_type",),
    registry=TELEMETRY_REGISTRY,
)

bot_ws_reconnects_total = Counter(
    "bot_ws_reconnects_total",
    "Total WebSocket stream reconnection attempts.",
    labelnames=("stream_type",),
    registry=TELEMETRY_REGISTRY,
)

bot_ws_active_streams = Gauge(
    "bot_ws_active_streams",
    "Current count of active WebSocket streams by stream type.",
    labelnames=("stream_type",),
    registry=TELEMETRY_REGISTRY,
)

bot_daily_drawdown_pct = Gauge(
    "bot_daily_drawdown_pct",
    "Current daily portfolio drawdown percentage.",
    registry=TELEMETRY_REGISTRY,
)

bot_circuit_breaker_tripped = Gauge(
    "bot_circuit_breaker_tripped",
    "Whether the risk circuit breaker is tripped (1.0) or clear (0.0).",
    registry=TELEMETRY_REGISTRY,
)

PORTFOLIO_VAR_95_PCT = Gauge(
    "bot_portfolio_var_95_pct",
    "Latest 1-day 95% parametric portfolio Value at Risk percentage",
    registry=TELEMETRY_REGISTRY,
)

bot_gemini_requests_total = Counter(
    "bot_gemini_requests_total",
    "Total Gemini AI requests by model and outcome.",
    labelnames=("model", "outcome"),
    registry=TELEMETRY_REGISTRY,
)

bot_gemini_latency_seconds = Histogram(
    "bot_gemini_latency_seconds",
    "Gemini AI request latency in seconds.",
    labelnames=("model",),
    registry=TELEMETRY_REGISTRY,
)


class BoundedInMemorySpanExporter(SpanExporter):
    """Thread-safe bounded in-memory OpenTelemetry span exporter."""

    def __init__(self, max_spans: int = DEFAULT_MAX_IN_MEMORY_SPANS) -> None:
        if max_spans <= 0:
            raise ValueError("max_spans must be a positive integer.")
        self._max_spans = max_spans
        self._spans: deque[ReadableSpan] = deque(maxlen=max_spans)
        self._lock = threading.Lock()
        self._shutdown = False

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        if self._shutdown:
            return SpanExportResult.FAILURE
        with self._lock:
            for span in spans:
                self._spans.append(span)
        return SpanExportResult.SUCCESS

    def get_finished_spans(self) -> tuple[ReadableSpan, ...]:
        with self._lock:
            return tuple(self._spans)

    def clear(self) -> None:
        with self._lock:
            self._spans.clear()

    def shutdown(self) -> None:
        with self._lock:
            self._shutdown = True

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


def _clean_label(value: Any, *, uppercase: bool = False, default: str = "unknown") -> str:
    text = str(value).strip() if value is not None else ""
    if not text:
        return default
    return text.upper() if uppercase else text


def _normalize_attributes(attributes: Mapping[str, Any] | None) -> dict[str, str | int | float | bool]:
    if not attributes:
        return {}
    normalized: dict[str, str | int | float | bool] = {}
    for key, val in attributes.items():
        clean_key = str(key).strip()
        if not clean_key or val is None:
            continue
        if isinstance(val, (bool, int, float, str)):
            normalized[clean_key] = val
        else:
            normalized[clean_key] = str(val)
    return normalized


def _load_otlp_exporter(endpoint: str) -> SpanExporter | None:
    """Attempt to import and construct an OTLP span exporter if installed."""
    for module_path in (
        "opentelemetry.exporter.otlp.proto.http.trace_exporter",
        "opentelemetry.exporter.otlp.proto.grpc.trace_exporter",
    ):
        try:
            module = __import__(module_path, fromlist=["OTLPSpanExporter"])
            exporter_cls = getattr(module, "OTLPSpanExporter")
            return exporter_cls(endpoint=endpoint)
        except ImportError:
            continue
        except Exception as exc:  # pragma: no cover - defensive fallback
            logger.warning(
                "Failed to initialize OTLP exporter from %s for endpoint %r: %s",
                module_path,
                endpoint,
                exc,
            )
            return None
    return None


_state_lock = threading.Lock()
_metrics_enabled: bool = settings.metrics_enabled
_service_name: str = settings.otel_service_name
_otlp_endpoint: str = settings.otel_exporter_otlp_endpoint.strip()
_otlp_active: bool = False
_in_memory_exporter: BoundedInMemorySpanExporter | None = None
_tracer_provider: TracerProvider | None = None


def configure_telemetry(
    service_name: str | None = None,
    otlp_endpoint: str | None = None,
    *,
    metrics_enabled: bool | None = None,
    max_spans: int = DEFAULT_MAX_IN_MEMORY_SPANS,
) -> TracerProvider:
    """Configure OpenTelemetry tracing and telemetry state safely."""
    global _metrics_enabled, _service_name, _otlp_endpoint, _otlp_active
    global _in_memory_exporter, _tracer_provider

    resolved_service = (service_name if service_name is not None else settings.otel_service_name).strip()
    if not resolved_service:
        resolved_service = "binance-trading-bot"
    resolved_endpoint = (
        otlp_endpoint if otlp_endpoint is not None else settings.otel_exporter_otlp_endpoint
    ).strip()
    resolved_metrics_enabled = (
        settings.metrics_enabled if metrics_enabled is None else bool(metrics_enabled)
    )

    resource = Resource.create({"service.name": resolved_service})
    provider = TracerProvider(resource=resource)

    in_memory_exporter: BoundedInMemorySpanExporter | None = None
    otlp_active = False

    if resolved_endpoint:
        otlp_exporter = _load_otlp_exporter(resolved_endpoint)
        if otlp_exporter is not None:
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            otlp_active = True
        else:
            logger.warning(
                "OTEL_EXPORTER_OTLP_ENDPOINT=%r is set, but opentelemetry-exporter-otlp "
                "is not installed; falling back to bounded in-memory span exporter.",
                resolved_endpoint,
            )
            in_memory_exporter = BoundedInMemorySpanExporter(max_spans=max_spans)
            provider.add_span_processor(SimpleSpanProcessor(in_memory_exporter))
    else:
        in_memory_exporter = BoundedInMemorySpanExporter(max_spans=max_spans)
        provider.add_span_processor(SimpleSpanProcessor(in_memory_exporter))

    with _state_lock:
        old_provider = _tracer_provider
        _metrics_enabled = resolved_metrics_enabled
        _service_name = resolved_service
        _otlp_endpoint = resolved_endpoint
        _otlp_active = otlp_active
        _in_memory_exporter = in_memory_exporter
        _tracer_provider = provider

        if isinstance(trace.get_tracer_provider(), trace.ProxyTracerProvider):
            trace.set_tracer_provider(provider)

    if old_provider is not None and old_provider is not provider:
        try:
            old_provider.shutdown()
        except Exception:  # pragma: no cover - defensive cleanup
            pass

    return provider


def _ensure_tracer_provider() -> TracerProvider:
    if _tracer_provider is None:
        return configure_telemetry()
    return _tracer_provider


def get_in_memory_exporter() -> BoundedInMemorySpanExporter | None:
    """Return the active bounded in-memory span exporter, if configured."""
    _ensure_tracer_provider()
    return _in_memory_exporter


def get_finished_spans() -> tuple[ReadableSpan, ...]:
    """Return finished spans stored in the bounded in-memory exporter."""
    exporter = get_in_memory_exporter()
    if exporter is None:
        return ()
    return exporter.get_finished_spans()


def clear_spans() -> None:
    """Clear any buffered spans in the bounded in-memory exporter."""
    exporter = get_in_memory_exporter()
    if exporter is not None:
        exporter.clear()


def record_http_request(
    method: str,
    route: str,
    status_code: int | str,
    duration_seconds: float,
) -> None:
    """Record HTTP request count and duration metrics."""
    if not _metrics_enabled:
        return
    clean_method = _clean_label(method, uppercase=True)
    clean_route = _clean_label(route, default="/")
    clean_status = _clean_label(status_code)
    bot_http_requests_total.labels(
        method=clean_method,
        route=clean_route,
        status_code=clean_status,
    ).inc()
    bot_http_request_duration_seconds.labels(
        method=clean_method,
        route=clean_route,
    ).observe(max(0.0, float(duration_seconds)))


def record_order_execution(
    symbol: str,
    side: str,
    order_type: str,
    status: str,
    latency_seconds: float | None = None,
) -> None:
    """Record spot order execution outcome and optional latency."""
    if not _metrics_enabled:
        return
    clean_symbol = _clean_label(symbol, uppercase=True)
    clean_side = _clean_label(side, uppercase=True)
    clean_order_type = _clean_label(order_type, uppercase=True)
    clean_status = _clean_label(status)
    bot_order_executions_total.labels(
        symbol=clean_symbol,
        side=clean_side,
        order_type=clean_order_type,
        status=clean_status,
    ).inc()
    if latency_seconds is not None:
        bot_order_latency_seconds.labels(order_type=clean_order_type).observe(
            max(0.0, float(latency_seconds))
        )


def record_ws_reconnect(stream_type: str) -> None:
    """Increment the WebSocket reconnect counter for a stream type."""
    if not _metrics_enabled:
        return
    clean_stream = _clean_label(stream_type)
    bot_ws_reconnects_total.labels(stream_type=clean_stream).inc()


def set_ws_active_streams(stream_type: str, count: int | float) -> None:
    """Set the active WebSocket stream gauge for a stream type."""
    if not _metrics_enabled:
        return
    clean_stream = _clean_label(stream_type)
    bot_ws_active_streams.labels(stream_type=clean_stream).set(max(0.0, float(count)))


def update_risk_gauges(daily_drawdown_pct: float, circuit_breaker_tripped: bool | int | float) -> None:
    """Update daily drawdown and circuit-breaker gauges."""
    if not _metrics_enabled:
        return
    bot_daily_drawdown_pct.set(float(daily_drawdown_pct))
    bot_circuit_breaker_tripped.set(1.0 if bool(circuit_breaker_tripped) else 0.0)


def update_portfolio_var_gauge(var_95_pct: float) -> None:
    """Update the latest 1-day 95% parametric portfolio VaR percentage gauge."""
    if not _metrics_enabled:
        return
    PORTFOLIO_VAR_95_PCT.set(float(var_95_pct))


def record_gemini_call(
    model: str,
    outcome: str,
    latency_seconds: float | None = None,
) -> None:
    """Record Gemini request outcome and optional latency."""
    if not _metrics_enabled:
        return
    clean_model = _clean_label(model)
    clean_outcome = _clean_label(outcome)
    bot_gemini_requests_total.labels(model=clean_model, outcome=clean_outcome).inc()
    if latency_seconds is not None:
        bot_gemini_latency_seconds.labels(model=clean_model).observe(
            max(0.0, float(latency_seconds))
        )


@contextmanager
def trace_operation(
    name: str,
    attributes: Mapping[str, Any] | None = None,
) -> Iterator[Span]:
    """Context manager wrapping an OpenTelemetry span for an operation."""
    provider = _ensure_tracer_provider()
    tracer = provider.get_tracer("binance_trading_bot.telemetry")
    clean_attrs = _normalize_attributes(attributes)
    with tracer.start_as_current_span(name, attributes=clean_attrs) as span:
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            raise
        else:
            if span.status.status_code == StatusCode.UNSET:
                span.set_status(Status(StatusCode.OK))


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Return Prometheus exposition payload bytes and its Content-Type header."""
    return generate_latest(TELEMETRY_REGISTRY), CONTENT_TYPE_LATEST


def _serialize_span(span: ReadableSpan) -> dict[str, Any]:
    ctx = span.get_span_context()
    duration_ms = 0.0
    if span.start_time is not None and span.end_time is not None:
        duration_ms = round(max(0, span.end_time - span.start_time) / 1_000_000.0, 3)
    return {
        "name": span.name,
        "trace_id": format(ctx.trace_id, "032x") if ctx else "",
        "span_id": format(ctx.span_id, "016x") if ctx else "",
        "status": span.status.status_code.name if span.status else "UNSET",
        "attributes": dict(span.attributes or {}),
        "duration_ms": duration_ms,
    }


def get_telemetry_snapshot() -> dict[str, Any]:
    """Return a JSON-serializable snapshot of collected metrics and recent spans."""
    _ensure_tracer_provider()
    metrics_summary: dict[str, list[dict[str, Any]]] = {}
    for metric_family in TELEMETRY_REGISTRY.collect():
        samples: list[dict[str, Any]] = []
        for sample in metric_family.samples:
            samples.append(
                {
                    "name": sample.name,
                    "labels": dict(sample.labels),
                    "value": float(sample.value),
                }
            )
        metrics_summary[metric_family.name] = samples

    spans = [_serialize_span(span) for span in get_finished_spans()]
    return {
        "metrics_enabled": _metrics_enabled,
        "service_name": _service_name,
        "otlp_configured": bool(_otlp_endpoint),
        "otlp_active": _otlp_active,
        "portfolio_var_95_pct": float(PORTFOLIO_VAR_95_PCT._value.get()),
        "metrics": metrics_summary,
        "recent_spans": spans,
        "span_count": len(spans),
    }


configure_telemetry()
