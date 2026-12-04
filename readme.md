<div align="center">

<img src="https://raw.githubusercontent.com/beydah/asset/main/banner/binance-trading-bot-upper.png" alt="Binance Trading Bot Banner" width="100%">

# Binance Trading Bot

**An AI-augmented, pure Pandas/NumPy algorithmic Binance Spot trading engine with real-time WebSocket streams, SQLAlchemy PnL ledger, OCO + trailing-delta protection, daily drawdown circuit breaker, FastAPI control plane, official 13-tool MCP server, Telegram ChatOps, and GHCR/Dokploy-ready deployment.**

[![CI & GHCR](https://github.com/beydah/Binance-Trading-Bot/actions/workflows/ci.yml/badge.svg)](https://github.com/beydah/Binance-Trading-Bot/actions/workflows/ci.yml)
[![GHCR](https://img.shields.io/badge/GHCR-ghcr.io%2Fbeydah%2Fbinance--trading--bot-2496ED?logo=docker&logoColor=white)](https://github.com/beydah/Binance-Trading-Bot/pkgs/container/binance-trading-bot)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](license)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-%2Fapi%2Fv1-009688?logo=fastapi&logoColor=white)](documents/api-and-mcp.md)
[![MCP Server](https://img.shields.io/badge/MCP-13%20Tools%20(stdio%20%26%20HTTP)-6E56CF)](documents/api-and-mcp.md)
[![Gemini 3.8 Flash](https://img.shields.io/badge/Gemini-3.8%20Flash-4285F4?logo=google&logoColor=white)](#gemini-38-flash-structured-output)
[![Dokploy Ready](https://img.shields.io/badge/Dokploy-Ready-0EA5E9?logo=docker&logoColor=white)](documents/dokploy-deployment.md)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[60-Second Keyless Tour](#60-second-keyless-showcase-tour) · [Quick Start](#quick-start) · [Architecture](#architecture) · [API & MCP](documents/api-and-mcp.md) · [Dokploy Deployment](documents/dokploy-deployment.md) · [Usage Guide](documents/usage.md) · [Security](SECURITY.md)

</div>

---

## Table of Contents

- [About](#about)
- [60-Second Keyless Showcase Tour](#60-second-keyless-showcase-tour)
- [Key Features](#key-features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
  - [Local Python](#1-local-python)
  - [Docker Compose & Prebuilt GHCR Image](#2-docker-compose--prebuilt-ghcr-image)
  - [Dokploy Deployment](#3-dokploy-zero-downtime-deployment)
  - [MCP Client Configuration](#4-mcp-client-configuration-claude-desktop--cursor)
- [Gemini 3.8 Flash Structured Output](#gemini-38-flash-structured-output)
- [REST API & MCP Reference](#rest-api--mcp-reference)
- [Project Structure](#project-structure)
- [Documentation](#documentation)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)
- [Financial Risk Disclaimer](#financial-risk-disclaimer)

---

## About

Algorithmic crypto systems frequently suffer from fragile native C-extension builds (such as TA-Lib) that break container deployments, opaque black-box signals without risk guardrails, flat-file trade logs with no realized PnL audit trail, and no standardized interface for AI assistants.

**Binance Trading Bot** solves these in one modular Python codebase. It pairs a deterministic **Golden-Five** technical indicator engine and vectorized DCA backtester built on pure Pandas and NumPy with **Gemini 3.8 Flash** structured JSON risk analysis, **Binance WebSocket** live kline/user-data streams, a **SQLAlchemy 2.0** PnL ledger (`SQLite WAL` or `PostgreSQL`), **Spot OCO + Trailing Delta (BIPS)** order protection, a **Daily Max Drawdown Circuit Breaker**, a 21-route **FastAPI** `/api/v1` control plane, a 13-tool **Model Context Protocol (MCP)** server, **Telegram** ChatOps, and **GitHub Actions CI + GHCR** images ready for **Dokploy**.

---

## 60-Second Keyless Showcase Tour

Try the entire engine right after `git clone` **without Binance, Telegram, or Gemini API keys**:

```bash
git clone https://github.com/beydah/Binance-Trading-Bot.git
cd Binance-Trading-Bot
python -m venv .venv
# Linux/macOS: source .venv/bin/activate | Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**1. Run the offline test suite (unit, API, MCP, WebSocket, ledger, and static contracts):**

```bash
pytest -v tests
```

**2. Run a vectorized Golden-Five DCA backtest in one command (ROI, Win Rate, Max Drawdown, Sharpe):**

```bash
python -B -c "import numpy as np, pandas as pd; from src.trading.strategy import run_backtest; rng = np.random.default_rng(42); df = pd.DataFrame({'Close Price': 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, 400)))}); print(run_backtest('BTC', period='4h', initial_capital=1000.0, monthly_addition=100.0, candles_df=df))"
```

**3. Boot the FastAPI control plane (`/docs` Swagger UI, `/health/ready`, and `/mcp` Streamable HTTP):**

```bash
python -m src.main --mode api
# Open http://localhost:8000/docs in your browser or check readiness:
# curl -fsS http://localhost:8000/health/ready
```

**4. Test the SQLAlchemy 2.0 SQLite WAL PnL ledger in an isolated temporary database:**

```bash
python -B -c "import tempfile; from src.data.ledger import record_order_execution, get_pnl_summary; db=f'sqlite:///{tempfile.mkdtemp()}/demo.db'; record_order_execution('BTCUSDT','BUY',0.1,60000,db_url=db); record_order_execution('BTCUSDT','SELL',0.1,62400,fee_usdt=6.0,db_url=db); print(get_pnl_summary(days=30, db_url=db))"
```

---

## Key Features

- **Pure Pandas / NumPy Golden-Five Engine & Vectorized Backtester** — Zero C-compiler dependencies. Evaluates `EMA`, `SMA`, `Golden Cross`, `RSI`, and `StochRSI` across multi-timeframe candles (`15m`, `30m`, `1h`, `2h`, `4h`) and includes a vectorized DCA backtest engine computing ROI, win rate, max drawdown, and annualized Sharpe ratio.
- **Real-Time WebSocket Streams** — `RealtimeStreamManager` (`src/services/websocket_service.py`) maintains low-latency kline price caches in keyless `public` mode and listens to `executionReport` / `outboundAccountPosition` events in `authenticated` mode with configurable stale-timeout watchdog reconnection (`WS_STALE_TIMEOUT_SECONDS`).
- **SQLAlchemy 2.0 SQLite WAL / PostgreSQL PnL Ledger** — Dual-backed persistence (`src/data/database.py`, `src/data/ledger.py`) defaults to SQLite with WAL mode (`PRAGMA journal_mode=WAL`) at `.data/trading_bot.db` and switches seamlessly to PostgreSQL via `DATABASE_URL`, tracking `orders`, `positions`, `realized_pnl`, and `daily_equity`.
- **Binance Spot OCO + Trailing Delta (BIPS) & Order Alignment** — Enforces exchange `LOT_SIZE`, `PRICE_FILTER` tick-size rounding, and `NOTIONAL` limits while supporting `STOP_LOSS_LIMIT` trailing protection and OCO take-profit + trailing-delta stop-loss orders (`DEFAULT_TRAILING_DELTA_BIPS`, `DEFAULT_TAKE_PROFIT_PCT`).
- **Daily Max Drawdown Circuit Breaker** — Pre-trade risk guardrails (`MAX_DAILY_DRAWDOWN_PCT`, `MAX_SINGLE_POSITION_PCT`, `MAX_OPEN_POSITIONS`) pause automated buying if daily equity drawdown breaches the configured limit, with status inspection and explicit operator reset via REST or MCP.
- **Gemini 3.8 Flash Structured JSON Analysis** — Transforms quantitative indicator snapshots into schema-validated JSON containing directional bias, confidence score, market regime, risk warnings, and optional gated execution.
- **FastAPI `/api/v1` Control Plane & Official 13-Tool MCP Server** — 21 REST routes secured via `X-API-Key` header authentication, `/health/live` & `/health/ready` probes, and 13 MCP tools exposed over both local `stdio` and remote Streamable HTTP (`/mcp`).
- **Telegram ChatOps & GitHub Actions CI + GHCR / Dokploy** — Authorized `TELEGRAM_USER_ID` command handler with hourly/daily scheduler, automated `pytest` + smoke-check CI publishing multi-tag images to `ghcr.io/beydah/binance-trading-bot`, and zero-downtime Dokploy Compose deployment.

---

## Architecture

```mermaid
flowchart LR
    subgraph Clients["External Clients & Agents"]
        TG["Telegram User<br/>(TELEGRAM_USER_ID)"]
        HTTP["REST Client<br/>(X-API-Key)"]
        MCPClient["Claude Desktop / Cursor<br/>(MCP Client)"]
    end

    subgraph Control["Control & Transport Layer"]
        Bot["Telegram Bot & Scheduler<br/>(src/bot/)"]
        API["FastAPI Control Plane<br/>(/api/v1, /health/live, /health/ready)"]
        MCP["Official 13-Tool MCP Server<br/>(/mcp Streamable HTTP & stdio)"]
    end

    subgraph Engine["Strategy, Risk & Intelligence Layer"]
        GF["Golden-Five & Backtest Engine<br/>(Pure Pandas / NumPy)"]
        AI["Gemini 3.8 Flash<br/>(Structured JSON Analysis)"]
        Risk["Risk Guard & Circuit Breaker<br/>(MAX_DAILY_DRAWDOWN_PCT)"]
        Strat["Trading Strategy, SL & OCO<br/>(Trailing Delta BIPS)"]
    end

    subgraph Infra["Exchange, Streams & Persistence"]
        Binance["Binance Spot REST API<br/>(src/services/)"]
        WS["Binance WebSocket Streams<br/>(Kline & User Data Watchdog)"]
        Ledger["SQLAlchemy 2.0 PnL Ledger<br/>(SQLite WAL / PostgreSQL)"]
        Storage["CSV & Watchlist Store<br/>(.data/ & logs/)"]
    end

    TG --> Bot
    HTTP --> API
    MCPClient --> MCP

    Bot --> Strat
    API --> Strat
    API --> AI
    API --> Risk
    API --> WS
    API --> Ledger
    MCP --> Strat
    MCP --> AI
    MCP --> Risk
    MCP --> WS
    MCP --> Ledger

    Strat --> GF
    Strat --> Risk
    GF --> AI
    Strat --> Binance
    WS --> Binance
    WS --> Ledger
    Strat --> Ledger
    Strat --> Storage
    Risk --> Ledger
```

---

## Quick Start

### 1. Local Python

```bash
# 1. Clone the repository
git clone https://github.com/beydah/Binance-Trading-Bot.git
cd Binance-Trading-Bot

# 2. Create and activate a virtual environment
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# 4. Configure environment variables
cp .env.example .env
# Edit .env with your Binance, Telegram, Gemini, Database, Risk, and API keys

# 5. Start the unified runtime (Telegram Bot + FastAPI + MCP)
python -m src.main --mode all
```

Supported runtime modes via `python -m src.main --mode <mode>`:

| Mode | Services Started | Typical Use Case |
| :--- | :--- | :--- |
| `all` | FastAPI (`/api/v1` + `/mcp`), Telegram Bot, Scheduler | Production / Docker / Dokploy default |
| `bot` | Telegram Bot & hourly/daily scheduler | ChatOps-only headless bot |
| `api` | FastAPI REST server + `/mcp` HTTP endpoint | API-first & remote MCP deployments |
| `mcp` | MCP server over `stdio` | Local Claude Desktop / Cursor integration |

See the full [Installation Guide](documents/installation.md) for environment variable definitions (including `DATABASE_URL`, WebSocket, OCO trailing-delta BIPS, and circuit breaker settings).

### 2. Docker Compose & Prebuilt GHCR Image

Build locally with Docker Compose:

```bash
cp .env.example .env
# Populate BINANCE_KEY, BINANCE_SECRET, API_SECRET_KEY, and optional DATABASE_URL / GEMINI_API_KEY

docker compose up -d --build
curl -fsS http://localhost:8000/health/ready
```

Or pull the CI-published container image directly from **GitHub Container Registry (GHCR)**:

```bash
docker pull ghcr.io/beydah/binance-trading-bot:latest
docker run -d --name binance-trading-bot \
  --env-file .env \
  -p 8000:8000 \
  -v bot_data:/app/.data \
  -v bot_logs:/app/logs \
  ghcr.io/beydah/binance-trading-bot:latest
```

Persistent state (`.data/` including `trading_bot.db`) and logs (`logs/`) are mounted to the `bot_data` and `bot_logs` named Docker volumes.

### 3. Dokploy Zero-Downtime Deployment

1. Create a **Compose** service in Dokploy pointing to your repository and `docker-compose.yml` (or deploy using `ghcr.io/beydah/binance-trading-bot:latest`).
2. Add your environment variables in Dokploy's **Environment** tab (`.env`, optionally including an external PostgreSQL `DATABASE_URL`).
3. Configure your domain to route HTTPS traffic to container port **`8000`**.
4. Verify Dokploy healthchecks target **`/health/ready`** on port **`8000`** for zero-downtime rolling updates (and optionally wire `DOKPLOY_WEBHOOK_URL` in GitHub Actions secrets for auto-deploy on `main`).

Step-by-step instructions, TLS reverse-proxy settings, and volume backup commands are covered in the [Dokploy Deployment Guide](documents/dokploy-deployment.md).

### 4. MCP Client Configuration (Claude Desktop / Cursor)

**Option A — Local `stdio` transport:**

```json
{
  "mcpServers": {
    "binance-trading-bot": {
      "command": "python",
      "args": ["-m", "src.main", "--mode", "mcp"],
      "cwd": "/path/to/Binance-Trading-Bot",
      "env": {
        "BINANCE_KEY": "your_binance_api_key",
        "BINANCE_SECRET": "your_binance_secret",
        "GEMINI_API_KEY": "your_gemini_api_key"
      }
    }
  }
}
```

**Option B — Remote Streamable HTTP transport (Docker / Dokploy):**

```json
{
  "mcpServers": {
    "binance-trading-bot-remote": {
      "url": "https://bot.yourdomain.com/mcp",
      "headers": {
        "X-API-Key": "your_api_secret_key"
      }
    }
  }
}
```

---

## Gemini 3.8 Flash Structured Output

When AI analysis is enabled, the Golden-Five indicator snapshot is passed to **Gemini 3.8 Flash** (`gemini-3.8-flash`) with a strict JSON response schema so REST callers (`POST /api/v1/ai/signal`) and MCP clients (`interpret_signal_with_gemini`) receive deterministic fields:

```json
{
  "analysis": {
    "symbol": "BTCUSDT",
    "interval": "4h",
    "signal": "BUY",
    "signal_score": 4
  },
  "ai_signal": {
    "symbol": "BTCUSDT",
    "interval": "4h",
    "action": "BUY",
    "confidence": 0.82,
    "risk_level": "MEDIUM",
    "suggested_position_pct": 15.0,
    "stop_loss_price": 63700.0,
    "take_profit_price": 67600.0,
    "rationale": "4/5 Golden-Five bullish alignment with short-term RSI/StochRSI exhaustion inside a positive SMA regime.",
    "key_factors": ["4/5 bullish score", "Oversold RSI pullback"],
    "risk_warnings": ["Confirm 15m momentum before entry", "Enforce 200-bip trailing delta protection"]
  },
  "execution": {
    "executed": false,
    "reason": "Dry-run mode (execute=False)"
  }
}
```

> **Note:** Gemini provides structured analytical context and risk commentary; live order execution remains gated by `execute=True`, deterministic exchange filters (`LOT_SIZE`, `PRICE_FILTER`), and the daily drawdown circuit breaker.

---

## REST API & MCP Reference

When `API_SECRET_KEY` is configured in `.env`, protected `/api/v1/*` routes and remote `/mcp` requests require the `X-API-Key` header. Health probes (`/health/live`, `/health/ready`) remain unauthenticated for orchestrator checks. Full schemas and `curl` examples live in [API & MCP Reference](documents/api-and-mcp.md).

### Health & MCP Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | None | Liveness probe confirming the ASGI event loop is responsive |
| `GET` | `/health/ready` | None | Readiness probe verifying `DATA_DIR` writability and MCP mount state |
| `POST` | `/mcp` | `X-API-Key` (when set) | Official MCP Streamable HTTP endpoint |

### REST Control Plane (`/api/v1`)

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/status` | Open | Bot runtime status, credential readiness, and MCP mount flag |
| `POST` | `/api/v1/bot/start` | `X-API-Key` | Start the background automated trading loop |
| `POST` | `/api/v1/bot/stop` | `X-API-Key` | Gracefully stop the background automated trading loop |
| `GET` | `/api/v1/market/{symbol}/analysis` | Open | Compute Golden-Five technical indicators for `{symbol}` |
| `POST` | `/api/v1/ai/signal` | `X-API-Key` | Run Gemini 3.8 Flash structured risk signal (with optional `execute`) |
| `POST` | `/api/v1/backtest` | Open | Run vectorized Golden-Five DCA strategy backtest |
| `GET` | `/api/v1/wallet` | Open | Sync Binance Spot balances and USDT valuations |
| `GET` | `/api/v1/coinlist` | `X-API-Key` | List tracked watchlist symbols in `coinlist.txt` |
| `PUT` | `/api/v1/coinlist` | `X-API-Key` | Replace tracked watchlist symbols in `coinlist.txt` |
| `POST` | `/api/v1/orders/market` | `X-API-Key` | Place an exchange-aligned Spot `BUY` or `SELL` market order |
| `POST` | `/api/v1/orders/stop-loss` | `X-API-Key` | Place a trailing `STOP_LOSS_LIMIT` sell order |
| `DELETE` | `/api/v1/orders/stop-loss/{symbol}` | `X-API-Key` | Cancel an active `STOP_LOSS_LIMIT` order for `{symbol}` |
| `POST` | `/api/v1/orders/oco` | `X-API-Key` | Place a Spot OCO order with take-profit and trailing delta (BIPS) |
| `DELETE` | `/api/v1/orders/oco/{symbol}` | `X-API-Key` | Cancel an active Spot OCO order list for `{symbol}` |
| `GET` | `/api/v1/ledger/pnl` | `X-API-Key` | Query realized PnL summary, win rate, fees, and open positions |
| `GET` | `/api/v1/ledger/orders` | `X-API-Key` | Query recent order execution records from the SQLAlchemy ledger |
| `GET` | `/api/v1/risk/status` | `X-API-Key` | Inspect daily drawdown, open position limits, and circuit breaker state |
| `POST` | `/api/v1/risk/reset` | `X-API-Key` | Reset a tripped daily drawdown circuit breaker |
| `GET` | `/api/v1/streams/status` | `X-API-Key` | Inspect WebSocket stream state (`stopped`/`public`/`authenticated`) |
| `POST` | `/api/v1/streams/start` | `X-API-Key` | Start Binance kline and optional user-data WebSocket streams |
| `POST` | `/api/v1/streams/stop` | `X-API-Key` | Stop active WebSocket streams cleanly |

### 13 MCP Tools

| MCP Tool | Category | Description |
| :--- | :--- | :--- |
| `get_bot_status` | Operations | Inspect trading loop state, scheduler, and integration readiness |
| `analyze_market` | Quantitative | Compute Golden-Five scores (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) |
| `interpret_signal_with_gemini` | AI (Gemini 3.8 Flash) | Generate structured JSON risk commentary and optionally execute spot orders |
| `run_strategy_backtest` | Backtesting | Run vectorized DCA strategy simulation (ROI, win rate, drawdown, Sharpe) |
| `get_wallet_balances` | Portfolio | Retrieve Spot balances and total USDT valuation |
| `manage_coinlist` | Watchlist | List, add, or remove symbols in `coinlist.txt` |
| `place_spot_order` | Execution | Place an exchange-aligned Spot `BUY` or `SELL` market order |
| `manage_stop_loss` | Protection | Place or cancel a `STOP_LOSS_LIMIT` sell order |
| `place_oco_order` | Protection | Place a Spot OCO order with take-profit and trailing delta (BIPS) |
| `get_pnl_ledger` | Ledger | Query realized PnL, win rate, recent orders, and open positions |
| `get_risk_status` | Risk Guard | Inspect daily equity drawdown and circuit breaker status |
| `reset_circuit_breaker` | Risk Guard | Acknowledge and reset a tripped daily drawdown circuit breaker |
| `manage_websocket_streams` | Streams | Start, stop, or inspect real-time kline and user-data WebSocket streams |

---

## Project Structure

```text
Binance-Trading-Bot/
├── .github/
│   ├── ISSUE_TEMPLATE/         # Bug report, feature request, and custom issue templates
│   └── workflows/
│       └── ci.yml              # GitHub Actions: pytest, FastAPI/MCP smoke check, GHCR & Dokploy webhook
├── documents/
│   ├── agreement.md            # User agreement & financial risk terms
│   ├── api-and-mcp.md          # REST API (/api/v1), OCO/Risk/Streams/Ledger, and 13-tool MCP guide
│   ├── dokploy-deployment.md   # Zero-downtime Dokploy Compose & GHCR deployment guide
│   ├── installation.md         # Local Python, env variables, and Docker Compose setup
│   └── usage.md                # Telegram ChatOps, Golden-Five, OCO BIPS, Circuit Breaker, & WebSockets
├── src/
│   ├── main.py                 # Unified CLI entrypoint (--mode all|bot|api|mcp)
│   ├── config.py               # Pydantic BaseSettings (.env, DATABASE_URL, risk, WS, OCO defaults)
│   ├── constants.py            # Strategy constants, indicator periods, thresholds, messages
│   ├── ai/
│   │   └── gemini_service.py   # Gemini 3.8 Flash structured JSON analysis client
│   ├── api/
│   │   ├── app.py              # FastAPI app factory, /health/live, /health/ready, /mcp mount
│   │   └── routes.py           # Versioned /api/v1 REST control plane endpoints
│   ├── bot/
│   │   ├── main.py             # Telegram polling & schedule runner
│   │   ├── handlers.py         # Command & state-machine message handlers
│   │   └── messenger.py        # Outbound Telegram notifications & reports
│   ├── core/
│   │   ├── calculations.py     # Binance LOT_SIZE quantity & PRICE_FILTER tick rounding
│   │   └── indicators.py       # Pure Pandas/NumPy Golden-Five indicator engine
│   ├── data/
│   │   ├── database.py         # SQLAlchemy 2.0 engine, SQLite WAL pragmas, PostgreSQL URL normalization
│   │   ├── ledger.py           # ORM models (orders, positions, realized_pnl, daily_equity) & queries
│   │   └── storage.py          # Thread-safe CSV persistence & automatic ledger mirroring
│   ├── mcp/
│   │   └── server.py           # Official 13-tool MCP server (stdio & /mcp Streamable HTTP)
│   ├── services/
│   │   ├── binance_service.py  # Binance Spot client, WS price cache lookup, & retries
│   │   ├── market_data_service.py # Candle fetching, wallet valuation, watchlist ranking
│   │   ├── trading_service.py  # Market orders, STOP_LOSS_LIMIT, and OCO trailing-delta orders
│   │   └── websocket_service.py # ThreadedWebsocketManager kline + user-data stream watchdog
│   ├── trading/
│   │   └── strategy.py         # Multi-timeframe signals, trailing SL, & vectorized backtester
│   ├── utils/
│   │   └── logger.py           # Console & logs/bot.log structured logger
│   └── .data/
│       └── coinlist.txt        # Default coinlist seed
├── tests/
│   ├── test_ai_gemini.py       # Gemini 3.8 Flash structured signal tests
│   ├── test_api.py             # FastAPI endpoints, auth, & MCP mount tests
│   ├── test_calculations.py    # Quantity, tick-size, and balance unit tests
│   ├── test_ci_workflow.py     # GitHub Actions CI & GHCR workflow contract tests
│   ├── test_docs_and_deploy.py # Static contract tests for docs, REST/MCP parity, Docker, & Compose
│   ├── test_indicators.py      # Golden-Five indicator tests
│   ├── test_ledger.py          # SQLAlchemy SQLite WAL ledger & realized PnL tests
│   ├── test_mcp.py             # Official MCP server tool & transport tests
│   ├── test_risk_and_oco.py    # OCO trailing-delta BIPS & daily drawdown circuit breaker tests
│   ├── test_services.py        # Mocked market data & order execution tests
│   ├── test_storage.py         # CSV & coinlist storage tests
│   └── test_websocket.py       # WebSocket stream manager, watchdog, & execution recording tests
├── .dockerignore               # Build context exclusions
├── .env.example                # Environment variable template
├── CONTRIBUTING.md             # Contribution workflow & code standards
├── Dockerfile                  # Non-root python:3.12-slim container with curl healthcheck
├── SECURITY.md                 # Vulnerability disclosure & key-hygiene policy
├── docker-compose.yml          # Dokploy-ready service, healthcheck, DATABASE_URL, & volumes
├── license                     # MIT License
├── pyproject.toml              # Project metadata & pytest configuration
├── readme.md                   # This file
└── requirements.txt            # Python runtime dependencies
```

---

## Documentation

| Document | Description |
| :--- | :--- |
| [Installation Guide](documents/installation.md) | Prerequisites, virtual environment setup, `.env` variables, GHCR pull, and tests |
| [Usage Guide](documents/usage.md) | Telegram commands, Golden-Five strategy, OCO BIPS, Circuit Breaker, WebSockets, & PnL Ledger |
| [API & MCP Reference](documents/api-and-mcp.md) | All 21 `/api/v1` endpoints, `X-API-Key` security, Gemini JSON schema, & 13 MCP tools |
| [Dokploy Deployment Guide](documents/dokploy-deployment.md) | Zero-downtime Dokploy Compose & GHCR deployment, PostgreSQL/SQLite WAL, & backups |
| [User Agreement](documents/agreement.md) | Terms of use, risk disclosure, and liability limitations |

---

## Roadmap

- [x] Pure Pandas/NumPy Golden-Five technical indicator engine
- [x] Vectorized historical backtesting metrics (ROI, win rate, max drawdown, Sharpe) via API & MCP
- [x] Exchange-safe `LOT_SIZE` quantity and `PRICE_FILTER` tick-size rounding
- [x] Binance Spot OCO + Trailing Delta (BIPS) order protection
- [x] Daily Max Drawdown Circuit Breaker & position concentration limits
- [x] Real-Time WebSocket streams (`public` kline cache & `authenticated` user-data watchdog)
- [x] SQLAlchemy 2.0 SQLite WAL / PostgreSQL PnL ledger (`orders`, `positions`, `realized_pnl`, `daily_equity`)
- [x] FastAPI `/api/v1` control plane with `X-API-Key` auth and `/health/live`, `/health/ready`
- [x] Official 13-tool MCP server (`stdio` and Streamable HTTP `/mcp`)
- [x] Gemini 3.8 Flash structured JSON signal & risk assessment
- [x] GitHub Actions CI + GHCR multi-tag container publishing & Dokploy webhook integration
- [x] Binance Testnet toggle (`BINANCE_TESTNET`) via environment configuration

---

## Contributing

Contributions are warmly welcomed! Please read the [Contributing Guide](CONTRIBUTING.md) before opening a Pull Request, and run the test suite (`pytest -v tests`) locally before pushing.

---

## Security

Never commit `.env`, Binance secrets, Telegram tokens, or API keys. Read our [Security Policy](SECURITY.md) for API key permission hardening (Spot-only, withdrawal disabled, IP allowlisting) and responsible vulnerability disclosure.

---

## License

Distributed under the **MIT License**. See [license](license) for full terms.

---

## Financial Risk Disclaimer

> **Warning:** This software is provided for **educational and research purposes only**. Cryptocurrency markets are highly volatile, and algorithmic trading carries substantial risk of financial loss. Past performance does not guarantee future results. Always test thoroughly before committing live funds. By running this software, you accept full responsibility for all trading outcomes and agree to the [User Agreement](documents/agreement.md).

<div align="center">
  <p>Built by <a href="https://github.com/beydah">Beydah Saglam</a></p>
</div>
