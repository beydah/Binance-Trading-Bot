# API & MCP Reference

**Binance Trading Bot** exposes a versioned **FastAPI** control plane (`/api/v1`), container health probes (`/health/live`, `/health/ready`), **Gemini 3.8 Flash** structured JSON analysis, and an official **Model Context Protocol (MCP)** server supporting both `stdio` and **Streamable HTTP** (`/mcp`).

---

## Authentication (`X-API-Key`)

All `/api/v1/*` endpoints and remote `/mcp` requests require the `X-API-Key` HTTP header matching the `API_SECRET_KEY` environment variable:

```http
X-API-Key: your_api_secret_key_here
```

- Missing or invalid `X-API-Key` headers return HTTP `401 Unauthorized` or `403 Forbidden`.
- Health endpoints (`/health/live` and `/health/ready`) do **not** require authentication so Docker, Dokploy, and load balancers can probe container health safely.

---

## Health Probes

| Method | Path | Expected Status | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | `200 OK` | Confirms the ASGI server event loop is alive |
| `GET` | `/health/ready` | `200 OK` / `503` | Verifies storage directories (`.data`, `logs`) and runtime dependencies are ready to serve traffic |

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
```

---

## REST API Endpoints (`/api/v1`)

### Operational & Portfolio Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/status` | Returns runtime mode, trading loop state (`is_trading`), and service availability |
| `GET` | `/api/v1/wallet` | Syncs and returns Spot asset balances and USDT valuations |
| `GET` | `/api/v1/coinlist` | Lists symbols in `.data/coinlist.txt` and current favorite buy candidates |
| `POST` | `/api/v1/coinlist` | Updates the tracked watchlist symbols |
| `POST` | `/api/v1/trade/start` | Starts the automated Golden-Five trading loop |
| `POST` | `/api/v1/trade/stop` | Stops the automated trading loop gracefully |

### Technical & Gemini 3.8 Flash Analysis Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/analysis/{symbol}` | Computes Golden-Five signals (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) for `{symbol}` |
| `POST` | `/api/v1/ai/analyze/{symbol}` | Runs Golden-Five analysis and enriches it with **Gemini 3.8 Flash** structured JSON risk & regime assessment |

### Example `curl` Requests

**1. Check runtime status:**

```bash
curl -fsS \
  -H "X-API-Key: $API_SECRET_KEY" \
  http://localhost:8000/api/v1/status
```

**2. Update the tracked watchlist:**

```bash
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"coins": ["BTC", "ETH", "BNB", "SOL"]}' \
  http://localhost:8000/api/v1/coinlist
```

**3. Run Golden-Five technical analysis:**

```bash
curl -fsS \
  -H "X-API-Key: $API_SECRET_KEY" \
  "http://localhost:8000/api/v1/analysis/BTC?timeframe=4h"
```

**4. Request Gemini 3.8 Flash structured JSON risk analysis:**

```bash
curl -fsS -X POST \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_SECRET_KEY" \
  -d '{"timeframe": "4h"}' \
  http://localhost:8000/api/v1/ai/analyze/BTC
```

**Sample Gemini 3.8 Flash JSON Response:**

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
    "rationale": "4/5 Golden-Five bullish alignment with short-term oscillator exhaustion inside an active bullish moving-average cross.",
    "warnings": [
      "Confirm 15m momentum before execution",
      "Enforce 2% trailing STOP_LOSS_LIMIT"
    ]
  }
}
```

---

## Official MCP Server

The Model Context Protocol (MCP) server exposes the bot's capabilities directly to AI assistants such as **Claude Desktop**, **Cursor**, and custom MCP-compatible agents.

### Transport Options

| Transport | Entrypoint | Authentication | Best For |
| :--- | :--- | :--- | :--- |
| `stdio` | `python -m src.main --mode mcp` | Local process environment | Local IDE & desktop assistants |
| Streamable HTTP | `POST /mcp` (port `8000`) | `X-API-Key` header | Docker, Dokploy, and remote multi-client access |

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

### Available MCP Tools

| Tool Name | Input Highlights | Description |
| :--- | :--- | :--- |
| `get_bot_status` | None | Returns current runtime mode, trading loop flag, and health status |
| `get_wallet_balances` | None | Syncs Binance Spot wallet and returns asset balances + USDT values |
| `manage_coinlist` | `action` (`list`/`set`/`add`/`drop`), `coins` | Reads or updates the watched symbol list in `.data/coinlist.txt` |
| `analyze_symbol` | `symbol`, `timeframe` | Evaluates Golden-Five indicators (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`) |
| `ai_risk_analysis` | `symbol`, `timeframe` | Invokes Gemini 3.8 Flash for structured JSON signal & risk commentary |
| `control_trading_loop` | `action` (`start`/`stop`) | Starts or stops automated trading loop execution |

---

## Security Best Practices for API & MCP

1. Generate a long, random `API_SECRET_KEY` (at least 32 bytes hex/base64) before exposing port `8000` publicly.
2. Always terminate TLS (HTTPS) in front of `/api/v1` and `/mcp` (handled automatically by Dokploy/Traefik).
3. Restrict Binance API permissions to Spot trading only — never enable withdrawals.
4. Keep `GEMINI_API_KEY` and `BINANCE_SECRET` out of client-side MCP JSON configs whenever connecting via remote `/mcp` so secrets stay isolated on your server.

For further reading, see the [Installation Guide](installation.md), [Dokploy Deployment Guide](dokploy-deployment.md), [Security Policy](../SECURITY.md), and [Project README](../readme.md).
