# Security Policy & User Agreement

## Supported Versions

Security patches are applied to the latest `main` release of **Binance Trading Bot**. Keep your deployment and container image (`ghcr.io/beydah/binance-trading-bot:latest`) up to date.

| Version | Supported |
| :--- | :--- |
| Latest (`main`) | Yes |
| Older snapshots | No |

---

## Implemented Security Controls (`cloudflare/security-audit-skill`)

The codebase enforces defense-in-depth protections verified offline by `tests/test_security_audit.py` and `tests/test_telemetry.py`:

1. **Constant-Time Auth Boundary Across `/mcp`, `/metrics`, and `/api/v1/*`**:
   - When `API_SECRET_KEY` is configured, `enforce_mcp_auth` ASGI middleware (`src/api/app.py`) guards `/mcp` and `/mcp/*`, while router-level `Depends(verify_api_key)` (`src/api/routes.py` & `src/api/app.py`) protects `/metrics` and **all 27 `/api/v1/*` endpoints**.
   - Both `X-API-Key` and `Authorization: Bearer <token>` headers are validated using constant-time `secrets.compare_digest` comparison; missing or invalid credentials return HTTP `401 Unauthorized`.
   - Container probes (`/health/live`, `/health/ready`) remain unauthenticated for orchestrator liveness/readiness checks.
