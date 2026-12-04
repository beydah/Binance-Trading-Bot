# Usage Guide

This guide covers Telegram ChatOps commands, the Golden-Five algorithmic trading strategy, Binance Spot OCO + Trailing Delta (BIPS) protection, the Daily Max Drawdown Circuit Breaker, Real-Time WebSocket stream modes, SQLAlchemy PnL Ledger persistence, and operational troubleshooting.

For HTTP endpoints and MCP tool calls, see the [API & MCP Reference](api-and-mcp.md).

---

## Telegram Commands

All Telegram messages are authenticated against `TELEGRAM_USER_ID` configured in `.env`. Messages from any other Telegram user ID are ignored and logged as unauthorized access attempts.

Command matching is case-insensitive (`src/bot/handlers.py`).

### Informational Commands

| Command | Description |
| :--- | :--- |
| `START` | Greets the authorized user and introduces the bot |
| `INFO` | Lists all supported operational commands |
| `HELP` | Prints command usage instructions and examples |
| `TRADE` | Displays strategy overview, configuration notes, and risk notice |

### Watchlist (Coinlist) Management

Interactive write commands enter a temporary state where your next message provides the payload. Send `/exit` or `exit` at any time to cancel write mode.

| Command | Description |
| :--- | :--- |
| `WRITE COINLIST` | Enter multi-line symbols (one per line, e.g. `BTC`, `ETH`, `SOL`) to replace the tracked coinlist and validate against Binance assets |
| `INSERT COINLIST` | Enter a single symbol to append to the watchlist |
| `DROP COINLIST` | Enter a symbol to remove from the watchlist |

### Wallet & Trade Control

| Command | Description |
| :--- | :--- |
| `ANALYSIS WALLET` | Fetches live Binance balances, updates `.data/wallet.csv`, computes 1/3/7/15/30-day portfolio changes, and updates `.data/wallet_changes.csv` |
| `OPEN TRADE` | Starts the background trading loop (`STATE.is_trading = True`) |
| `CLOSE TRADE` | Gracefully stops the background trading loop (`STATE.is_trading = False`). Existing exchange `STOP_LOSS_LIMIT` / OCO orders remain intact |

> **Tip:** You can also inspect wallet balances, trigger Golden-Five or Gemini 3.8 Flash analysis, run backtests, manage OCO/stop-loss orders, inspect the PnL ledger, control WebSocket streams, and reset the circuit breaker through the [REST API & MCP server](api-and-mcp.md).

---

## Trading Strategy: Golden-Five Engine

The core trading engine (`src/core/indicators.py` and `src/trading/strategy.py`) evaluates five technical signals in pure Pandas/NumPy:

1. **EMA (`MA_LENGTHS[0]`, 20-period)** — Compares recent close price against the exponential moving average (`+1` bullish, `-1` bearish).
2. **SMA (`MA_LENGTHS[1]`, 40-period)** — Compares recent close price against the simple moving average (`+1` bullish, `-1` bearish).
3. **Golden Cross (`MA_LENGTHS[2]` vs `MA_LENGTHS[3]`, 80 vs 160)** — Bullish (`+1`) when faster SMA is above slower SMA; bearish (`-1`) otherwise.
4. **RSI (`RSI_LENGTHS[1]`, 10-period)** — Oversold (`< 30` -> `+1`), overbought (`> 70` -> `-1`), neutral (`0`).
5. **StochRSI (`RSI_LENGTHS[0]`, 5-period)** — Oversold (`< 30` -> `+1`), overbought (`> 70` -> `-1`), neutral (`0`).

### Multi-Timeframe Signal Confirmation

- **Buy Threshold (`GOLDEN_FIVE_BUY_LIMIT = 4`)**: At least **4 of 5** signals must agree. Before executing a market buy on a favorite coin, the engine checks the `4h` timeframe (must not be a sell signal) and confirms with a `15m` buy signal.
- **Sell Threshold (`GOLDEN_FIVE_SELL_LIMIT = 4`)**: At least **4 of 5** bearish signals on the `15m` timeframe while `4h` is not in a strong buy state triggers an automated market exit after canceling any open stop-loss order.

---

## Order Protection: Trailing Stop-Loss & OCO + Trailing Delta (BIPS)

- **Exchange Precision Rounding (`src/core/calculations.py`)**: Market order quantities are truncated strictly to Binance's `LOT_SIZE` (`minQty`, `maxQty`, `stepSize`) and checked against `NOTIONAL` / `MIN_NOTIONAL`. Stop and take-profit prices are rounded down to `PRICE_FILTER` (`tickSize`).
- **Trailing `STOP_LOSS_LIMIT` (`STOP_LOSS_RATE = 0.98`)**: After buying, the strategy can place a `STOP_LOSS_LIMIT` sell order 2% below current price and ratchet it upward as price appreciates (`current_price * 0.98 > existing_stop_price`).
- **Spot OCO + Trailing Delta (BIPS)**:
  - Combines a limit-maker **take-profit** leg (`DEFAULT_TAKE_PROFIT_PCT = 4.0`, i.e., +4.0% above current price) with a protective **stop-loss** leg using a Binance trailing delta in basis points (`DEFAULT_TRAILING_DELTA_BIPS = 200`, where `1 bip = 0.01%`, so `200` bips = `2.00%`).
  - Place or cancel OCO orders via REST (`POST /api/v1/orders/oco`, `DELETE /api/v1/orders/oco/{symbol}`) or MCP (`place_oco_order`).
- **Minimum USDT Guard (`MIN_USDT_BALANCE = 10`)**: Dust balances below 10 USDT are skipped during trading evaluations.

---

## Risk Guardrails & Daily Max Drawdown Circuit Breaker

