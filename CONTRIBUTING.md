# Contributing to Binance Trading Bot

Thank you for considering contributing to **Binance Trading Bot**! We welcome bug reports, documentation improvements, test additions, and feature pull requests.

---

## Getting Started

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

## Development Setup

1. **Prerequisites**: Python 3.10+ (3.12 recommended).
2. **Create a virtual environment & install dependencies**:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   - Copy `.env.example` to `.env`.
   - Use dummy values when running mocked unit tests; never commit `.env`.

See the [Installation Guide](documents/installation.md) for detailed environment variable descriptions.

---

## Code & Documentation Standards

- **Language**: All code, comments, docstrings, commit messages, and documentation must be written in **English**.
- **Style**: Follow [PEP 8](https://peps.python.org/pep-0008/). Keep functions concise, single-purpose, and cleanly typed.
- **Type Hints**: Use Python type annotations for function arguments and return values.
- **Pure Indicator Math**: Technical indicators in `src/core/indicators.py` use pure Pandas/NumPy—do not introduce C-extension dependencies (such as TA-Lib) that complicate container builds.
- **Logging**: Use `LOGGER` from `src/utils/logger.py` rather than `print()`.
- **Precision Safety**: Any quantity or price calculations must preserve `Decimal` precision and exchange filter compliance (`LOT_SIZE`, `PRICE_FILTER`).
- **Security**: Never hardcode credentials or log secrets (`BINANCE_SECRET`, `TELEGRAM_TOKEN`, `GEMINI_API_KEY`, `API_SECRET_KEY`).

---

## Running Tests

Run the full test suite before opening a Pull Request:

```bash
python -m pytest -q
```

Run static contract tests (documentation links, README sections, Docker/Compose checks):

```bash
python -m pytest -q -m static
```

Add or update tests under `tests/` for every new feature or bug fix. Live network calls must always be mocked in unit tests.

---

## Submitting a Pull Request

1. Ensure all tests pass locally (`python -m pytest -q`).
2. Verify no secrets, `.env` files, `.data/` artifacts, or log files are staged.
3. Push your branch and open a Pull Request against `main`.
4. Provide a clear summary of changes, testing evidence, and linked issues (e.g., `Fixes #123`).

---

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](license).
