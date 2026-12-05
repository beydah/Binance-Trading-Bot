# Security Policy & User Agreement

## Supported Versions

Security patches are applied to the latest `main` release of **Binance Trading Bot**. Keep your deployment and container image (`ghcr.io/beydah/binance-trading-bot:latest`) up to date.

| Version | Supported |
| :--- | :--- |
| Latest (`main`) | Yes |
| Older snapshots | No |

---

## Hardening Checklist for Operators

Because this software integrates with live cryptocurrency exchanges, Telegram bots, AI APIs, databases, and an HTTP/MCP control plane, follow these baseline protections:

1. **Exchange API Key Least Privilege**:
   - Enable **Reading** and **Spot Trading** only if automated execution is intended.
   - **Never enable withdrawals** on any API key (`BINANCE_KEY`, `EXCHANGE_API_KEY`) used by an automated bot.
   - Enable **IP Access Restrictions** whenever deploying on a VPS or Dokploy host with a static outbound IPv4 address.
   - Test new strategies on `BINANCE_TESTNET=true` or `EXCHANGE_SANDBOX=true` before committing live funds.
2. **Protect HTTP & MCP Endpoints (`X-API-Key`)**:
   - Configure a strong random `API_SECRET_KEY` (`32+` random bytes) in `.env` so protected `/api/v1/*` routes and remote `/mcp` requests enforce `X-API-Key` authentication (verified with constant-time `hmac.compare_digest`).
   - Always terminate HTTPS/TLS in front of public ports (for example, via Dokploy/Traefik).
3. **Restrict Telegram Access**:
   - Set `TELEGRAM_USER_ID` to your exact numeric Telegram user ID so messages from unauthorized users are rejected and logged.
4. **Secret Hygiene**:
   - Never commit `.env`, API keys, `EXCHANGE_PASSPHRASE`, `DATABASE_URL`, or `.data/` CSV/DB snapshots to Git.
   - Rotate `BINANCE_KEY`, `BINANCE_SECRET`, `EXCHANGE_API_KEY`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, and `API_SECRET_KEY` immediately if exposure is suspected.
5. **Non-Root Container Runtime**:
   - Use the provided [`Dockerfile`](/Dockerfile) and [`docker-compose.yml`](/docker-compose.yml), which run the Python application under unprivileged system user `botuser`.

---

## Reporting a Vulnerability

We take security disclosures seriously:

1. **Do NOT open a public GitHub issue** for security vulnerabilities.
2. Report findings privately via GitHub Security Advisories (when enabled on the repository) or directly to the maintainer with:
   - Affected component (`src/api`, `src/mcp`, `src/bot`, `src/trading`, `web/`, Docker configuration, etc.).
   - Clear reproduction steps or proof of concept.
   - Potential impact and any suggested remediation.

We aim to acknowledge vulnerability reports within **48 hours** and coordinate a patch before public disclosure.

---

## User Agreement & Financial Risk Disclaimer

### Risks of Loss

This software employs quantitative algorithms (`EMA`, `SMA`, `Golden Cross`, `RSI`, `StochRSI`), walk-forward parameter optimization, and optional AI risk scoring to analyze markets and execute spot orders. **Cryptocurrency trading involves substantial risk of financial loss and is not suitable for every investor.**

- **No Guarantee**: Past performance and backtest or walk-forward simulation metrics do not guarantee future results.
- **Market Volatility**: Digital asset markets are highly volatile; automated or OCO/stop-loss orders may incur slippage or losses during rapid downturns or flash crashes.
- **Technical Failures**: Network interruptions, exchange API downtime, rate limits, WebSocket disconnects, or software defects may prevent timely order placement or cancellation.

### Theft Prevention

- **Never share** `BINANCE_SECRET`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, or `API_SECRET_KEY`.
- **Verify code integrity**: Only deploy trusted releases from the official repository or signed GHCR builds.

### Not Investment Advice

This software is provided for **educational and research purposes only**. It does not constitute financial, investment, tax, or legal advice. By running this software, you accept full responsibility for all trading decisions and outcomes.

### License

This project is licensed under the **MIT License** (see [LICENSE](/LICENSE)). The software is provided `"AS IS"`, without warranty of any kind, express or implied.
