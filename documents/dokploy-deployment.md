# Dokploy Deployment Guide

This guide walks through deploying **Binance Trading Bot** on **Dokploy** using Docker Compose or the CI-published **GHCR** image with zero-downtime healthchecks, SQLite WAL or external PostgreSQL persistence, non-root container execution, and automated webhook rollouts.

---

## Architecture on Dokploy

The included [`Dockerfile`](../Dockerfile) and [`docker-compose.yml`](../docker-compose.yml) are tailored for Dokploy:

- **Base Image**: `python:3.12-slim` with `curl` and `ca-certificates` for reliable HTTP readiness checks.
- **Prebuilt GHCR Image**: `ghcr.io/beydah/binance-trading-bot:latest` (built and pushed on `main` and `v*` tags by [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) after `pytest -v tests` and the FastAPI/MCP smoke check pass).
- **Non-Root Security**: Runs as dedicated system user `botuser`.
- **Entrypoint**: `python -m src.main --mode all` (runs FastAPI `/api/v1`, MCP `/mcp`, Telegram bot, and scheduler in one container).
- **Port**: Exposes container port `8000`.
- **Healthcheck**: Polls `http://localhost:8000/health/ready` every `30s` (`timeout: 5s`, `retries: 3`, `start_period: 15s`).
- **Database (`DATABASE_URL`)**:
  - Defaults to **SQLite in WAL mode** at `/app/.data/trading_bot.db` (persisted on `bot_data`).
  - Supports managed **PostgreSQL** (`postgresql://...` or `postgres://...`) configured via `DATABASE_URL` in Dokploy's Environment tab.
- **Persistent Volumes**:
  - `bot_data` -> `/app/.data` (SQLite WAL `trading_bot.db`, `coinlist.txt`, `trades.csv`, `wallet.csv`, cached candles)
  - `bot_logs` -> `/app/logs` (`bot.log`)

---

## Step-by-Step Dokploy Setup

### 1. Create a Compose Service in Dokploy

1. Open your Dokploy dashboard and select or create a **Project**.
2. Click **Create Service** -> **Compose**.
3. Connect your Git provider (GitHub/GitLab) and select the `Binance-Trading-Bot` repository and branch (e.g., `main`).
4. Set **Compose Path** to `docker-compose.yml`.

> **Tip (Prebuilt GHCR Image):** Instead of building on the VPS, you can reference `image: ghcr.io/beydah/binance-trading-bot:latest` in a Dokploy Compose override or pull it directly via `docker pull ghcr.io/beydah/binance-trading-bot:latest`.

### 2. Configure Environment Variables

In the service's **Environment** tab, provide your production secrets and risk/database/stream configuration (Dokploy writes these to `.env` alongside `docker-compose.yml`):

```ini
BINANCE_KEY=your_binance_api_key
BINANCE_SECRET=your_binance_secret
BINANCE_TESTNET=false
TELEGRAM_TOKEN=your_telegram_bot_token
TELEGRAM_USER_ID=your_telegram_user_id
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.8-flash
API_HOST=0.0.0.0
API_PORT=8000
API_SECRET_KEY=replace_with_strong_random_secret
ENABLE_TELEGRAM_BOT=true
ENABLE_SCHEDULER=true

# Database (leave blank for SQLite WAL in /app/.data/trading_bot.db, or set PostgreSQL DSN)
DATABASE_URL=

# WebSocket Streams
ENABLE_WEBSOCKET=true
WS_STALE_TIMEOUT_SECONDS=90

# Risk Guardrails & OCO Trailing-Delta (BIPS)
MAX_DAILY_DRAWDOWN_PCT=3.0
MAX_SINGLE_POSITION_PCT=25.0
MAX_OPEN_POSITIONS=5
DEFAULT_TRAILING_DELTA_BIPS=200
DEFAULT_TAKE_PROFIT_PCT=4.0

DATA_DIR=.data
LOG_LEVEL=INFO
```

