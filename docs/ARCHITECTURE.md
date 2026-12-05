# System Architecture, Strategy Engine & API/MCP Reference

This document consolidates the core architecture, quantitative trading algorithms, **Walk-Forward Parameter Optimizer**, **CCXT 5-Exchange Adapter**, **SQLAlchemy 2.0 PnL Ledger**, **Modern `websockets.asyncio.client.connect` Stream Engine**, **Prometheus, Grafana & OpenTelemetry Observability Pipeline**, **Telegram ChatOps Usage Guide**, and the complete **27-route REST API + 17-tool MCP Reference** for **Binance Trading Bot**.

---

## 1. System Architecture

The platform separates interactive interfaces, an authenticated HTTP/MCP transport boundary, deterministic quantitative strategy + risk management, observability instrumentation, and exchange/database adapters:

```mermaid
flowchart TB
    subgraph Surfaces["User & Agent Surfaces"]
        WebUI["Next.js 16 Zinc Control Plane (web/)<br/>Sidebar · Breadcrumb · NumberFlow · 4 Views"]
        TG["Telegram ChatOps<br/>(TELEGRAM_USER_ID gated)"]
        MCP["MCP Clients (Claude Desktop / Cursor)<br/>stdio or Streamable HTTP /mcp"]
        REST["Automation & Prometheus Scraper<br/>(X-API-Key / Bearer header)"]
    end

    subgraph ControlPlane["Authenticated Control Plane & Runtime Orchestrator (src/main.py)"]
        AuthBoundary["ASGI Auth Boundary (src/api/app.py & routes.py)<br/>Constant-time secrets.compare_digest on /mcp, /metrics, /api/v1/*"]
        FastAPI["FastAPI Control Plane<br/>27 /api/v1/* routes + /metrics + /health/{live,ready}"]
        MCPServer["Official 17-Tool MCP Server<br/>(src/mcp/server.py)"]
        BotLoop["Telegram Handlers & Scheduler<br/>(src/bot/main.py)"]
    end

    subgraph Quantitative["Strategy, Optimization, Risk, AI & Telemetry"]
        Indicators["Pure Pandas/NumPy Golden-Five<br/>(src/core/indicators.py)"]
        Strategy["Multi-Timeframe Strategy & DCA Backtester<br/>(src/trading/strategy.py)"]
        Optimizer["Walk-Forward Grid Optimizer<br/>(src/trading/optimizer.py)"]
        RiskMgr["Risk Guard & Circuit Breaker<br/>(src/trading/risk_manager.py)"]
        Gemini["Gemini 3.8 Flash JSON Risk Engine<br/>(src/ai/gemini_service.py)"]
        Telemetry["Observability Pipeline<br/>(src/services/telemetry.py: Prometheus + OTel)"]
    end

    subgraph Infrastructure["Exchanges, Streams & Persistence"]
        BinanceSvc["Binance Spot Service & Filters<br/>(src/services/binance_service.py, trading_service.py)"]
        CCXT["CCXT 5-Exchange Adapter<br/>(src/services/exchange_adapter.py)"]
        Streams["RealtimeStreamManager + ModernBinanceWebsocketClient<br/>(src/services/websocket_service.py · websockets.asyncio.client.connect)"]
        Ledger["SQLAlchemy 2.0 Ledger<br/>(SQLite WAL / PostgreSQL)"]
        CSV["Path-Safe CSV & Watchlist Store<br/>(.data/ is_relative_to guard & logs/bot.log)"]
    end

    WebUI --> AuthBoundary
    REST --> AuthBoundary
    MCP --> AuthBoundary
    TG --> BotLoop

    AuthBoundary --> FastAPI
    AuthBoundary --> MCPServer

    FastAPI --> Strategy
    FastAPI --> Optimizer
    FastAPI --> RiskMgr
    FastAPI --> Gemini
    FastAPI --> Streams
    FastAPI --> Ledger
    FastAPI --> CCXT
    FastAPI --> Telemetry

    MCPServer --> Strategy
    MCPServer --> Optimizer
    MCPServer --> RiskMgr
    MCPServer --> Gemini
    MCPServer --> Streams
    MCPServer --> Ledger
    MCPServer --> CCXT
    MCPServer --> Telemetry

    BotLoop --> Strategy
    Strategy --> Indicators
    Strategy --> RiskMgr
    Optimizer --> Indicators
    Strategy --> BinanceSvc
    Strategy --> Telemetry
    BinanceSvc --> Streams
    Streams --> Ledger
    Streams --> Telemetry
    Strategy --> Ledger
    Strategy --> CSV
    RiskMgr --> Ledger
    RiskMgr --> Telemetry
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
- **Smart Execution & Slippage Modeling (`run_backtest`, `tests/test_trailing_and_slippage.py`)**:
  - **Rising Ratchet Trailing Stop-Loss (`trailing_stop_pct`, default recommended `8.0%` via `DEFAULT_RECOMMENDED_TRAILING_STOP_PCT`)**: Checks stop breach conservatively against intrabar `low` before updating `highest_since_entry`, ratchets `current_trailing_stop` strictly upward, and fills gap-downs at `min(open, current_trailing_stop)`.
  - **Descending Trailing-Buy Entry Delay (`trailing_buy_pct`, `entry_delay_bars`, `smart_execution`)**: When `smart_execution=True` (or explicit parameters are set; recommended defaults `trailing_buy_pct=0.75%`, `entry_delay_bars=3`), a `BUY` signal enters a pending window that trails downward (`lowest_since_signal * (1 + trailing_buy_pct / 100)`) and triggers either on an intrabar rebound (`max(open, buy_trigger)`) or upon reaching `entry_delay_bars`, reporting `trailing_stop_exits` and `avg_entry_improvement_bps`.
  - **Configurable `slippage_bps`**: Applies symmetric basis-point execution slippage (`>= 0`) on buys/sells in both `run_backtest` and the Walk-Forward Optimizer (`POST /api/v1/backtest`, `POST /api/v1/backtest/optimize`, MCP `run_strategy_backtest`, and `optimize_strategy_parameters`).

---

## 3. Walk-Forward Parameter Optimizer

The walk-forward engine (`src/trading/optimizer.py`) eliminates curve-fitting and look-ahead bias across historical or synthetic OHLCV candles:

- **Default Search Grid (`DEFAULT_PARAM_GRID`)**:
  - `fast_ma`: `[12, 20, 30]`
  - `slow_ma`: `[50, 80, 120]` (enforces `fast_ma < slow_ma`)
  - `rsi_buy`: `[25, 30, 35]`
  - `rsi_sell`: `[65, 70, 75]` (enforces `rsi_buy < rsi_sell`)
- **Causal Lagged Execution & Slippage**: Every simulation executes `signal.shift(1)` inside `_simulate_strategy_window()` so decisions computed at bar `t - 1` apply strictly to return `(t - 1 -> t)`. Configurable `slippage_bps` (plus optional `smart_execution`, `trailing_stop_pct`, `trailing_buy_pct`, and `entry_delay_bars` forwarded by `run_walk_forward_optimization`) deducts realistic per-trade execution costs monotonically across In-Sample and Out-of-Sample folds.
- **Rolling In-Sample / Out-of-Sample Folds**:
  - Optimizes parameters on `[is_start : is_end]` ranked by annualized Sharpe Ratio (tie-broken by ROI %).
  - Pre-warms causal indicators across `[is_start : oos_end]` and evaluates exclusively on blind Out-of-Sample bars `[is_end : oos_end]`.
  - Produces `parameter_stability_score` (`[0.0, 1.0]`, measuring cross-fold dispersion of chosen parameters), `recommended_params`, per-fold metrics, and a stitched `oos_equity_curve`.
- **Keyless Synthetic Fallback**: When exchange data is unavailable (`BINANCE_KEY` unset or offline showcase), `generate_synthetic_candles()` produces deterministic multi-frequency sinusoidal + stochastic OHLCV candles (`data_source: "synthetic_demo"`).
- **API DoS Guardrails**: `POST /api/v1/backtest/optimize` rejects custom `param_grid` payloads exceeding **64 combinations** or implied/requested **10 folds** with HTTP `422`.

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

### Multi-Asset Portfolio VaR, CVaR & Correlation (`calculate_portfolio_var`)

`PortfolioRiskManager.calculate_portfolio_var()` (`src/trading/risk_manager.py`) quantifies multi-asset spot portfolio tail risk across up to `12` symbols using either historical market/CSV candles or caller-supplied `price_series_by_symbol`:

- **Correlation & Covariance**: Computes log returns across aligned lookback bars (`3..1000`), a symmetric Pearson correlation matrix (`correlation_matrix`), and a sample covariance matrix (`covariance_matrix`).
- **Parametric & Historical VaR / CVaR**: Reports 1-day or multi-day (`horizon_days` 1..365) 95% and 99% Value at Risk (`var_95_pct`, `var_95_usdt`, `var_99_pct`, `var_99_usdt`) and Expected Shortfall / CVaR (`cvar_95_pct`, `cvar_95_usdt`, `cvar_99_pct`, `cvar_99_usdt`) alongside `diversification_benefit_pct` and `diversification_savings_usdt`.
- **Interfaces, Telemetry & Next.js `RiskView` Bridge**: Exposed via `GET /api/v1/risk/var`, `POST /api/v1/risk/var`, and MCP `calculate_portfolio_var`, updating the Prometheus gauge `bot_portfolio_var_95_pct`. On the frontend, `web/src/lib/api-client.ts` (`loadDashboardBundle()` and `fetchLivePortfolioVar()`) streams live `/api/v1/risk/var` payloads—authenticating via `NEXT_PUBLIC_API_KEY` (`X-API-Key`) when configured—directly into the Next.js `RiskView` (`web/src/components/views/risk-view.tsx`) correlation matrix and VaR/CVaR panels, falling back gracefully to deterministic demo data offline.

---

## 6. Real-Time WebSocket Streams, SQLAlchemy 2.0 Ledger & Observability Pipeline

### WebSocket Stream Modes & Asyncio Engine (`src/services/websocket_service.py`)

`RealtimeStreamManager` uses `ModernBinanceWebsocketClient` built directly on `websockets.asyncio.client.connect` (eliminating legacy `ThreadedWebsocketManager` deprecation warnings) inside a dedicated background event loop thread (`binance-modern-ws`). It connects via Binance's combined `/stream?streams=...` endpoint with configurable `ping_interval` / `ping_timeout`, exponential-backoff reconnection, stream subscription coalescing, and automatic `listenKey` keepalive (`_keepalive_loop`).

| Mode | Trigger | Behavior |
| :--- | :--- | :--- |
| `stopped` | `ENABLE_WEBSOCKET=false` or `stop_streams()` | REST polling only; zero active sockets |
| `public` | Started without API keys or `include_user_stream=false` | Subscribes to `<symbol>@kline_<interval>` streams and populates the live price cache |
| `authenticated` | Started with `BINANCE_KEY`/`BINANCE_SECRET` and `include_user_stream=true` | Subscribes to klines **plus** user-data stream (`outboundAccountPosition` & `executionReport` auto-recorded to the PnL ledger on `FILLED` orders) |

If no message arrives within `WS_STALE_TIMEOUT_SECONDS` (default `90`), `check_watchdog()` restarts streams automatically and increments `reconnect_count` (and `bot_ws_reconnects_total`).

### SQLAlchemy 2.0 Ledger (`src/data/database.py`, `src/data/ledger.py`)

- **Backend Selection**: Blank `DATABASE_URL` defaults to **SQLite in WAL mode** (`PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA foreign_keys=ON;`) at `.data/trading_bot.db`. Setting `DATABASE_URL` to `postgresql://...` or `postgres://...` enables PostgreSQL with `pool_pre_ping=True`.
- **Tables**:
  - `orders` — Order placement and execution audit trail (`exchange_order_id`, `order_list_id`, `order_type`, `stop_price`, `take_profit_price`, `trailing_delta_bips`, `fee_usdt`).
  - `positions` — Weighted-average cost basis, open quantity, realized PnL, and cumulative fees per symbol.
  - `realized_pnl` — Closed-trade gross/net PnL and return % emitted on `FILLED` sell executions.
  - `daily_equity` — UTC daily starting/peak/current equity and circuit-breaker status.
