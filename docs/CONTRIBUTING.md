# Contributing to Binance Trading Bot

Thank you for contributing to **Binance Trading Bot**! We welcome bug reports, test additions, `shadcn/ui` Zinc Control Plane enhancements, strategy/optimizer improvements, observability extensions, and documentation updates.

---

## 1. Getting Started

1. **Fork** the repository on GitHub.
2. **Clone** your fork locally:
   ```bash
   git clone https://github.com/your-username/Binance-Trading-Bot.git
   cd Binance-Trading-Bot
   ```
3. **Create a feature branch**:
   ```bash
   git checkout -b feature/your-feature-name
   ```

---

## 2. Development Setup

### Python Backend

1. **Prerequisites**: Python 3.10+ (**3.12** recommended).
2. **Create a virtual environment & install dependencies**:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   pip install --upgrade pip
   pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   - Copy [`.env.example`](/.env.example) to `.env`.
   - Leave secrets blank or use dummy values for offline unit tests; **never commit `.env`**.

### Next.js Web Dashboard (`web/`)

1. **Prerequisites**: Node.js 22+ and npm.
2. **Install & run locally**:
   ```bash
   cd web
   npm ci
   npm run dev
   ```

See the [Deployment Guide](DEPLOYMENT.md) for full `.env` and Docker details.

---

## 3. Code & Documentation Standards

