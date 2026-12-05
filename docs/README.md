<div align="center">

# Binance Trading Bot

**An AI-augmented, pure Pandas/NumPy algorithmic spot trading engine and redesigned `shadcn/ui` Zinc Next.js 16 Control Plane featuring Walk-Forward Parameter Optimization, CCXT 5-exchange routing, `ModernBinanceWebsocketClient` asyncio WebSocket streams, SQLAlchemy 2.0 PnL ledger, Spot OCO + trailing-delta protection, daily drawdown circuit breaker & multi-asset portfolio VaR/CVaR, 27-route FastAPI control plane, Prometheus `/metrics`, Grafana & OpenTelemetry instrumentation, official 17-tool MCP server, Telegram ChatOps, and GHCR/Dokploy-ready deployment.**

[![CI & GHCR](https://github.com/beydah/Binance-Trading-Bot/actions/workflows/ci.yml/badge.svg)](https://github.com/beydah/Binance-Trading-Bot/actions/workflows/ci.yml)
[![GHCR](https://img.shields.io/badge/GHCR-ghcr.io%2Fbeydah%2Fbinance--trading--bot-2496ED?logo=docker&logoColor=white)](https://github.com/beydah/Binance-Trading-Bot/pkgs/container/binance-trading-bot)
[![Next.js Dashboard](https://img.shields.io/badge/Next.js-16%20Zinc%20Control%20Plane-000000?logo=nextdotjs&logoColor=white)](#visual-dashboard-tour)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Gemini 3.8 Flash](https://img.shields.io/badge/Gemini-3.8%20Flash-4285F4?logo=google&logoColor=white)](#gemini-38-flash-structured-output)
[![MCP Server](https://img.shields.io/badge/MCP-17%20Tools%20(stdio%20%26%20HTTP)-6E56CF)](#17-mcp-tools)
[![CCXT Exchanges](https://img.shields.io/badge/CCXT-5%20Exchanges-10B981)](#walk-forward-optimization--ccxt-multi-exchange)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](/LICENSE)

[Visual Tour](#visual-dashboard-tour) · [60-Second Keyless Tour](#60-second-keyless-showcase-tour) · [Architecture](ARCHITECTURE.md) · [Deployment](DEPLOYMENT.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

</div>

<img src="../assets/showcase/dashboard-showcase.gif" alt="Binance Trading Bot Interactive Next.js Dashboard Showcase" width="100%">

<p align="center"><em>4-scene narrative showcase (1280×720 @ 15 fps): architectural hook card, live <code>&lt;NumberFlow&gt;</code> tick telemetry with Zinc Dark/Light toggle, Walk-Forward Optimizer Lab, and Spot OCO Ledger + Risk &amp; 5-Exchange CCXT Matrix.</em></p>

---

## Table of Contents

- [Visual Dashboard Tour](#visual-dashboard-tour)
- [About](#about)
- [60-Second Keyless Showcase Tour](#60-second-keyless-showcase-tour)
- [Key Features](#key-features)
- [Architecture](#architecture)
- [Walk-Forward Optimization & CCXT Multi-Exchange](#walk-forward-optimization--ccxt-multi-exchange)
- [Gemini 3.8 Flash Structured Output](#gemini-38-flash-structured-output)
- [REST API, Telemetry & MCP Reference](#rest-api-telemetry--mcp-reference)
  - [Health, Metrics & MCP Endpoints](#health-metrics--mcp-endpoints)
  - [REST Control Plane (`/api/v1`)](#rest-control-plane-apiv1)
  - [17 MCP Tools](#17-mcp-tools)
- [Project Structure](#project-structure)
- [Documentation](#documentation)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [Security](#security)
- [License](#license)
- [Financial Risk Disclaimer](#financial-risk-disclaimer)

---

## Visual Dashboard Tour

The redesigned **`shadcn/ui` Zinc Control Plane** (`web/`) pairs Next.js 16, React 19, Tailwind CSS v4, Radix UI, Recharts, and `@number-flow/react` (`<NumberFlow>`) with a collapsible `Sidebar` (`AppSidebar`), header `Breadcrumb`, instant **Dark/Light** theme toggle, symbol switcher (`BTC/USDT`, `ETH/USDT`, `SOL/USDT`), and automatic zero-key demo telemetry mode.

| Overview & Live Telemetry | Walk-Forward Parameter Optimizer |
| :---: | :---: |
| ![Overview Telemetry](../assets/showcase/01-overview-telemetry.png) | ![Walk-Forward Optimizer](../assets/showcase/02-walk-forward-optimizer.png) |
| **Golden-Five multi-timeframe signals, Gemini 3.8 Flash risk card, & `<NumberFlow>` live KPI strip** | **Rolling In-Sample grid search, blind Out-of-Sample equity folds, & stability score** |

| PnL Ledger & Spot OCO Orders | Risk Guard & CCXT Multi-Exchange Matrix |
| :---: | :---: |
| ![PnL Ledger & OCO](../assets/showcase/03-pnl-ledger-oco.png) | ![Risk Guard & CCXT Exchanges](../assets/showcase/04-risk-ccxt-exchanges.png) |
| **SQLAlchemy 2.0 realized PnL, open positions, & trailing-delta OCO order blotter** | **Daily max drawdown circuit breaker, portfolio VaR/CVaR, & 5-exchange CCXT matrix** |

---

## About

Algorithmic crypto systems frequently suffer from fragile native C-extension builds (such as TA-Lib) that break container deployments, curve-fitted backtests with look-ahead bias, opaque black-box signals without risk guardrails, flat-file trade logs with no realized PnL audit trail, missing observability metrics/traces, and no standardized interface for AI assistants.

**Binance Trading Bot** solves these in one modular Python + Next.js codebase. It combines a deterministic **Golden-Five** technical indicator engine and vectorized DCA backtester built on pure Pandas and NumPy (with **Rising Ratchet Trailing Stop-Loss**, **Descending Trailing-Buy Entry Delay**, and configurable **`slippage_bps`**) with a rolling **Walk-Forward Parameter Optimizer**, a **CCXT 5-Exchange Spot Adapter** (`binance`, `bybit`, `okx`, `kraken`, `coinbase`), **Gemini 3.8 Flash** structured JSON risk analysis, **`ModernBinanceWebsocketClient`** (`websockets.asyncio.client.connect`) live kline/user-data streams, a **SQLAlchemy 2.0** PnL ledger (`SQLite WAL` or `PostgreSQL`), **Spot OCO + Trailing Delta (BIPS)** order protection, a **Daily Max Drawdown Circuit Breaker & Multi-Asset Portfolio VaR/CVaR Engine** wired live from `/api/v1/risk/var` into the Next.js `RiskView`, a 27-route **FastAPI** `/api/v1` control plane with Prometheus `GET /metrics`, `GET /api/v1/telemetry`, an optional `docker compose --profile observability up -d` stack ([`deploy/prometheus/prometheus.yml`](/deploy/prometheus/prometheus.yml) on `:9090` + auto-provisioned Grafana on `:3001` with [`deploy/grafana/binance-bot-dashboard.json`](/deploy/grafana/binance-bot-dashboard.json)), and **OpenTelemetry** tracing, an official 17-tool **Model Context Protocol (MCP)** server, a redesigned **`shadcn/ui` Zinc** Next.js 16 Control Plane, **Telegram** ChatOps, and **GitHub Actions CI (with `bandit -r src -ll -q` SAST) + GHCR** images ready for **Dokploy**.

---

## 60-Second Keyless Showcase Tour

Try the entire engine and interactive Control Plane UI immediately after `git clone` **without Binance, Telegram, or Gemini API keys**:

```bash
git clone https://github.com/beydah/Binance-Trading-Bot.git
cd Binance-Trading-Bot
python -m venv .venv
# Linux/macOS: source .venv/bin/activate | Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**1. Run the offline test suite (unit, API, MCP, telemetry, security audit, optimizer, CCXT, WebSocket, ledger, `tests/test_trailing_and_slippage.py`, and static contracts):**

```bash
pytest -v tests
```

**2. Run a vectorized Golden-Five DCA backtest (including smart execution & slippage modeling) or Walk-Forward Optimization in one command:**

```bash
python -B -c "import numpy as np, pandas as pd; from src.trading.strategy import run_backtest; rng = np.random.default_rng(42); df = pd.DataFrame({'Close Price': 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, 400)))}); print(run_backtest('BTC', period='4h', initial_capital=1000.0, monthly_addition=100.0, candles_df=df, smart_execution=True, slippage_bps=10.0))"

python -B -c "from src.trading.optimizer import run_walk_forward_optimization; res = run_walk_forward_optimization('BTC', period='4h', slippage_bps=10.0, smart_execution=True); print({k: res[k] for k in ('symbol', 'data_source', 'folds_count', 'oos_roi_pct', 'oos_sharpe_ratio', 'parameter_stability_score', 'recommended_params')})"
```

**3. Boot the FastAPI control plane (`/docs` Swagger UI, `/health/ready`, `/metrics`, `/api/v1/telemetry`, and `/mcp` Streamable HTTP):**

```bash
python -m src.main --mode api
# Open http://localhost:8000/docs in your browser or check readiness & metrics:
# curl -fsS http://localhost:8000/health/ready
# curl -fsS http://localhost:8000/metrics
# curl -fsS http://localhost:8000/api/v1/telemetry
```

**4. Launch the redesigned `shadcn/ui` Zinc Next.js 16 Control Plane (with automatic keyless demo mode):**

```bash
cd web
npm install
npm run dev
# Open http://localhost:3000 in your browser
```

**5. Test the SQLAlchemy 2.0 SQLite WAL PnL ledger in an isolated temporary database:**

```bash
python -B -c "import tempfile; from src.data.ledger import record_order_execution, get_pnl_summary; db=f'sqlite:///{tempfile.mkdtemp()}/demo.db'; record_order_execution('BTCUSDT','BUY',0.1,60000,db_url=db); record_order_execution('BTCUSDT','SELL',0.1,62400,fee_usdt=6.0,db_url=db); print(get_pnl_summary(days=30, db_url=db))"
```

---

## Key Features

- **Pure Pandas / NumPy Golden-Five Engine, Smart Execution & Vectorized Backtester** — Zero C-compiler dependencies. Evaluates `EMA`, `SMA`, `Golden Cross`, `RSI`, and `StochRSI` across multi-timeframe candles (`15m`, `30m`, `1h`, `2h`, `4h`) and includes a vectorized DCA backtest engine computing ROI, win rate, max drawdown, and annualized Sharpe ratio. Supports **Rising Ratchet Trailing Stop-Loss** (`trailing_stop_pct`, default recommended `8.0%`, conservative intrabar check before peak update), **Descending Trailing-Buy Entry Delay** (`trailing_buy_pct`, `entry_delay_bars`, `smart_execution`, default recommended `0.75%` rebound / `3` bars), and configurable **`slippage_bps`** across both `run_backtest` and Walk-Forward Optimization.
- **Walk-Forward Parameter Optimizer (`src/trading/optimizer.py`)** — Performs rolling In-Sample grid searches (`fast_ma`, `slow_ma`, `rsi_buy`, `rsi_sell`) and evaluates on blind Out-of-Sample folds using strictly lagged `signal.shift(1)` execution to eliminate look-ahead bias, reporting `parameter_stability_score` and `recommended_params` (capped at 64 combinations / 10 folds at the API layer, with `slippage_bps` and `smart_execution` forwarding).
- **CCXT 5-Exchange Spot Adapter (`src/services/exchange_adapter.py`)** — Unified adapter for `binance`, `bybit`, `okx`, `kraken`, and `coinbase` providing normalized ticker quotes, OHLCV candles, precision/market limits, balances, sandbox toggle (`EXCHANGE_SANDBOX`), and spot order execution.
- **Redesigned `shadcn/ui` Zinc Control Plane (`web/`) & Live `/api/v1/risk/var` Bridge** — Four interactive views (`Overview & Signals`, `Walk-Forward Lab`, `Execution & Ledger`, `Risk & Exchanges` via `RiskView`) with a collapsible `Sidebar`, `Breadcrumb`, Dark/Light theme toggle, and `<NumberFlow>` (`@number-flow/react`) live telemetry strip. `web/src/lib/api-client.ts` bridges live `/api/v1/risk/var` data into `RiskView` (sending `NEXT_PUBLIC_API_KEY` via `X-API-Key` when `API_SECRET_KEY` is enabled) and falls back smoothly to deterministic demo data when offline.
- **Prometheus `/metrics`, Auto-Provisioned Grafana Stack (`--profile observability`), `GET /api/v1/telemetry` & OpenTelemetry (`src/services/telemetry.py`)** — Exposes low-cardinality HTTP, order execution, WebSocket, risk circuit-breaker, portfolio VaR (`bot_portfolio_var_95_pct`), and Gemini latency/counter metrics at `GET /metrics`. Run `docker compose --profile observability up -d` to launch `prometheus` (`:9090`, [`deploy/prometheus/prometheus.yml`](/deploy/prometheus/prometheus.yml)) and auto-provisioned `grafana` (`:3001`, [`deploy/grafana/binance-bot-dashboard.json`](/deploy/grafana/binance-bot-dashboard.json)), alongside a bounded in-memory OpenTelemetry `TracerProvider` (256 spans, optional OTLP export) surfaced via `GET /api/v1/telemetry` and MCP `get_telemetry_summary`.
- **Real-Time WebSocket Streams** — `RealtimeStreamManager` (`src/services/websocket_service.py`) uses `ModernBinanceWebsocketClient` powered by `websockets.asyncio.client.connect` to maintain low-latency kline price caches in keyless `public` mode and listen to `executionReport` / `outboundAccountPosition` events in `authenticated` mode with exponential-backoff reconnection, listen-key keepalive, and configurable stale-timeout watchdog recovery (`WS_STALE_TIMEOUT_SECONDS`).
- **SQLAlchemy 2.0 SQLite WAL / PostgreSQL PnL Ledger** — Dual-backed persistence (`src/data/database.py`, `src/data/ledger.py`) defaults to SQLite with WAL mode (`PRAGMA journal_mode=WAL`) at `.data/trading_bot.db` and switches seamlessly to PostgreSQL via `DATABASE_URL`, tracking `orders`, `positions`, `realized_pnl`, and `daily_equity`.
- **Binance Spot OCO + Trailing Delta (BIPS) & Order Alignment** — Enforces exchange `LOT_SIZE`, `PRICE_FILTER` tick-size rounding, and `NOTIONAL` limits while supporting `STOP_LOSS_LIMIT` trailing protection and OCO take-profit + trailing-delta stop-loss orders (`DEFAULT_TRAILING_DELTA_BIPS`, `DEFAULT_TAKE_PROFIT_PCT`).
- **Daily Max Drawdown Circuit Breaker & Multi-Asset VaR/CVaR** — Pre-trade risk guardrails (`MAX_DAILY_DRAWDOWN_PCT`, `MAX_SINGLE_POSITION_PCT`, `MAX_OPEN_POSITIONS`) pause automated buying if daily equity drawdown breaches the configured limit, while `GET /api/v1/risk/var`, `POST /api/v1/risk/var`, and MCP `calculate_portfolio_var` compute multi-asset Pearson correlation, parametric/historical 95%/99% VaR & CVaR, and diversification benefit—streamed directly into the Next.js `RiskView` via `NEXT_PUBLIC_API_KEY`.
- **Gemini 3.8 Flash Structured JSON Analysis** — Transforms quantitative indicator snapshots into schema-validated JSON containing directional bias, confidence score, market regime, risk warnings, and optional gated execution.
- **Hardened FastAPI `/api/v1` Control Plane & Official 17-Tool MCP Server** — When `API_SECRET_KEY` is set, `/mcp`, `/metrics`, and all 27 `/api/v1/*` routes enforce constant-time `X-API-Key` or `Bearer` authentication while `/health/live` & `/health/ready` remain public; 17 MCP tools are exposed over both local `stdio` and Streamable HTTP (`/mcp`).
- **Telegram ChatOps & GitHub Actions CI + GHCR / Dokploy** — Authorized `TELEGRAM_USER_ID` command handler with hourly/daily scheduler, GitHub Free–optimized CI (`concurrency`, `paths-ignore`, `pytest` + `bandit -r src -ll -q` SAST + Next.js build) publishing multi-tag images to `ghcr.io/beydah/binance-trading-bot` on `v*` tags / `workflow_dispatch`, and zero-downtime Dokploy Compose deployment.

---

## Architecture

```mermaid
flowchart LR
    subgraph Clients["External Clients, UI & Agents"]
        Web["Next.js 16 Zinc Control Plane<br/>(web/, Sidebar · Breadcrumb · NumberFlow)"]
        TG["Telegram User<br/>(TELEGRAM_USER_ID)"]
        HTTP["REST & Prometheus Clients<br/>(X-API-Key / Bearer)"]
        MCPClient["Claude Desktop / Cursor<br/>(MCP Client + X-API-Key)"]
    end

    subgraph Control["Control, Security Boundary & Transport"]
        Auth["Constant-Time Auth Boundary<br/>(X-API-Key / Bearer on /mcp, /metrics, /api/v1/*)"]
        API["FastAPI Control Plane<br/>(27 /api/v1 routes, /metrics, /health/*)"]
        MCP["Official 17-Tool MCP Server<br/>(/mcp Streamable HTTP & stdio)"]
        Bot["Telegram Bot & Scheduler<br/>(src/bot/)"]
    end

    subgraph Engine["Strategy, Optimization, Risk & Telemetry"]
        GF["Golden-Five & Backtest Engine<br/>(Pure Pandas / NumPy)"]
        WFO["Walk-Forward Optimizer<br/>(In-Sample / Blind OOS)"]
        AI["Gemini 3.8 Flash<br/>(Structured JSON Analysis)"]
        Risk["Risk Guard & Circuit Breaker<br/>(MAX_DAILY_DRAWDOWN_PCT)"]
        Strat["Trading Strategy, SL & OCO<br/>(Trailing Delta BIPS)"]
        Telemetry["Observability Pipeline<br/>(src/services/telemetry.py: Prometheus & OTel)"]
    end

    subgraph Infra["Exchanges, Streams & Persistence"]
        Binance["Binance Spot REST API<br/>(src/services/)"]
        CCXT["CCXT 5-Exchange Adapter<br/>(Binance, Bybit, OKX, Kraken, Coinbase)"]
        WS["Binance WebSocket Streams<br/>(ModernBinanceWebsocketClient · websockets.asyncio)"]
        Ledger["SQLAlchemy 2.0 PnL Ledger<br/>(SQLite WAL / PostgreSQL)"]
        Storage["Path-Safe CSV & Watchlist Store<br/>(.data/ is_relative_to guard)"]
    end

    Web --> Auth
    HTTP --> Auth
    MCPClient --> Auth
    TG --> Bot

    Auth --> API
    Auth --> MCP

    Bot --> Strat
    API --> Strat
    API --> WFO
    API --> AI
    API --> Risk
    API --> WS
    API --> Ledger
    API --> CCXT
    API --> Telemetry
    MCP --> Strat
    MCP --> WFO
    MCP --> AI
    MCP --> Risk
    MCP --> WS
    MCP --> Ledger
    MCP --> CCXT
    MCP --> Telemetry

    Strat --> GF
    Strat --> Risk
    WFO --> GF
    GF --> AI
    Strat --> Binance
    Strat --> Telemetry
    WS --> Binance
    WS --> Ledger
    WS --> Telemetry
    Strat --> Ledger
    Strat --> Storage
    Risk --> Ledger
    Risk --> Telemetry
```

Deep-dive technical specifications live in [Architecture & Engine Reference](ARCHITECTURE.md).

---

## Walk-Forward Optimization & CCXT Multi-Exchange

- **Rolling Walk-Forward Optimizer (`POST /api/v1/backtest/optimize` · MCP `optimize_strategy_parameters`)**:
  - Sweeps `DEFAULT_PARAM_GRID` (`fast_ma`, `slow_ma`, `rsi_buy`, `rsi_sell`) across rolling In-Sample windows and evaluates strictly on unseen Out-of-Sample slices (`eval_start=oos_offset`, `signal.shift(1)`).
  - Computes per-fold Sharpe/ROI/drawdown, stitched OOS equity curve, `parameter_stability_score` (`0.0` to `1.0`), and `recommended_params`.
  - Automatically falls back to deterministic synthetic OHLCV candles (`generate_synthetic_candles`) when exchange keys are omitted, making keyless backtesting and CI verification reproducible.
  - API requests cap custom grids at **64 combinations** and **10 folds** (`HTTP 422` otherwise) to protect against compute DoS.
- **CCXT 5-Exchange Spot Adapter (`GET /api/v1/exchanges`, `GET /api/v1/exchanges/{exchange_id}/ticker/{symbol}` · MCP `list_supported_exchanges`)**:
  - Supports **Binance** (`USDT`), **Bybit** (`USDT`), **OKX** (`USDT`, requires `EXCHANGE_PASSPHRASE`), **Kraken** (`USD`), and **Coinbase** (`USD`).
  - Exposes unified `fetch_ticker`, `fetch_ohlcv`, `get_market_limits`, `fetch_balance`, and `create_order` primitives configured via `EXCHANGE_PROVIDER`, `EXCHANGE_API_KEY`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, and `EXCHANGE_SANDBOX`.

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

## REST API, Telemetry & MCP Reference

When `API_SECRET_KEY` is configured in `.env`, **all `/api/v1/*` routes, `/metrics`, and remote `/mcp` requests** require authentication via `X-API-Key` or `Authorization: Bearer <key>` (verified with constant-time `secrets.compare_digest`). Health probes (`/health/live`, `/health/ready`) remain unauthenticated for container orchestrator checks. Full request/response schemas and `curl` examples live in [Architecture & Engine Reference](ARCHITECTURE.md).

### Health, Metrics & MCP Endpoints

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | None | Liveness probe confirming the ASGI event loop is responsive |
| `GET` | `/health/ready` | None | Readiness probe verifying `DATA_DIR` writability and MCP mount state |
| `GET` | `/metrics` | `X-API-Key` (when set) | Prometheus text exposition endpoint (returns `404` when `METRICS_ENABLED=false`) |
| `POST` | `/mcp` | `X-API-Key` (when set) | Official MCP Streamable HTTP endpoint |

### REST Control Plane (`/api/v1`)

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/status` | `X-API-Key` | Bot runtime status, credential readiness, and MCP mount flag |
| `GET` | `/api/v1/telemetry` | `X-API-Key` | Snapshot of collected Prometheus metrics and bounded OpenTelemetry spans |
| `POST` | `/api/v1/bot/start` | `X-API-Key` | Start the background automated trading loop |
| `POST` | `/api/v1/bot/stop` | `X-API-Key` | Gracefully stop the background automated trading loop |
| `GET` | `/api/v1/market/{symbol}/analysis` | `X-API-Key` | Compute Golden-Five technical indicators for `{symbol}` |
| `POST` | `/api/v1/ai/signal` | `X-API-Key` | Run Gemini 3.8 Flash structured risk signal (with optional `execute`) |
| `POST` | `/api/v1/backtest` | `X-API-Key` | Run vectorized Golden-Five DCA strategy backtest |
| `POST` | `/api/v1/backtest/optimize` | `X-API-Key` | Run rolling Walk-Forward Golden-Five parameter optimization (max 64 combos / 10 folds) |
| `GET` | `/api/v1/wallet` | `X-API-Key` | Sync Binance Spot balances and USDT valuations |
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
| `GET` | `/api/v1/risk/var` | `X-API-Key` | Compute multi-asset Pearson correlation and parametric/historical VaR & CVaR |
| `POST` | `/api/v1/risk/var` | `X-API-Key` | Compute custom or market-data portfolio VaR/CVaR and correlation matrix |
| `GET` | `/api/v1/streams/status` | `X-API-Key` | Inspect WebSocket stream state (`stopped`/`public`/`authenticated`) |
| `POST` | `/api/v1/streams/start` | `X-API-Key` | Start Binance kline and optional user-data WebSocket streams |
| `POST` | `/api/v1/streams/stop` | `X-API-Key` | Stop active WebSocket streams cleanly |
| `GET` | `/api/v1/exchanges` | `X-API-Key` | List supported CCXT and native spot exchanges (5 adapters) |
| `GET` | `/api/v1/exchanges/{exchange_id}/ticker/{symbol}` | `X-API-Key` | Fetch normalized spot ticker data for `{symbol}` from `{exchange_id}` |

### 17 MCP Tools

| MCP Tool | Category | Description |
| :--- | :--- | :--- |
| `get_bot_status` | Operations | Inspect trading loop state, scheduler, and integration readiness |
| `analyze_market` | Quantitative | Compute Golden-Five scores (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) |
| `interpret_signal_with_gemini` | AI (Gemini 3.8 Flash) | Generate structured JSON risk commentary and optionally execute spot orders |
| `run_strategy_backtest` | Backtesting | Run vectorized DCA strategy simulation (ROI, win rate, drawdown, Sharpe) |
| `optimize_strategy_parameters` | Optimization | Run rolling Walk-Forward In-Sample/OOS parameter optimization and stability scoring |
| `get_wallet_balances` | Portfolio | Retrieve Spot balances and total USDT valuation |
| `manage_coinlist` | Watchlist | List, add, or remove symbols in `coinlist.txt` |
| `place_spot_order` | Execution | Place an exchange-aligned Spot `BUY` or `SELL` market order |
| `manage_stop_loss` | Protection | Place or cancel a `STOP_LOSS_LIMIT` sell order |
| `place_oco_order` | Protection | Place a Spot OCO order with take-profit and trailing delta (BIPS) |
| `get_pnl_ledger` | Ledger | Query realized PnL, win rate, recent orders, and open positions |
| `get_risk_status` | Risk Guard | Inspect daily equity drawdown and circuit breaker status |
| `reset_circuit_breaker` | Risk Guard | Acknowledge and reset a tripped daily drawdown circuit breaker |
| `calculate_portfolio_var` | Risk Guard | Compute multi-asset Pearson correlation, parametric/historical VaR & CVaR, and diversification benefit |
| `manage_websocket_streams` | Streams | Start, stop, or inspect real-time kline and user-data WebSocket streams |
| `list_supported_exchanges` | Multi-Exchange | List supported CCXT spot exchanges or fetch normalized tickers by exchange |
| `get_telemetry_summary` | Observability | Return JSON summary of Prometheus metrics and recent OpenTelemetry spans |

---

## Project Structure

```text
Binance-Trading-Bot/
├── .github/
│   ├── ISSUE_TEMPLATE/             # Bug report, feature request, and custom issue templates
│   └── workflows/
│       └── ci.yml                  # GitHub Actions: concurrency, paths-ignore, Bandit SAST, pytest, web build, & GHCR
├── assets/
│   └── showcase/                   # 4-scene narrative GIF & 4 high-res Zinc showcase screenshots
├── deploy/
│   ├── grafana/
│   │   ├── provisioning/           # Auto-provisioned Prometheus datasource & Trading Bot dashboard loader
│   │   └── binance-bot-dashboard.json  # Prebuilt Grafana dashboard for bot Prometheus metrics
│   └── prometheus/
│       └── prometheus.yml          # Ready-to-use Prometheus scrape job targeting bot:8000/metrics
├── docs/
│   ├── README.md                   # Canonical project showcase, tour, API/MCP tables, & structure
│   ├── ARCHITECTURE.md             # System architecture, observability, WFO, CCXT, & API/MCP specs
│   ├── DEPLOYMENT.md               # Local Python + Next.js, .env, Prometheus, Docker Compose, Dokploy
│   ├── CONTRIBUTING.md             # Contribution workflow, Python/Next.js standards, & capture script
│   └── SECURITY.md                 # Security audit controls, X-API-Key, Dependabot floors, & User Agreement
├── scripts/
│   └── capture_showcase.py         # Playwright + HyperFrames + 2-pass FFmpeg Lanczos GIF capture tool
├── src/
│   ├── main.py                     # Unified CLI entrypoint (--mode all|api|bot|mcp)
│   ├── config.py                   # Pydantic BaseSettings (.env, CCXT, telemetry, CORS, risk, WS, OCO)
│   ├── constants.py                # Strategy constants, indicator periods, thresholds, messages
│   ├── ai/
│   │   └── gemini_service.py       # Gemini 3.8 Flash structured JSON analysis client
│   ├── api/
│   │   ├── app.py                  # FastAPI app factory, CORS, auth middleware, /metrics, /api/v1/telemetry, /mcp
│   │   └── routes.py               # Versioned /api/v1 REST control plane (26 routes + /telemetry = 27 total)
│   ├── bot/
│   │   ├── main.py                 # Telegram polling & schedule runner
│   │   ├── handlers.py             # Command & state-machine message handlers
│   │   └── messenger.py            # Outbound Telegram notifications & reports
│   ├── core/
│   │   ├── calculations.py         # Binance LOT_SIZE quantity & PRICE_FILTER tick rounding
│   │   └── indicators.py           # Pure Pandas/NumPy Golden-Five indicator engine
│   ├── data/
│   │   ├── database.py             # SQLAlchemy 2.0 engine, SQLite WAL, PostgreSQL normalization
│   │   ├── ledger.py               # ORM models (orders, positions, realized_pnl, daily_equity)
│   │   └── storage.py              # Thread-safe CSV persistence with is_relative_to(DATA_DIR) guard
│   ├── mcp/
│   │   └── server.py               # Official 17-tool MCP server (stdio & /mcp Streamable HTTP)
│   ├── services/
│   │   ├── binance_service.py      # Binance Spot client, WS price cache lookup, & retries
│   │   ├── exchange_adapter.py     # CCXT 5-exchange adapter (Binance, Bybit, OKX, Kraken, Coinbase)
│   │   ├── market_data_service.py  # Candle fetching, wallet valuation, watchlist ranking
│   │   ├── telemetry.py            # Prometheus CollectorRegistry & bounded in-memory OTel TracerProvider
│   │   ├── trading_service.py      # Market orders, STOP_LOSS_LIMIT, and OCO trailing-delta orders
│   │   └── websocket_service.py    # ModernBinanceWebsocketClient (websockets.asyncio.client.connect) watchdog
│   ├── trading/
│   │   ├── optimizer.py            # Rolling Walk-Forward optimizer & synthetic candle generator
│   │   ├── risk_manager.py         # Daily max drawdown circuit breaker & exposure caps
│   │   └── strategy.py             # Multi-timeframe signals, trailing SL, & vectorized backtester
│   ├── utils/
│   │   └── logger.py               # Console & logs/bot.log structured logger
│   └── .data/
│       └── coinlist.txt            # Default coinlist seed
├── web/
│   ├── package.json                # Next.js 16, React 19, Tailwind CSS v4, Radix UI, Recharts, NumberFlow
│   ├── next.config.ts              # Next.js configuration
│   └── src/
│       ├── app/                    # App Router layout, Zinc Dark/Light CSS tokens, & entry page
│       ├── components/             # AppSidebar, DashboardShell, shadcn/ui primitives, & 4 desk views
│       └── lib/                    # Live API client, TypeScript contracts, & demo telemetry
├── tests/
│   ├── test_ai_gemini.py           # Gemini 3.8 Flash structured signal tests
│   ├── test_api.py                 # FastAPI endpoints, auth, & MCP mount tests
│   ├── test_calculations.py        # Quantity, tick-size, and balance unit tests
│   ├── test_ci_workflow.py         # GitHub Actions CI, web-build, & GHCR contract tests
│   ├── test_docs_and_deploy.py     # Static contract tests for docs/, API/MCP parity, GIF, & Docker
│   ├── test_indicators.py          # Golden-Five indicator tests
│   ├── test_ledger.py              # SQLAlchemy SQLite WAL ledger & realized PnL tests
│   ├── test_mcp.py                 # Official 17-tool MCP server & transport tests
│   ├── test_optimizer_and_ccxt.py  # Walk-forward optimizer & CCXT 5-exchange adapter tests
│   ├── test_risk_and_oco.py        # OCO trailing-delta BIPS & daily drawdown circuit breaker tests
│   ├── test_security_audit.py      # Adversarial auth, regex, path traversal, & optimizer DoS tests
│   ├── test_services.py            # Mocked market data & order execution tests
│   ├── test_storage.py             # CSV & coinlist storage tests
│   ├── test_telemetry.py           # Prometheus metrics, OTel spans, & dependency version floor tests
│   ├── test_trailing_and_slippage.py  # Rising ratchet trailing SL, trailing-buy delay, slippage, & API/MCP parity tests
│   └── test_websocket.py           # WebSocket stream manager, watchdog, & execution recording tests
├── .dockerignore                   # Build context exclusions
├── .env.example                    # Environment variable template
├── Dockerfile                      # Non-root python:3.12-slim container with curl healthcheck
├── LICENSE                         # MIT License
├── docker-compose.yml              # Dokploy-ready service, healthcheck, DATABASE_URL, & volumes
├── pyproject.toml                  # Project metadata & pytest configuration
└── requirements.txt                # Python runtime dependencies
```

---

## Documentation

| Document | Description |
| :--- | :--- |
| [README](README.md) | Showcase overview, visual dashboard tour, 60-second keyless tour, API/MCP tables, & structure |
| [Architecture & Reference](ARCHITECTURE.md) | Golden-Five engine, observability pipeline, WFO, CCXT 5-exchange adapter, Telegram ChatOps, & full API/MCP specs |
| [Deployment Guide](DEPLOYMENT.md) | Local Python + Next.js setup, `.env` configuration, Prometheus scraping, Docker Compose, GHCR, Dokploy, & CI/CD |
| [Contributing Guide](CONTRIBUTING.md) | Fork/branch workflow, Python & Next.js code standards, `capture_showcase.py`, and pytest/build test commands |
| [Security & User Agreement](SECURITY.md) | Security audit controls, `X-API-Key` auth boundary, path-traversal defense, Dependabot floors, & risk agreement |

---

## Roadmap

- [x] Pure Pandas/NumPy Golden-Five technical indicator engine
- [x] Vectorized historical backtesting metrics (ROI, win rate, max drawdown, Sharpe) via API & MCP
- [x] Rolling Walk-Forward Parameter Optimizer with blind OOS folds & stability scoring
- [x] CCXT 5-Exchange Spot Adapter (`binance`, `bybit`, `okx`, `kraken`, `coinbase`)
- [x] Redesigned `shadcn/ui` Zinc Next.js 16 Control Plane (`Sidebar`, `Breadcrumb`, Dark/Light toggle, `<NumberFlow>`)
- [x] Prometheus `GET /metrics`, `GET /api/v1/telemetry`, & bounded OpenTelemetry tracing (`get_telemetry_summary` MCP tool)
- [x] Exchange-safe `LOT_SIZE` quantity and `PRICE_FILTER` tick-size rounding
- [x] Binance Spot OCO + Trailing Delta (BIPS) order protection
- [x] Daily Max Drawdown Circuit Breaker & position concentration limits
- [x] Real-Time WebSocket streams (`public` kline cache & `authenticated` user-data watchdog)
- [x] SQLAlchemy 2.0 SQLite WAL / PostgreSQL PnL ledger (`orders`, `positions`, `realized_pnl`, `daily_equity`)
- [x] Hardened FastAPI `/api/v1` control plane (27 routes) & `/mcp` ASGI `X-API-Key` / `Bearer` security boundary
- [x] Official 17-tool MCP server (`stdio` and Streamable HTTP `/mcp`)
- [x] Multi-Asset Portfolio VaR/CVaR & Pearson correlation matrix (`GET/POST /api/v1/risk/var` & `calculate_portfolio_var`)
- [x] Modern `websockets.asyncio.client.connect` stream engine (`ModernBinanceWebsocketClient`) & Grafana/Prometheus deploy configs
- [x] Gemini 3.8 Flash structured JSON signal & risk assessment
- [x] GitHub Actions CI + GHCR multi-tag container publishing & Dokploy webhook integration
- [x] Rising Ratchet Trailing Stop-Loss (`trailing_stop_pct`), Descending Trailing-Buy Entry Delay (`trailing_buy_pct`, `entry_delay_bars`, `smart_execution`), & configurable `slippage_bps`
- [x] Live `/api/v1/risk/var` -> Next.js `RiskView` bridge (`NEXT_PUBLIC_API_KEY`) & `docker compose --profile observability up -d` (`prometheus` `:9090` + auto-provisioned `grafana` `:3001`)
- [x] Binance Testnet & CCXT Sandbox toggles (`BINANCE_TESTNET`, `EXCHANGE_SANDBOX`)

---

## Contributing

Contributions are warmly welcomed! Please read the [Contributing Guide](CONTRIBUTING.md) before opening a Pull Request, and run `python -m pytest -v tests` and `cd web && npm run build` locally before pushing.

---

## Security

Never commit `.env`, exchange secrets, Telegram tokens, or API keys. Read our [Security Policy & User Agreement](SECURITY.md) for API key permission hardening (Spot-only, withdrawals disabled, IP allowlisting), `X-API-Key` / `Bearer` enforcement, path-traversal and DoS controls, Dependabot dependency floors, and responsible vulnerability disclosure.

---

## License

Distributed under the **MIT License**. See [LICENSE](/LICENSE) for full terms.

---

## Financial Risk Disclaimer

> **Warning:** This software is provided for **educational and research purposes only**. Cryptocurrency markets are highly volatile, and algorithmic trading carries substantial risk of financial loss. Past performance does not guarantee future results. Always test thoroughly before committing live funds. By running this software, you accept full responsibility for all trading outcomes and agree to the [User Agreement & Risk Terms](SECURITY.md#user-agreement--financial-risk-disclaimer).

<div align="center">
  <p>Built by <a href="https://github.com/beydah">Beydah Saglam</a></p>
</div>
