"""Binance API client wrapper with testnet support and bounded retries."""

import time
import warnings
from typing import Any, Callable, TypeVar

with warnings.catch_warnings():
    warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"binance\.ws.*")
    warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"websockets\.legacy.*")
    from binance.client import Client

from src.config import settings
from src.constants import CANDLE_LIMIT, CANDLE_PERIODS
from src.services import websocket_service
from src.utils.logger import LOGGER

T = TypeVar("T")

BINANCE_KEY = settings.binance_key
BINANCE_SECRET = settings.binance_secret
BINANCE_TESTNET = settings.binance_testnet

if BINANCE_KEY and BINANCE_SECRET:
    BINANCE = Client(BINANCE_KEY, BINANCE_SECRET, testnet=BINANCE_TESTNET)
else:
    BINANCE = None
    LOGGER.warning("Binance API Keys not found. Client not initialized.")


def _format_symbol(coin: str) -> str:
    """Normalize a coin or symbol string to a `<BASE>USDT` spot trading symbol."""
    cleaned = coin.upper().strip()
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned
    return f"{cleaned}USDT"


def _send_error(p_error: str) -> None:
    """Forward error notification to Telegram messenger without circular imports."""
    try:
        from src.bot.messenger import send_error

        send_error(p_error)
    except Exception:
        LOGGER.error(f"Could not send error to Telegram: {p_error}")


def F_Get_Binance() -> Client | None:
    """Return the initialized Binance Client instance, or None if unconfigured."""
    return BINANCE


def _require_client() -> Client:
    """Return the active Binance client or raise if credentials are not configured."""
    client = F_Get_Binance()
    if client is None:
        raise RuntimeError("Binance client is not initialized")
    return client


def _with_retry(
    operation_name: str,
    func: Callable[[], T],
    max_retries: int = 3,
    retry_delay: float = 0.5,
    notify_error: bool = True,
) -> T:
    """Execute a Binance API call with bounded retries."""
    attempts = max(1, max_retries)
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except Exception as e:
            last_error = e
            LOGGER.error(f"{operation_name} (attempt {attempt}/{attempts}): {e}")
            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay)

    if notify_error and last_error is not None:
        _send_error(f"{operation_name}: {last_error}")
    assert last_error is not None
    raise last_error


