# Security Policy

## Supported Versions

Security patches are applied to the latest `main` release of **Binance Trading Bot**. Always keep your deployment up to date.

| Version | Supported |
| :--- | :--- |
| Latest (`main`) | :white_check_mark: |
| Older snapshots | :x: |

---

## Hardening Checklist for Operators

Because this software interacts with live exchange accounts, Telegram bots, AI APIs, and an HTTP/MCP control plane, follow these baseline protections:

1. **Binance API Key Least Privilege**:
   - Enable **Enable Reading** and **Enable Spot & Margin Trading** only if automated trading is intended.
   - **Never enable withdrawals** on an API key used by an automated bot.
   - Enable **IP Access Restrictions** whenever running from a VPS or Dokploy host with a static IP.
2. **Protect HTTP & MCP Endpoints**:
   - Set a strong random `API_SECRET_KEY` (`32+` random bytes) in `.env` so all `/api/v1/*` and `/mcp` requests enforce `X-API-Key` authentication.
   - Always serve public endpoints over HTTPS/TLS (for example, via Dokploy/Traefik).
3. **Restrict Telegram Access**:
   - Set `TELEGRAM_USER_ID` to your exact numeric Telegram user ID so unauthorized users cannot issue commands.
4. **Secret Hygiene**:
   - Never commit `.env`, API keys, tokens, or `.data/` CSV snapshots to Git.
   - Rotate `BINANCE_KEY`, `BINANCE_SECRET`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, and `API_SECRET_KEY` immediately if exposure is suspected.
5. **Non-Root Container Runtime**:
   - Use the provided [`Dockerfile`](Dockerfile) and [`docker-compose.yml`](docker-compose.yml), which run the process as unprivileged user `botuser`.

---

## Reporting a Vulnerability

We take security reports seriously.

1. **Do NOT open a public GitHub issue** for security vulnerabilities.
2. Report findings privately via GitHub Security Advisories (if available on the repository) or directly to the maintainer with:
   - Affected component (`src/api`, `src/mcp`, `src/bot`, `src/trading`, Docker config, etc.).
   - Clear reproduction steps or proof of concept.
   - Potential impact and any suggested remediation.

We aim to acknowledge vulnerability reports within **48 hours** and coordinate a fix before public disclosure.
