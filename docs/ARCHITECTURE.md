# System Architecture, Strategy Engine & API/MCP Reference

This document consolidates the core architecture, quantitative trading algorithms, **Walk-Forward Parameter Optimizer**, **CCXT 5-Exchange Adapter**, **SQLAlchemy 2.0 PnL Ledger**, **Real-Time WebSocket Streams**, **Telegram ChatOps Usage Guide**, and the complete **24-route REST API + 15-tool MCP Reference** for **Binance Trading Bot**.

---

## 1. System Architecture

The platform separates interactive interfaces, HTTP/MCP control transport, deterministic quantitative strategy + risk management, and exchange/database adapters:

```mermaid
flowchart TB
    subgraph Surfaces["User & Agent Surfaces"]
        WebUI["Next.js 16 Quant Desk (web/)<br/>Overview · Optimizer · Ledger · Risk"]
        TG["Telegram ChatOps<br/>(TELEGRAM_USER_ID gated)"]
        MCP["MCP Clients (Claude Desktop / Cursor)<br/>stdio or Streamable HTTP /mcp"]
        REST["External Automation / curl<br/>(X-API-Key header)"]
    end

    subgraph ControlPlane["FastAPI & Runtime Orchestrator (src/main.py)"]
        FastAPI["FastAPI Control Plane (src/api/app.py)<br/>24 /api/v1/* routes + /health/live + /health/ready"]
        MCPServer["Official 15-Tool MCP Server<br/>(src/mcp/server.py)"]
        BotLoop["Telegram Handlers & Scheduler<br/>(src/bot/main.py)"]
    end

    subgraph Quantitative["Strategy, Optimization, Risk & AI"]
        Indicators["Pure Pandas/NumPy Golden-Five<br/>(src/core/indicators.py)"]
        Strategy["Multi-Timeframe Strategy & DCA Backtester<br/>(src/trading/strategy.py)"]
        Optimizer["Walk-Forward Grid Optimizer<br/>(src/trading/optimizer.py)"]
        RiskMgr["Risk Guard & Circuit Breaker<br/>(src/trading/risk_manager.py)"]
        Gemini["Gemini 3.8 Flash JSON Risk Engine<br/>(src/ai/gemini_service.py)"]
    end

    subgraph Infrastructure["Exchanges, Streams & Persistence"]
        BinanceSvc["Binance Spot Service & Filters<br/>(src/services/binance_service.py, trading_service.py)"]
        CCXT["CCXT 5-Exchange Adapter<br/>(src/services/exchange_adapter.py)"]
        Streams["RealtimeStreamManager Watchdog<br/>(src/services/websocket_service.py)"]
        Ledger["SQLAlchemy 2.0 Ledger<br/>(SQLite WAL / PostgreSQL)"]
        CSV["Thread-Safe CSV & Watchlist Store<br/>(.data/ & logs/bot.log)"]
    end

    WebUI --> FastAPI
    REST --> FastAPI
    MCP --> MCPServer
    TG --> BotLoop

    FastAPI --> Strategy
    FastAPI --> Optimizer
    FastAPI --> RiskMgr
    FastAPI --> Gemini
    FastAPI --> Streams
    FastAPI --> Ledger
    FastAPI --> CCXT

    MCPServer --> Strategy
    MCPServer --> Optimizer
    MCPServer --> RiskMgr
    MCPServer --> Gemini
    MCPServer --> Streams
    MCPServer --> Ledger
    MCPServer --> CCXT

    BotLoop --> Strategy
    Strategy --> Indicators
    Strategy --> RiskMgr
    Optimizer --> Indicators
    Strategy --> BinanceSvc
    BinanceSvc --> Streams
    Streams --> Ledger
    Strategy --> Ledger
    Strategy --> CSV
    RiskMgr --> Ledger
```

---

## 2. Golden-Five Quantitative Engine & Strategy

The core trading engine (`src/core/indicators.py` and `src/trading/strategy.py`) runs entirely on pure Pandas and NumPy without native C extensions (no TA-Lib dependency).

