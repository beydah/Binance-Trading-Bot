"""Static unit and contract tests for telemetry, config, and dependency floors."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest

from src.config import Settings
from src.services import telemetry

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    import tomli as tomllib  # type: ignore[no-redef]

REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_PATH = REPO_ROOT / "requirements.txt"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
ENV_EXAMPLE_PATH = REPO_ROOT / ".env.example"

pytestmark = pytest.mark.static

REQUIRED_MIN_VERSIONS: dict[str, tuple[int, ...]] = {
    "requests": (2, 33, 0),
    "python-dotenv": (1, 2, 2),
    "mcp": (2, 3, 0),
    "pytest": (9, 0, 3),
    "ccxt": (4, 4, 0),
    "sqlalchemy": (2, 0, 30),
    "prometheus-client": (0, 21, 0),
    "opentelemetry-api": (1, 30, 0),
    "opentelemetry-sdk": (1, 30, 0),
    "bandit": (1, 7, 9),
}

_DEP_SPEC_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*>=\s*([0-9]+(?:\.[0-9]+)*)")


def _parse_version_tuple(version_str: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version_str.split("."))


def _parse_dep_specs(lines: list[str]) -> dict[str, tuple[int, ...]]:
    parsed: dict[str, tuple[int, ...]] = {}
    for line in lines:
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        match = _DEP_SPEC_RE.match(stripped)
        if match:
            pkg_name = match.group(1).lower()
            parsed[pkg_name] = _parse_version_tuple(match.group(2))
    return parsed


@pytest.fixture(autouse=True)
def _reset_otel_state() -> None:
    telemetry.configure_telemetry(
        service_name="binance-trading-bot",
        otlp_endpoint="",
        metrics_enabled=True,
    )
    telemetry.clear_spans()


def test_prometheus_metric_helpers_and_exposition() -> None:
    """All Prometheus metric helpers record values and render valid exposition output."""
    before_http = telemetry.bot_http_requests_total.labels(
        method="GET", route="/api/v1/status", status_code="200"
    )._value.get()
    telemetry.record_http_request("get", "/api/v1/status", 200, 0.042)
    after_http = telemetry.bot_http_requests_total.labels(
        method="GET", route="/api/v1/status", status_code="200"
    )._value.get()
    assert after_http == pytest.approx(before_http + 1.0)

    before_order = telemetry.bot_order_executions_total.labels(
        symbol="BTCUSDT", side="BUY", order_type="MARKET", status="FILLED"
    )._value.get()
    telemetry.record_order_execution("btcusdt", "buy", "market", "FILLED", latency_seconds=0.125)
    after_order = telemetry.bot_order_executions_total.labels(
        symbol="BTCUSDT", side="BUY", order_type="MARKET", status="FILLED"
    )._value.get()
    assert after_order == pytest.approx(before_order + 1.0)

    before_ws = telemetry.bot_ws_reconnects_total.labels(stream_type="kline")._value.get()
    telemetry.record_ws_reconnect("kline")
    after_ws = telemetry.bot_ws_reconnects_total.labels(stream_type="kline")._value.get()
    assert after_ws == pytest.approx(before_ws + 1.0)

    telemetry.set_ws_active_streams("kline", 3)
    assert telemetry.bot_ws_active_streams.labels(stream_type="kline")._value.get() == pytest.approx(3.0)

    telemetry.update_risk_gauges(daily_drawdown_pct=1.75, circuit_breaker_tripped=True)
    assert telemetry.bot_daily_drawdown_pct._value.get() == pytest.approx(1.75)
    assert telemetry.bot_circuit_breaker_tripped._value.get() == pytest.approx(1.0)

    telemetry.update_risk_gauges(daily_drawdown_pct=0.5, circuit_breaker_tripped=False)
    assert telemetry.bot_daily_drawdown_pct._value.get() == pytest.approx(0.5)
    assert telemetry.bot_circuit_breaker_tripped._value.get() == pytest.approx(0.0)

    before_gemini = telemetry.bot_gemini_requests_total.labels(
        model="gemini-3.8-flash", outcome="success"
    )._value.get()
    telemetry.record_gemini_call("gemini-3.8-flash", "success", latency_seconds=0.31)
    after_gemini = telemetry.bot_gemini_requests_total.labels(
        model="gemini-3.8-flash", outcome="success"
    )._value.get()
    assert after_gemini == pytest.approx(before_gemini + 1.0)

    payload, content_type = telemetry.render_prometheus_metrics()
    assert isinstance(payload, bytes)
    assert "text/plain" in content_type

    text = payload.decode("utf-8")
    for metric_name in (
        "bot_http_requests_total",
        "bot_http_request_duration_seconds",
        "bot_order_executions_total",
        "bot_order_latency_seconds",
        "bot_ws_reconnects_total",
        "bot_ws_active_streams",
        "bot_daily_drawdown_pct",
        "bot_circuit_breaker_tripped",
        "bot_gemini_requests_total",
        "bot_gemini_latency_seconds",
    ):
        assert f"# TYPE {metric_name}" in text


def test_otel_trace_operation_records_spans_and_errors() -> None:
    """trace_operation creates spans in bounded memory without an external collector."""
    with telemetry.trace_operation(
        "order.execute",
        {"symbol": "BTCUSDT", "qty": 0.01, "ignored_none": None},
    ):
        pass

    spans = telemetry.get_finished_spans()
    assert len(spans) == 1
    span = spans[0]
    assert span.name == "order.execute"
    assert span.resource.attributes["service.name"] == "binance-trading-bot"
    assert span.attributes["symbol"] == "BTCUSDT"
    assert span.attributes["qty"] == pytest.approx(0.01)
    assert "ignored_none" not in span.attributes
    assert span.status.status_code.name == "OK"

    with pytest.raises(RuntimeError, match="boom"):
        with telemetry.trace_operation("order.fail", {"symbol": "ETHUSDT"}):
            raise RuntimeError("boom")

    spans = telemetry.get_finished_spans()
    assert len(spans) == 2
    assert spans[1].name == "order.fail"
    assert spans[1].status.status_code.name == "ERROR"


def test_bounded_in_memory_span_exporter_caps_history() -> None:
    """In-memory span exporter discards oldest spans beyond max_spans."""
    telemetry.configure_telemetry(service_name="test-bot", otlp_endpoint="", max_spans=3)
    for idx in range(5):
        with telemetry.trace_operation(f"op.{idx}"):
            pass

    spans = telemetry.get_finished_spans()
    assert [s.name for s in spans] == ["op.2", "op.3", "op.4"]

    snapshot = telemetry.get_telemetry_snapshot()
    assert snapshot["service_name"] == "test-bot"
    assert snapshot["span_count"] == 3
    assert snapshot["otlp_configured"] is False
    assert snapshot["otlp_active"] is False
    json.dumps(snapshot)


def test_otlp_endpoint_missing_exporter_falls_back_gracefully(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Configured OTLP endpoint without exporter package warns and falls back without crashing."""
    monkeypatch.setattr(telemetry, "_load_otlp_exporter", lambda _endpoint: None)

    with caplog.at_level(logging.WARNING):
        telemetry.configure_telemetry(
            service_name="fallback-bot",
            otlp_endpoint="http://localhost:4318/v1/traces",
        )

    assert "falling back" in caplog.text.lower()
    with telemetry.trace_operation("fallback.op"):
        pass

    snapshot = telemetry.get_telemetry_snapshot()
    assert snapshot["otlp_configured"] is True
    assert snapshot["otlp_active"] is False
    assert snapshot["span_count"] == 1


