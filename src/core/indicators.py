"""Pure pandas/numpy technical indicators and Golden Five signal evaluation."""

from typing import Any, Iterable

import numpy as np
import pandas as pd

from src.constants import (
    GOLDEN_FIVE_BUY_LIMIT,
    GOLDEN_FIVE_SELL_LIMIT,
    MA_LENGTHS,
    RSI_LENGTHS,
)


def _to_series(prices: pd.Series | pd.DataFrame | Iterable[float]) -> pd.Series:
    """Convert list, array, Series, or DataFrame close prices into a float64 Series."""
    if isinstance(prices, pd.DataFrame):
        if "Close Price" in prices.columns:
            series = prices["Close Price"]
        elif "close" in prices.columns:
            series = prices["close"]
        else:
            raise ValueError("DataFrame must contain 'Close Price' or 'close' column")
        return pd.to_numeric(series, errors="coerce").astype("float64")
    if isinstance(prices, pd.Series):
        return pd.to_numeric(prices, errors="coerce").astype("float64")
    return pd.Series(list(prices), dtype="float64")


def sma(prices: pd.Series | Iterable[float], length: int) -> pd.Series:
    """Compute Simple Moving Average (SMA) over `length` periods."""
    series = _to_series(prices)
    return series.rolling(window=length, min_periods=length).mean()


def ema(prices: pd.Series | Iterable[float], length: int) -> pd.Series:
    """Compute Exponential Moving Average (EMA) over `length` periods."""
    series = _to_series(prices)
    return series.ewm(span=length, adjust=False, min_periods=length).mean()


