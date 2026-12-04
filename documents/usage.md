# Usage Guide

This guide covers Telegram ChatOps commands, the Golden-Five algorithmic trading strategy, trailing stop-loss protection, background scheduling, and operational troubleshooting.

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
| `CLOSE TRADE` | Gracefully stops the background trading loop (`STATE.is_trading = False`). Existing exchange `STOP_LOSS_LIMIT` orders remain intact |

> **Tip:** You can also inspect wallet balances, trigger Golden-Five or Gemini 3.8 Flash analysis, and start/stop the trading loop through the [REST API & MCP server](api-and-mcp.md).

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

### Exchange Filter & Trailing Stop-Loss Protection

- **Precision Rounding**: Market order quantities are truncated strictly to Binance's `LOT_SIZE` (`minQty` / `maxQty` / step precision), and stop-loss prices are rounded down to `PRICE_FILTER` (`tickSize`) to prevent `Filter failure: PRICE_FILTER` rejections.
- **Trailing Stop-Loss (`STOP_LOSS_RATE = 0.98`)**: After buying, the bot places a `STOP_LOSS_LIMIT` sell order 2% below current price. As price appreciates (`current_price * 0.98 > existing_stop_price`), the bot cancels the old stop-loss and trails it upward.
- **Minimum USDT Guard (`MIN_USDT_BALANCE = 10`)**: Dust balances below 10 USDT are skipped during trading evaluations.

---

## Background Scheduler

When running in `bot` or `all` mode (`src/bot/main.py`):

- **Hourly (`:00`)**: Recalculates watchlist performance changes and refreshes favorite candidates.
- **Daily (`00:00`)**: Updates wallet valuation and appends a daily portfolio snapshot to `.data/wallet_changes.csv`.

---

## Persistent Data & Logs

| Path | Contents |
| :--- | :--- |
| `.data/coinlist.txt` | Tracked base symbols (e.g., `BTC`, `ETH`, `BNB`) |
| `.data/favoritelist.csv` | Candidate buy symbols selected by watchlist ranking |
| `.data/wallet.csv` | Latest synced Binance Spot balances and USDT valuations |
| `.data/wallet_changes.csv` | Historical daily portfolio value & percent-change log |
| `.data/<COIN>_<PERIOD>.csv` | Cached OHLCV candle history |
| `logs/bot.log` | Application, trade execution, API, and error logs |

---

## Troubleshooting

- **Bot does not respond on Telegram**:
  - Verify `TELEGRAM_TOKEN` and `TELEGRAM_USER_ID` in `.env`.
  - Inspect `logs/bot.log` or `docker compose logs -f bot` for unauthorized user warnings or network errors.
- **Binance API errors (`Invalid API-key`, `Timestamp for this request`, `IP`)**:
  - Confirm Spot trading permissions are enabled on your Binance API key.
  - If IP restriction is enabled on Binance, add your server's outbound IPv4 address.
  - Time skew is handled automatically via `F_Get_Server_Time()` and `F_Find_Time_Gap()`.
- **HTTP `401` / `403` on `/api/v1` or `/mcp`**:
  - Ensure your request includes the `X-API-Key: <your_api_secret_key>` header matching `API_SECRET_KEY` in `.env`.
- **`/health/ready` fails**:
  - Confirm `/app/.data` and `/app/logs` are writable by `botuser` and required environment variables are set.
  - Check `curl -fsS http://localhost:8000/health/live` to distinguish process startup from readiness checks.