def test_settings_observability_and_cors_defaults() -> None:
    """Settings exposes observability/CORS fields and parses cors_origins_list cleanly."""
    cfg = Settings(_env_file=None)
    assert cfg.metrics_enabled is True
    assert cfg.otel_service_name == "binance-trading-bot"
    assert cfg.otel_exporter_otlp_endpoint == ""
    assert cfg.cors_allowed_origins == "http://localhost:3000,http://127.0.0.1:3000"
    assert cfg.cors_origins_list == ["http://localhost:3000", "http://127.0.0.1:3000"]

    custom = Settings(
        _env_file=None,
        CORS_ALLOWED_ORIGINS=" https://app.example.com , , http://localhost:5173, ",
        METRICS_ENABLED=False,
        OTEL_SERVICE_NAME="custom-bot",
        OTEL_EXPORTER_OTLP_ENDPOINT="http://otel:4318",
    )
    assert custom.metrics_enabled is False
    assert custom.otel_service_name == "custom-bot"
    assert custom.otel_exporter_otlp_endpoint == "http://otel:4318"
    assert custom.cors_origins_list == ["https://app.example.com", "http://localhost:5173"]

    env_text = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    for env_key in (
        "METRICS_ENABLED=",
        "OTEL_SERVICE_NAME=",
        "OTEL_EXPORTER_OTLP_ENDPOINT=",
        "CORS_ALLOWED_ORIGINS=",
    ):
        assert env_key in env_text


def test_requirements_and_pyproject_metadata_and_version_floors() -> None:
    """requirements.txt and pyproject.toml enforce metadata and minimum security/observability floors."""
    req_specs = _parse_dep_specs(REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines())

    pyproject_data = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    project = pyproject_data["project"]
    assert project["version"] == "0.6.0"
    assert project["readme"] == "docs/README.md"

    pyproject_lines = list(project["dependencies"]) + list(
        project.get("optional-dependencies", {}).get("dev", [])
    )
    pyproject_specs = _parse_dep_specs(pyproject_lines)

    for package_name, min_floor in REQUIRED_MIN_VERSIONS.items():
        assert package_name in req_specs, f"{package_name} missing from requirements.txt"
        assert req_specs[package_name] >= min_floor, (
            f"requirements.txt {package_name} floor {req_specs[package_name]} < {min_floor}"
        )
        assert package_name in pyproject_specs, f"{package_name} missing from pyproject.toml"
        assert pyproject_specs[package_name] >= min_floor, (
            f"pyproject.toml {package_name} floor {pyproject_specs[package_name]} < {min_floor}"
        )
