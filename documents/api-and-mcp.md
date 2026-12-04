# API & MCP Reference

**Binance Trading Bot** exposes a versioned **FastAPI** control plane (`/api/v1` with 21 routes), container health probes (`/health/live`, `/health/ready`), **Gemini 3.8 Flash** structured JSON analysis, **Spot OCO + Trailing Delta (BIPS)** order execution, a **Daily Max Drawdown Circuit Breaker**, **SQLAlchemy 2.0 PnL Ledger** queries, **WebSocket Stream** controls, and an official **13-tool Model Context Protocol (MCP)** server supporting both `stdio` and **Streamable HTTP** (`/mcp`).

---

## Authentication (`X-API-Key`)

When `API_SECRET_KEY` is configured in `.env`, protected `/api/v1/*` endpoints and remote `/mcp` requests require the `X-API-Key` HTTP header:

```http
X-API-Key: your_api_secret_key_here
```

- Missing or invalid `X-API-Key` headers return HTTP `401 Unauthorized` (checked via constant-time comparison).
- When `API_SECRET_KEY` is left empty (e.g., during local keyless testing), API-key enforcement is bypassed so you can explore `/docs` immediately.
- Health endpoints (`/health/live` and `/health/ready`) never require authentication so Docker, Dokploy, and load balancers can probe container health safely.

---

## Health Probes & MCP Mount

| Method | Path | Auth | Expected Status | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | None | `200 OK` | Confirms the ASGI server event loop is alive |
| `GET` | `/health/ready` | None | `200 OK` / `503` | Verifies `DATA_DIR` writability and reports `mcp_mounted` status |
| `POST` | `/mcp` | `X-API-Key` (when set) | `200 OK` | Official MCP Streamable HTTP endpoint |

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
```

---

## REST API Endpoints (`/api/v1`)

### Operational, Portfolio & Watchlist

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/status` | Open | Returns `is_trading`, `binance_configured`, `testnet`, `gemini_configured`, and `mcp_mounted` |
| `POST` | `/api/v1/bot/start` | `X-API-Key` | Starts the background automated Golden-Five trading loop |
| `POST` | `/api/v1/bot/stop` | `X-API-Key` | Stops the automated trading loop gracefully |
| `GET` | `/api/v1/wallet` | Open | Syncs Binance Spot balances and returns asset records + `total_usdt` |
| `GET` | `/api/v1/coinlist` | `X-API-Key` | Lists symbols persisted in `.data/coinlist.txt` |
| `PUT` | `/api/v1/coinlist` | `X-API-Key` | Replaces the tracked watchlist symbols in `.data/coinlist.txt` |

### Quantitative Analysis, Gemini 3.8 Flash & Backtesting

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/market/{symbol}/analysis` | Open | Computes Golden-Five signals (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) for `{symbol}` (`?interval=1h`) |
| `POST` | `/api/v1/ai/signal` | `X-API-Key` | Evaluates `{symbol}` with **Gemini 3.8 Flash** structured JSON and optionally executes if `execute=true` |
| `POST` | `/api/v1/backtest` | Open | Runs the vectorized Golden-Five DCA backtest returning ROI, win rate, max drawdown, and Sharpe ratio |

### Spot Market, Stop-Loss & OCO Trailing-Delta (BIPS) Orders

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/orders/market` | `X-API-Key` | Places an exchange-aligned (`stepSize`, `minNotional`) Spot `BUY` or `SELL` market order |
| `POST` | `/api/v1/orders/stop-loss` | `X-API-Key` | Places a `STOP_LOSS_LIMIT` sell order for the current balance of `symbol` |
| `DELETE` | `/api/v1/orders/stop-loss/{symbol}` | `X-API-Key` | Cancels an active `STOP_LOSS_LIMIT` sell order for `{symbol}` |
| `POST` | `/api/v1/orders/oco` | `X-API-Key` | Places a Binance Spot OCO sell order combining a take-profit target with a stop-loss + **trailing delta (BIPS)** |
| `DELETE` | `/api/v1/orders/oco/{symbol}` | `X-API-Key` | Cancels an active Spot OCO order list for `{symbol}` |

