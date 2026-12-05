"""Static contract tests for GitHub Actions CI/CD workflow and Compose DB pass-through."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - fallback when PyYAML is unavailable
    yaml = None

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
COMPOSE_PATH = REPO_ROOT / "docker-compose.yml"

pytestmark = pytest.mark.static


def _load_yaml_or_fallback(path: Path) -> dict[str, Any] | None:
    """Parse YAML if PyYAML is installed; otherwise validate basic indentation/structure."""
    text = path.read_text(encoding="utf-8")
    assert text.strip(), f"{path} must not be empty"
    for line_no, line in enumerate(text.splitlines(), start=1):
        assert "\t" not in line, f"Tab indentation is invalid in YAML ({path.name}:{line_no})"

    if yaml is not None:
        parsed = yaml.safe_load(text)
        assert isinstance(parsed, dict), f"Expected top-level YAML mapping in {path.name}"
        return parsed
    return None


def _get_workflow_on(parsed: dict[str, Any]) -> dict[str, Any]:
    """Return the workflow trigger mapping (handling YAML 1.1 `on` -> True quirk)."""
    if "on" in parsed:
        return parsed["on"]
    if True in parsed:
        return parsed[True]
    raise AssertionError("Workflow is missing top-level 'on:' triggers")


def test_ci_workflow_exists_and_parses_cleanly() -> None:
    """ci.yml must exist under .github/workflows/ and parse cleanly as YAML."""
    assert WORKFLOW_PATH.is_file(), f"Missing workflow file: {WORKFLOW_PATH}"
    parsed = _load_yaml_or_fallback(WORKFLOW_PATH)
    text = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert re.search(r"^on:\s*$", text, re.MULTILINE)
    assert re.search(r"^jobs:\s*$", text, re.MULTILINE)

    if parsed is not None:
        triggers = _get_workflow_on(parsed)
        assert triggers["push"]["branches"] == ["main"]
        assert triggers["push"]["tags"] == ["v*"]
        assert triggers["pull_request"]["branches"] == ["main"]
        assert "workflow_dispatch" in triggers
        assert "test" in parsed["jobs"]
        assert "web-build" in parsed["jobs"]
        assert "docker-ghcr" in parsed["jobs"]
    else:
        assert "workflow_dispatch:" in text
        assert "branches:" in text
        assert "- main" in text
        assert "- 'v*'" in text or '- "v*"' in text


def test_ci_test_job_runs_pytest_and_smoke_check_without_secrets() -> None:
    """The test job must run Python 3.12, pytest -v tests, and /health/{live,ready} smoke checks with no secrets."""
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml_or_fallback(WORKFLOW_PATH)

    assert "actions/checkout@v4" in text
    assert "actions/setup-python@v5" in text
    assert 'python-version: "3.12"' in text or "python-version: '3.12'" in text
    assert 'cache: "pip"' in text or "cache: 'pip'" in text
    assert "pip install -r requirements.txt" in text
    assert "bandit -r src -ll -q" in text
    assert "pytest -v tests" in text
    assert "/health/live" in text
    assert "/health/ready" in text
    assert "src.api.app" in text
    assert "src.mcp.server" in text

    if parsed is not None:
        test_job = parsed["jobs"]["test"]
        assert test_job["runs-on"] == "ubuntu-latest"
        test_job_serialized = str(test_job)
        assert "secrets." not in test_job_serialized, "Test job must not require external secrets"
    else:
        test_section = text.split("docker-ghcr:", 1)[0]
        assert "secrets." not in test_section, "Test job must not require external secrets"


def test_ci_web_build_job_builds_nextjs_dashboard() -> None:
    """The web-build job must set up Node 22 with npm cache and build the Next.js app in web/."""
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml_or_fallback(WORKFLOW_PATH)

    assert "actions/setup-node@v4" in text
    assert 'node-version: "22"' in text or "node-version: '22'" in text
    assert 'cache: "npm"' in text or "cache: 'npm'" in text
    assert 'cache-dependency-path: "web/package-lock.json"' in text
    assert "working-directory: web" in text
    assert "npm ci" in text
    assert "npm run build" in text

    if parsed is not None:
        web_job = parsed["jobs"]["web-build"]
        assert web_job["runs-on"] == "ubuntu-latest"
        assert web_job["defaults"]["run"]["working-directory"] == "web"
        assert "secrets." not in str(web_job), "web-build job must not require external secrets"

        steps_by_uses = {step.get("uses"): step for step in web_job["steps"] if "uses" in step}
        assert "actions/checkout@v4" in steps_by_uses
        node_step = steps_by_uses["actions/setup-node@v4"]
        assert str(node_step["with"]["node-version"]) == "22"
        assert node_step["with"]["cache"] == "npm"
        assert node_step["with"]["cache-dependency-path"] == "web/package-lock.json"

        run_commands = [step["run"] for step in web_job["steps"] if "run" in step]
        assert "npm ci" in run_commands
        assert "npm run build" in run_commands


def test_ci_docker_ghcr_job_enforces_lowercase_repo_and_gates_push() -> None:
    """docker-ghcr job must depend on test and web-build, lowercase GITHUB_REPOSITORY, and gate push/login on non-PRs."""
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml_or_fallback(WORKFLOW_PATH)

    assert 'echo "REPO_LC=${GITHUB_REPOSITORY,,}" >> "$GITHUB_ENV"' in text
    assert "ghcr.io/${{ env.REPO_LC }}" in text
    assert "docker/setup-buildx-action@v3" in text
    assert "docker/login-action@v3" in text
    assert "docker/metadata-action@v5" in text
    assert "docker/build-push-action@v6" in text
    assert "github.event_name != 'pull_request'" in text
    assert "${{ steps.meta.outputs.tags }}" in text
    assert "${{ steps.meta.outputs.labels }}" in text

    if parsed is not None:
        ghcr_job = parsed["jobs"]["docker-ghcr"]
        assert ghcr_job["needs"] == ["test", "web-build"]
        assert ghcr_job["runs-on"] == "ubuntu-latest"
        assert ghcr_job["permissions"] == {"contents": "read", "packages": "write"}

        steps_by_uses = {step.get("uses"): step for step in ghcr_job["steps"] if "uses" in step}
        login_step = steps_by_uses["docker/login-action@v3"]
        assert login_step["if"] == "github.event_name != 'pull_request'"
        assert login_step["with"]["registry"] == "ghcr.io"
        assert login_step["with"]["password"] == "${{ secrets.GITHUB_TOKEN }}"

        meta_step = steps_by_uses["docker/metadata-action@v5"]
        assert meta_step["id"] == "meta"
        assert meta_step["with"]["images"] == "ghcr.io/${{ env.REPO_LC }}"

        push_step = steps_by_uses["docker/build-push-action@v6"]
        assert push_step["with"]["context"] == "."
        assert push_step["with"]["push"] == "${{ github.event_name != 'pull_request' }}"


def test_ci_dokploy_webhook_step_is_gated_and_optional() -> None:
    """Dokploy webhook trigger must only run on main push and skip cleanly when DOKPLOY_WEBHOOK_URL is empty."""
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml_or_fallback(WORKFLOW_PATH)

    assert "DOKPLOY_WEBHOOK_URL" in text
    assert "github.ref == 'refs/heads/main' && github.event_name == 'push'" in text
    assert "if [ -n \"$DOKPLOY_WEBHOOK_URL\" ]" in text

    if parsed is not None:
        ghcr_job = parsed["jobs"]["docker-ghcr"]
        webhook_steps = [s for s in ghcr_job["steps"] if s.get("name") == "Trigger Dokploy Webhook"]
        assert len(webhook_steps) == 1
        webhook_step = webhook_steps[0]
        assert webhook_step["if"] == "github.ref == 'refs/heads/main' && github.event_name == 'push'"
        assert webhook_step["env"]["DOKPLOY_WEBHOOK_URL"] == "${{ secrets.DOKPLOY_WEBHOOK_URL }}"


def test_docker_compose_passes_through_optional_database_url() -> None:
    """docker-compose.yml must pass through optional DATABASE_URL for PostgreSQL switching."""
    assert COMPOSE_PATH.is_file(), f"Missing compose file: {COMPOSE_PATH}"
    text = COMPOSE_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml_or_fallback(COMPOSE_PATH)

    assert "DATABASE_URL=${DATABASE_URL:-}" in text

    if parsed is not None:
        bot_env = parsed["services"]["bot"].get("environment", [])
        assert "DATABASE_URL=${DATABASE_URL:-}" in bot_env


def test_ci_workflow_free_tier_optimizations_and_bandit_gate() -> None:
    """ci.yml must configure concurrency, paths-ignore, job timeouts, Bandit SAST, and tag/dispatch GHCR gating."""
    text = WORKFLOW_PATH.read_text(encoding="utf-8")
    parsed = _load_yaml_or_fallback(WORKFLOW_PATH)

    assert "cancel-in-progress: true" in text
    assert "paths-ignore:" in text
    assert "timeout-minutes: 10" in text
    assert "timeout-minutes: 15" in text
    assert "Run Bandit Python SAST" in text
    assert "bandit -r src -ll -q" in text
    assert "startsWith(github.ref, 'refs/tags/v') || github.event_name == 'workflow_dispatch'" in text

    if parsed is not None:
        concurrency = parsed["concurrency"]
        assert concurrency["group"] == "${{ github.workflow }}-${{ github.head_ref || github.ref }}"
        assert concurrency["cancel-in-progress"] is True

        triggers = _get_workflow_on(parsed)
        expected_ignore = ["docs/**", "assets/**", "LICENSE", ".gitignore"]
        assert triggers["push"]["paths-ignore"] == expected_ignore
        assert triggers["pull_request"]["paths-ignore"] == expected_ignore

        jobs = parsed["jobs"]
        assert jobs["test"]["timeout-minutes"] == 10
        assert jobs["web-build"]["timeout-minutes"] == 10
        assert jobs["docker-ghcr"]["timeout-minutes"] == 15
        assert jobs["docker-ghcr"]["if"] == (
            "startsWith(github.ref, 'refs/tags/v') || github.event_name == 'workflow_dispatch'"
        )

        bandit_steps = [s for s in jobs["test"]["steps"] if s.get("name") == "Run Bandit Python SAST"]
        assert len(bandit_steps) == 1
        assert bandit_steps[0]["run"] == "bandit -r src -ll -q"


def test_docker_compose_observability_profile_and_volumes() -> None:
    """docker-compose.yml must define optional observability profile services and volumes for Prometheus and Grafana."""
    parsed = _load_yaml_or_fallback(COMPOSE_PATH)
    assert parsed is not None

    services = parsed["services"]
    assert "profiles" not in services["bot"]

    prom = services["prometheus"]
    assert prom["image"] == "prom/prometheus:v2.55.1"
    assert prom["profiles"] == ["observability"]
    assert "9090:9090" in prom["ports"]
    assert "./deploy/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro" in prom["volumes"]
    assert "prometheus_data:/prometheus" in prom["volumes"]

    grafana = services["grafana"]
    assert grafana["image"] == "grafana/grafana:11.3.1"
    assert grafana["profiles"] == ["observability"]
    assert "3001:3000" in grafana["ports"]
    assert "GF_USERS_ALLOW_SIGN_UP=false" in grafana["environment"]
    assert "./deploy/grafana/provisioning:/etc/grafana/provisioning:ro" in grafana["volumes"]
    assert (
        "./deploy/grafana/binance-bot-dashboard.json:/var/lib/grafana/dashboards/binance-bot-dashboard.json:ro"
        in grafana["volumes"]
    )
    assert "grafana_data:/var/lib/grafana" in grafana["volumes"]

    volumes = parsed["volumes"]
    for vol_name in ("bot_data", "bot_logs", "prometheus_data", "grafana_data"):
        assert vol_name in volumes
