"""CCXT multi-exchange adapter supporting Binance, Bybit, OKX, Kraken, and Coinbase."""

from __future__ import annotations

from typing import Any

import ccxt
import pandas as pd

from src.config import settings
from src.utils.logger import LOGGER

SUPPORTED_EXCHANGES: tuple[str, ...] = ("binance", "bybit", "okx", "kraken", "coinbase")

_EXCHANGE_METADATA: dict[str, dict[str, Any]] = {
    "binance": {
        "name": "Binance",
        "requires_passphrase": False,
        "default_quote": "USDT",
        "supports_sandbox": True,
    },
    "bybit": {
        "name": "Bybit",
        "requires_passphrase": False,
        "default_quote": "USDT",
        "supports_sandbox": True,
    },
    "okx": {
        "name": "OKX",
        "requires_passphrase": True,
        "default_quote": "USDT",
        "supports_sandbox": True,
    },
    "kraken": {
        "name": "Kraken",
        "requires_passphrase": False,
        "default_quote": "USD",
        "supports_sandbox": False,
    },
    "coinbase": {
        "name": "Coinbase",
        "requires_passphrase": False,
        "default_quote": "USD",
        "supports_sandbox": True,
    },
}

_KNOWN_QUOTE_SUFFIXES: tuple[str, ...] = ("USDT", "USDC", "BUSD", "FDUSD")


def normalize_ccxt_symbol(coin_or_symbol: str, quote: str = "USDT") -> str:
    """Normalize a coin or trading pair into CCXT `'BASE/QUOTE'` format."""
    cleaned = str(coin_or_symbol or "").upper().strip()
    if not cleaned:
        raise ValueError("coin_or_symbol must not be empty")

    quote_upper = str(quote or "USDT").upper().strip()
    if "/" in cleaned:
        base, q = cleaned.split("/", 1)
        return f"{base.strip()}/{q.strip()}"
    if "-" in cleaned:
        base, q = cleaned.split("-", 1)
        return f"{base.strip()}/{q.strip()}"

    if cleaned.endswith(quote_upper) and len(cleaned) > len(quote_upper):
        return f"{cleaned[:-len(quote_upper)]}/{quote_upper}"

    for suffix in _KNOWN_QUOTE_SUFFIXES:
        if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
            return f"{cleaned[:-len(suffix)]}/{suffix}"

    return f"{cleaned}/{quote_upper}"


