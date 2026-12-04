<div align="center">

<img src="https://raw.githubusercontent.com/beydah/asset/main/banner/binance-trading-bot-upper.png" alt="Binance Trading Bot Banner" width="100%">

# Binance Trading Bot

**An AI-augmented, pure Pandas/NumPy algorithmic Binance Spot trading engine with a FastAPI control plane, official MCP server, Telegram ChatOps, and Dokploy-ready zero-downtime deployment.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](license)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-%2Fapi%2Fv1-009688?logo=fastapi&logoColor=white)](documents/api-and-mcp.md)
[![MCP Server](https://img.shields.io/badge/MCP-stdio%20%26%20HTTP-6E56CF)](documents/api-and-mcp.md)
[![Gemini 3.8 Flash](https://img.shields.io/badge/Gemini-3.8%20Flash-4285F4?logo=google&logoColor=white)](#gemini-38-flash-structured-output)
[![Dokploy Ready](https://img.shields.io/badge/Dokploy-Ready-0EA5E9?logo=docker&logoColor=white)](documents/dokploy-deployment.md)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[Quick Start](#quick-start) · [Architecture](#architecture) · [API & MCP](documents/api-and-mcp.md) · [Dokploy Deployment](documents/dokploy-deployment.md) · [Usage Guide](documents/usage.md) · [Security](SECURITY.md)

</div>

---

## Table of Contents

- [About](#about)
- [Key Features](#key-features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
  - [Local Python](#1-local-python)
  - [Docker Compose](#2-docker-compose)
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

Algorithmic crypto tools frequently suffer from three bottlenecks: fragile native C-extension builds (such as TA-Lib) that break container deployments, opaque black-box signals without risk commentary, and no standardized interface for AI coding/trading assistants.

**Binance Trading Bot** solves all three in a single modular Python codebase. It pairs a deterministic **Golden-Five** technical indicator engine built on pure Pandas and NumPy with **Gemini 3.8 Flash** structured JSON risk analysis, exposes a versioned **FastAPI** control plane and **Model Context Protocol (MCP)** server alongside **Telegram** ChatOps, and ships hardened for **Dokploy** with non-root containers and readiness probes.

---

## Key Features

- **Pure Pandas / NumPy Golden-Five Engine** — Zero C-compiler build dependencies. Evaluates five core signals (`EMA`, `SMA`, `Golden Cross`, `RSI`, and `StochRSI`) across multi-timeframe candles (`15m`, `30m`, `1h`, `2h`, `4h`) with exchange-compliant `LOT_SIZE` quantity truncation, `PRICE_FILTER` tick-size rounding, and automated `STOP_LOSS_LIMIT` trailing protection.
- **Gemini 3.8 Flash Structured JSON Analysis** — Transforms raw indicator snapshots and market context into strict, schema-validated JSON containing directional bias, confidence score, regime classification, and risk-guardrail notes.
- **FastAPI `/api/v1` Control Plane** — Clean REST endpoints secured via `X-API-Key` header authentication, backed by Kubernetes/Dokploy-friendly `/health/live` and `/health/ready` health endpoints.
- **Official MCP Server (`/mcp` & `stdio`)** — Connect Claude Desktop, Cursor, or any MCP-compatible agent over local `stdio` or remote Streamable HTTP (`/mcp`) to inspect balances, manage watchlists, run technical + AI analysis, and control trading state safely.
- **Telegram ChatOps & Scheduler** — Real-time Telegram command handler restricted to `TELEGRAM_USER_ID`, paired with non-blocking hourly watchlist scans and daily portfolio change snapshots.
- **Dokploy Zero-Downtime Deployment** — Hardened `python:3.12-slim` image running as non-root `botuser`, Compose service definitions with persistent named volumes (`bot_data`, `bot_logs`), and `/health/ready` healthcheck gating.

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
        MCP["Official MCP Server<br/>(/mcp Streamable HTTP & stdio)"]
    end

    subgraph Engine["Strategy & Intelligence Layer"]
        GF["Golden-Five Engine<br/>(Pure Pandas / NumPy)"]
        AI["Gemini 3.8 Flash<br/>(Structured JSON Analysis)"]
        Strat["Trading Strategy & Trailing SL<br/>(src/trading/strategy.py)"]
    end

    subgraph Infra["Exchange & Persistence"]
        Binance["Binance Spot API<br/>(src/services/)"]
        Storage["CSV & Watchlist Store<br/>(/app/.data)"]
        Logs["Application Logs<br/>(/app/logs)"]
    end

    TG --> Bot
    HTTP --> API
    MCPClient --> MCP

    Bot --> Strat
    API --> Strat
    API --> AI
    MCP --> Strat
    MCP --> AI

    Strat --> GF
    GF --> AI
    Strat --> Binance
    Bot --> Binance
    Strat --> Storage
    API --> Logs
    Bot --> Logs
```

---

## Quick Start

Get up and running in under two minutes using local Python, Docker Compose, or Dokploy.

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
pip install -r requirements.txt

# 4. Configure environment variables
cp .env.example .env
# Edit .env with your Binance, Telegram, Gemini, and API keys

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

See the full [Installation Guide](documents/installation.md) for Windows/Linux setup and environment variable details.

### 2. Docker Compose

```bash
cp .env.example .env
# Populate BINANCE_KEY, BINANCE_SECRET, TELEGRAM_TOKEN, TELEGRAM_USER_ID, GEMINI_API_KEY, API_SECRET_KEY

docker compose up -d --build
curl -fsS http://localhost:8000/health/ready
```

Persistent state (`.data/`) and logs (`logs/`) are automatically mounted to the `bot_data` and `bot_logs` named Docker volumes.

### 3. Dokploy Zero-Downtime Deployment

1. Create a **Compose** service in Dokploy pointing to your fork/repository and `docker-compose.yml`.
2. Add your secrets in Dokploy's **Environment** tab (`.env`).
3. Configure your domain to route HTTP traffic to container port **`8000`**.
4. Verify Dokploy healthchecks target **`/health/ready`** on port **`8000`** for zero-downtime rolling deployments.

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

When AI analysis is enabled, the Golden-Five indicator snapshot is passed to **Gemini 3.8 Flash** (`gemini-3.8-flash`) with a strict JSON response schema so downstream automation, REST callers, and MCP clients receive deterministic fields:

```json
{
  "symbol": "BTCUSDT",
  "timeframe": "4h",
  "model": "gemini-3.8-flash",
  "quantitative_summary": {
    "golden_five_buy_score": 4,
    "golden_five_sell_score": 1,
    "signal": "BUY",
    "rsi_10": 28.4,
    "stoch_rsi_k": 19.2,
    "golden_cross_active": true
  },
  "ai_assessment": {
    "recommended_action": "BUY",
    "confidence": 0.82,
    "market_regime": "oversold_uptrend_pullback",
    "risk_level": "MEDIUM",
    "suggested_stop_loss_pct": 2.0,
    "rationale": "4/5 Golden-Five bullish alignment with short-term RSI/StochRSI exhaustion inside a positive SMA50/SMA200 regime.",
    "warnings": [
      "Confirm 15m momentum before market entry",
      "Maintain strict 2% trailing STOP_LOSS_LIMIT"
    ]
  }
}
```

> **Note:** Gemini provides structured analytical context and risk commentary; final order placement always remains gated by deterministic exchange filters (`LOT_SIZE`, `PRICE_FILTER`) and your configured trading controls.

---

## REST API & MCP Reference

All `/api/v1/*` and remote `/mcp` endpoints require the `X-API-Key` header (health probes remain unauthenticated for orchestrator checks). Full request/response schemas and `curl` examples live in [API & MCP Reference](documents/api-and-mcp.md).

### Core HTTP Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | None | Liveness probe confirming the process event loop is responsive |
| `GET` | `/health/ready` | None | Readiness probe verifying storage, config, and service health |
| `GET` | `/api/v1/status` | `X-API-Key` | Bot runtime status, trading loop state, and active mode |
| `GET` | `/api/v1/wallet` | `X-API-Key` | Current Spot balances and USDT valuations |
| `GET` | `/api/v1/coinlist` | `X-API-Key` | Watchlist symbols (`coinlist.txt`) and favorite candidates |
| `POST` | `/api/v1/coinlist` | `X-API-Key` | Replace or update tracked watchlist symbols |
| `GET` | `/api/v1/analysis/{symbol}` | `X-API-Key` | Golden-Five technical indicators across configured timeframes |
| `POST` | `/api/v1/ai/analyze/{symbol}` | `X-API-Key` | Gemini 3.8 Flash structured JSON signal & risk evaluation |
| `POST` | `/api/v1/trade/start` | `X-API-Key` | Start the automated trading loop |
| `POST` | `/api/v1/trade/stop` | `X-API-Key` | Gracefully stop the automated trading loop |
| `POST` | `/mcp` | `X-API-Key` | Official MCP Streamable HTTP endpoint |

### MCP Tools

| MCP Tool | Category | Description |
| :--- | :--- | :--- |
| `get_bot_status` | Operations | Inspect trading state, scheduler status, and runtime mode |
| `get_wallet_balances` | Portfolio | Retrieve Spot balances, USDT values, and historical wallet deltas |
| `manage_coinlist` | Watchlist | Read, add, or drop symbols from the tracked watchlist |
| `analyze_symbol` | Quantitative | Compute Golden-Five scores (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) |
| `ai_risk_analysis` | AI (Gemini 3.8 Flash) | Generate structured JSON risk & regime assessment for a symbol |
| `control_trading_loop` | Execution | Start or stop automated buy/sell signal processing |

---

## Project Structure

```text
Binance-Trading-Bot/
├── .github/
│   └── ISSUE_TEMPLATE/         # Bug report, feature request, and custom issue templates
├── documents/
│   ├── agreement.md            # User agreement & financial risk terms
│   ├── api-and-mcp.md          # REST API, X-API-Key auth, and MCP client reference
│   ├── dokploy-deployment.md   # Zero-downtime Dokploy Compose deployment guide
│   ├── installation.md         # Local & containerized setup instructions
│   └── usage.md                # Telegram commands, strategy logic, and troubleshooting
├── src/
│   ├── main.py                 # Unified CLI entrypoint (--mode all|bot|api|mcp)
│   ├── config.py               # Pydantic BaseSettings configuration (.env)
│   ├── constants.py            # Strategy constants, indicator periods, thresholds, messages
│   ├── ai/                     # Gemini 3.8 Flash structured JSON analysis client
│   ├── api/                    # FastAPI /api/v1 control plane & /health/* probes
│   ├── bot/
│   │   ├── main.py             # Telegram polling & schedule runner
│   │   ├── handlers.py         # Command & state-machine message handlers
│   │   └── messenger.py        # Outbound Telegram notifications & reports
│   ├── core/
│   │   ├── calculations.py     # Binance LOT_SIZE quantity & PRICE_FILTER tick rounding
│   │   └── indicators.py       # Pure Pandas/NumPy Golden-Five indicator engine
│   ├── data/
│   │   └── storage.py          # CSV & coinlist persistence under .data/
│   ├── mcp/                    # Official MCP server (stdio & /mcp Streamable HTTP)
│   ├── services/
│   │   ├── binance_service.py  # Binance Spot API client & server-time sync
│   │   ├── market_data_service.py # Candle fetching, wallet valuation, watchlist ranking
│   │   └── trading_service.py  # Market orders & STOP_LOSS_LIMIT management
│   ├── trading/
│   │   └── strategy.py         # Multi-timeframe buy/sell & trailing stop-loss engine
│   ├── utils/
│   │   └── logger.py           # Console & logs/bot.log structured logger
│   └── .data/
│       └── coinlist.txt        # Default coinlist seed
├── tests/
│   ├── test_calculations.py    # Quantity, tick-size, and balance unit tests
│   ├── test_docs_and_deploy.py # Static contract tests for docs, Docker, and Compose
│   ├── test_indicators.py      # Golden-Five indicator tests
│   ├── test_services.py        # Mocked market data & order execution tests
│   └── test_storage.py         # CSV & coinlist storage tests
├── .dockerignore               # Build context exclusions
├── .env.example                # Environment variable template
├── CONTRIBUTING.md             # Contribution workflow & code standards
├── Dockerfile                  # Non-root python:3.12-slim container with curl healthcheck
├── SECURITY.md                 # Vulnerability disclosure & key-hygiene policy
├── docker-compose.yml          # Dokploy-ready service, healthcheck, and named volumes
├── license                     # MIT License
├── pyproject.toml              # Project metadata & pytest configuration
├── readme.md                   # This file
└── requirements.txt            # Python runtime dependencies
```

---

## Documentation

| Document | Description |
| :--- | :--- |
| [Installation Guide](documents/installation.md) | Prerequisites, virtual environment setup, `.env` variables, and verification |
| [Usage Guide](documents/usage.md) | Telegram commands, Golden-Five strategy mechanics, trailing SL, and troubleshooting |
| [API & MCP Reference](documents/api-and-mcp.md) | FastAPI `/api/v1` endpoints, `X-API-Key` security, Gemini JSON schema, and MCP setup |
| [Dokploy Deployment Guide](documents/dokploy-deployment.md) | Zero-downtime Docker Compose deployment, volumes, healthchecks, and backups |
| [User Agreement](documents/agreement.md) | Terms of use, risk disclosure, and liability limitations |

---

## Roadmap

- [x] Pure Pandas/NumPy Golden-Five technical indicator engine
- [x] Exchange-safe `LOT_SIZE` quantity and `PRICE_FILTER` tick-size rounding
- [x] FastAPI `/api/v1` control plane with `X-API-Key` auth and `/health/live`, `/health/ready`
- [x] Official MCP server (`stdio` and Streamable HTTP `/mcp`)
- [x] Gemini 3.8 Flash structured JSON signal & risk assessment
- [x] Non-root Docker image & Dokploy Compose zero-downtime deployment
- [x] Binance Testnet toggle (`BINANCE_TESTNET`) via environment configuration
- [ ] Extended historical backtesting metrics (Sharpe, max drawdown, win rate) via API & MCP

---

## Contributing

Contributions are warmly welcomed! Please read the [Contributing Guide](CONTRIBUTING.md) before opening a Pull Request, and run the test suite locally before pushing.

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