def F_Get_Server_Time(max_retries: int = 3, retry_delay: float = 0.5) -> int:
    """Fetch Binance server time in milliseconds."""
    client = _require_client()
    return _with_retry(
        "GET_BINANCE_SERVER_TIME",
        lambda: client.get_server_time()["serverTime"],
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def F_Get_Candle(
    p_coin: str,
    p_period: str = None,
    p_limit: int = None,
    p_datetime: str = None,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> list:
    """Fetch historical klines for a coin against USDT."""
    client = _require_client()
    period = p_period if p_period is not None else CANDLE_PERIODS[0]
    limit = p_limit if p_limit is not None else CANDLE_LIMIT
    symbol = _format_symbol(p_coin)
    return _with_retry(
        "GET_CANDLE",
        lambda: client.get_historical_klines(
            symbol=symbol,
            interval=period,
            end_str=p_datetime,
            limit=limit,
        ),
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def get_symbol_filters(
    coin: str,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> dict[str, Any]:
    """Return normalized exchange trading filters (`LOT_SIZE`, `PRICE_FILTER`, `NOTIONAL`)."""
    client = _require_client()
    symbol = _format_symbol(coin)

    def _fetch() -> dict[str, Any]:
        symbol_info = client.get_symbol_info(symbol)
        if not symbol_info:
            raise ValueError(f"Symbol info not found for {symbol}")
        filters_by_type = {
            item["filterType"]: item for item in symbol_info.get("filters", [])
        }
        lot_size = filters_by_type.get("LOT_SIZE", {})
        price_filter = filters_by_type.get("PRICE_FILTER", {})
        notional_filter = (
            filters_by_type.get("NOTIONAL")
            or filters_by_type.get("MIN_NOTIONAL")
            or {}
        )
        return {
            "symbol": symbol,
            "min_qty": lot_size.get("minQty", "0"),
            "max_qty": lot_size.get("maxQty", "0"),
            "step_size": lot_size.get("stepSize", "0"),
            "tick_size": price_filter.get("tickSize", "0"),
            "min_notional": (
                notional_filter.get("minNotional")
                or notional_filter.get("notional")
                or "0"
            ),
            "filters": filters_by_type,
        }

    return _with_retry(
        "GET_SYMBOL_FILTERS",
        _fetch,
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def get_ticker_price(
    coin: str,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> float:
    """Fetch the latest spot ticker price in USDT for the given coin."""
    try:
        cached_price = websocket_service.get_cached_price(coin)
        if cached_price is not None:
            return float(cached_price)
    except Exception as exc:
        LOGGER.debug("WebSocket price cache lookup failed for %s: %s", coin, exc)

    client = _require_client()
    symbol = _format_symbol(coin)
    return _with_retry(
        "GET_TICKER_PRICE",
        lambda: float(client.get_symbol_ticker(symbol=symbol)["price"]),
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def F_Get_Symbol_Info(
    p_coin: str,
    p_info: str,
    p_filter_type: str = "LOT_SIZE",
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> Any:
    """Fetch a specific filter attribute for `<coin>USDT`."""
    client = _require_client()
    symbol = _format_symbol(p_coin)

    def _fetch() -> Any:
        symbol_info = client.get_symbol_info(symbol)
        symbol_filter = next(
            item for item in symbol_info["filters"] if item["filterType"] == p_filter_type
        )
        return symbol_filter[p_info]

    return _with_retry(
        "GET_SYMBOLINFO",
        _fetch,
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def F_Get_Last_Price(
    p_coin: str,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> Any:
    """Fetch the last trade price from recent account trades for `<coin>USDT`."""
    client = _require_client()
    symbol = _format_symbol(p_coin)
    return _with_retry(
        "GET_LAST_PRICE",
        lambda: client.get_my_trades(symbol=symbol, limit=1)[0]["price"],
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def F_Find_Time_Gap(p_time_gap: int, p_error: str) -> int:
    """Increment timestamp offset up to 10s to recover from clock skew errors."""
    if p_time_gap < 10000:
        return p_time_gap + 1000
    _send_error(p_error)
    return 0


def F_Get_Open_Orders(
    p_symbol: str = None,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> list:
    """Fetch open spot orders with bounded retry and timestamp adjustment."""
    client = _require_client()
    time_gap = 0
    attempts = max(1, max_retries)
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            server_time = F_Get_Server_Time(max_retries=max_retries, retry_delay=retry_delay)
            return client.get_open_orders(symbol=p_symbol, timestamp=server_time - time_gap)
        except Exception as e:
            last_error = e
            LOGGER.error(f"GET_OPEN_ORDERS (attempt {attempt}/{attempts}): {e}")
            time_gap = F_Find_Time_Gap(p_time_gap=time_gap, p_error=f"GET_OPEN_ORDERS: {e}")
            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay)

    if last_error is not None:
        _send_error(f"GET_OPEN_ORDERS: {last_error}")
        raise last_error
    return []


def F_Get_Stop_Loss_Order(
    p_coin: str,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> dict | None:
    """Return the active STOP_LOSS_LIMIT SELL order for a coin, or None."""
    symbol = _format_symbol(p_coin)

    def _fetch() -> dict | None:
        open_orders = F_Get_Open_Orders(symbol, max_retries=max_retries, retry_delay=retry_delay)
        if open_orders is None:
            return None
        for order in open_orders:
            if order.get("type") == "STOP_LOSS_LIMIT" and order.get("side") == "SELL":
                return order
        return None

    return _with_retry(
        "GET_STOP_LOSS_ORDER",
        _fetch,
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def F_Get_Account(max_retries: int = 3, retry_delay: float = 0.5) -> dict:
    """Fetch account details with bounded retry and timestamp adjustment."""
    client = _require_client()
    time_gap = 0
    attempts = max(1, max_retries)
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            server_time = F_Get_Server_Time(max_retries=max_retries, retry_delay=retry_delay)
            return client.get_account(timestamp=server_time - time_gap)
        except Exception as e:
            last_error = e
            LOGGER.error(f"GET_ACCOUNT (attempt {attempt}/{attempts}): {e}")
            time_gap = F_Find_Time_Gap(p_time_gap=time_gap, p_error=f"GET_ACCOUNT: {e}")
            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay)

    if last_error is not None:
        _send_error(f"GET_ACCOUNT: {last_error}")
        raise last_error
    return {}


def F_Get_Balances() -> list:
    """Return all asset balance entries from the Binance account."""
    return F_Get_Account()["balances"]


def _resolve_listen_key_client(
    api_key: str | None = None,
    api_secret: str | None = None,
    testnet: bool | None = None,
) -> Client:
    """Return the active Binance client, or construct one from explicit credentials."""
    existing = F_Get_Binance()
    if existing is not None and not api_key and not api_secret:
        return existing
    if api_key and api_secret:
        use_testnet = BINANCE_TESTNET if testnet is None else bool(testnet)
        if (
            existing is not None
            and api_key == BINANCE_KEY
            and api_secret == BINANCE_SECRET
            and use_testnet == BINANCE_TESTNET
        ):
            return existing
        return Client(api_key, api_secret, testnet=use_testnet, ping=False)
    return _require_client()


def create_spot_listen_key(
    api_key: str | None = None,
    api_secret: str | None = None,
    testnet: bool | None = None,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> str:
    """Create or retrieve a Binance Spot user-data stream listen key."""
    client = _resolve_listen_key_client(
        api_key=api_key,
        api_secret=api_secret,
        testnet=testnet,
    )
    listen_key = _with_retry(
        "CREATE_SPOT_LISTEN_KEY",
        lambda: client.stream_get_listen_key(),
        max_retries=max_retries,
        retry_delay=retry_delay,
    )
    return str(listen_key)


def keepalive_spot_listen_key(
    listen_key: str,
    api_key: str | None = None,
    api_secret: str | None = None,
    testnet: bool | None = None,
    max_retries: int = 3,
    retry_delay: float = 0.5,
) -> dict[str, Any]:
    """Send a keepalive ping for an active Binance Spot user-data listen key."""
    cleaned = (listen_key or "").strip()
    if not cleaned:
        raise ValueError("listen_key must be a non-empty string")
    client = _resolve_listen_key_client(
        api_key=api_key,
        api_secret=api_secret,
        testnet=testnet,
    )
    result = _with_retry(
        "KEEPALIVE_SPOT_LISTEN_KEY",
        lambda: client.stream_keepalive(listenKey=cleaned),
        max_retries=max_retries,
        retry_delay=retry_delay,
    )
    return result if isinstance(result, dict) else {}