- **CSV Mirror Files (`.data/` & `logs/`)**: `coinlist.txt`, `favoritelist.csv`, `trades.csv`, `wallet.csv`, `wallet_changes.csv`, `<COIN>_<PERIOD>.csv`, and `logs/bot.log` (all `.data/` file writes pass through `_safe_data_path()` enforcing `is_relative_to(DATA_DIR)`).

### Observability Pipeline (`src/services/telemetry.py`)

`src/services/telemetry.py` unifies Prometheus metrics and OpenTelemetry distributed tracing without requiring an external collector for local or CI execution:

- **Prometheus Registry (`TELEMETRY_REGISTRY`)**:
  - `bot_http_requests_total` (`method`, `route`, `status_code`) & `bot_http_request_duration_seconds` (`method`, `route`) — recorded by `record_http_telemetry` ASGI middleware using normalized route templates (`request.scope["route"].path` or `"unmatched"`) to guarantee low label cardinality.
  - `bot_order_executions_total` (`symbol`, `side`, `order_type`, `status`) & `bot_order_latency_seconds` (`order_type`).
  - `bot_ws_reconnects_total` (`stream_type`) & `bot_ws_active_streams` (`stream_type`).
  - `bot_daily_drawdown_pct`, `bot_circuit_breaker_tripped`, & `bot_portfolio_var_95_pct`.
  - `bot_gemini_requests_total` (`model`, `outcome`) & `bot_gemini_latency_seconds` (`model`).
