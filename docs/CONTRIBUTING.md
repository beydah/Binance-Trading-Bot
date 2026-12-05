# Contributing to Binance Trading Bot

Thank you for contributing to **Binance Trading Bot**! We welcome bug reports, test additions, Next.js Quant Desk UI enhancements, strategy/optimizer improvements, and documentation updates.

---

## 1. Getting Started

1. **Fork** the repository on GitHub.
2. **Clone** your fork locally:
   ```bash
   git clone https://github.com/your-username/Binance-Trading-Bot.git
   cd Binance-Trading-Bot
   ```
3. **Create a feature branch**:
   ```bash
   git checkout -b feature/your-feature-name
   ```

---

## 2. Development Setup

### Python Backend

1. **Prerequisites**: Python 3.10+ (**3.12** recommended).
2. **Create a virtual environment & install dependencies**:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   pip install --upgrade pip
   pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   - Copy [`.env.example`](/.env.example) to `.env`.
   - Leave secrets blank or use dummy values for offline unit tests; **never commit `.env`**.

### Next.js Web Dashboard (`web/`)

1. **Prerequisites**: Node.js 22+ and npm.
2. **Install & run locally**:
   ```bash
   cd web
   npm ci
   npm run dev
   ```

See the [Deployment Guide](DEPLOYMENT.md) for full `.env` and Docker details.

---

## 3. Code & Documentation Standards

- **Language**: All code, comments, docstrings, commit messages, and documentation must be written **100% in English**.
- **Python Style**: Follow [PEP 8](https://peps.python.org/pep-0008/) with explicit type annotations for function arguments and return values.
- **Pure Indicator Math**: Keep `src/core/indicators.py` and `src/trading/optimizer.py` pure Pandas/NumPy—do not introduce native C-extension dependencies (such as TA-Lib) that complicate container builds.
- **Causal Backtesting**: Any optimizer or backtesting additions must preserve strictly lagged execution (`signal.shift(1)`) so look-ahead bias is prevented.
- **Precision Safety**: Quantity and price calculations in `src/core/calculations.py` and `src/services/trading_service.py` must preserve `Decimal` precision and exchange filter compliance (`LOT_SIZE`, `PRICE_FILTER`, `NOTIONAL`).
- **Logging**: Use `LOGGER` from `src/utils/logger.py` instead of `print()`.
- **Next.js / TypeScript**: Keep UI components cleanly typed under `web/src/`, preserve keyless demo fallback behavior in `web/src/lib/api-client.ts`, and verify production compilation with `npm run build` and `npm run lint`.
- **Canonical 5-File `docs/` Layout**: Keep documentation consolidated inside the 5 canonical `UPPER_SNAKE_CASE.md` files under `docs/` (`README.md`, `ARCHITECTURE.md`, `DEPLOYMENT.md`, `CONTRIBUTING.md`, `SECURITY.md`) with `LICENSE` at repository root.
- **Secret Hygiene**: Never hardcode or log `BINANCE_SECRET`, `EXCHANGE_API_SECRET`, `EXCHANGE_PASSPHRASE`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, `DATABASE_URL`, or `API_SECRET_KEY`.

---

## 4. Running Tests & Verification

Run the complete offline Python test suite before opening a Pull Request:

```bash
python -m pytest -v tests
```

Run static contract tests (canonical `docs/` structure, link integrity, 24-route REST & 15-tool MCP parity, Dockerfile/Compose/CI checks):

```bash
python -m pytest -q -m static
```

Verify the Next.js 16 Quant Desk build and lint checks:

```bash
cd web
npm run lint
npm run build
```

All unit and contract tests under `tests/` must mock external exchange, Telegram, and Gemini network calls so CI runs 100% offline.

---

## 5. Submitting a Pull Request

1. Confirm `python -m pytest -v tests` and `cd web && npm run build` pass locally.
2. Verify no `.env`, `.data/` artifacts, `logs/`, or `node_modules/` files are staged.
3. Push your branch and open a Pull Request against `main` with a clear summary, verification output, and linked issues (e.g., `Fixes #123`).

---

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](/LICENSE).