def rsi(prices: pd.Series | Iterable[float], length: int = 14) -> pd.Series:
    """Compute Wilder's Relative Strength Index (RSI), handling zero gain/loss edges."""
    series = _to_series(prices)
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)

    avg_gain = gain.ewm(alpha=1.0 / length, min_periods=length, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, min_periods=length, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi_series = 100.0 - (100.0 / (1.0 + rs))

    valid = avg_gain.notna() & avg_loss.notna()
    both_zero = valid & (avg_gain == 0.0) & (avg_loss == 0.0)
    only_loss_zero = valid & (avg_loss == 0.0) & (avg_gain > 0.0)
    only_gain_zero = valid & (avg_gain == 0.0) & (avg_loss > 0.0)

    rsi_series = rsi_series.mask(only_loss_zero, 100.0)
    rsi_series = rsi_series.mask(only_gain_zero, 0.0)
    rsi_series = rsi_series.mask(both_zero, 50.0)
    return rsi_series


def stoch_rsi(
    prices: pd.Series | Iterable[float],
    length: int = 14,
    rsi_length: int = 14,
    k: int = 3,
    d: int = 3,
) -> pd.DataFrame:
    """Compute Stochastic RSI returning a DataFrame with `stochRSI_K` and `stochRSI_D`."""
    rsi_vals = rsi(prices, length=rsi_length)
    min_rsi = rsi_vals.rolling(window=length, min_periods=length).min()
    max_rsi = rsi_vals.rolling(window=length, min_periods=length).max()
    denom = max_rsi - min_rsi

    valid = rsi_vals.notna() & min_rsi.notna() & max_rsi.notna()
    raw_stoch = ((rsi_vals - min_rsi) / denom.replace(0.0, np.nan)) * 100.0
    raw_stoch = raw_stoch.mask(valid & (denom == 0.0), 0.0)

    k_series = raw_stoch.rolling(window=k, min_periods=k).mean()
    d_series = k_series.rolling(window=d, min_periods=d).mean()

    return pd.DataFrame(
        {"stochRSI_K": k_series, "stochRSI_D": d_series},
        index=rsi_vals.index,
    )


def macd(
    prices: pd.Series | Iterable[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> pd.DataFrame:
    """Compute MACD line, signal line, and histogram."""
    fast_ema = ema(prices, length=fast)
    slow_ema = ema(prices, length=slow)
    macd_line = fast_ema - slow_ema
    signal_line = macd_line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    histogram = macd_line - signal_line
    return pd.DataFrame(
        {"macd": macd_line, "signal": signal_line, "histogram": histogram},
        index=macd_line.index,
    )


def bollinger_bands(
    prices: pd.Series | Iterable[float],
    length: int = 20,
    std_dev: float = 2.0,
) -> pd.DataFrame:
    """Compute Bollinger Bands (`upper`, `middle`, `lower`)."""
    series = _to_series(prices)
    middle = sma(series, length=length)
    std = series.rolling(window=length, min_periods=length).std(ddof=0)
    upper = middle + (std_dev * std)
    lower = middle - (std_dev * std)
    return pd.DataFrame(
        {"upper": upper, "middle": middle, "lower": lower},
        index=series.index,
    )


def atr(
    high: pd.Series | Iterable[float],
    low: pd.Series | Iterable[float],
    close: pd.Series | Iterable[float],
    length: int = 14,
) -> pd.Series:
    """Compute Average True Range (ATR) using Wilder's smoothing."""
    h = _to_series(high)
    l = _to_series(low)
    c = _to_series(close)
    prev_c = c.shift(1)
    true_range = pd.concat(
        [(h - l).abs(), (h - prev_c).abs(), (l - prev_c).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1.0 / length, min_periods=length, adjust=False).mean()


def _safe_float(value: Any) -> float | None:
    """Convert scalar value to float, returning None for NaN/None."""
    if value is None or pd.isna(value):
        return None
    return float(value)


def compute_indicator_snapshot(df_or_prices: pd.DataFrame | pd.Series | Iterable[float]) -> dict[str, Any]:
    """Compute a JSON-serializable snapshot of all technical indicators and signals."""
    high_series = None
    low_series = None

    if isinstance(df_or_prices, pd.DataFrame):
        close_series = _to_series(df_or_prices).reset_index(drop=True)
        if "High Price" in df_or_prices.columns and "Low Price" in df_or_prices.columns:
            high_series = _to_series(df_or_prices["High Price"]).reset_index(drop=True)
            low_series = _to_series(df_or_prices["Low Price"]).reset_index(drop=True)
        elif "high" in df_or_prices.columns and "low" in df_or_prices.columns:
            high_series = _to_series(df_or_prices["high"]).reset_index(drop=True)
            low_series = _to_series(df_or_prices["low"]).reset_index(drop=True)
    else:
        close_series = _to_series(df_or_prices).reset_index(drop=True)

    if close_series.empty:
        return {
            "price": None,
            "ema_20": None,
            "sma_40": None,
            "sma_80": None,
            "sma_160": None,
            "rsi": None,
            "rsi_14": None,
            "stoch_rsi_k": None,
            "stoch_rsi_d": None,
            "macd": None,
            "macd_signal": None,
            "macd_histogram": None,
            "bb_upper": None,
            "bb_middle": None,
            "bb_lower": None,
            "atr": None,
            "golden_five": [0, 0],
            "signal_score": 0,
            "signal": "HOLD",
        }

    ema_20 = ema(close_series, MA_LENGTHS[0])
    sma_40 = sma(close_series, MA_LENGTHS[1])
    sma_80 = sma(close_series, MA_LENGTHS[2])
    sma_160 = sma(close_series, MA_LENGTHS[3])
    rsi_10 = rsi(close_series, RSI_LENGTHS[1])
    rsi_14 = rsi(close_series, 14)
    stoch_df = stoch_rsi(
        close_series,
        length=RSI_LENGTHS[0],
        rsi_length=RSI_LENGTHS[0],
        k=RSI_LENGTHS[0],
        d=RSI_LENGTHS[0],
    )
    macd_df = macd(close_series)
    bb_df = bollinger_bands(close_series)
    atr_series = (
        atr(high_series, low_series, close_series)
        if high_series is not None and low_series is not None
        else None
    )

    golden_five = F_Golden_Five(close_series)
    signal_score = F_Golden_Five_Signal(golden_five)
    signal_label = "BUY" if signal_score == 1 else ("SELL" if signal_score == -1 else "HOLD")

    return {
        "price": _safe_float(close_series.iloc[-1]),
        "ema_20": _safe_float(ema_20.iloc[-1]),
        "sma_40": _safe_float(sma_40.iloc[-1]),
        "sma_80": _safe_float(sma_80.iloc[-1]),
        "sma_160": _safe_float(sma_160.iloc[-1]),
        "rsi": _safe_float(rsi_10.iloc[-1]),
        "rsi_14": _safe_float(rsi_14.iloc[-1]),
        "stoch_rsi_k": _safe_float(stoch_df["stochRSI_K"].iloc[-1]),
        "stoch_rsi_d": _safe_float(stoch_df["stochRSI_D"].iloc[-1]),
        "macd": _safe_float(macd_df["macd"].iloc[-1]),
        "macd_signal": _safe_float(macd_df["signal"].iloc[-1]),
        "macd_histogram": _safe_float(macd_df["histogram"].iloc[-1]),
        "bb_upper": _safe_float(bb_df["upper"].iloc[-1]),
        "bb_middle": _safe_float(bb_df["middle"].iloc[-1]),
        "bb_lower": _safe_float(bb_df["lower"].iloc[-1]),
        "atr": _safe_float(atr_series.iloc[-1]) if atr_series is not None else None,
        "golden_five": golden_five,
        "signal_score": signal_score,
        "signal": signal_label,
    }


# region Backwards-Compatible Wrappers
def F_Sma(p_ma_length: int, p_prices: list | pd.Series) -> pd.Series:
    return sma(p_prices, length=p_ma_length)


def F_Ema(p_ma_length: int, p_prices: list | pd.Series) -> pd.Series:
    return ema(p_prices, length=p_ma_length)


def F_Rsi(p_prices: list | pd.Series) -> pd.Series:
    return rsi(p_prices, length=RSI_LENGTHS[1])


def F_Stoch_Rsi(p_prices: list | pd.Series) -> pd.Series:
    stoch_df = stoch_rsi(
        p_prices,
        length=RSI_LENGTHS[0],
        rsi_length=RSI_LENGTHS[0],
        k=RSI_LENGTHS[0],
        d=RSI_LENGTHS[0],
    )
    return stoch_df["stochRSI_K"]


def F_Golden_Five(p_prices: list | pd.Series) -> list[int]:
    full_signals = F_Full_Signals(p_prices)
    signal_buy = signal_sell = 0
    for signal in full_signals:
        if signal == 1:
            signal_buy += 1
        elif signal == -1:
            signal_sell += 1
    return [signal_buy, signal_sell]


def F_Golden_Five_Test(
    p_old_price,
    p_price,
    p_old_ema25,
    p_ema25,
    p_old_sma25,
    p_sma25,
    p_old_sma50,
    p_sma50,
    p_old_sma200,
    p_sma200,
    p_rsi_num,
    p_stoch_rsi_num,
) -> list[int]:
    ema_signal = F_Dca_Signal(p_old_price, p_price, p_old_ema25, p_ema25)
    dca_signal = F_Dca_Signal(p_old_price, p_price, p_old_sma25, p_sma25)
    golden_cross_signal = F_Golden_Cross_Signal(p_old_sma50, p_sma50, p_old_sma200, p_sma200)
    rsi_signal = F_Rsi_Signal(p_rsi_num)
    stoch_rsi_signal = F_Rsi_Signal(p_stoch_rsi_num)
    indicator_signals = [ema_signal, dca_signal, golden_cross_signal, rsi_signal, stoch_rsi_signal]
    signal_buy = signal_sell = 0
    for signal in indicator_signals:
        if signal == 1:
            signal_buy += 1
        elif signal == -1:
            signal_sell += 1
    return [signal_buy, signal_sell]


def F_Dca_Signal(p_old_prices, p_prices, p_old_sma25, p_sma25) -> int:
    if pd.isna(p_prices) or pd.isna(p_sma25):
        return 0
    if p_prices > p_sma25:
        return 1
    elif p_prices < p_sma25:
        return -1
    return 0


def F_Golden_Cross_Signal(p_old_sma50, p_sma50, p_old_sma200, p_sma200) -> int:
    if pd.isna(p_sma50) or pd.isna(p_sma200):
        return 0
    if p_sma50 > p_sma200:
        return 1
    elif p_sma50 < p_sma200:
        return -1
    return 0


def F_Rsi_Signal(p_rsi_num: float) -> int:
    if pd.isna(p_rsi_num):
        return 0
    if p_rsi_num < 30:
        return 1
    elif p_rsi_num > 70:
        return -1
    return 0


def F_Full_Signals(p_prices: list | pd.Series) -> list[int]:
    series = _to_series(p_prices).reset_index(drop=True)
    if len(series) < 3:
        return [0, 0, 0, 0, 0]

    ema25 = F_Ema(p_ma_length=MA_LENGTHS[0], p_prices=series)
    sma25 = F_Sma(p_ma_length=MA_LENGTHS[1], p_prices=series)
    sma50 = F_Sma(p_ma_length=MA_LENGTHS[2], p_prices=series)
    sma200 = F_Sma(p_ma_length=MA_LENGTHS[3], p_prices=series)
    rsi_series = F_Rsi(series)
    stoch_k = F_Stoch_Rsi(series)

    last = len(series) - 2
    return [
        F_Dca_Signal(series.iloc[last - 1], series.iloc[last], ema25.iloc[last - 1], ema25.iloc[last]),
        F_Dca_Signal(series.iloc[last - 1], series.iloc[last], sma25.iloc[last - 1], sma25.iloc[last]),
        F_Golden_Cross_Signal(sma50.iloc[last - 1], sma50.iloc[last], sma200.iloc[last - 1], sma200.iloc[last]),
        F_Rsi_Signal(rsi_series.iloc[last]),
        F_Rsi_Signal(stoch_k.iloc[last]),
    ]


def F_Golden_Five_Signal(p_golden_nums: list[int]) -> int:
    if p_golden_nums[0] >= GOLDEN_FIVE_BUY_LIMIT:
        return 1
    elif p_golden_nums[1] >= GOLDEN_FIVE_SELL_LIMIT:
        return -1
    return 0
# endregion