- **Prebuilt Prometheus & Grafana Stack (`deploy/` & `--profile observability`)**:
  - [`deploy/prometheus/prometheus.yml`](/deploy/prometheus/prometheus.yml) provides a 15-second scrape configuration targeting `bot:8000` on `/metrics`.
  - [`deploy/grafana/binance-bot-dashboard.json`](/deploy/grafana/binance-bot-dashboard.json) and auto-provisioning manifests under `deploy/grafana/provisioning/` ([`prometheus.yml`](/deploy/grafana/provisioning/datasources/prometheus.yml), [`dashboards.yml`](/deploy/grafana/provisioning/dashboards/dashboards.yml)) power Grafana `11.3.1` (`Trading Bot` folder) visualizing circuit breaker state, daily drawdown, portfolio VaR, WebSocket stream health, HTTP request rates/latency, order executions, and Gemini AI metrics.
  - Run `docker compose --profile observability up -d` to launch `prometheus` (`:9090`) and auto-provisioned `grafana` (`:3001`, container port `3000`) alongside `bot` (`:8000`).
- **Exposition & Snapshot Endpoints**:
  - `GET /metrics` returns Prometheus exposition format (`CONTENT_TYPE_LATEST`) via `render_prometheus_metrics()`, or HTTP `404` when `METRICS_ENABLED=false`.
  - `GET /api/v1/telemetry` and MCP `get_telemetry_summary` return `get_telemetry_snapshot()`, serializing metric families and recent spans.
