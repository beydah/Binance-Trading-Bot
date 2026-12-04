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