#### OCO Trailing-Delta (BIPS) Parameters

Binance Spot OCO orders accept basis-point trailing stop deltas (`1 bip = 0.01%`, so `200` bips = `2.00%` trailing callback):

| Parameter / Env Var | Default | Meaning |
| :--- | :--- | :--- |
| `DEFAULT_TAKE_PROFIT_PCT` | `4.0` | Default take-profit percentage above current market price when an explicit `take_profit_price` / `take_profit_pct` is omitted |
| `DEFAULT_TRAILING_DELTA_BIPS` | `200` | Default trailing stop delta in basis points (`200` bips = `2.00%`) attached to the stop-loss leg of an OCO order |
| `trailing_delta_bips` | `DEFAULT_TRAILING_DELTA_BIPS` | Per-order override for trailing delta in basis points (BIPS) |
| `take_profit_pct` / `take_profit_price` | `DEFAULT_TAKE_PROFIT_PCT` | Limit-maker take-profit target above spot price |
| `stop_loss_pct` / `stop_price` | Derived from `STOP_LOSS_RATE` / risk config | Stop trigger price rounded down to `PRICE_FILTER` `tickSize` |

### PnL Ledger, Risk Circuit Breaker & WebSocket Streams

| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/ledger/pnl` | `X-API-Key` | Returns aggregated realized PnL, win rate, fees, open positions, and per-symbol breakdown (`?days=30`) |
| `GET` | `/api/v1/ledger/orders` | `X-API-Key` | Returns recent persisted orders from the SQLAlchemy 2.0 ledger (`?limit=50&symbol=BTCUSDT`) |
| `GET` | `/api/v1/risk/status` | `X-API-Key` | Returns daily equity snapshot, current drawdown %, `MAX_DAILY_DRAWDOWN_PCT`, and circuit-breaker status |
| `POST` | `/api/v1/risk/reset` | `X-API-Key` | Resets a tripped daily drawdown circuit breaker after operator review |
| `GET` | `/api/v1/streams/status` | `X-API-Key` | Returns WebSocket stream status (`stopped` / `public` / `authenticated`), subscribed streams, and message/reconnect counters |
| `POST` | `/api/v1/streams/start` | `X-API-Key` | Starts kline streams (and user-data stream when keys are configured and `include_user_stream=true`) |
| `POST` | `/api/v1/streams/stop` | `X-API-Key` | Stops all active `ThreadedWebsocketManager` streams cleanly |

---

### Example `curl` Requests

**1. Check runtime status & readiness:**

```bash
curl -fsS http://localhost:8000/health/ready
curl -fsS http://localhost:8000/api/v1/status
```

**2. Replace the tracked watchlist:**

```bash
curl -fsS -X PUT \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"coins": ["BTC", "ETH", "BNB", "SOL"]}' \
  http://localhost:8000/api/v1/coinlist
```

**3. Run Golden-Five technical analysis:**

```bash
curl -fsS "http://localhost:8000/api/v1/market/BTC/analysis?interval=4h"
```

**4. Request Gemini 3.8 Flash structured JSON risk signal:**

```bash
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "interval": "4h", "execute": false}' \
  http://localhost:8000/api/v1/ai/signal
```

**5. Place an OCO order with trailing delta (BIPS):**

```bash
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"symbol": "BTC", "take_profit_pct": 4.0, "stop_loss_pct": 2.0, "trailing_delta_bips": 200}' \
  http://localhost:8000/api/v1/orders/oco