### Five Technical Signals

| Signal | Config Constant | Period | Bullish (`+1`) | Bearish (`-1`) |
| :--- | :--- | :--- | :--- | :--- |
| **EMA** | `MA_LENGTHS[0]` | `20` | Close above EMA | Close below EMA |
| **SMA** | `MA_LENGTHS[1]` | `40` | Close above SMA | Close below SMA |
| **Golden Cross** | `MA_LENGTHS[2]` vs `MA_LENGTHS[3]` | `80` vs `160` | Fast SMA above Slow SMA | Fast SMA below Slow SMA |
| **RSI** | `RSI_LENGTHS[1]` | `10` | Oversold (`< 30`) | Overbought (`> 70`) |
| **StochRSI** | `RSI_LENGTHS[0]` | `5` | Oversold (`< 30`) | Overbought (`> 70`) |

### Multi-Timeframe Confirmation & Execution Rules

- **Buy Threshold (`GOLDEN_FIVE_BUY_LIMIT = 4`)**: Requires at least **4 of 5** bullish signals. Before executing a spot buy on a candidate coin, the engine confirms the `4h` macro timeframe is not in a sell state and verifies a `15m` buy trigger.
- **Sell Threshold (`GOLDEN_FIVE_SELL_LIMIT = 4`)**: At least **4 of 5** bearish signals on `15m` while `4h` is not strongly bullish cancels open stop-loss orders and executes an exchange-aligned market exit.
- **Exchange Precision Rounding (`src/core/calculations.py`)**: Market quantities are truncated strictly to Binance `LOT_SIZE` (`minQty`, `maxQty`, `stepSize`) and verified against `NOTIONAL` / `MIN_NOTIONAL`. Limit/stop prices are rounded down to `PRICE_FILTER` (`tickSize`).
- **Minimum USDT Guard (`MIN_USDT_BALANCE = 10`)**: Balances below `10 USDT` are ignored during automated trading evaluations.

---

## 3. Walk-Forward Parameter Optimizer

The walk-forward engine (`src/trading/optimizer.py`) eliminates curve-fitting and look-ahead bias across historical or synthetic OHLCV candles:

- **Default Search Grid (`DEFAULT_PARAM_GRID`)**:
  - `fast_ma`: `[12, 20, 30]`
  - `slow_ma`: `[50, 80, 120]` (enforces `fast_ma < slow_ma`)
  - `rsi_buy`: `[25, 30, 35]`
  - `rsi_sell`: `[65, 70, 75]` (enforces `rsi_buy < rsi_sell`)
- **Causal Lagged Execution**: Every simulation executes `signal.shift(1)` inside `_simulate_strategy_window()` so decisions computed at bar `t - 1` apply strictly to return `(t - 1 -> t)`.
- **Rolling In-Sample / Out-of-Sample Folds**:
  - Optimizes parameters on `[is_start : is_end]` ranked by annualized Sharpe Ratio (tie-broken by ROI %).
  - Pre-warms causal indicators across `[is_start : oos_end]` and evaluates exclusively on blind Out-of-Sample bars `[is_end : oos_end]`.
  - Produces `parameter_stability_score` (`[0.0, 1.0]`, measuring cross-fold dispersion of chosen parameters), `recommended_params`, per-fold metrics, and a stitched `oos_equity_curve`.
- **Keyless Synthetic Fallback**: When exchange data is unavailable (`BINANCE_KEY` unset or offline showcase), `generate_synthetic_candles()` produces deterministic multi-frequency sinusoidal + stochastic OHLCV candles (`data_source: "synthetic_demo"`).

---

## 4. CCXT 5-Exchange Spot Adapter

`CCXTExchangeAdapter` (`src/services/exchange_adapter.py`) standardizes market data and spot order execution across five major exchanges:

| Exchange ID | Display Name | Default Quote | Passphrase Required | Sandbox Supported |
| :--- | :--- | :--- | :--- | :--- |
| `binance` | Binance | `USDT` | No | Yes |
| `bybit` | Bybit | `USDT` | No | Yes |
| `okx` | OKX | `USDT` | Yes (`EXCHANGE_PASSPHRASE`) | Yes |
| `kraken` | Kraken | `USD` | No | No |
| `coinbase` | Coinbase | `USD` | No | Yes |

### Standardized Methods

- `normalize_ccxt_symbol(coin_or_symbol, quote="USDT")` — Converts `BTC`, `BTCUSDT`, or `BTC-USDT` into CCXT `BASE/QUOTE` notation (`BTC/USDT`).
- `fetch_ticker(symbol)` — Returns normalized `exchange`, `symbol`, `last`, `bid`, `ask`, `high`, `low`, `volume`, and `timestamp`.
- `fetch_ohlcv(symbol, timeframe="1h", limit=200)` — Returns a standardized Pandas DataFrame with `Open Time`, `Open Price`, `High Price`, `Low Price`, `Close Price`, `Volume`.
- `get_market_limits(symbol)` — Extracts `min_amount`, `max_amount`, `min_price`, `max_price`, `min_cost`, `amount_precision`, and `price_precision`.
- `fetch_balance()` — Aggregates positive `free`, `used`, and `total` balances.
- `create_order(symbol, side, order_type="market", amount=..., price=...)` — Submits `market` or `limit` spot orders.

---

## 5. Spot OCO + Trailing Delta (BIPS) & Risk Circuit Breaker

### Order Protection

- **Trailing `STOP_LOSS_LIMIT` (`STOP_LOSS_RATE = 0.98`)**: Places a stop-loss sell order 2% below spot price and ratchets it upward as price climbs (`current_price * 0.98 > existing_stop_price`).
- **Spot OCO + Trailing Delta (BIPS)**: Combines a limit-maker take-profit leg (`DEFAULT_TAKE_PROFIT_PCT = 4.0`) with a protective stop-loss leg using a Binance trailing delta in basis points (`DEFAULT_TRAILING_DELTA_BIPS = 200`, where `1 bip = 0.01%`, so `200` bips = `2.00%`; valid per-order range `10..2000` bips).

### Daily Max Drawdown Circuit Breaker (`src/trading/risk_manager.py`)

Configured via `.env` and persisted across restarts in the `daily_equity` table:

| Env Var | Default | Purpose |
| :--- | :--- | :--- |
| `MAX_DAILY_DRAWDOWN_PCT` | `3.0` | Trips the circuit breaker and blocks new automated buys if daily equity drops more than `3.0%` from starting/peak equity |
| `MAX_SINGLE_POSITION_PCT` | `25.0` | Caps single-asset exposure at `25.0%` of portfolio equity |
| `MAX_OPEN_POSITIONS` | `5` | Limits simultaneous open spot positions to `5` |

Inspect state via `GET /api/v1/risk/status` (or MCP `get_risk_status`) and reset intentionally via `POST /api/v1/risk/reset` (or MCP `reset_circuit_breaker`).

---

## 6. Real-Time WebSocket Streams & SQLAlchemy 2.0 PnL Ledger

### WebSocket Stream Modes (`src/services/websocket_service.py`)

| Mode | Trigger | Behavior |
| :--- | :--- | :--- |
| `stopped` | `ENABLE_WEBSOCKET=false` or `stop_streams()` | REST polling only; zero active sockets |
| `public` | Started without API keys or `include_user_stream=false` | Subscribes to `<symbol>@kline_<interval>` streams and populates the live price cache |
| `authenticated` | Started with `BINANCE_KEY`/`BINANCE_SECRET` and `include_user_stream=true` | Subscribes to klines **plus** user-data stream (`outboundAccountPosition` & `executionReport` auto-recorded to the PnL ledger on `FILLED` orders) |

If no message arrives within `WS_STALE_TIMEOUT_SECONDS` (default `90`), `check_watchdog()` restarts streams automatically and increments `reconnect_count`.