Configured in `.env` (`src/config.py`) and persisted across restarts in the `daily_equity` ledger table:

| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `MAX_DAILY_DRAWDOWN_PCT` | `3.0` | Trips the daily circuit breaker and blocks new entries if intraday equity drawdown exceeds 3.0% from daily starting/peak equity |
| `MAX_SINGLE_POSITION_PCT` | `25.0` | Caps single-asset exposure at 25.0% of portfolio equity |
| `MAX_OPEN_POSITIONS` | `5` | Limits simultaneous open positions to 5 |

- Inspect current drawdown, peak equity, and breaker state via `GET /api/v1/risk/status` or MCP `get_risk_status`.
- Reset a tripped breaker intentionally after reviewing market conditions via `POST /api/v1/risk/reset` or MCP `reset_circuit_breaker`.

---

## Real-Time WebSocket Stream Modes

`RealtimeStreamManager` (`src/services/websocket_service.py`) uses `python-binance`'s `ThreadedWebsocketManager` and operates in three states:

| Mode | Trigger | Behavior |
| :--- | :--- | :--- |
| `stopped` | Default when `ENABLE_WEBSOCKET=false` or after `stop` | Rest-only polling; no active sockets |
| `public` | Started without Binance API keys (or `include_user_stream=false`) | Subscribes to `<symbol>@kline_<interval>` streams and populates the fresh-price cache (`get_ticker_price()` checks WebSocket cache first) |
| `authenticated` | Started with `BINANCE_KEY`/`BINANCE_SECRET` and `include_user_stream=true` | Subscribes to kline streams **plus** the Binance user-data stream (`outboundAccountPosition` live balances & `executionReport` auto-recorded to the PnL ledger on `FILLED` orders) |

- **Watchdog Reconnection**: If no kline or user-data message arrives within `WS_STALE_TIMEOUT_SECONDS` (default `90`), `check_watchdog()` automatically stops and restarts the subscribed streams and increments `reconnect_count`.
- Manage streams dynamically at runtime via `GET /api/v1/streams/status`, `POST /api/v1/streams/start`, `POST /api/v1/streams/stop`, or MCP `manage_websocket_streams`.

---

## SQLAlchemy 2.0 PnL Ledger & CSV Persistence

Every trade logged through `storage.save_trade()` (and filled WebSocket `executionReport` events) mirrors automatically into the **SQLAlchemy 2.0 PnL Ledger** (`src/data/database.py`, `src/data/ledger.py`):

- **Database Backend (`DATABASE_URL`)**:
  - When `DATABASE_URL` is blank, defaults to **SQLite in WAL mode** (`PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA foreign_keys=ON;`) at `.data/trading_bot.db`.
  - When `DATABASE_URL` is set to a PostgreSQL DSN (`postgresql://...` or `postgres://...`), connects with `pool_pre_ping=True`.
- **Ledger Tables**:
  - `orders` — Order execution & placement audit trail (`exchange_order_id`, `order_list_id`, `order_type`, `stop_price`, `take_profit_price`, `trailing_delta_bips`, `fee_usdt`).
  - `positions` — Running weighted-average entry cost, open quantity, realized PnL, and total fees per symbol.
  - `realized_pnl` — Closed-trade gross/net PnL and return % generated on `FILLED` sell executions.
  - `daily_equity` — UTC daily starting/peak/current equity and circuit-breaker state.

### Persistent Files & Logs

| Path | Contents |
| :--- | :--- |
| `.data/trading_bot.db` | Default SQLite WAL database (when `DATABASE_URL` is empty) |
| `.data/coinlist.txt` | Tracked base symbols (e.g., `BTC`, `ETH`, `BNB`) |
| `.data/favoritelist.csv` | Candidate buy symbols selected by watchlist ranking |
| `.data/trades.csv` | Append-only trade execution log (mirrored to SQLAlchemy `orders` ledger) |
| `.data/wallet.csv` | Latest synced Binance Spot balances and USDT valuations |
| `.data/wallet_changes.csv` | Historical daily portfolio value & percent-change log |
| `.data/<COIN>_<PERIOD>.csv` | Cached OHLCV candle history |
| `logs/bot.log` | Application, trade execution, API, and error logs |

---

## Background Scheduler

When running in `bot` or `all` mode (`src/bot/main.py`):

- **Hourly (`:00`)**: Recalculates watchlist performance changes and refreshes favorite candidates.
- **Daily (`00:00`)**: Updates wallet valuation and appends a daily portfolio snapshot to `.data/wallet_changes.csv`.

---

## Troubleshooting

- **Bot does not respond on Telegram**:
  - Verify `TELEGRAM_TOKEN` and `TELEGRAM_USER_ID` in `.env`.
  - Inspect `logs/bot.log` or `docker compose logs -f bot` for unauthorized user warnings or network errors.
- **Binance API errors (`Invalid API-key`, `Timestamp for this request`, `IP`)**:
  - Confirm Spot trading permissions are enabled on your Binance API key.
  - If IP restriction is enabled on Binance, add your server's outbound IPv4 address.
  - Time skew is handled automatically via `F_Get_Server_Time()` and `F_Find_Time_Gap()`.
- **HTTP `401` on `/api/v1` or `/mcp`**:
  - Ensure your request includes the `X-API-Key: <your_api_secret_key>` header matching `API_SECRET_KEY` in `.env`.
- **Automated buys are blocked**:
  - Check `GET /api/v1/risk/status` (or MCP `get_risk_status`) to see if `MAX_DAILY_DRAWDOWN_PCT` tripped the circuit breaker.
- **`/health/ready` fails**:
  - Confirm `/app/.data` and `/app/logs` are writable by `botuser` and required environment variables are set.
  - Check `curl -fsS http://localhost:8000/health/live` to distinguish process startup from readiness checks.