2. **Strict Input Validation & Path-Traversal Defense**:
   - REST handlers validate symbols against `_SYMBOL_RE` (`^[A-Z0-9]{2,12}([/_-][A-Z0-9]{2,12})?\Z`) and timeframes against `_TIMEFRAME_RE` (`^[0-9]{1,3}[mhdwM]\Z`), rejecting traversal strings (`..`, slashes, shell metacharacters) with HTTP `422`.
   - `src/data/storage.py` funnels all CSV, candle, and watchlist file access through `_safe_data_path()`, rejecting path separators (`/`, `\`), NUL bytes, and `..`, and verifying `resolved.is_relative_to(base_dir)` against `DATA_DIR` before opening any file.
3. **Walk-Forward Optimizer DoS & Execution Input Validation**:
   - `POST /api/v1/backtest/optimize` enforces a strict **64-combination** limit on custom `param_grid` sweeps and a **10-fold** cap on walk-forward slices, returning HTTP `422` to prevent CPU/memory exhaustion.
   - `POST /api/v1/backtest`, `POST /api/v1/backtest/optimize`, and the underlying `run_backtest` / `run_walk_forward_optimization` functions reject negative `slippage_bps`, `trailing_stop_pct`, `trailing_buy_pct`, and `entry_delay_bars` values (including with `smart_execution=True`), enforced by `tests/test_trailing_and_slippage.py`.
4. **CORS Origin Allowlisting**:
   - `CORS_ALLOWED_ORIGINS` restricts cross-origin requests (default `http://localhost:3000,http://127.0.0.1:3000`). If `*` is explicitly configured, `allow_credentials` is automatically forced to `False`.
5. **CI Supply-Chain, Bandit SAST & Dependabot Minimum Safe Floors**:
   - [`.github/workflows/ci.yml`](/.github/workflows/ci.yml) enforces automated security and dependency gates on code changes (`concurrency` + `paths-ignore` for GitHub Free efficiency, with `docker-ghcr` image publishing gated to `v*` tags or `workflow_dispatch`):
     - Python (`test` job): `pip-audit -r requirements.txt` and `bandit -r src -ll -q` (high/medium-severity Python SAST)
     - Node.js (`web-build` job): `npm audit --audit-level=moderate`
   - [`pyproject.toml`](/pyproject.toml) enforces zero-warning async test execution (`asyncio_default_fixture_loop_scope = "function"`) alongside patched dependency floors in `requirements.txt`, `pyproject.toml`, and `tests/test_telemetry.py`:
     - `requests>=2.33.0`
     - `python-dotenv>=1.2.2`
     - `mcp>=2.3.0`
     - `pytest>=9.0.3`

---

## Hardening Checklist for Operators

Because this software integrates with live cryptocurrency exchanges, Telegram bots, AI APIs, databases, and an HTTP/MCP control plane, follow these baseline protections:

1. **Exchange API Key Least Privilege**:
   - Enable **Reading** and **Spot Trading** only if automated execution is intended.
   - **Never enable withdrawals** on any API key (`BINANCE_KEY`, `EXCHANGE_API_KEY`) used by an automated bot.
   - Enable **IP Access Restrictions** whenever deploying on a VPS or Dokploy host with a static outbound IPv4 address.
   - Test new strategies on `BINANCE_TESTNET=true` or `EXCHANGE_SANDBOX=true` before committing live funds.
2. **Protect HTTP, Telemetry & MCP Endpoints (`X-API-Key` / `Bearer`)**:
   - Configure a strong random `API_SECRET_KEY` (`32+` random bytes) in `.env` so `/mcp`, `/metrics`, and all `/api/v1/*` routes enforce authentication.
   - Because `NEXT_PUBLIC_API_KEY` (used by `web/src/lib/api-client.ts` to bridge `/api/v1/risk/var` into `RiskView`) is embedded into the Next.js client bundle, only set `NEXT_PUBLIC_API_KEY` on trusted private/internal dashboards and pair it with strict `CORS_ALLOWED_ORIGINS` and HTTPS/TLS termination (for example, via Dokploy/Traefik).
   - When starting the optional observability stack (`docker compose --profile observability up -d`), `prometheus` (`:9090`) and auto-provisioned `grafana` (`:3001`, `GF_USERS_ALLOW_SIGN_UP=false`) should remain bound to internal networks or behind TLS/auth proxies, and default `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` credentials must be rotated before exposure.
3. **Restrict Telegram Access**:
   - Set `TELEGRAM_USER_ID` to your exact numeric Telegram user ID so messages from unauthorized users are rejected and logged.
4. **Secret Hygiene**:
   - Never commit `.env`, API keys, `EXCHANGE_PASSPHRASE`, `DATABASE_URL`, or `.data/` CSV/DB snapshots to Git.
   - Rotate `BINANCE_KEY`, `BINANCE_SECRET`, `EXCHANGE_API_KEY`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, and `API_SECRET_KEY` immediately if exposure is suspected.
5. **Non-Root Container Runtime**:
   - Use the provided [`Dockerfile`](/Dockerfile) and [`docker-compose.yml`](/docker-compose.yml), which run the Python application under unprivileged system user `botuser`.

---

## Reporting a Vulnerability

We take security disclosures seriously:

1. **Do NOT open a public GitHub issue** for security vulnerabilities.
2. Report findings privately via GitHub Security Advisories (when enabled on the repository) or directly to the maintainer with:
   - Affected component (`src/api`, `src/mcp`, `src/bot`, `src/trading`, `web/`, Docker configuration, etc.).
   - Clear reproduction steps or proof of concept.
   - Potential impact and any suggested remediation.

We aim to acknowledge vulnerability reports within **48 hours** and coordinate a patch before public disclosure.

---

## User Agreement & Financial Risk Disclaimer

### Risks of Loss

This software employs quantitative algorithms (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`), walk-forward parameter optimization, and optional AI risk scoring to analyze markets and execute spot orders. **Cryptocurrency trading involves substantial risk of financial loss and is not suitable for every investor.**

- **No Guarantee**: Past performance and backtest or walk-forward simulation metrics do not guarantee future results.
- **Market Volatility**: Digital asset markets are highly volatile; automated or OCO/stop-loss orders may incur slippage or losses during rapid downturns or flash crashes.
- **Technical Failures**: Network interruptions, exchange API downtime, rate limits, WebSocket disconnects, or software defects may prevent timely order placement or cancellation.

### Theft Prevention

- **Never share** `BINANCE_SECRET`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, or `API_SECRET_KEY`.
- **Verify code integrity**: Only deploy trusted releases from the official repository or signed GHCR builds.

### Not Investment Advice

This software is provided for **educational and research purposes only**. It does not constitute financial, investment, tax, or legal advice. By running this software, you accept full responsibility for all trading decisions and outcomes.

### License

This project is licensed under the **MIT License** (see [LICENSE](/LICENSE)). The software is provided `"AS IS"`, without warranty of any kind, express or implied.