- **Language**: All code, comments, docstrings, commit messages, and documentation must be written **100% in English**.
- **Python Style**: Follow [PEP 8](https://peps.python.org/pep-0008/) with explicit type annotations for function arguments and return values.
- **Pure Indicator Math**: Keep `src/core/indicators.py` and `src/trading/optimizer.py` pure Pandas/NumPy—do not introduce native C-extension dependencies (such as TA-Lib) that complicate container builds.
- **Causal Backtesting & Smart Execution**: Any optimizer or backtesting additions must preserve strictly lagged execution (`signal.shift(1)`) so look-ahead bias is prevented, maintain backward-compatible defaults (`smart_execution=False`), enforce conservative intrabar trailing stop ordering (`trailing_stop_pct`), preserve descending trailing-buy delay bounds (`trailing_buy_pct`, `entry_delay_bars`), and reject negative `slippage_bps` values (verified in `tests/test_trailing_and_slippage.py`).
- **Precision Safety**: Quantity and price calculations in `src/core/calculations.py` and `src/services/trading_service.py` must preserve `Decimal` precision and exchange filter compliance (`LOT_SIZE`, `PRICE_FILTER`, `NOTIONAL`).
- **Observability Hygiene**: Use `src/services/telemetry.py` helpers with low-cardinality route template labels (never raw path parameters) and bounded in-memory span storage. Verify local scraping and dashboards with `docker compose --profile observability up -d` (`prometheus` `:9090` + auto-provisioned `grafana` `:3001`).
- **Security Hygiene**: Preserve `X-API-Key` / `Bearer` constant-time checks (`secrets.compare_digest`), symbol/timeframe regex validation, `_safe_data_path()` `is_relative_to(DATA_DIR)` traversal checks, and optimizer combination/fold caps. Never hardcode or log `BINANCE_SECRET`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, `DATABASE_URL`, or `API_SECRET_KEY`.
- **Logging**: Use `LOGGER` from `src/utils/logger.py` instead of `print()`.
- **Next.js / TypeScript**: Keep UI components cleanly typed under `web/src/components/` (`AppSidebar`, `DashboardShell`, `shadcn/ui` Zinc tokens, `<NumberFlow>`), preserve keyless demo fallback behavior in `web/src/lib/api-client.ts`, and verify production compilation with `npm run build` and `npm run lint`.
- **Canonical 5-File `docs/` Layout**: Keep documentation consolidated inside the 5 canonical `UPPER_SNAKE_CASE.md` files under `docs/` (`README.md`, `ARCHITECTURE.md`, `DEPLOYMENT.md`, `CONTRIBUTING.md`, `SECURITY.md`) with zero `.md` files and uppercase `LICENSE` at repository root.
- **Zero-Warning `pytest` Async Configuration**: [`pyproject.toml`](/pyproject.toml) configures `asyncio_mode = "auto"`, `asyncio_default_fixture_loop_scope = "function"`, `asyncio_default_test_loop_scope = "function"`, and targeted third-party `filterwarnings` so `pytest -v tests` runs cleanly with zero warnings; do not introduce unawaited coroutines or deprecated event-loop fixtures.

---

## 4. Running Tests & Verification

Run the complete offline Python test suite (including `tests/test_trailing_and_slippage.py` for `slippage_bps`, `smart_execution`, rising ratchet trailing stop-loss, and descending trailing-buy delay contracts; `tests/test_telemetry.py` for Prometheus/OTel/dependency floors; and `tests/test_security_audit.py` for auth boundary, input regex, path traversal, and optimizer DoS cap coverage):

```bash
pytest -v tests
```

Run static contract tests (canonical 5-file `docs/` structure, link integrity, 27-route REST & 17-tool MCP parity, showcase GIF frame count, Dockerfile/Compose/CI checks):

```bash
python -m pytest -q -m static
```

Verify the Next.js 16 Zinc Control Plane lint, audit, and production build checks, plus Python dependency vulnerability scanning and Bandit SAST (mirroring [`.github/workflows/ci.yml`](/.github/workflows/ci.yml), which optimizes GitHub Free usage via `concurrency`, `paths-ignore` for `docs/**`/`assets/**`/`LICENSE`/`.gitignore`, and `v*` tag / `workflow_dispatch`-gated `docker-ghcr` builds):

```bash
pip-audit -r requirements.txt
bandit -r src -ll -q
cd web
npm audit --audit-level=moderate
npm run lint
npm run build
```

All unit and contract tests under `tests/` must mock external exchange, Telegram, and Gemini network calls so CI runs 100% offline.

---

## 5. Regenerating Dashboard Screenshots & Showcase GIF

When UI views or theme tokens under `web/` change, regenerate the 4 canonical `1440×900` Zinc screenshots (`01-overview-telemetry.png` .. `04-risk-ccxt-exchanges.png`) and the 4-scene `1280×720` @ 15 fps narrative promo GIF (`assets/showcase/dashboard-showcase.gif`) using [`scripts/capture_showcase.py`](/scripts/capture_showcase.py):

1. Build the production Next.js bundle first:
   ```bash
   cd web
   npm run build
   cd ..
   ```
2. Run the Playwright + HyperFrames + two-pass FFmpeg Lanczos palette pipeline (requires `playwright`, `Pillow`, and `ffmpeg` available on PATH or Playwright's bundled binary):
   ```bash
   python scripts/capture_showcase.py
   ```
   - Starts the built Next.js app on `127.0.0.1:3210` if not already running.
   - Captures the 4 `1440×900` PNG views under `assets/showcase/`.
   - Injects seekable `window.__seek(t)` HyperFrames DOM overlays and drives live UI clicks (`Simulate Tick`, Dark/Light theme toggle, and all 4 views) to render `189` deterministic `1280×720` frames (`12.6s` @ 15 fps).
   - Encodes an H.264 MP4 (`libx264`) and converts it to `assets/showcase/dashboard-showcase.gif` via a two-pass FFmpeg Lanczos `palettegen` / `paletteuse` filter, plus a 6-tile contact sheet for visual QA.

---

## 6. Submitting a Pull Request

1. Confirm `pytest -v tests` and `cd web && npm run build` pass locally.
2. Verify no `.env`, `.data/` artifacts, `logs/`, or `node_modules/` files are staged.
3. Push your branch and open a Pull Request against `main` with a clear summary, verification output, and linked issues (e.g., `Fixes #123`).

---

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](/LICENSE).
