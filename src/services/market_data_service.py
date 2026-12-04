"""Market data retrieval, wallet valuation, and technical coin analysis service."""

from typing import Any

import pandas as pd

from src.constants import (
    CANDLE_PERIODS,
    COINLIST_CHANGES_HEADERS,
    COIN_CHANGE_DAYS,
    WALLET_CHANGE_DAYS,
    WALLET_HEADERS,
)
from src.core import calculations as CALC
from src.core import indicators as IND
from src.data import storage as STORE
from src.services import binance_service as API
from src.utils.logger import LOGGER


def _normalize_coin(coin: str) -> str:
    """Return base asset ticker without trailing USDT suffix."""
    cleaned = coin.upper().strip()
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned[:-4]
    return cleaned


# region Candle Data
def get_candle_data(
    p_coin: str,
    p_period: str = None,
    p_limit: int = None,
    p_datetime: str = None,
):
    """Fetch candles from Binance, persist to CSV, and return a DataFrame."""
    base_coin = _normalize_coin(p_coin)
    period = p_period or CANDLE_PERIODS[0]
    candles = API.F_Get_Candle(base_coin, p_period, p_limit, p_datetime)
    STORE.save_candles(base_coin, period, candles)
    return STORE.load_candles(base_coin, period)
# endregion


# region Coin Analysis
def analyze_coin(coin: str, interval: str = "1h", limit: int = 250) -> dict[str, Any]:
    """Fetch candle history for `coin` and compute a full technical indicator snapshot."""
    base_coin = _normalize_coin(coin)
    symbol = f"{base_coin}USDT"
    df = get_candle_data(base_coin, p_period=interval, p_limit=limit)

    if df is None or df.empty:
        return {
            "symbol": symbol,
            "coin": base_coin,
            "interval": interval,
            "candles_count": 0,
            "price": None,
            "change_pct": 0.0,
            "signal": "HOLD",
            "signal_score": 0,
            "golden_five": [0, 0],
            "indicators": IND.compute_indicator_snapshot([]),
        }

    close_col = "Close Price" if "Close Price" in df.columns else "close"
    closes = pd.to_numeric(df[close_col], errors="coerce").dropna()
    first_price = float(closes.iloc[0]) if not closes.empty else 0.0
    last_price = float(closes.iloc[-1]) if not closes.empty else 0.0
    change_pct = float(CALC.F_Find_Wallet_Change(last_price, first_price))

    snapshot = IND.compute_indicator_snapshot(df)
    return {
        "symbol": symbol,
        "coin": base_coin,
        "interval": interval,
        "candles_count": int(len(df)),
        "price": snapshot["price"],
        "change_pct": change_pct,
        "signal": snapshot["signal"],
        "signal_score": snapshot["signal_score"],
        "golden_five": snapshot["golden_five"],
        "indicators": snapshot,
    }
# endregion


# region Wallet Data
def _get_price(p_coin: str) -> float:
    """Return latest 1m close price for a coin, falling back to 0.0 on error."""
    try:
        candles = get_candle_data(p_coin, "1m", 1)
        if candles is not None and not candles.empty:
            return float(candles.iloc[-1]["Close Price"])
        return 0.0
    except Exception:
        return 0.0


def update_wallet():
    """Synchronize spot balances and open orders into `wallet.csv`."""
    balances = API.F_Get_Balances()
    orders = API.F_Get_Open_Orders()

    wallet_data = []

    for balance in balances:
        free = float(balance["free"])
        if free <= 0:
            continue

        coin = balance["asset"]
        price = _get_price(coin) if coin != "USDT" else 1.0
        usdt_val = CALC.F_Usdt_Balance(free, price)

        if usdt_val > 0:
            wallet_data.append([coin, free, usdt_val])

    if orders:
        for order in orders:
            coin = order["symbol"].replace("USDT", "")
            qty = float(order["origQty"])
            price = _get_price(coin)
            usdt_val = CALC.F_Find_Usdt_Quantity(qty, price)
            wallet_data.append([coin, qty, usdt_val])

    STORE.save_wallet(wallet_data)
    return STORE.load_wallet()


def calculate_wallet_changes():
    """Update wallet and record daily percentage changes in `wallet_changes.csv`."""
    wallet_df = update_wallet()
    if wallet_df is None or wallet_df.empty:
        return None

    total_usdt = float(wallet_df[WALLET_HEADERS[2]].sum())
    changes_history = STORE.load_wallet_changes()

    past_balances = []
    if changes_history is not None and not changes_history.empty:
        past_balances = changes_history.iloc[:, 0].tolist()

    current_changes = []
    for day in WALLET_CHANGE_DAYS:
        if len(past_balances) >= day:
            past_val = float(past_balances[-day])
            change = CALC.F_Find_Wallet_Change(total_usdt, past_val)
        else:
            change = 0
        current_changes.append(change)

    avg = round(sum(current_changes) / len(current_changes), 2)
    row = [total_usdt] + current_changes + [avg]
    STORE.save_wallet_changes(row)
    return row
# endregion


# region Coin List
def get_full_coin_list() -> list[str]:
    """Return all asset tickers present in the Binance account."""
    balances = API.F_Get_Balances()
    return [b["asset"] for b in balances]


def optimize_coinlist() -> None:
    """Filter `coinlist.txt` to retain only assets recognized by the exchange."""
    current_list = STORE.load_coinlist()
    all_assets_set = set(get_full_coin_list())
    verified_list = [coin for coin in current_list if coin in all_assets_set]
    STORE.save_coinlist(verified_list)


def calculate_coinlist_changes():
    """Compute multi-horizon percentage price changes for all coins in `coinlist.txt`."""
    coinlist = STORE.load_coinlist()
    rows = []
    max_days = max(COIN_CHANGE_DAYS) + 1

    for coin in coinlist:
        changes: list[float] = []
        try:
            klines = API.F_Get_Candle(coin, "1d", max_days)
            closes = [float(k[4]) for k in klines] if klines else []
            if closes:
                current_price = closes[-1]
                for day in COIN_CHANGE_DAYS:
                    if len(closes) > day:
                        past_price = closes[-(day + 1)]
                        changes.append(float(CALC.F_Find_Wallet_Change(current_price, past_price)))
                    else:
                        changes.append(0.0)
            else:
                changes = [0.0 for _ in COIN_CHANGE_DAYS]
        except Exception as e:
            LOGGER.warning(f"Failed calculating changes for {coin}: {e}")
            changes = [0.0 for _ in COIN_CHANGE_DAYS]

        avg = round(sum(changes) / len(changes), 2) if changes else 0.0
        rows.append([coin] + changes + [avg])

    STORE.save_coinlist_changes(rows)
    return STORE.load_coinlist_changes()


def get_min_max_lists():
    """Return bottom-half and top-half coins sorted by average percentage change."""
    df = STORE.load_coinlist_changes()
    if df is None or df.empty:
        return [], []

    avg_col = COINLIST_CHANGES_HEADERS[6]
    n = int(len(df) / 2)
    sorted_df = df.sort_values(by=avg_col)

    min_list = sorted_df.head(n)[COINLIST_CHANGES_HEADERS[0]].tolist()
    max_list = sorted_df.tail(n)[COINLIST_CHANGES_HEADERS[0]].tolist()
    max_list.reverse()
    return min_list, max_list


def update_favorites():
    """Update `favoritelist.csv` with the lowest-performing half of the coinlist."""
    min_list, _ = get_min_max_lists()
    STORE.save_favoritelist(min_list)
    return min_list
# endregion