### SQLAlchemy 2.0 Ledger (`src/data/database.py`, `src/data/ledger.py`)

- **Backend Selection**: Blank `DATABASE_URL` defaults to **SQLite in WAL mode** (`PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA foreign_keys=ON;`) at `.data/trading_bot.db`. Setting `DATABASE_URL` to `postgresql://...` or `postgres://...` enables PostgreSQL with `pool_pre_ping=True`.
- **Tables**:
  - `orders` — Order placement and execution audit trail (`exchange_order_id`, `order_list_id`, `order_type`, `stop_price`, `take_profit_price`, `trailing_delta_bips`, `fee_usdt`).
  - `positions` — Weighted-average cost basis, open quantity, realized PnL, and cumulative fees per symbol.
  - `realized_pnl` — Closed-trade gross/net PnL and return % emitted on `FILLED` sell executions.
  - `daily_equity` — UTC daily starting/peak/current equity and circuit-breaker status.
- **CSV Mirror Files (`.data/` & `logs/`)**: `coinlist.txt`, `favoritelist.csv`, `trades.csv`, `wallet.csv`, `wallet_changes.csv`, `<COIN>_<PERIOD>.csv`, and `logs/bot.log`.

---

## 7. Telegram ChatOps Usage Guide

Telegram commands (`src/bot/handlers.py`) are restricted to `TELEGRAM_USER_ID`. Unauthorized IDs are ignored and logged. Interactive write modes accept `/exit` or `exit` to cancel.

| Command | Category | Description |
| :--- | :--- | :--- |
| `START` | Info | Greets the authorized user and introduces the bot |
| `INFO` | Info | Lists all supported operational commands |
| `HELP` | Info | Prints command usage instructions and examples |
| `TRADE` | Info | Displays strategy overview and risk disclosure |
| `WRITE COINLIST` | Watchlist | Enter multi-line symbols (`BTC`, `ETH`, `SOL`) to replace `.data/coinlist.txt` |
| `INSERT COINLIST` | Watchlist | Append a single symbol to the watchlist |
| `DROP COINLIST` | Watchlist | Remove a symbol from the watchlist |
| `ANALYSIS WALLET` | Portfolio | Sync Binance balances and compute 1/3/7/15/30-day portfolio changes |
| `OPEN TRADE` | Control | Starts the background trading loop (`STATE.is_trading = True`) |
| `CLOSE TRADE` | Control | Gracefully stops the loop (`STATE.is_trading = False`); existing exchange SL/OCO orders remain active |

When running in `bot` or `all` mode with `ENABLE_SCHEDULER=true`, the background scheduler updates watchlist rankings hourly (`:00`) and snapshots daily wallet equity (`00:00`).

---

## 8. Complete REST API Reference (`/api/v1`)

When `API_SECRET_KEY` is non-empty in `.env`, protected routes require:

```http
X-API-Key: your_api_secret_key_here
```

- Invalid or missing headers return `401 Unauthorized` (validated with `hmac.compare_digest`).
- Leaving `API_SECRET_KEY` empty allows keyless local testing via `/docs` and the Next.js Quant Desk UI.
- Health probes (`/health/live`, `/health/ready`) are always unauthenticated.

### Health & MCP Mount Endpoints

| Method | Path | Auth | Expected Status | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | None | `200 OK` | Confirms ASGI event loop responsiveness |
| `GET` | `/health/ready` | None | `200 OK` / `503` | Verifies `DATA_DIR` writability and reports `mcp_mounted` |
| `POST` | `/mcp` | `X-API-Key` (when set) | `200 OK` | Official MCP Streamable HTTP endpoint |