- **OpenTelemetry `TracerProvider` & `BoundedInMemorySpanExporter`**:
  - Configures `Resource({"service.name": OTEL_SERVICE_NAME})` (default `binance-trading-bot`).
  - When `OTEL_EXPORTER_OTLP_ENDPOINT` is unset, attaches `SimpleSpanProcessor(BoundedInMemorySpanExporter(max_spans=256))`, capping memory usage deterministically.
  - When `OTEL_EXPORTER_OTLP_ENDPOINT` is set, attempts to load `OTLPSpanExporter` (HTTP or gRPC) with `BatchSpanProcessor`; if `opentelemetry-exporter-otlp` is not installed, logs a warning and falls back gracefully to `BoundedInMemorySpanExporter`.
  - Wrap critical operations with `trace_operation(name, attributes)` to capture trace/span IDs, duration, status, and recorded exceptions.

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

## 8. Complete REST API Reference (`/api/v1`) & Auth Boundary

When `API_SECRET_KEY` is non-empty in `.env`, the ASGI security boundary protects **`/mcp` (and `/mcp/*`), `/metrics`, and all 27 `/api/v1/*` routes** using constant-time `secrets.compare_digest` comparison:

```http
X-API-Key: your_api_secret_key_here
```

`Authorization: Bearer your_api_secret_key_here` is also accepted by both `enforce_mcp_auth` (`src/api/app.py`) and `verify_api_key` (`src/api/routes.py`).

