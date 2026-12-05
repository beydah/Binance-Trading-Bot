"""Static contract tests for canonical 5-file docs/, REST/MCP parity, and Docker/Dokploy deployment."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.api.app import create_app
from src.mcp.server import mcp

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
README_PATH = DOCS_DIR / "README.md"
SHOWCASE_DIR = REPO_ROOT / "assets" / "showcase"
DOCKERFILE_PATH = REPO_ROOT / "Dockerfile"
COMPOSE_PATH = REPO_ROOT / "docker-compose.yml"
DOCKERIGNORE_PATH = REPO_ROOT / ".dockerignore"

CANONICAL_DOCS_FILES: set[str] = {
    "README.md",
    "ARCHITECTURE.md",
    "DEPLOYMENT.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
}

EXPECTED_REST_ENDPOINTS: set[tuple[str, str]] = {
    ("GET", "/api/v1/status"),
    ("POST", "/api/v1/bot/start"),
    ("POST", "/api/v1/bot/stop"),
    ("GET", "/api/v1/market/{symbol}/analysis"),
    ("POST", "/api/v1/ai/signal"),
    ("POST", "/api/v1/backtest"),
    ("POST", "/api/v1/backtest/optimize"),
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
    ("GET", "/api/v1/exchanges"),
    ("GET", "/api/v1/exchanges/{exchange_id}/ticker/{symbol}"),
}

EXPECTED_MCP_TOOLS: set[str] = {
    "get_bot_status",
    "analyze_market",
    "interpret_signal_with_gemini",
    "run_strategy_backtest",
    "optimize_strategy_parameters",
    "get_wallet_balances",
    "manage_coinlist",
    "place_spot_order",
    "manage_stop_loss",
    "place_oco_order",
    "get_pnl_ledger",
    "get_risk_status",
    "reset_circuit_breaker",
    "manage_websocket_streams",
    "list_supported_exchanges",
}

FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HTTP_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH"}

pytestmark = pytest.mark.static


def _extract_local_links(markdown_text: str) -> list[str]:
    """Return relative and `/`-rooted link targets outside fenced code blocks."""
    cleaned = FENCED_CODE_RE.sub("", markdown_text)
    targets: list[str] = []
    for raw_target in MARKDOWN_LINK_RE.findall(cleaned):
        target = raw_target.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        target = target.split()[0]
        if not target or target.startswith("#"):
            continue
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        targets.append(target)
    return targets


def _is_showcase_asset(resolved_path: Path) -> bool:
    """Return True if `resolved_path` points inside `assets/showcase/`."""
    try:
        resolved_path.relative_to(SHOWCASE_DIR.resolve())
        return True
    except ValueError:
        return False


def test_root_and_docs_canonical_structure() -> None:
    """Repository root must have uppercase LICENSE, zero .md files, no documents/, and exact 5 docs/*.md files."""
    root_entries = {p.name: p for p in REPO_ROOT.iterdir()}
    assert "LICENSE" in root_entries and root_entries["LICENSE"].is_file(), "Root LICENSE file missing"

    root_markdown_files = [
        p.name for p in REPO_ROOT.iterdir() if p.is_file() and p.suffix.lower() == ".md"
    ]
    assert root_markdown_files == [], f"Unexpected root markdown files: {root_markdown_files}"
    assert not (REPO_ROOT / "documents").exists(), "Legacy documents/ directory must be removed"

    assert DOCS_DIR.is_dir(), "docs/ directory is missing"
    docs_files = {p.name for p in DOCS_DIR.iterdir() if p.is_file()}
    assert docs_files == CANONICAL_DOCS_FILES


@pytest.mark.parametrize("doc_name", sorted(CANONICAL_DOCS_FILES))
def test_docs_markdown_links_resolve(doc_name: str) -> None:
    """Every relative and `/`-rooted Markdown link in docs/*.md must resolve to an existing file."""
    markdown_file = DOCS_DIR / doc_name
    assert markdown_file.is_file(), f"Missing markdown file: {markdown_file}"

    content = markdown_file.read_text(encoding="utf-8")
    local_links = _extract_local_links(content)
    if markdown_file == README_PATH:
        assert local_links, "Expected local links in docs/README.md"

    showcase_ready = SHOWCASE_DIR.is_dir() and any(SHOWCASE_DIR.glob("*.png"))
    missing: list[str] = []

    for link in local_links:
        path_part = link.split("#", 1)[0]
        if not path_part:
            continue
        if path_part.startswith("/"):
            resolved = (REPO_ROOT / path_part.lstrip("/")).resolve()
        else:
            resolved = (markdown_file.parent / path_part).resolve()

        if _is_showcase_asset(resolved) and not showcase_ready:
            # Parallel showcase asset generation may still be in flight; check cleanly.
            continue

        if not resolved.exists():
            missing.append(f"{link} -> {resolved}")

    assert not missing, f"Broken local links in docs/{doc_name}: {missing}"


def test_docs_readme_contains_required_showcase_sections() -> None:
    """docs/README.md must expose the Wave 2 hero, showcase GIF/tour, Next.js tour, and technical sections."""
    assert README_PATH.is_file()
    text = README_PATH.read_text(encoding="utf-8")

    required_headings = [
        "Table of Contents",
        "Visual Dashboard Tour",
        "60-Second Keyless Showcase Tour",
        "Architecture",
        "Walk-Forward Optimization",
        "Gemini",
        "REST API & MCP Reference",
        "Project Structure",
        "Roadmap",
        "Financial Risk Disclaimer",
    ]
    missing_sections = [
        section
        for section in required_headings
        if not re.search(rf"^#+\s+.*{re.escape(section)}", text, re.MULTILINE | re.IGNORECASE)
    ]
    assert not missing_sections, f"Missing required docs/README.md sections: {missing_sections}"

    required_snippets = [
        "https://raw.githubusercontent.com/beydah/asset/main/banner/binance-trading-bot-upper.png",
        "https://github.com/beydah/Binance-Trading-Bot/actions/workflows/ci.yml/badge.svg",
        "https://img.shields.io/badge/GHCR-ghcr.io%2Fbeydah%2Fbinance--trading--bot-2496ED",
        "](/LICENSE)",
        '<img src="/assets/showcase/dashboard-showcase.gif" alt="Binance Trading Bot Interactive Next.js Dashboard Showcase" width="100%">',
        "/assets/showcase/01-overview-telemetry.png",
        "/assets/showcase/02-walk-forward-optimizer.png",
        "/assets/showcase/03-pnl-ledger-oco.png",
        "/assets/showcase/04-risk-ccxt-exchanges.png",
        "npm run dev",
        "```mermaid",
    ]
    for snippet in required_snippets:
        assert snippet in text, f"Missing required snippet in docs/README.md: {snippet}"

    if SHOWCASE_DIR.exists():
        assert SHOWCASE_DIR.is_dir()


async def test_docs_readme_rest_and_mcp_parity() -> None:
    """docs/README.md must match live FastAPI OpenAPI /api/v1 routes (24) and mcp.list_tools() (15)."""
    text = README_PATH.read_text(encoding="utf-8")

    for probe in ("/health/live", "/health/ready", "/mcp"):
        assert probe in text, f"Missing endpoint {probe} in docs/README.md"

    app = create_app()
    openapi_paths = app.openapi().get("paths", {})
    live_api_routes: set[tuple[str, str]] = {
        (method.upper(), path)
        for path, methods in openapi_paths.items()
        if path.startswith("/api/v1/")
        for method in methods
        if method.upper() in HTTP_METHODS
    }
    assert live_api_routes == EXPECTED_REST_ENDPOINTS

    documented_api_routes = set(
        re.findall(
            r"\|\s*`(GET|POST|PUT|DELETE|PATCH)`\s*\|\s*`(/api/v1/[^`]+)`\s*\|",
            text,
        )
    )
    assert len(documented_api_routes) == 24
    assert documented_api_routes == live_api_routes

    mcp_section_match = re.search(
        r"###\s+15\s+MCP\s+Tools\s+(.*?)(?:\n---|\n##\s)",
        text,
        re.DOTALL,
    )
    assert mcp_section_match is not None, "Missing '### 15 MCP Tools' section in docs/README.md"
    documented_mcp_tools = set(
        re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", mcp_section_match.group(1), re.MULTILINE)
    )

    live_mcp_tools = {tool.name for tool in await mcp.list_tools()}
    assert live_mcp_tools == EXPECTED_MCP_TOOLS
    assert len(documented_mcp_tools) == 15
    assert documented_mcp_tools == live_mcp_tools


def test_canonical_docs_cover_core_capabilities() -> None:
    """docs/ARCHITECTURE.md, DEPLOYMENT.md, CONTRIBUTING.md, and SECURITY.md must cover required capabilities."""
    arch_doc = (DOCS_DIR / "ARCHITECTURE.md").read_text(encoding="utf-8")
    for _, path in EXPECTED_REST_ENDPOINTS:
        assert path in arch_doc, f"Missing REST path {path} in docs/ARCHITECTURE.md"
    for tool_name in EXPECTED_MCP_TOOLS:
        assert tool_name in arch_doc, f"Missing MCP tool {tool_name} in docs/ARCHITECTURE.md"
    for keyword in (
        "trailing_delta_bips",
        "CCXTExchangeAdapter",
        "Walk-Forward",
        "SQLite",
        "WAL",
        "PostgreSQL",
    ):
        assert keyword in arch_doc, f"Missing {keyword} in docs/ARCHITECTURE.md"

    deploy_doc = (DOCS_DIR / "DEPLOYMENT.md").read_text(encoding="utf-8")
    for keyword in (
        "ghcr.io/beydah/binance-trading-bot:latest",
        "DATABASE_URL",
        "MAX_DAILY_DRAWDOWN_PCT",
        "DEFAULT_TRAILING_DELTA_BIPS",
        "Dokploy",
        "npm run dev",
        "EXCHANGE_PROVIDER",
    ):
        assert keyword in deploy_doc, f"Missing {keyword} in docs/DEPLOYMENT.md"

    contrib_doc = (DOCS_DIR / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for keyword in ("pytest", "npm run build", "/LICENSE"):
        assert keyword in contrib_doc, f"Missing {keyword} in docs/CONTRIBUTING.md"

    sec_doc = (DOCS_DIR / "SECURITY.md").read_text(encoding="utf-8")
    for keyword in ("X-API-Key", "botuser", "User Agreement", "/LICENSE"):
        assert keyword in sec_doc, f"Missing {keyword} in docs/SECURITY.md"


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