> **Important:** `docker-compose.yml` references `env_file: [.env]` and explicitly passes `DATABASE_URL=${DATABASE_URL:-}`. Ensure the Environment tab in Dokploy is populated before clicking **Deploy**.

### 3. Configure Domain & TLS (Traefik)

If you want remote access to `/api/v1`, `/mcp`, and `/health/ready`:

1. Open the **Domains** tab for the `bot` service in Dokploy.
2. Add your domain (for example, `bot.yourdomain.com`).
3. Set **Container Port** to **`8000`** and enable **HTTPS (Let's Encrypt)**.
4. If the bot is used strictly via Telegram and local/internal network only, remove or restrict public domain routing and keep `ports` bound safely behind your firewall.

### 4. Zero-Downtime Rolling Deployments & CI Webhook

Because [`docker-compose.yml`](../docker-compose.yml) defines an explicit `healthcheck` on `http://localhost:8000/health/ready`:

- New containers must return HTTP `200 OK` from `/health/ready` within `start_period: 15s` + `retries: 3` before being marked healthy.
- Previous healthy containers continue serving until the replacement passes readiness.

To trigger automatic Dokploy deployments whenever CI passes on `main`:

1. Copy the **Deploy Webhook URL** from your Dokploy service settings.
2. Add it as a GitHub Actions repository secret named `DOKPLOY_WEBHOOK_URL`.
3. Every push to `main` runs `pytest -v tests`, verifies `/health/live` + `/health/ready` + MCP mounting, publishes `ghcr.io/beydah/binance-trading-bot:latest`, and POSTs to `DOKPLOY_WEBHOOK_URL`.

Verify post-deploy health:

```bash
curl -fsS https://bot.yourdomain.com/health/live
curl -fsS https://bot.yourdomain.com/health/ready
```

---

## Volume Management & Backups

Data in `/app/.data` (including SQLite WAL files `trading_bot.db`, `trading_bot.db-wal`, `trading_bot.db-shm`) and `/app/logs` survives container rebuilds via Docker named volumes (`bot_data` and `bot_logs`).

### Inspect Volumes

```bash
docker volume ls | grep -E "bot_data|bot_logs"
```

### Backup `bot_data` to a Local Tarball

Run on the Dokploy host (replace `<compose_project>` with your Dokploy service prefix):

```bash
docker run --rm \
  -v <compose_project>_bot_data:/data:ro \
  -v "$(pwd)":/backup \
  alpine tar czf /backup/bot_data_backup.tar.gz -C /data .
```

### Restore `bot_data`

```bash
docker run --rm \
  -v <compose_project>_bot_data:/data \
  -v "$(pwd)":/backup \
  alpine sh -c "rm -rf /data/* && tar xzf /backup/bot_data_backup.tar.gz -C /data"
```

> **Note:** If you use an external PostgreSQL `DATABASE_URL`, manage database backups through your PostgreSQL provider or `pg_dump` alongside `bot_data` backups for CSVs/coinlist.

---

## Binance IP Whitelisting Tip

If your Binance API key enforces **Restrict access to trusted IPs only**, whitelist the static outbound IPv4 address of your Dokploy VPS in the Binance API Management console.

---

## Troubleshooting Dokploy Deploys

- **Container restarts or fails healthcheck**:
  - Check Dokploy container logs for missing environment variables, invalid `DATABASE_URL` DSNs, or permission errors on `/app/.data` or `/app/logs`.
  - Run `curl -fsS http://localhost:8000/health/ready` inside the container shell to inspect the readiness response.
- **502 Bad Gateway on custom domain**:
  - Confirm the Dokploy domain rule targets container port `8000` and service name `bot`.
- **`.env` not found error during Compose build**:
  - Confirm environment variables are saved in Dokploy's **Environment** tab so `.env` is materialized before `docker compose up`.
