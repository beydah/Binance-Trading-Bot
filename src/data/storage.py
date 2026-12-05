"""Thread-safe local CSV and text storage helpers."""

import csv
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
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


def _safe_data_path(filename: str) -> Path:
    """Resolve `filename` inside `DATA_DIR`, rejecting path separators and traversal."""
    if not filename or not isinstance(filename, str):
        raise ValueError("Unsafe storage path rejected")
    if "/" in filename or "\\" in filename or "\x00" in filename:
        raise ValueError("Unsafe storage path rejected")
    candidate = Path(filename)
    if (
        candidate.is_absolute()
        or ".." in candidate.parts
        or ".." in candidate.stem
        or candidate.name != filename
    ):
        raise ValueError("Unsafe storage path rejected")

    base_dir = Path(DATA_DIR).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    resolved = (base_dir / candidate).resolve()
    if not resolved.is_relative_to(base_dir) or resolved == base_dir:
        raise ValueError("Unsafe storage path rejected")
    return resolved


def _get_path(p_filename: str) -> str:
    return str(_safe_data_path(p_filename))


# region Generic CSV I/O
def save_csv(p_filename: str, p_data: list, p_mode: str = "w"):
    path = _safe_data_path(p_filename)
    try:
        with _STORAGE_LOCK:
            with open(path, p_mode, newline="", encoding="utf-8") as file:
                writer = csv.writer(file, delimiter=",")
                writer.writerows(p_data)
            return str(path)
    except Exception as e:
        LOGGER.error(f"Error saving CSV {p_filename}: {e}")
        return None


def load_csv(p_filename: str, p_headers: list = None):
    path = _safe_data_path(p_filename)
    try:
        with _STORAGE_LOCK:
            if not path.exists():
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
    _safe_data_path(filename)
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
        path = _safe_data_path(filename)
        if not path.exists():
            return None
        return load_csv(filename, CANDLE_HEADERS)


def delete_candle_file(p_coin: str, p_period: str):
    filename = f"{p_coin}_{p_period}.csv"
    with _STORAGE_LOCK:
        path = _safe_data_path(filename)
        if path.exists():
            path.unlink()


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


def _to_float(value: Any, default: float = 0.0) -> float:
    """Convert a trade field to float safely."""
    if value is None or value == "":
        return default
    return float(value)


def _to_optional_float(value: Any) -> float | None:
    """Convert an optional trade field to float or return None."""
    if value is None or value == "":
        return None
    return float(value)


def _to_optional_int(value: Any) -> int | None:
    """Convert an optional trade field to int or return None."""
    if value is None or value == "":
        return None
    return int(value)


def _mirror_trade_to_ledger(row: dict[str, Any] | list[Any], record: list[Any]) -> None:
    """Best-effort mirror a CSV trade record into the SQLAlchemy PnL ledger."""
    try:
        from src.data.database import resolve_database_url
        from src.data.ledger import record_order_execution

        if isinstance(row, dict):
            timestamp = row.get("timestamp") or row.get("Timestamp") or (record[0] if len(record) > 0 else None)
            symbol = str(row.get("symbol") or row.get("Symbol") or row.get("coin") or "").strip()
            side = str(row.get("side") or row.get("Side") or "").strip()
            quantity = _to_float(row.get("quantity") if "quantity" in row else row.get("Quantity"))
            price = _to_float(row.get("price") if "price" in row else row.get("Price"))
            usdt_raw = row.get("usdt_amount") if "usdt_amount" in row else row.get("USDT Amount")
            usdt_amount = _to_optional_float(usdt_raw)
            order_id = row.get("order_id") if "order_id" in row else row.get("Order ID")
            status = str(row.get("status") or row.get("Status") or "FILLED").strip()
            order_type = str(row.get("order_type") or row.get("Order Type") or "MARKET").strip()
            order_list_id = row.get("order_list_id")
            fee_usdt = _to_float(row.get("fee_usdt"), default=0.0)
            stop_price = _to_optional_float(row.get("stop_price"))
            take_profit_price = _to_optional_float(row.get("take_profit_price"))
            trailing_delta_bips = _to_optional_int(row.get("trailing_delta_bips"))
        else:
            timestamp = record[0] if len(record) > 0 else None
            symbol = str(record[1]).strip() if len(record) > 1 else ""
            side = str(record[2]).strip() if len(record) > 2 else ""
            quantity = _to_float(record[3]) if len(record) > 3 else 0.0
            price = _to_float(record[4]) if len(record) > 4 else 0.0
            usdt_amount = _to_optional_float(record[5]) if len(record) > 5 else None
            order_id = record[6] if len(record) > 6 else None
            status = str(record[7]).strip() if len(record) > 7 and record[7] else "FILLED"
            order_type = "MARKET"
            order_list_id = None
            fee_usdt = 0.0
            stop_price = None
            take_profit_price = None
            trailing_delta_bips = None

        if not symbol or not side:
            return

        record_order_execution(
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=price,
            usdt_amount=usdt_amount,
            order_type=order_type,
            status=status,
            exchange_order_id=str(order_id) if order_id not in (None, "") else None,
            order_list_id=str(order_list_id) if order_list_id not in (None, "") else None,
            fee_usdt=fee_usdt,
            stop_price=stop_price,
            take_profit_price=take_profit_price,
            trailing_delta_bips=trailing_delta_bips,
            created_at=timestamp,
            db_url=resolve_database_url(data_dir=DATA_DIR),
        )
    except Exception as e:
        LOGGER.warning(f"Best-effort ledger mirror skipped: {e}")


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

            _mirror_trade_to_ledger(row, record)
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