```

**6. Inspect PnL ledger, risk circuit breaker, and WebSocket streams:**

```bash
curl -fsS -H "X-API-Key: $API_SECRET_KEY" "http://localhost:8000/api/v1/ledger/pnl?days=30"
curl -fsS -H "X-API-Key: $API_SECRET_KEY" http://localhost:8000/api/v1/risk/status
curl -fsS -H "X-API-Key: $API_SECRET_KEY" http://localhost:8000/api/v1/streams/status
```

---

## Official 13-Tool MCP Server

The Model Context Protocol (MCP) server exposes the bot's capabilities directly to AI assistants such as **Claude Desktop**, **Cursor**, and custom MCP-compatible agents.

### Transport Options

| Transport | Entrypoint | Authentication | Best For |
| :--- | :--- | :--- | :--- |
| `stdio` | `python -m src.main --mode mcp` | Local process environment | Local IDE & desktop assistants |
| Streamable HTTP | `POST /mcp` (port `8000`) | `X-API-Key` header (when set) | Docker, Dokploy, and remote multi-client access |

### Claude Desktop / Cursor Configuration (`stdio`)

Add to your `claude_desktop_config.json` or `.cursor/mcp.json`:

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

### Remote Streamable HTTP Configuration (`/mcp`)

When running in Docker Compose or Dokploy (`--mode all` or `--mode api`), point your MCP client to `/mcp`:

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

### Available MCP Tools (13 Tools)

| Tool Name | Category | Key Inputs | Description |
| :--- | :--- | :--- | :--- |
| `get_bot_status` | Operations | None | Returns runtime mode, trading loop flag, Binance/Gemini readiness, and coinlist count |
| `analyze_market` | Quantitative | `symbol`, `interval` | Evaluates Golden-Five indicators (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) |
| `interpret_signal_with_gemini` | AI (Gemini 3.8 Flash) | `symbol`, `interval`, `execute`, `usdt_amount` | Runs structured JSON risk assessment and optionally places a gated spot order |
| `run_strategy_backtest` | Backtesting | `symbol`, `period`, `initial_capital`, `monthly_addition` | Simulates Golden-Five DCA strategy and returns ROI, win rate, drawdown, and Sharpe |
| `get_wallet_balances` | Portfolio | None | Syncs Binance Spot wallet and returns asset balances + USDT valuations |
| `manage_coinlist` | Watchlist | `action` (`list`/`add`/`remove`), `symbol` | Reads or mutates the tracked symbol list in `.data/coinlist.txt` |
| `place_spot_order` | Execution | `symbol`, `side`, `quantity`, `usdt_amount` | Places an exchange-aligned Spot `BUY` or `SELL` market order |
| `manage_stop_loss` | Protection | `symbol`, `action` (`place`/`cancel`) | Places or cancels a `STOP_LOSS_LIMIT` sell order |
| `place_oco_order` | Protection | `symbol`, `take_profit_pct`, `stop_loss_pct`, `trailing_delta_bips`, `quantity` | Places a Binance Spot OCO order with take-profit and trailing-delta BIPS stop protection |
| `get_pnl_ledger` | Ledger | `days`, `limit`, `symbol` | Queries realized PnL metrics, open positions, and recent SQLAlchemy ledger orders |
| `get_risk_status` | Risk Guard | None | Returns current daily drawdown, position limits, and circuit breaker state |
| `reset_circuit_breaker` | Risk Guard | None | Resets a tripped `MAX_DAILY_DRAWDOWN_PCT` circuit breaker |
| `manage_websocket_streams` | Streams | `action` (`status`/`start`/`stop`), `symbols`, `interval`, `include_user_stream` | Starts, stops, or inspects real-time kline and user-data WebSocket streams |

---

## Security Best Practices for API & MCP

1. Generate a long, random `API_SECRET_KEY` (at least 32 bytes hex/base64) before exposing port `8000` publicly.
2. Always terminate TLS (HTTPS) in front of `/api/v1` and `/mcp` (handled automatically by Dokploy/Traefik).
3. Restrict Binance API permissions to Spot trading only — never enable withdrawals.
4. Keep `GEMINI_API_KEY`, `DATABASE_URL`, and `BINANCE_SECRET` out of client-side MCP JSON configs whenever connecting via remote `/mcp` so secrets stay isolated on your server.

For further reading, see the [Installation Guide](installation.md), [Dokploy Deployment Guide](dokploy-deployment.md), [Usage Guide](usage.md), [Security Policy](../SECURITY.md), and [Project README](../readme.md).