### All 24 `/api/v1` Routes

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/status` | Open | Runtime state (`is_trading`, `binance_configured`, `testnet`, `gemini_configured`, `mcp_mounted`) |
| `POST` | `/api/v1/bot/start` | `X-API-Key` | Start background automated Golden-Five trading loop |
| `POST` | `/api/v1/bot/stop` | `X-API-Key` | Gracefully stop background trading loop |
| `GET` | `/api/v1/market/{symbol}/analysis` | Open | Compute Golden-Five indicators (`?interval=1h`) for `{symbol}` |
| `POST` | `/api/v1/ai/signal` | `X-API-Key` | Evaluate `{symbol}` via Gemini 3.8 Flash structured JSON (`execute=false` default) |
| `POST` | `/api/v1/backtest` | Open | Run vectorized Golden-Five DCA backtest (ROI, win rate, drawdown, Sharpe) |
| `POST` | `/api/v1/backtest/optimize` | Open | Run rolling Walk-Forward In-Sample/OOS optimization for `{symbol}` |
| `GET` | `/api/v1/wallet` | Open | Sync Binance Spot balances and USDT valuations |
| `GET` | `/api/v1/coinlist` | `X-API-Key` | List symbols persisted in `.data/coinlist.txt` |
| `PUT` | `/api/v1/coinlist` | `X-API-Key` | Replace tracked watchlist symbols in `.data/coinlist.txt` |
| `POST` | `/api/v1/orders/market` | `X-API-Key` | Place exchange-aligned Spot `BUY` or `SELL` market order |
| `POST` | `/api/v1/orders/stop-loss` | `X-API-Key` | Place a `STOP_LOSS_LIMIT` sell order for `{symbol}` |
| `DELETE` | `/api/v1/orders/stop-loss/{symbol}` | `X-API-Key` | Cancel an active `STOP_LOSS_LIMIT` order for `{symbol}` |
| `POST` | `/api/v1/orders/oco` | `X-API-Key` | Place Spot OCO sell order with take-profit and `trailing_delta_bips` |
| `DELETE` | `/api/v1/orders/oco/{symbol}` | `X-API-Key` | Cancel an active Spot OCO order list for `{symbol}` |
| `GET` | `/api/v1/ledger/pnl` | `X-API-Key` | Query realized PnL summary, win rate, fees, and open positions (`?days=30`) |
| `GET` | `/api/v1/ledger/orders` | `X-API-Key` | Query recent order executions (`?limit=50&symbol=BTCUSDT`) |
| `GET` | `/api/v1/risk/status` | Open | Inspect daily equity snapshot, drawdown %, and circuit breaker state |
| `POST` | `/api/v1/risk/reset` | `X-API-Key` | Reset a tripped daily drawdown circuit breaker back to `ACTIVE` |
| `GET` | `/api/v1/streams/status` | Open | Inspect WebSocket stream mode (`stopped`/`public`/`authenticated`) and counters |
| `POST` | `/api/v1/streams/start` | `X-API-Key` | Start Binance kline and optional user-data WebSocket streams |
| `POST` | `/api/v1/streams/stop` | `X-API-Key` | Stop active `ThreadedWebsocketManager` streams cleanly |
| `GET` | `/api/v1/exchanges` | Open | List all 5 supported CCXT spot exchange adapters and metadata |
| `GET` | `/api/v1/exchanges/{exchange_id}/ticker/{symbol}` | Open | Fetch normalized ticker data for `{symbol}` from `{exchange_id}` |

### Example `curl` Requests

```bash
# 1. Check container readiness and runtime status
curl -fsS http://localhost:8000/health/ready
curl -fsS http://localhost:8000/api/v1/status

# 2. Run rolling Walk-Forward Optimization (works keylessly via synthetic fallback)
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -d '{"symbol": "BTC", "period": "4h", "in_sample_bars": 160, "out_of_sample_bars": 60, "initial_capital": 1000}' \
  http://localhost:8000/api/v1/backtest/optimize

# 3. Inspect supported CCXT exchanges
curl -fsS http://localhost:8000/api/v1/exchanges

# 4. Request Gemini 3.8 Flash structured JSON risk signal
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "interval": "4h", "execute": false}' \
  http://localhost:8000/api/v1/ai/signal