- Missing or invalid credentials return `401 Unauthorized`.
- Leaving `API_SECRET_KEY` empty allows keyless local testing via `/docs` and the Next.js Zinc Control Plane.
- Health probes (`/health/live`, `/health/ready`) are always unauthenticated.
- CORS origins are parsed from `CORS_ALLOWED_ORIGINS` (default `http://localhost:3000,http://127.0.0.1:3000`); specifying `*` disables `allow_credentials`.

### Health, Metrics & MCP Mount Endpoints

| Method | Path | Auth | Expected Status | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | None | `200 OK` | Confirms ASGI event loop responsiveness |
| `GET` | `/health/ready` | None | `200 OK` / `503` | Verifies `DATA_DIR` writability and reports `mcp_mounted` |
| `GET` | `/metrics` | `X-API-Key` / `Bearer` (when set) | `200 OK` / `404` | Prometheus metrics exposition (`404` if `METRICS_ENABLED=false`) |
| `POST` | `/mcp` | `X-API-Key` / `Bearer` (when set) | `200 OK` | Official MCP Streamable HTTP endpoint (`enforce_mcp_auth` ASGI middleware) |

### All 27 `/api/v1` Routes

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/status` | `X-API-Key` | Runtime state (`is_trading`, `binance_configured`, `testnet`, `gemini_configured`, `mcp_mounted`) |
| `GET` | `/api/v1/telemetry` | `X-API-Key` | JSON snapshot of Prometheus metric families and recent bounded OpenTelemetry spans |
| `POST` | `/api/v1/bot/start` | `X-API-Key` | Start background automated Golden-Five trading loop |
| `POST` | `/api/v1/bot/stop` | `X-API-Key` | Gracefully stop background trading loop |
| `GET` | `/api/v1/market/{symbol}/analysis` | `X-API-Key` | Compute Golden-Five indicators (`?interval=1h`) for `{symbol}` |
| `POST` | `/api/v1/ai/signal` | `X-API-Key` | Evaluate `{symbol}` via Gemini 3.8 Flash structured JSON (`execute=false` default) |
| `POST` | `/api/v1/backtest` | `X-API-Key` | Run vectorized Golden-Five DCA backtest (ROI, win rate, drawdown, Sharpe) |
| `POST` | `/api/v1/backtest/optimize` | `X-API-Key` | Run rolling Walk-Forward In-Sample/OOS optimization for `{symbol}` (capped at 64 combos / 10 folds) |
| `GET` | `/api/v1/wallet` | `X-API-Key` | Sync Binance Spot balances and USDT valuations |
| `GET` | `/api/v1/coinlist` | `X-API-Key` | List symbols persisted in `.data/coinlist.txt` |
| `PUT` | `/api/v1/coinlist` | `X-API-Key` | Replace tracked watchlist symbols in `.data/coinlist.txt` |
| `POST` | `/api/v1/orders/market` | `X-API-Key` | Place exchange-aligned Spot `BUY` or `SELL` market order |
| `POST` | `/api/v1/orders/stop-loss` | `X-API-Key` | Place a `STOP_LOSS_LIMIT` sell order for `{symbol}` |
| `DELETE` | `/api/v1/orders/stop-loss/{symbol}` | `X-API-Key` | Cancel an active `STOP_LOSS_LIMIT` order for `{symbol}` |
| `POST` | `/api/v1/orders/oco` | `X-API-Key` | Place Spot OCO sell order with take-profit and `trailing_delta_bips` |
| `DELETE` | `/api/v1/orders/oco/{symbol}` | `X-API-Key` | Cancel an active Spot OCO order list for `{symbol}` |
| `GET` | `/api/v1/ledger/pnl` | `X-API-Key` | Query realized PnL summary, win rate, fees, and open positions (`?days=30`) |
| `GET` | `/api/v1/ledger/orders` | `X-API-Key` | Query recent order executions (`?limit=50&symbol=BTCUSDT`) |
| `GET` | `/api/v1/risk/status` | `X-API-Key` | Inspect daily equity snapshot, drawdown %, and circuit breaker state |
| `POST` | `/api/v1/risk/reset` | `X-API-Key` | Reset a tripped daily drawdown circuit breaker back to `ACTIVE` |
| `GET` | `/api/v1/risk/var` | `X-API-Key` | Compute multi-asset Pearson correlation and parametric/historical VaR & CVaR |
| `POST` | `/api/v1/risk/var` | `X-API-Key` | Compute custom or market-data portfolio VaR/CVaR and correlation matrix |
| `GET` | `/api/v1/streams/status` | `X-API-Key` | Inspect WebSocket stream mode (`stopped`/`public`/`authenticated`) and counters |
| `POST` | `/api/v1/streams/start` | `X-API-Key` | Start Binance kline and optional user-data WebSocket streams |
| `POST` | `/api/v1/streams/stop` | `X-API-Key` | Stop active `ModernBinanceWebsocketClient` streams cleanly |
| `GET` | `/api/v1/exchanges` | `X-API-Key` | List all 5 supported CCXT spot exchange adapters and metadata |
| `GET` | `/api/v1/exchanges/{exchange_id}/ticker/{symbol}` | `X-API-Key` | Fetch normalized ticker data for `{symbol}` from `{exchange_id}` |

### Example `curl` Requests

```bash
# 1. Check container readiness and runtime status
curl -fsS http://localhost:8000/health/ready
curl -fsS -H "X-API-Key: $API_SECRET_KEY" http://localhost:8000/api/v1/status

