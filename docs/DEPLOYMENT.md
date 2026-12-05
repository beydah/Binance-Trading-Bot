# Deployment & Setup Guide

This guide covers local Python + Next.js `web/` development setup, all `.env` configuration variables, Docker Compose, prebuilt **GHCR** images, zero-downtime **Dokploy** deployment, and the **GitHub Actions CI/CD** pipeline.

---

## 1. Prerequisites

- **Python 3.10+** (Python **3.12** recommended; matches [`Dockerfile`](/Dockerfile) and [`.github/workflows/ci.yml`](/.github/workflows/ci.yml)).
- **Node.js 22+ & npm** (optional, required only to run or build the Next.js 16 Quant Desk UI in `web/`).
- **Binance Account (optional for keyless testing)**: API key and secret with **Spot & Margin Trading** enabled and **Withdrawals disabled**.
- **CCXT Exchange Credentials (optional)**: Keys for `bybit`, `okx` (with passphrase), `kraken`, or `coinbase` when routing through `CCXTExchangeAdapter`.
- **Telegram Bot (optional)**: Token from [@BotFather](https://t.me/BotFather) and your numeric user ID.
- **Google Gemini API Key (optional)**: Access to `gemini-3.8-flash`.
- **PostgreSQL (optional)**: Blank `DATABASE_URL` defaults to **SQLite in WAL mode** (`.data/trading_bot.db`).
- **Docker & Docker Compose (optional)**: Required for containerized, GHCR, or Dokploy deployments.

---

## 2. Local Python + Next.js `web/` Setup

### Backend Setup (Python)

```bash
git clone https://github.com/beydah/Binance-Trading-Bot.git
cd Binance-Trading-Bot

python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
```

Launch the unified backend runtime or an individual subsystem via `python -m src.main --mode <mode>`:

| Mode | Command | Services Started |
| :--- | :--- | :--- |
| `all` | `python -m src.main --mode all` | FastAPI (`/api/v1` + `/mcp`), optional Telegram Bot & Scheduler, optional WebSocket streams |
| `api` | `python -m src.main --mode api` | FastAPI REST control plane + Streamable HTTP `/mcp` endpoint |
| `bot` | `python -m src.main --mode bot` | Telegram Bot polling & hourly/daily scheduler |
| `mcp` | `python -m src.main --mode mcp` | Official 15-tool MCP server over `stdio` |

Verify health probes when running `all` or `api`:

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
```

### Frontend Setup (Next.js 16 Quant Desk in `web/`)

FastAPI automatically allows CORS requests from `http://localhost:3000` and `http://127.0.0.1:3000` (`src/api/app.py`).

```bash
cd web
npm install
npm run dev
```

- Open `http://localhost:3000` to explore the 4-tab Quant Desk dashboard (`Overview`, `Walk-Forward Optimizer`, `PnL & OCO Ledger`, `Risk & CCXT Matrix`).
- Set `NEXT_PUBLIC_API_URL` (default: `http://127.0.0.1:8000`) if your FastAPI backend listens on a custom host or port.
- If the backend is offline or unconfigured, the dashboard cleanly switches to deterministic demo telemetry so every chart and interaction works keylessly.
- Build for production with `npm run build` and start with `npm run start`.

---

## 3. Environment Variables Reference (`.env`)

All configuration fields are validated by Pydantic `BaseSettings` in `src/config.py` and documented in [`.env.example`](/.env.example):

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `BINANCE_KEY` | Live Binance ops | `""` | Binance Spot API key |
| `BINANCE_SECRET` | Live Binance ops | `""` | Binance Spot API secret |
| `BINANCE_TESTNET` | No | `false` | Route native Binance client calls to Spot Testnet |
| `EXCHANGE_PROVIDER` | No | `binance` | Active CCXT adapter (`binance`, `bybit`, `okx`, `kraken`, `coinbase`) |
| `EXCHANGE_API_KEY` | Non-Binance CCXT | `""` | Exchange API key for CCXT adapter (falls back to `BINANCE_KEY` for `binance`) |
| `EXCHANGE_API_SECRET` | Non-Binance CCXT | `""` | Exchange API secret for CCXT adapter (falls back to `BINANCE_SECRET` for `binance`) |
| `EXCHANGE_PASSPHRASE` | OKX CCXT | `""` | Exchange API passphrase (required by OKX) |
| `EXCHANGE_SANDBOX` | No | `false` | Enable CCXT exchange sandbox/testnet mode when supported |
| `TELEGRAM_TOKEN` | When `ENABLE_TELEGRAM_BOT=true` | `""` | Telegram Bot token from `@BotFather` |
| `TELEGRAM_USER_ID` | When `ENABLE_TELEGRAM_BOT=true` | `""` | Authorized numeric Telegram user ID |
| `GEMINI_API_KEY` | When using AI analysis | `""` | Google GenAI API key |
| `GEMINI_MODEL` | No | `gemini-3.8-flash` | Gemini model identifier for structured JSON analysis |
| `API_HOST` | No | `0.0.0.0` | Bind host for FastAPI and `/mcp` |
| `API_PORT` | No | `8000` | Listen port for FastAPI and `/mcp` |
| `API_SECRET_KEY` | Recommended | `""` | Shared secret enforced via `X-API-Key` on protected `/api/v1/*` and `/mcp` routes |
| `ENABLE_TELEGRAM_BOT` | No | `false` | Start Telegram bot daemon thread in `--mode all` |
| `ENABLE_SCHEDULER` | No | `true` | Enable hourly watchlist and daily wallet jobs |
| `DATABASE_URL` | No | `""` | SQLAlchemy DSN; blank defaults to SQLite WAL at `.data/trading_bot.db`. Supports `postgresql://...` / `postgres://...` |
| `ENABLE_WEBSOCKET` | No | `false` | Automatically start `RealtimeStreamManager` in `--mode all` |
| `WS_STALE_TIMEOUT_SECONDS` | No | `90` | Idle watchdog threshold (seconds) before reconnecting WebSocket streams |
| `MAX_DAILY_DRAWDOWN_PCT` | No | `3.0` | Daily drawdown % threshold that trips the trading circuit breaker |
| `MAX_SINGLE_POSITION_PCT` | No | `25.0` | Maximum portfolio allocation % for a single open position |
| `MAX_OPEN_POSITIONS` | No | `5` | Maximum concurrent open positions allowed by the risk guard |
| `DEFAULT_TRAILING_DELTA_BIPS` | No | `200` | Default Spot OCO trailing stop delta in basis points (`200` bips = `2.00%`) |
| `DEFAULT_TAKE_PROFIT_PCT` | No | `4.0` | Default Spot OCO take-profit percentage above spot price |
| `DATA_DIR` | No | `.data` | Directory for persisted CSVs, `coinlist.txt`, and default SQLite WAL DB |
| `LOG_LEVEL` | No | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

---

## 4. Docker Compose & Prebuilt GHCR Image

[`Dockerfile`](/Dockerfile) uses `python:3.12-slim`, installs `curl` and `ca-certificates`, creates an unprivileged system user `botuser`, exposes port `8000`, defines a `/health/ready` `HEALTHCHECK`, and launches `python -m src.main --mode all`.

### Option A — Build & Run Locally with Docker Compose

[`docker-compose.yml`](/docker-compose.yml) mounts persistent named volumes `bot_data` (`/app/.data`) and `bot_logs` (`/app/logs`):

```bash
cp .env.example .env
# Populate credentials and risk/database variables in .env

docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8000/health/ready
```

### Option B — Pull Prebuilt GHCR Image

```bash
docker pull ghcr.io/beydah/binance-trading-bot:latest
docker run -d --name binance-trading-bot \
  --env-file .env \
  -p 8000:8000 \
  -v bot_data:/app/.data \
  -v bot_logs:/app/logs \
  ghcr.io/beydah/binance-trading-bot:latest
```

---

## 5. Dokploy Zero-Downtime Deployment

1. **Create a Compose Service**: In Dokploy, create a **Compose** service connected to `Binance-Trading-Bot` on branch `main` with **Compose Path** set to `docker-compose.yml` (or override the service image to `ghcr.io/beydah/binance-trading-bot:latest`).
2. **Populate Environment Tab**: Copy your `.env` keys (`BINANCE_*`, `EXCHANGE_*`, `API_SECRET_KEY`, `DATABASE_URL`, `MAX_DAILY_DRAWDOWN_PCT`, `DEFAULT_TRAILING_DELTA_BIPS`, `ENABLE_WEBSOCKET`, etc.) into Dokploy's **Environment** tab so `.env` is materialized beside `docker-compose.yml`.
3. **Configure Domain & TLS (Traefik)**: Route your custom domain (e.g., `bot.yourdomain.com`) to container port **`8000`** with **HTTPS (Let's Encrypt)** enabled.
4. **Zero-Downtime Readiness Checks**: `docker-compose.yml` polls `http://localhost:8000/health/ready` every `30s` (`timeout: 5s`, `retries: 3`, `start_period: 15s`). Dokploy keeps the previous healthy container serving until the replacement passes `/health/ready`.
5. **Binance IP Whitelisting**: If your exchange API key restricts trusted IPs, whitelist your Dokploy VPS outbound IPv4 address.

### Volume Backup & Restore (`bot_data`)

```bash
# Backup SQLite WAL DB, coinlist, and CSVs from bot_data
docker run --rm \
  -v <compose_project>_bot_data:/data:ro \
  -v "$(pwd)":/backup \
  alpine tar czf /backup/bot_data_backup.tar.gz -C /data .

# Restore bot_data
docker run --rm \
  -v <compose_project>_bot_data:/data \
  -v "$(pwd)":/backup \
  alpine sh -c "rm -rf /data/* && tar xzf /backup/bot_data_backup.tar.gz -C /data"
```

> **Tip:** When `DATABASE_URL` points to an external PostgreSQL instance, manage database backups via `pg_dump` or your managed database snapshots alongside `bot_data` backups.

---

## 6. GitHub Actions CI/CD Pipeline

[`.github/workflows/ci.yml`](/.github/workflows/ci.yml) runs three coordinated jobs on pushes to `main`, `v*` tags, and pull requests targeting `main`:

1. **`test` (Test & Smoke Check)**: Installs Python 3.12 + `requirements.txt`, executes `pytest -v tests`, and runs a `TestClient` smoke verification confirming `/health/live`, `/health/ready`, and `mcp_mounted=True`.
2. **`web-build` (Build Next.js Web Dashboard)**: Sets up Node.js 22 in `web/`, installs dependencies with `npm ci`, and runs `npm run build`.
3. **`docker-ghcr` (Build & Push GHCR Image)**: Runs after `test` and `web-build` succeed; builds the multi-tag container image (`latest` on `main`, branch/PR/semver/SHA tags), pushes to `ghcr.io/beydah/binance-trading-bot` on non-PR events, and triggers `DOKPLOY_WEBHOOK_URL` (if configured as a repository secret) on pushes to `main`.

---

## 7. Troubleshooting

- **HTTP `401 Unauthorized` on `/api/v1` or `/mcp`**: Include `-H "X-API-Key: $API_SECRET_KEY"` matching `.env`.
- **`/health/ready` returns `503`**: Verify `/app/.data` is writable by `botuser` and `DATA_DIR` permissions are intact.
- **Automated buys blocked**: Check `GET /api/v1/risk/status` to see if `MAX_DAILY_DRAWDOWN_PCT` tripped the circuit breaker; reset via `POST /api/v1/risk/reset` after review.
- **Web dashboard shows `Demo Telemetry` badge**: Ensure the FastAPI backend is running on `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`) and reachable from the browser.
