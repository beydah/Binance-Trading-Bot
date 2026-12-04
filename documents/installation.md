# Installation Guide

This guide covers local Python installation, environment configuration (including database, WebSocket, OCO trailing-delta BIPS, and circuit breaker variables), prebuilt GHCR container usage, and Docker Compose setup for the **Binance Trading Bot**.

For production server deployments on Dokploy, see the [Dokploy Deployment Guide](dokploy-deployment.md).

---

## Prerequisites

- **Python 3.10+** (Python 3.12 recommended; used by the official [Dockerfile](../Dockerfile) and CI workflow).
- **Binance Account (Optional for keyless testing)**: API key and secret with **Spot & Margin Trading** permissions enabled and **Withdrawals disabled**.
- **Telegram Bot (Optional, for ChatOps mode)**:
  - Bot token from [@BotFather](https://t.me/BotFather).
  - Your numeric Telegram user ID from `@userinfobot`.
- **Google Gemini API Key (Optional, for AI analysis)**: API key with access to `gemini-3.8-flash`.
- **PostgreSQL (Optional)**: By default the SQLAlchemy 2.0 ledger uses local **SQLite in WAL mode** (`.data/trading_bot.db`). Set `DATABASE_URL` only if you prefer PostgreSQL.
- **Docker & Docker Compose (Optional)**: Required only for containerized, GHCR, or Dokploy deployments.

> **Try without API keys:** You can run `pytest -v tests`, vectorized `run_backtest`, FastAPI `/docs` + `/mcp`, and the SQLite WAL PnL ledger immediately after `git clone` without configuring any secrets — see the [60-Second Keyless Showcase Tour](../readme.md#60-second-keyless-showcase-tour).

---

## Local Python Installation

### 1. Clone the Repository

```bash
git clone https://github.com/beydah/Binance-Trading-Bot.git
cd Binance-Trading-Bot
```

### 2. Create a Virtual Environment

**Linux / macOS:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

Because the Golden-Five technical indicator engine runs on pure Pandas and NumPy, no C compiler or TA-Lib system headers are required.

### 4. Configure Environment Variables

Copy the template file and edit it with your credentials and risk limits:

```bash
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
```

Review [`.env.example`](../.env.example) and populate `.env`:

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `BINANCE_KEY` | Yes (live/auth market ops) | `""` | Binance Spot API key |
| `BINANCE_SECRET` | Yes (live/auth market ops) | `""` | Binance Spot API secret |
| `BINANCE_TESTNET` | No | `false` | Set `true` to route Binance client requests to Binance Spot Testnet |
| `TELEGRAM_TOKEN` | When `ENABLE_TELEGRAM_BOT=true` | `""` | Telegram Bot API token from `@BotFather` |
| `TELEGRAM_USER_ID` | When `ENABLE_TELEGRAM_BOT=true` | `""` | Authorized Telegram numeric user ID |
| `GEMINI_API_KEY` | When using Gemini analysis | `""` | Google GenAI API key |
| `GEMINI_MODEL` | No | `gemini-3.8-flash` | Gemini model identifier for structured JSON analysis |
| `API_HOST` | No | `0.0.0.0` | Bind host for FastAPI and `/mcp` |
| `API_PORT` | No | `8000` | HTTP listen port for FastAPI and `/mcp` |
| `API_SECRET_KEY` | Recommended | `""` | Shared secret verified via `X-API-Key` header on `/api/v1/*` and `/mcp` |
| `ENABLE_TELEGRAM_BOT` | No | `false` | Enables Telegram polling inside unified startup |
| `ENABLE_SCHEDULER` | No | `true` | Enables hourly watchlist and daily wallet scheduled jobs |
| `DATABASE_URL` | No | `""` | SQLAlchemy DSN; blank defaults to SQLite WAL (`sqlite:///.data/trading_bot.db`). Supports `postgresql://...` / `postgres://...` |
| `ENABLE_WEBSOCKET` | No | `false` | Enables automatic Binance WebSocket stream startup |
| `WS_STALE_TIMEOUT_SECONDS` | No | `90` | Idle watchdog threshold (seconds) before reconnecting WebSocket streams |
| `MAX_DAILY_DRAWDOWN_PCT` | No | `3.0` | Daily equity drawdown % threshold that trips the trading circuit breaker |
| `MAX_SINGLE_POSITION_PCT` | No | `25.0` | Maximum portfolio allocation % allowed for a single open position |
| `MAX_OPEN_POSITIONS` | No | `5` | Maximum concurrent open positions allowed by the risk guard |
| `DEFAULT_TRAILING_DELTA_BIPS` | No | `200` | Default Binance OCO trailing delta in basis points (`200` bips = `2.00%`) |
| `DEFAULT_TAKE_PROFIT_PCT` | No | `4.0` | Default OCO take-profit percentage above entry/spot price |
| `DATA_DIR` | No | `.data` | Directory for persisted CSVs, `coinlist.txt`, and default SQLite WAL DB |
| `LOG_LEVEL` | No | `INFO` | Python logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

> **Security:** Never commit `.env` to Git. Keep `BINANCE_SECRET`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, `DATABASE_URL`, and `API_SECRET_KEY` private. See [Security Policy](../SECURITY.md).

---

## Running Locally

Launch the unified runtime (Telegram Bot + FastAPI `/api/v1` + MCP HTTP `/mcp`):

```bash
python -m src.main --mode all
```

Or run an individual subsystem:

```bash
# Telegram bot & scheduler only
python -m src.main --mode bot

# FastAPI REST control plane + Streamable HTTP MCP endpoint only
python -m src.main --mode api

# Official MCP server over stdio (for local Claude Desktop / Cursor)
python -m src.main --mode mcp
```

### Verify Health Probes

When running in `all` or `api` mode, verify liveness and readiness:

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
```

---

## Docker Compose & Prebuilt GHCR Image

### Option A — Build Locally with Docker Compose

Build and start the hardened non-root container (`botuser`) using [`docker-compose.yml`](../docker-compose.yml):

```bash
docker compose up -d --build
```

Check container status and logs:

```bash
docker compose ps
docker compose logs -f bot
```

Verify the readiness endpoint:

```bash
curl -fsS http://localhost:8000/health/ready
```

Persistent market/wallet CSVs, SQLite WAL database (`trading_bot.db`), and logs are stored in the `bot_data` (`/app/.data`) and `bot_logs` (`/app/logs`) named volumes.

### Option B — Run the Prebuilt GHCR Image

Pull the CI-verified multi-tag container image from GitHub Container Registry:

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

## Running Tests

Run the full offline test suite locally using `pytest`:

```bash
python -m pytest -v tests
```

To run only static contract tests (documentation links, REST/MCP parity, Docker/Compose contracts):

```bash
python -m pytest -q -m static
```

---

## Next Steps

- Learn Telegram commands, OCO BIPS, Circuit Breaker, WebSocket modes, and PnL Ledger internals in the [Usage Guide](usage.md).
- Connect REST clients or Claude Desktop / Cursor in the [API & MCP Reference](api-and-mcp.md).
- Deploy to production with zero downtime in the [Dokploy Deployment Guide](dokploy-deployment.md).
- Review the [User Agreement](agreement.md) before trading live capital.