# 2. Scrape Prometheus metrics & fetch JSON telemetry snapshot
curl -fsS -H "X-API-Key: $API_SECRET_KEY" http://localhost:8000/metrics
curl -fsS -H "X-API-Key: $API_SECRET_KEY" http://localhost:8000/api/v1/telemetry

# 3. Run rolling Walk-Forward Optimization (works keylessly via synthetic fallback)
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "period": "4h", "in_sample_bars": 160, "out_of_sample_bars": 60, "initial_capital": 1000}' \
  http://localhost:8000/api/v1/backtest/optimize

# 4. Inspect supported CCXT exchanges
curl -fsS -H "X-API-Key: $API_SECRET_KEY" http://localhost:8000/api/v1/exchanges

# 5. Request Gemini 3.8 Flash structured JSON risk signal
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "interval": "4h", "execute": false}' \
  http://localhost:8000/api/v1/ai/signal

# 6. Place an OCO order with 200-bip (2.00%) trailing delta
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "take_profit_pct": 4.0, "stop_loss_pct": 2.0, "trailing_delta_bips": 200}' \
  http://localhost:8000/api/v1/orders/oco
```

---

## 9. Official 17-Tool MCP Server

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

### All 17 MCP Tools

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
| `calculate_portfolio_var` | Risk Guard | `symbols`, `weights`, `portfolio_value_usdt`, `horizon_days`, `period`, `lookback_bars`, `price_series_by_symbol` | Computes multi-asset Pearson correlation, parametric/historical VaR & CVaR, and diversification benefit |
| `manage_websocket_streams` | Streams | `action` (`status`/`start`/`stop`), `symbols`, `interval` | Inspects, starts, or stops real-time kline and user-data WebSocket streams |
| `list_supported_exchanges` | Multi-Exchange | `exchange_id`, `symbol` | Lists all 5 supported CCXT spot exchanges or fetches a normalized ticker for an exchange |
| `get_telemetry_summary` | Observability | None | Returns JSON summary of collected Prometheus metrics and bounded OpenTelemetry spans |

For installation, `.env` configuration, Prometheus scraping, Docker Compose, Dokploy, and CI/CD pipelines, continue to the [Deployment Guide](DEPLOYMENT.md).