class CCXTExchangeAdapter:
    """Unified spot exchange adapter wrapping CCXT exchange clients."""

    def __init__(
        self,
        exchange_id: str = "binance",
        api_key: str = "",
        api_secret: str = "",
        passphrase: str = "",
        sandbox: bool = False,
        exchange_client: Any = None,
    ) -> None:
        normalized_id = str(exchange_id or "").lower().strip()
        if normalized_id not in SUPPORTED_EXCHANGES:
            supported_str = ", ".join(SUPPORTED_EXCHANGES)
            raise ValueError(
                f"Unsupported exchange '{exchange_id}'. Supported exchanges: {supported_str}"
            )

        self.exchange_id: str = normalized_id
        self.sandbox: bool = bool(sandbox)

        if exchange_client is not None:
            self.client = exchange_client
        else:
            exchange_cls = getattr(ccxt, normalized_id, None)
            if exchange_cls is None:
                raise ValueError(f"CCXT does not expose exchange class '{normalized_id}'")

            config: dict[str, Any] = {"enableRateLimit": True}
            if api_key:
                config["apiKey"] = api_key
            if api_secret:
                config["secret"] = api_secret
            if passphrase:
                config["password"] = passphrase

            self.client = exchange_cls(config)

        if self.sandbox and hasattr(self.client, "set_sandbox_mode"):
            try:
                self.client.set_sandbox_mode(True)
            except ccxt.NotSupported as exc:
                LOGGER.warning(
                    "Sandbox mode is not supported by %s: %s",
                    self.exchange_id,
                    exc,
                )

    def fetch_ticker(self, symbol: str) -> dict[str, Any]:
        """Fetch latest normalized ticker data for `symbol`."""
        ccxt_symbol = normalize_ccxt_symbol(symbol)
        raw = self.client.fetch_ticker(ccxt_symbol) or {}
        volume = raw.get("baseVolume")
        if volume is None:
            volume = raw.get("volume")
        return {
            "exchange": self.exchange_id,
            "symbol": raw.get("symbol", ccxt_symbol),
            "last": raw.get("last"),
            "bid": raw.get("bid"),
            "ask": raw.get("ask"),
            "high": raw.get("high"),
            "low": raw.get("low"),
            "volume": volume,
            "timestamp": raw.get("timestamp"),
        }

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str = "1h",
        limit: int = 200,
    ) -> pd.DataFrame:
        """Fetch OHLCV candles and return a standardized DataFrame."""
        ccxt_symbol = normalize_ccxt_symbol(symbol)
        rows = self.client.fetch_ohlcv(ccxt_symbol, timeframe=timeframe, limit=limit) or []
        columns = [
            "Open Time",
            "Open Price",
            "High Price",
            "Low Price",
            "Close Price",
            "Volume",
        ]
        if not rows:
            return pd.DataFrame(columns=columns)

        df = pd.DataFrame(rows, columns=columns)
        df["Open Time"] = pd.to_datetime(df["Open Time"], unit="ms", utc=True)
        for col in ("Open Price", "High Price", "Low Price", "Close Price", "Volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        return df

    def get_market_limits(self, symbol: str) -> dict[str, Any]:
        """Load markets if needed and return normalized order limits and precision."""
        ccxt_symbol = normalize_ccxt_symbol(symbol)
        markets = getattr(self.client, "markets", None) or {}
        if ccxt_symbol not in markets:
            loaded = self.client.load_markets()
            markets = loaded or getattr(self.client, "markets", None) or {}

        market = markets.get(ccxt_symbol)
        if not market:
            raise ValueError(
                f"Market '{ccxt_symbol}' not found on exchange '{self.exchange_id}'"
            )

        limits = market.get("limits") or {}
        precision = market.get("precision") or {}
        amount_limits = limits.get("amount") or {}
        price_limits = limits.get("price") or {}
        cost_limits = limits.get("cost") or {}

        return {
            "exchange": self.exchange_id,
            "symbol": ccxt_symbol,
            "base": market.get("base"),
            "quote": market.get("quote"),
            "active": bool(market.get("active", True)),
            "min_amount": amount_limits.get("min"),
            "max_amount": amount_limits.get("max"),
            "min_price": price_limits.get("min"),
            "max_price": price_limits.get("max"),
            "min_cost": cost_limits.get("min"),
            "max_cost": cost_limits.get("max"),
            "amount_precision": precision.get("amount"),
            "price_precision": precision.get("price"),
        }

    def fetch_balance(self) -> dict[str, Any]:
        """Fetch account balances grouped into non-zero `free`, `used`, and `total` maps."""
        raw = self.client.fetch_balance() or {}

        def _filter_positive(bucket: Any) -> dict[str, float]:
            if not isinstance(bucket, dict):
                return {}
            result: dict[str, float] = {}
            for asset, val in bucket.items():
                if val is None:
                    continue
                amount = float(val)
                if amount > 0.0:
                    result[str(asset)] = amount
            return result

        return {
            "exchange": self.exchange_id,
            "free": _filter_positive(raw.get("free")),
            "used": _filter_positive(raw.get("used")),
            "total": _filter_positive(raw.get("total")),
        }

    def create_order(
        self,
        symbol: str,
        side: str,
        order_type: str = "market",
        amount: float = 0.0,
        price: float | None = None,
    ) -> dict[str, Any]:
        """Submit a spot order (`market` or `limit`) through the underlying CCXT client."""
        ccxt_symbol = normalize_ccxt_symbol(symbol)
        normalized_side = str(side or "").lower().strip()
        if normalized_side not in {"buy", "sell"}:
            raise ValueError(f"Order side must be 'buy' or 'sell', got '{side}'")

        normalized_type = str(order_type or "market").lower().strip()
        if normalized_type not in {"market", "limit"}:
            raise ValueError(
                f"Order type must be 'market' or 'limit', got '{order_type}'"
            )

        qty = float(amount)
        if qty <= 0.0:
            raise ValueError("Order amount must be greater than zero")

        if normalized_type == "limit":
            if price is None or float(price) <= 0.0:
                raise ValueError("Limit orders require a positive price")
            raw = self.client.create_order(
                ccxt_symbol,
                normalized_type,
                normalized_side,
                qty,
                float(price),
            )
        else:
            if price is not None:
                raw = self.client.create_order(
                    ccxt_symbol,
                    normalized_type,
                    normalized_side,
                    qty,
                    float(price),
                )
            else:
                raw = self.client.create_order(
                    ccxt_symbol,
                    normalized_type,
                    normalized_side,
                    qty,
                )

        raw = raw or {}
        return {
            "exchange": self.exchange_id,
            "id": str(raw.get("id", "")),
            "symbol": raw.get("symbol", ccxt_symbol),
            "side": str(raw.get("side", normalized_side)).lower(),
            "type": str(raw.get("type", normalized_type)).lower(),
            "status": raw.get("status"),
            "amount": raw.get("amount", qty),
            "filled": raw.get("filled"),
            "price": raw.get("price", price),
            "average": raw.get("average"),
        }


def get_exchange_adapter(
    exchange_id: str | None = None,
    sandbox: bool | None = None,
    exchange_client: Any = None,
) -> CCXTExchangeAdapter:
    """Create a configured `CCXTExchangeAdapter` using explicit overrides or `Settings`."""
    resolved_exchange = (exchange_id or settings.exchange_provider or "binance").lower().strip()

    if sandbox is not None:
        resolved_sandbox = bool(sandbox)
    elif resolved_exchange == "binance":
        resolved_sandbox = bool(settings.exchange_sandbox or settings.binance_testnet)
    else:
        resolved_sandbox = bool(settings.exchange_sandbox)

    api_key = settings.exchange_api_key
    api_secret = settings.exchange_api_secret
    if resolved_exchange == "binance":
        api_key = api_key or settings.binance_key
        api_secret = api_secret or settings.binance_secret

    return CCXTExchangeAdapter(
        exchange_id=resolved_exchange,
        api_key=api_key,
        api_secret=api_secret,
        passphrase=settings.exchange_passphrase,
        sandbox=resolved_sandbox,
        exchange_client=exchange_client,
    )


def list_supported_exchanges() -> list[dict[str, Any]]:
    """Return metadata entries for all supported CCXT spot exchanges."""
    return [
        {
            "id": exchange_id,
            **_EXCHANGE_METADATA[exchange_id],
        }
        for exchange_id in SUPPORTED_EXCHANGES
    ]
