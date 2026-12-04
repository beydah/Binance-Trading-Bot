"""Static contract tests for documentation links, README sections, and Docker/Dokploy deployment."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
README_PATH = REPO_ROOT / "readme.md"
DOCS_DIR = REPO_ROOT / "documents"
DOCKERFILE_PATH = REPO_ROOT / "Dockerfile"
COMPOSE_PATH = REPO_ROOT / "docker-compose.yml"
DOCKERIGNORE_PATH = REPO_ROOT / ".dockerignore"

FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

pytestmark = pytest.mark.static


def _extract_relative_links(markdown_text: str) -> list[str]:
    """Return relative link targets outside fenced code blocks."""
    cleaned = FENCED_CODE_RE.sub("", markdown_text)
    targets: list[str] = []
    for raw_target in MARKDOWN_LINK_RE.findall(cleaned):
        target = raw_target.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        # Drop optional markdown link title (e.g. 'path "title"')
        target = target.split()[0]
        if not target or target.startswith("#"):
            continue
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        targets.append(target)
    return targets


@pytest.mark.parametrize(
    "markdown_file",
    [
        README_PATH,
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / "SECURITY.md",
        *sorted(DOCS_DIR.glob("*.md")),
    ],
    ids=lambda path: path.relative_to(REPO_ROOT).as_posix(),
)
def test_relative_markdown_links_resolve(markdown_file: Path) -> None:
    """Every relative Markdown link in root guides and documents/*.md must point to an existing file."""
    assert markdown_file.is_file(), f"Missing markdown file: {markdown_file}"
    content = markdown_file.read_text(encoding="utf-8")
    relative_links = _extract_relative_links(content)
    if markdown_file == README_PATH:
        assert relative_links, f"Expected relative links in {markdown_file}"

    missing: list[str] = []
    for link in relative_links:
        path_part = link.split("#", 1)[0]
        if not path_part:
            continue
        resolved = (markdown_file.parent / path_part).resolve()
        if not resolved.exists():
            missing.append(f"{link} -> {resolved}")

    assert not missing, f"Broken relative links in {markdown_file.name}: {missing}"


def test_readme_contains_required_sections() -> None:
    """readme.md must stay lowercase and expose all required Wave 1 sections."""
    assert README_PATH.is_file()
    assert README_PATH.name == "readme.md"

    text = README_PATH.read_text(encoding="utf-8")
    required_headings = [
        "Table of Contents",
        "Quick Start",
        "Architecture",
        "MCP",
        "Gemini",
        "Dokploy",
        "Disclaimer",
    ]
    missing_sections = [
        section
        for section in required_headings
        if not re.search(rf"^#+\s+.*{re.escape(section)}", text, re.MULTILINE | re.IGNORECASE)
    ]
    assert not missing_sections, f"Missing required README sections: {missing_sections}"
    assert "https://raw.githubusercontent.com/beydah/asset/main/banner/binance-trading-bot-upper.png" in text
    assert "https://github.com/beydah/Binance-Trading-Bot/actions/workflows/ci.yml/badge.svg" in text
    assert "https://img.shields.io/badge/GHCR-ghcr.io%2Fbeydah%2Fbinance--trading--bot-2496ED" in text
    assert "60-Second Keyless Showcase Tour" in text


EXPECTED_REST_ENDPOINTS: set[tuple[str, str]] = {
    ("GET", "/api/v1/status"),
    ("POST", "/api/v1/bot/start"),
    ("POST", "/api/v1/bot/stop"),
    ("GET", "/api/v1/market/{symbol}/analysis"),
    ("POST", "/api/v1/ai/signal"),
    ("POST", "/api/v1/backtest"),
    ("GET", "/api/v1/wallet"),
    ("GET", "/api/v1/coinlist"),
    ("PUT", "/api/v1/coinlist"),
    ("POST", "/api/v1/orders/market"),
    ("POST", "/api/v1/orders/stop-loss"),
    ("DELETE", "/api/v1/orders/stop-loss/{symbol}"),
    ("POST", "/api/v1/orders/oco"),
    ("DELETE", "/api/v1/orders/oco/{symbol}"),
    ("GET", "/api/v1/ledger/pnl"),
    ("GET", "/api/v1/ledger/orders"),
    ("GET", "/api/v1/risk/status"),
    ("POST", "/api/v1/risk/reset"),
    ("GET", "/api/v1/streams/status"),
    ("POST", "/api/v1/streams/start"),
    ("POST", "/api/v1/streams/stop"),
}

EXPECTED_MCP_TOOLS: set[str] = {
    "get_bot_status",
    "analyze_market",
    "interpret_signal_with_gemini",
    "run_strategy_backtest",
    "get_wallet_balances",
    "manage_coinlist",
    "place_spot_order",
    "manage_stop_loss",
    "place_oco_order",
    "get_pnl_ledger",
    "get_risk_status",
    "reset_circuit_breaker",
    "manage_websocket_streams",
}


def test_readme_rest_and_mcp_parity() -> None:
    """readme.md must document the exact 21 /api/v1 endpoints, health/MCP mounts, and 13 MCP tools."""
    text = README_PATH.read_text(encoding="utf-8")

    for probe in ("/health/live", "/health/ready", "/mcp"):
        assert probe in text, f"Missing endpoint {probe} in readme.md"

    documented_api_routes = set(
        re.findall(
            r"\|\s*`(GET|POST|PUT|DELETE|PATCH)`\s*\|\s*`(/api/v1/[^`]+)`\s*\|",
            text,
        )
    )
    assert documented_api_routes == EXPECTED_REST_ENDPOINTS

    mcp_section_match = re.search(
        r"###\s+13\s+MCP\s+Tools\s+(.*?)(?:\n---|\n##\s)",
        text,
        re.DOTALL,
    )
    assert mcp_section_match is not None, "Missing '### 13 MCP Tools' section in readme.md"
    documented_mcp_tools = set(
        re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", mcp_section_match.group(1), re.MULTILINE)
    )
    assert documented_mcp_tools == EXPECTED_MCP_TOOLS


def test_docs_reference_wave2_capabilities() -> None:
    """documents/*.md must cover Wave 2 REST/MCP parity, OCO BIPS, DATABASE_URL, Circuit Breaker, WS, and GHCR."""
    api_doc = (DOCS_DIR / "api-and-mcp.md").read_text(encoding="utf-8")
    for _, path in EXPECTED_REST_ENDPOINTS:
        assert path in api_doc, f"Missing REST path {path} in documents/api-and-mcp.md"
    for tool_name in EXPECTED_MCP_TOOLS:
        assert tool_name in api_doc, f"Missing MCP tool {tool_name} in documents/api-and-mcp.md"
    assert "trailing_delta_bips" in api_doc

    dokploy_doc = (DOCS_DIR / "dokploy-deployment.md").read_text(encoding="utf-8")
    assert "ghcr.io/beydah/binance-trading-bot:latest" in dokploy_doc
    assert "DATABASE_URL" in dokploy_doc
    assert "MAX_DAILY_DRAWDOWN_PCT" in dokploy_doc

    install_doc = (DOCS_DIR / "installation.md").read_text(encoding="utf-8")
    assert "DATABASE_URL" in install_doc
    assert "DEFAULT_TRAILING_DELTA_BIPS" in install_doc
    assert "MAX_DAILY_DRAWDOWN_PCT" in install_doc
    assert "ghcr.io/beydah/binance-trading-bot:latest" in install_doc

    usage_doc = (DOCS_DIR / "usage.md").read_text(encoding="utf-8")
    assert "DEFAULT_TRAILING_DELTA_BIPS" in usage_doc
    assert "MAX_DAILY_DRAWDOWN_PCT" in usage_doc
    assert "SQLite" in usage_doc and "WAL" in usage_doc
    assert "authenticated" in usage_doc and "public" in usage_doc


def test_dockerfile_contract() -> None:
    """Dockerfile must define Python 3.12 slim, non-root botuser, healthcheck, and unified mode."""
    assert DOCKERFILE_PATH.is_file(), "Dockerfile is missing"
    content = DOCKERFILE_PATH.read_text(encoding="utf-8")

    assert "FROM python:3.12-slim" in content
    assert "curl" in content
    assert "ca-certificates" in content
    assert "botuser" in content
    assert "USER botuser" in content
    assert "pip install --no-cache-dir -r requirements.txt" in content
    assert "EXPOSE 8000" in content
    assert "/health/ready" in content
    assert "HEALTHCHECK" in content
    assert 'CMD ["python", "-m", "src.main", "--mode", "all"]' in content


def test_docker_compose_contract() -> None:
    """docker-compose.yml must define Dokploy-ready service, healthcheck, and persistent volumes."""
    assert COMPOSE_PATH.is_file(), "docker-compose.yml is missing"
    content = COMPOSE_PATH.read_text(encoding="utf-8")

    assert "bot:" in content
    assert "build: ." in content
    assert "restart: unless-stopped" in content
    assert "8000:8000" in content
    assert ".env" in content
    assert "/health/ready" in content
    assert "bot_data:/app/.data" in content
    assert "bot_logs:/app/logs" in content
    assert "bot_data:" in content
    assert "bot_logs:" in content


def test_dockerignore_contract() -> None:
    """dockerignore must exclude local environments, caches, secrets, data, and logs."""
    assert DOCKERIGNORE_PATH.is_file(), ".dockerignore is missing"
    lines = {line.strip() for line in DOCKERIGNORE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()}
    expected = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".env", ".data", "logs", "*.pyc"}
    missing = sorted(expected - lines)
    assert not missing, f"Missing .dockerignore entries: {missing}"