# 5. Place an OCO order with 200-bip (2.00%) trailing delta
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "take_profit_pct": 4.0, "stop_loss_pct": 2.0, "trailing_delta_bips": 200}' \
  http://localhost:8000/api/v1/orders/oco
```

---

## 9. Official 15-Tool MCP Server

The Model Context Protocol server (`src/mcp/server.py`) supports both local `stdio` and remote Streamable HTTP (`/mcp`).

### Client Configuration

**Option A — Local `stdio` (`claude_desktop_config.json` / `.cursor/mcp.json`):**

```json
{
  "mcpServers": {
    "binance-trading-bot": {
      "command": "python",
      "args": ["-m", "src.main", "--mode", "mcp"],
      "cwd": "/absolute/path/to/Binance-Trading-Bot",
      "env": {
        "BINANCE_KEY": "your_binance_api_key",
        "BINANCE_SECRET": "your_binance_secret",
        "GEMINI_API_KEY": "your_gemini_api_key"
      }
    }
  }
}
```

**Option B — Remote Streamable HTTP (`/mcp`):**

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

### All 15 MCP Tools

| Tool Name | Category | Key Inputs | Description |
| :--- | :--- | :--- | :--- |
| `get_bot_status` | Operations | None | Returns runtime mode, trading loop state, readiness flags, and coinlist count |
| `analyze_market` | Quantitative | `symbol`, `interval` | Computes Golden-Five indicators (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) |
| `interpret_signal_with_gemini` | AI (Gemini 3.8 Flash) | `symbol`, `interval`, `execute`, `usdt_amount` | Generates structured JSON risk assessment and optionally executes a gated spot order |
| `run_strategy_backtest` | Backtesting | `symbol`, `period`, `initial_capital`, `monthly_addition` | Simulates Golden-Five DCA strategy and returns ROI, win rate, drawdown, and Sharpe |
| `optimize_strategy_parameters` | Optimization | `symbol`, `period`, `in_sample_bars`, `out_of_sample_bars`, `initial_capital` | Runs rolling Walk-Forward In-Sample/OOS optimization and returns `recommended_params` |
| `get_wallet_balances` | Portfolio | None | Syncs Binance Spot wallet and returns asset balances + USDT valuations |
| `manage_coinlist` | Watchlist | `action` (`list`/`add`/`remove`), `symbol` | Reads or mutates the tracked symbol list in `.data/coinlist.txt` |
| `place_spot_order` | Execution | `symbol`, `side`, `quantity`, `usdt_amount` | Places an exchange-aligned Spot `BUY` or `SELL` market order |
| `manage_stop_loss` | Protection | `symbol`, `action` (`place`/`cancel`) | Places or cancels a `STOP_LOSS_LIMIT` sell order |
| `place_oco_order` | Protection | `symbol`, `take_profit_price`, `take_profit_pct`, `stop_price`, `trailing_delta_bips`, `quantity` | Places a Binance Spot OCO sell order with take-profit and trailing-delta BIPS protection |
| `get_pnl_ledger` | Ledger | `days`, `include_orders` | Queries realized PnL summary, open positions, and recent SQLAlchemy ledger orders |
| `get_risk_status` | Risk Guard | None | Returns daily equity drawdown, position limits, and circuit breaker state |
| `reset_circuit_breaker` | Risk Guard | `current_equity_usdt` | Resets a tripped `MAX_DAILY_DRAWDOWN_PCT` circuit breaker back to `ACTIVE` |
| `manage_websocket_streams` | Streams | `action` (`status`/`start`/`stop`), `symbols`, `interval` | Inspects, starts, or stops real-time kline and user-data WebSocket streams |
| `list_supported_exchanges` | Multi-Exchange | `exchange_id`, `symbol` | Lists all 5 supported CCXT spot exchanges or fetches a normalized ticker for an exchange |

For installation, `.env` configuration, Docker Compose, Dokploy, and CI/CD pipelines, continue to the [Deployment Guide](DEPLOYMENT.md).
