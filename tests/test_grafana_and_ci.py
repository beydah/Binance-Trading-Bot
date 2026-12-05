"""Static contract tests for Grafana dashboard, Prometheus scrape config, CI security gates, and pytest warning-free config."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    import tomli as tomllib  # type: ignore[no-redef]

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - fallback when PyYAML is unavailable
    yaml = None

REPO_ROOT = Path(__file__).resolve().parents[1]
DEPLOY_DIR = REPO_ROOT / "deploy"
GRAFANA_DASHBOARD_PATH = DEPLOY_DIR / "grafana" / "binance-bot-dashboard.json"
GRAFANA_DATASOURCE_PROVISIONING_PATH = (
    DEPLOY_DIR / "grafana" / "provisioning" / "datasources" / "prometheus.yml"
)
GRAFANA_DASHBOARD_PROVISIONING_PATH = (
    DEPLOY_DIR / "grafana" / "provisioning" / "dashboards" / "dashboards.yml"
)
PROMETHEUS_CONFIG_PATH = DEPLOY_DIR / "prometheus" / "prometheus.yml"
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
REQUIREMENTS_PATH = REPO_ROOT / "requirements.txt"

EXPECTED_METRICS: tuple[str, ...] = (
    "bot_circuit_breaker_tripped",
    "bot_daily_drawdown_pct",
    "bot_portfolio_var_95_pct",
    "bot_ws_active_streams",
    "bot_ws_reconnects_total",
    "bot_http_requests_total",
    "bot_http_request_duration_seconds",
    "bot_order_executions_total",
    "bot_order_latency_seconds",
    "bot_gemini_requests_total",
    "bot_gemini_latency_seconds",
)

pytestmark = pytest.mark.static


def _load_yaml(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    assert text.strip(), f"{path} must not be empty"
    for line_no, line in enumerate(text.splitlines(), start=1):
        assert "\t" not in line, f"Tab indentation is invalid in YAML ({path.name}:{line_no})"
    if yaml is not None:
        parsed = yaml.safe_load(text)
        assert isinstance(parsed, dict), f"Expected YAML mapping in {path.name}"
        return parsed
    return {}


def test_deploy_contains_no_markdown_files() -> None:
    """deploy/ must contain only observability config files and zero Markdown documentation."""
    assert DEPLOY_DIR.is_dir(), f"Missing deploy directory: {DEPLOY_DIR}"
    md_files = list(DEPLOY_DIR.rglob("*.md"))
    assert md_files == [], f"Unexpected Markdown files inside deploy/: {md_files}"


def test_grafana_dashboard_schema_variables_and_all_11_metrics() -> None:
    """Grafana dashboard must follow schemaVersion 39, use ${DS_PROMETHEUS}, and query all 11 bot metrics."""
    assert GRAFANA_DASHBOARD_PATH.is_file(), f"Missing Grafana dashboard: {GRAFANA_DASHBOARD_PATH}"
    raw_text = GRAFANA_DASHBOARD_PATH.read_text(encoding="utf-8")
    dashboard = json.loads(raw_text)

    assert dashboard["schemaVersion"] == 39
    assert dashboard["uid"] == "binance-bot-v2"
    assert dashboard["refresh"] == "30s"

    templating_vars = dashboard.get("templating", {}).get("list", [])
    assert any(
        var.get("name") == "DS_PROMETHEUS" and var.get("type") == "datasource"
        for var in templating_vars
    ), "Grafana dashboard must define DS_PROMETHEUS datasource templating variable"
    assert "${DS_PROMETHEUS}" in raw_text

    panels = dashboard.get("panels", [])
    panel_types = {panel.get("type") for panel in panels}
    assert "stat" in panel_types, "Dashboard must include Stat panels"
    assert "timeseries" in panel_types, "Dashboard must include Time Series panels"

    exprs = [
        target.get("expr", "")
        for panel in panels
        for target in panel.get("targets", [])
    ]
    assert exprs, "Dashboard panels must define Prometheus PromQL targets"
    combined_exprs = "\n".join(exprs)

    assert "$__rate_interval" in combined_exprs
    assert "histogram_quantile" in combined_exprs

    for metric in EXPECTED_METRICS:
        assert metric in combined_exprs, f"Metric {metric} missing from Grafana PromQL targets"


def test_prometheus_scrape_config_targets_bot_metrics() -> None:
    """prometheus.yml must configure 15s scrape interval for binance-trading-bot /metrics on bot:8000."""
    assert PROMETHEUS_CONFIG_PATH.is_file(), f"Missing Prometheus config: {PROMETHEUS_CONFIG_PATH}"
    raw_text = PROMETHEUS_CONFIG_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml(PROMETHEUS_CONFIG_PATH)

    assert "15s" in raw_text
    assert "binance-trading-bot" in raw_text
    assert "/metrics" in raw_text
    assert "bot:8000" in raw_text

    if parsed:
        assert parsed["global"]["scrape_interval"] == "15s"
        scrape_configs = parsed["scrape_configs"]
        bot_jobs = [job for job in scrape_configs if job.get("job_name") == "binance-trading-bot"]
        assert len(bot_jobs) == 1
        bot_job = bot_jobs[0]
        assert bot_job["metrics_path"] == "/metrics"
        static_targets = [
            target
            for cfg in bot_job.get("static_configs", [])
            for target in cfg.get("targets", [])
        ]
        assert "bot:8000" in static_targets


def test_grafana_provisioning_datasources_and_dashboards() -> None:
    """Grafana provisioning configs must bind Prometheus uid=prometheus and /var/lib/grafana/dashboards."""
    assert GRAFANA_DATASOURCE_PROVISIONING_PATH.is_file(), (
        f"Missing Grafana datasource provisioning file: {GRAFANA_DATASOURCE_PROVISIONING_PATH}"
    )
    ds_parsed = _load_yaml(GRAFANA_DATASOURCE_PROVISIONING_PATH)
    datasources = ds_parsed.get("datasources", [])
    assert len(datasources) >= 1
    prom_ds = next((ds for ds in datasources if ds.get("uid") == "prometheus"), None)
    assert prom_ds is not None, "Expected Prometheus datasource with uid=prometheus"
    assert prom_ds["type"] == "prometheus"
    assert prom_ds["url"] == "http://prometheus:9090"
    assert prom_ds["isDefault"] is True

    assert GRAFANA_DASHBOARD_PROVISIONING_PATH.is_file(), (
        f"Missing Grafana dashboard provisioning file: {GRAFANA_DASHBOARD_PROVISIONING_PATH}"
    )
    dash_parsed = _load_yaml(GRAFANA_DASHBOARD_PROVISIONING_PATH)
    providers = dash_parsed.get("providers", [])
    assert len(providers) >= 1
    assert any(
        provider.get("options", {}).get("path") == "/var/lib/grafana/dashboards"
        for provider in providers
    ), "Expected Grafana dashboard provider path /var/lib/grafana/dashboards"


def test_ci_workflow_enforces_pip_audit_and_npm_audit_gates() -> None:
    """ci.yml must run pip-audit and Bandit SAST in test job and npm audit --audit-level=moderate in web-build job."""
    assert CI_WORKFLOW_PATH.is_file(), f"Missing CI workflow: {CI_WORKFLOW_PATH}"
    raw_text = CI_WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml(CI_WORKFLOW_PATH)

    assert "pip install pip-audit" in raw_text
    assert "pip-audit -r requirements.txt" in raw_text
    assert "bandit -r src -ll -q" in raw_text
    assert "npm audit --audit-level=moderate" in raw_text

    if parsed:
        test_steps = parsed["jobs"]["test"]["steps"]
        test_runs = [step.get("run", "") for step in test_steps]
        assert any("pip-audit -r requirements.txt" in cmd for cmd in test_runs)
        assert any("bandit -r src -ll -q" in cmd for cmd in test_runs)

        web_steps = parsed["jobs"]["web-build"]["steps"]
        web_runs = [step.get("run", "") for step in web_steps]
        assert any("npm audit --audit-level=moderate" in cmd for cmd in web_runs)


def test_pyproject_and_requirements_version_websockets_and_pytest_loop_scope() -> None:
    """pyproject.toml and requirements.txt must declare 0.6.0, websockets>=14.0, bandit>=1.7.9, and warning-free pytest config."""
    pyproject = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert project["version"] == "0.6.0"

    deps = [d.lower() for d in project.get("dependencies", [])]
    assert any(d.startswith("websockets>=14.0") for d in deps), "websockets>=14.0 missing from pyproject.toml"

    dev_deps = [d.lower() for d in project.get("optional-dependencies", {}).get("dev", [])]
    assert any(d.startswith("bandit>=1.7.9") for d in dev_deps), "bandit>=1.7.9 missing from pyproject.toml dev deps"

    req_lines = [
        line.split("#", 1)[0].strip().lower()
        for line in REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines()
        if line.split("#", 1)[0].strip()
    ]
    assert any(line.startswith("websockets>=14.0") for line in req_lines), (
        "websockets>=14.0 missing from requirements.txt"
    )
    assert any(line.startswith("bandit>=1.7.9") for line in req_lines), (
        "bandit>=1.7.9 missing from requirements.txt"
    )

    pytest_cfg = pyproject["tool"]["pytest"]["ini_options"]
    assert pytest_cfg["asyncio_default_fixture_loop_scope"] == "function"
    assert pytest_cfg["asyncio_default_test_loop_scope"] == "function"

    filterwarnings = pytest_cfg.get("filterwarnings", [])
    assert any("binance\\.ws.*" in item for item in filterwarnings)
    assert any("websockets\\.legacy.*" in item for item in filterwarnings)
    assert any("fastapi\\.telemetry\\._api.*" in item for item in filterwarnings)
