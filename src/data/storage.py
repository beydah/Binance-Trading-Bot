"""Thread-safe local CSV and text storage helpers."""

import csv
import os
import threading
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from src.constants import (
    CANDLE_HEADERS,
    COINLIST_CHANGES_HEADERS,
    DATA_DIR,
    WALLET_CHANGES_HEADERS,
    WALLET_HEADERS,
)
from src.utils.logger import LOGGER

TRADE_HEADERS = [
    "Timestamp",
    "Symbol",
    "Side",
    "Quantity",
    "Price",
    "USDT Amount",
    "Order ID",
    "Status",
]

_STORAGE_LOCK = threading.RLock()

# Ensure initial Data Directory exists
if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR, exist_ok=True)


def _get_path(p_filename: str) -> str:
    os.makedirs(DATA_DIR, exist_ok=True)
    return os.path.join(DATA_DIR, p_filename)


# region Generic CSV I/O
def save_csv(p_filename: str, p_data: list, p_mode: str = "w"):
    try:
        with _STORAGE_LOCK:
            path = _get_path(p_filename)
            with open(path, p_mode, newline="", encoding="utf-8") as file:
                writer = csv.writer(file, delimiter=",")
                writer.writerows(p_data)
            return path
    except Exception as e:
        LOGGER.error(f"Error saving CSV {p_filename}: {e}")
        return None


def load_csv(p_filename: str, p_headers: list = None):
    try:
        with _STORAGE_LOCK:
            path = _get_path(p_filename)
            if not os.path.exists(path):
                return None
            if p_headers:
                return pd.read_csv(path, names=p_headers)
            return pd.read_csv(path)
    except Exception as e:
        LOGGER.error(f"Error loading CSV {p_filename}: {e}")
        return None
# endregion


# region Specific Data Storage
def save_candles(p_coin: str, p_period: str, p_candles: list):
    """Persist candle rows to CSV without mutating the caller's input list."""
    filename = f"{p_coin}_{p_period}.csv"
    formatted_candles = []
    for candle in p_candles:
        row = list(candle)
        if len(row) > 6:
            if isinstance(row[0], (int, float)):
                row[0] = datetime.fromtimestamp(row[0] / 1000)
            if isinstance(row[6], (int, float)):
                row[6] = datetime.fromtimestamp(row[6] / 1000)
        formatted_candles.append(row)

    return save_csv(filename, formatted_candles)


def load_candles(p_coin: str, p_period: str):
    filename = f"{p_coin}_{p_period}.csv"
    with _STORAGE_LOCK:
        path = _get_path(filename)
        if not os.path.exists(path):
            return None
        return load_csv(filename, CANDLE_HEADERS)


def delete_candle_file(p_coin: str, p_period: str):
    filename = f"{p_coin}_{p_period}.csv"
    with _STORAGE_LOCK:
        path = _get_path(filename)
        if os.path.exists(path):
            os.remove(path)


def save_wallet(p_data: list):
    return save_csv("wallet.csv", p_data)


def load_wallet():
    return load_csv("wallet.csv", WALLET_HEADERS)


def save_coinlist(p_coins: list):
    try:
        with _STORAGE_LOCK:
            path = _get_path("coinlist.txt")
            with open(path, "w", newline="", encoding="utf-8") as file:
                for coin in p_coins:
                    file.write(f"{coin}\n")
    except Exception as e:
        LOGGER.error(f"Error saving coinlist: {e}")


def load_coinlist():
    try:
        with _STORAGE_LOCK:
            path = _get_path("coinlist.txt")
            if not os.path.exists(path):
                return []
            with open(path, "r", encoding="utf-8") as file:
                return [line.strip() for line in file if line.strip()]
    except Exception as e:
        LOGGER.error(f"Error loading coinlist: {e}")
        return []


def append_coinlist(p_coin: str):
    try:
        with _STORAGE_LOCK:
            path = _get_path("coinlist.txt")
            with open(path, "a", newline="", encoding="utf-8") as file:
                file.write(f"{p_coin}\n")
    except Exception as e:
        LOGGER.error(f"Error appending coinlist: {e}")


def save_wallet_changes(p_row: list, p_mode: str = "a"):
    return save_csv("wallet_changes.csv", [p_row], p_mode)


def load_wallet_changes():
    return load_csv("wallet_changes.csv", WALLET_CHANGES_HEADERS)


def save_coinlist_changes(p_data: list):
    return save_csv("coinlist_changes.csv", p_data)


def load_coinlist_changes():
    return load_csv("coinlist_changes.csv", COINLIST_CHANGES_HEADERS)


def save_favoritelist(p_coins: list):
    return save_csv("favoritelist.csv", [[c] for c in p_coins])


def load_favoritelist():
    return load_csv("favoritelist.csv", [WALLET_HEADERS[0]])


def save_trade(row: dict[str, Any] | list[Any]) -> str | None:
    """Append a trade execution record to `trades.csv` in a thread-safe manner."""
    try:
        with _STORAGE_LOCK:
            path = _get_path("trades.csv")
            needs_header = not os.path.exists(path) or os.path.getsize(path) == 0

            if isinstance(row, dict):
                record = [
                    row.get("timestamp") or row.get("Timestamp") or datetime.now(timezone.utc).isoformat(),
                    row.get("symbol") or row.get("Symbol") or row.get("coin") or "",
                    row.get("side") or row.get("Side") or "",
                    row.get("quantity") or row.get("Quantity") or "",
                    row.get("price") or row.get("Price") or "",
                    row.get("usdt_amount") or row.get("USDT Amount") or "",
                    row.get("order_id") or row.get("Order ID") or "",
                    row.get("status") or row.get("Status") or "FILLED",
                ]
            else:
                record = list(row)

            with open(path, "a", newline="", encoding="utf-8") as file:
                writer = csv.writer(file, delimiter=",")
                if needs_header:
                    writer.writerow(TRADE_HEADERS)
                writer.writerow(record)
            return path
    except Exception as e:
        LOGGER.error(f"Error saving trade: {e}")
        return None


def load_trades() -> pd.DataFrame:
    """Load persisted trade records from `trades.csv`, returning an empty DataFrame if none."""
    try:
        with _STORAGE_LOCK:
            path = _get_path("trades.csv")
            if not os.path.exists(path) or os.path.getsize(path) == 0:
                return pd.DataFrame(columns=TRADE_HEADERS)
            return pd.read_csv(path)
    except Exception as e:
        LOGGER.error(f"Error loading trades: {e}")
        return pd.DataFrame(columns=TRADE_HEADERS)
# endregion
