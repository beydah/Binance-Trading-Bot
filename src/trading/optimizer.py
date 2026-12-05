"""Walk-forward parameter grid optimizer and deterministic synthetic candle generator."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import product
from typing import Any

import numpy as np
import pandas as pd

from src.constants import BINANCE_COMISSION_RATE, CANDLE_HEADERS
from src.core import indicators as IND
from src.services import market_data_service as DATA
from src.utils.logger import LOGGER

DEFAULT_PARAM_GRID: dict[str, list[int]] = {
    "fast_ma": [12, 20, 30],
    "slow_ma": [50, 80, 120],
    "rsi_buy": [25, 30, 35],
    "rsi_sell": [65, 70, 75],
}

_PERIODS_PER_YEAR: dict[str, int] = {
    "1m": 525600,
    "5m": 105120,
    "15m": 35040,
    "30m": 17520,
    "1h": 8760,
    "2h": 4380,
    "4h": 2190,
    "6h": 1460,
    "12h": 730,
    "1d": 365,
}

_PERIOD_DELTAS: dict[str, timedelta] = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "2h": timedelta(hours=2),
    "4h": timedelta(hours=4),
    "6h": timedelta(hours=6),
    "12h": timedelta(hours=12),
    "1d": timedelta(days=1),
}

_BASE_PRICES: dict[str, float] = {
    "BTC": 60000.0,
    "ETH": 3200.0,
    "BNB": 550.0,
    "SOL": 150.0,
    "XRP": 0.65,
    "ADA": 0.55,
}


def _normalize_symbol(coin_or_symbol: str) -> tuple[str, str]:
    """Normalize a coin/symbol string into `(base_coin, '<BASE>USDT')`."""
    cleaned = str(coin_or_symbol or "BTC").upper().strip().replace("/", "").replace("-", "")
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned[:-4], cleaned
    return cleaned, f"{cleaned}USDT"


def _extract_closes_and_timestamps(
    candles_df: pd.DataFrame,
) -> tuple[pd.Series, list[str]]:
    """Extract numeric close prices and string timestamps from a candle DataFrame."""
    if candles_df is None or candles_df.empty:
        return pd.Series(dtype="float64"), []

    close_col = "Close Price" if "Close Price" in candles_df.columns else "close"
    if close_col not in candles_df.columns:
        raise ValueError("candles_df must contain 'Close Price' or 'close' column")

    working = candles_df.copy()
    working["_close_num"] = pd.to_numeric(working[close_col], errors="coerce")
    working = working.dropna(subset=["_close_num"]).reset_index(drop=True)
    closes = working["_close_num"].astype("float64")

    timestamps: list[str] = []
    for ts_col in ("Open Time", "Close Time", "timestamp", "open_time"):
        if ts_col in working.columns:
            parsed = pd.to_datetime(working[ts_col], errors="coerce", utc=True)
            if parsed.notna().all():
                timestamps = [ts.isoformat() for ts in parsed]
                break

    if not timestamps:
        timestamps = [str(i) for i in range(len(closes))]

    return closes, timestamps


def generate_synthetic_candles(
    symbol: str = "BTCUSDT",
    period: str = "4h",
    bars: int = 360,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate deterministic, realistic OHLCV candles with `CANDLE_HEADERS`."""
    if bars <= 0:
        return pd.DataFrame(columns=CANDLE_HEADERS)

    base_coin, _ = _normalize_symbol(symbol)
    start_price = _BASE_PRICES.get(base_coin, 100.0)
    delta = _PERIOD_DELTAS.get(period, timedelta(hours=4))
    rng = np.random.default_rng(seed)

    # Multi-frequency sinusoidal cycle + gentle drift + stochastic noise
    # so MA crossovers and RSI swings trigger realistically across folds.
    t = np.arange(bars, dtype="float64")
    cycle = (
        0.0045 * np.sin(2.0 * np.pi * t / 48.0)
        + 0.0025 * np.cos(2.0 * np.pi * t / 19.0)
    )
    noise = rng.normal(loc=0.0004, scale=0.011, size=bars)
    log_returns = cycle + noise
    close_prices = start_price * np.exp(np.cumsum(log_returns))

    open_prices = np.empty(bars, dtype="float64")
    open_prices[0] = start_price
    open_prices[1:] = close_prices[:-1]

    intra_spread = np.abs(rng.normal(loc=0.006, scale=0.003, size=bars))
    high_prices = np.maximum(open_prices, close_prices) * (1.0 + intra_spread)
    low_prices = np.minimum(open_prices, close_prices) * np.maximum(0.05, 1.0 - intra_spread)

    base_volume = max(10.0, 250000.0 / start_price)
    volumes = base_volume * rng.uniform(0.6, 2.2, size=bars)
    qav = volumes * close_prices
    nat = rng.integers(150, 2500, size=bars)
    taker_ratio = rng.uniform(0.42, 0.58, size=bars)
    tbbav = volumes * taker_ratio
    tbqav = qav * taker_ratio

    anchor_end = datetime(2026, 1, 1, tzinfo=timezone.utc)
    start_dt = anchor_end - delta * bars
    open_times = [start_dt + delta * i for i in range(bars)]
    close_times = [dt + delta - timedelta(milliseconds=1) for dt in open_times]

    return pd.DataFrame(
        {
            "Open Time": open_times,
            "Open Price": np.round(open_prices, 6),
            "High Price": np.round(high_prices, 6),
            "Low Price": np.round(low_prices, 6),
            "Close Price": np.round(close_prices, 6),
            "Volume": np.round(volumes, 4),
            "Close Time": close_times,
            "QAV": np.round(qav, 4),
            "NAT": nat,
            "TBBAV": np.round(tbbav, 4),
            "TBQAV": np.round(tbqav, 4),
            "Ignore": np.zeros(bars, dtype="int64"),
        },
        columns=CANDLE_HEADERS,
    )


def _compute_metrics(
    equity_series: np.ndarray,
    bar_returns: np.ndarray,
    initial_capital: float,
    period: str,
) -> dict[str, float]:
    """Compute final equity, ROI %, max drawdown %, and annualized Sharpe ratio."""
    final_equity = float(equity_series[-1]) if len(equity_series) > 0 else float(initial_capital)
    roi_pct = (
        ((final_equity - initial_capital) / initial_capital) * 100.0
        if initial_capital > 0
        else 0.0
    )

    max_dd = 0.0
    if len(equity_series) > 0:
        equity_with_start = np.concatenate(([float(initial_capital)], equity_series))
        peaks = np.maximum.accumulate(equity_with_start)
        drawdowns = np.where(peaks > 0, ((peaks - equity_with_start) / peaks) * 100.0, 0.0)
        max_dd = float(np.max(drawdowns))

    sharpe = 0.0
    if len(bar_returns) > 1:
        std = float(np.std(bar_returns, ddof=1))
        if std > 1e-12:
            periods_per_year = _PERIODS_PER_YEAR.get(period, 2190)
            sharpe = float((np.mean(bar_returns) / std) * np.sqrt(periods_per_year))

    return {
        "final_equity": round(final_equity, 4),
        "roi_pct": round(float(roi_pct), 2),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe_ratio": round(sharpe, 4),
    }


def _simulate_strategy_window(
    fast_series: pd.Series,
    slow_series: pd.Series,
    rsi_series: pd.Series,
    closes: pd.Series,
    rsi_buy: float,
    rsi_sell: float,
    period: str,
    initial_capital: float,
    eval_start: int = 0,
    slippage_bps: float = 0.0,
) -> dict[str, Any]:
    """Simulate a long-only strategy using strictly lagged `signal.shift(1)` positions."""
    if slippage_bps < 0:
        raise ValueError("slippage_bps must be non-negative")

    buy_cond = ((fast_series > slow_series) & (rsi_series < rsi_sell)) | (rsi_series <= rsi_buy)
    sell_cond = ((fast_series < slow_series) & (rsi_series > rsi_buy)) | (rsi_series >= rsi_sell)

    raw_signal = pd.Series(np.nan, index=closes.index, dtype="float64")
    raw_signal = raw_signal.mask(buy_cond, 1.0)
    raw_signal = raw_signal.mask(sell_cond, 0.0)

    # Carry forward active state; remain flat before the first valid signal.
    state = raw_signal.ffill().fillna(0.0)
    # Shift by 1 bar so decisions made at close[t-1] apply to return (t-1 -> t), eliminating look-ahead bias.
    executed_pos = state.shift(1).fillna(0.0)

    asset_returns = closes.pct_change().fillna(0.0)
    fee_rate = max(0.0, 1.0 - float(BINANCE_COMISSION_RATE))
    trade_cost_rate = fee_rate + (float(slippage_bps) / 10000.0)
    trades_mask = executed_pos.diff().fillna(0.0).abs()

    pos_slice = executed_pos.iloc[eval_start:].to_numpy(dtype="float64", copy=True)
    ret_slice = asset_returns.iloc[eval_start:].to_numpy(dtype="float64", copy=True)
    trade_slice = trades_mask.iloc[eval_start:].to_numpy(dtype="float64", copy=True)

    if len(ret_slice) == 0:
        return {
            "equity_series": np.array([], dtype="float64"),
            "bar_returns": np.array([], dtype="float64"),
            "total_trades": 0,
            "final_equity": round(float(initial_capital), 4),
            "roi_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "sharpe_ratio": 0.0,
        }

    # For the first evaluated bar of an OOS slice, check if a position is entered vs prior bar.
    if eval_start > 0:
        prev_pos = float(executed_pos.iloc[eval_start - 1])
        trade_slice[0] = abs(pos_slice[0] - prev_pos)
    else:
        trade_slice[0] = 0.0
        ret_slice[0] = 0.0

    strat_returns = (pos_slice * ret_slice) - (trade_slice * trade_cost_rate)
    strat_returns = np.clip(strat_returns, -0.9999, None)

    equity_series = float(initial_capital) * np.cumprod(1.0 + strat_returns)
    total_trades = int(np.sum(trade_slice > 0))
    metrics = _compute_metrics(equity_series, strat_returns, float(initial_capital), period)

    return {
        "equity_series": equity_series,
        "bar_returns": strat_returns,
        "total_trades": total_trades,
        **metrics,
    }


_simulate_strategy = _simulate_strategy_window


def optimize_parameter_grid(
    candles_df: pd.DataFrame,
    period: str = "4h",
    param_grid: dict[str, list[int]] | None = None,
    initial_capital: float = 1000.0,
    slippage_bps: float = 0.0,
) -> dict[str, Any]:
    """Sweep MA/RSI grid with `fast_ma < slow_ma` and `signal.shift(1)` ranked by Sharpe Ratio."""
    grid = dict(DEFAULT_PARAM_GRID)
    if param_grid:
        for key, vals in param_grid.items():
            if vals is not None:
                grid[key] = list(vals)

    fast_list = sorted({int(v) for v in grid.get("fast_ma", DEFAULT_PARAM_GRID["fast_ma"])})
    slow_list = sorted({int(v) for v in grid.get("slow_ma", DEFAULT_PARAM_GRID["slow_ma"])})
    rsi_buy_list = sorted({int(v) for v in grid.get("rsi_buy", DEFAULT_PARAM_GRID["rsi_buy"])})
    rsi_sell_list = sorted({int(v) for v in grid.get("rsi_sell", DEFAULT_PARAM_GRID["rsi_sell"])})

    valid_combos = [
        (fast_ma, slow_ma, rsi_buy, rsi_sell)
        for fast_ma, slow_ma, rsi_buy, rsi_sell in product(
            fast_list, slow_list, rsi_buy_list, rsi_sell_list
        )
        if fast_ma < slow_ma and rsi_buy < rsi_sell
    ]
    if not valid_combos:
        raise ValueError("param_grid produced zero valid combinations with fast_ma < slow_ma")

    closes, _ = _extract_closes_and_timestamps(candles_df)
    if closes.empty:
        return {
            "best_params": {},
            "best_sharpe": 0.0,
            "best_roi_pct": 0.0,
            "evaluated_combinations": 0,
            "top_candidates": [],
        }

    # Precompute indicator series once per unique MA length to avoid redundant work.
    ema_cache = {length: IND.ema(closes, length) for length in fast_list}
    sma_cache = {length: IND.sma(closes, length) for length in slow_list}
    rsi_series = IND.rsi(closes, length=14)

    candidates: list[dict[str, Any]] = []
    for fast_ma, slow_ma, rsi_buy, rsi_sell in valid_combos:
        sim = _simulate_strategy_window(
            fast_series=ema_cache[fast_ma],
            slow_series=sma_cache[slow_ma],
            rsi_series=rsi_series,
            closes=closes,
            rsi_buy=float(rsi_buy),
            rsi_sell=float(rsi_sell),
            period=period,
            initial_capital=initial_capital,
            eval_start=0,
            slippage_bps=slippage_bps,
        )
        candidates.append(
            {
                "params": {
                    "fast_ma": fast_ma,
                    "slow_ma": slow_ma,
                    "rsi_buy": rsi_buy,
                    "rsi_sell": rsi_sell,
                },
                "sharpe_ratio": sim["sharpe_ratio"],
                "roi_pct": sim["roi_pct"],
                "max_drawdown_pct": sim["max_drawdown_pct"],
                "total_trades": sim["total_trades"],
                "final_equity": sim["final_equity"],
            }
        )

    candidates.sort(key=lambda item: (item["sharpe_ratio"], item["roi_pct"]), reverse=True)
    best = candidates[0]

    return {
        "best_params": best["params"],
        "best_sharpe": best["sharpe_ratio"],
        "best_roi_pct": best["roi_pct"],
        "evaluated_combinations": len(candidates),
        "top_candidates": candidates[:5],
    }


def _compute_parameter_stability(
    chosen_params_list: list[dict[str, int]],
    grid: dict[str, list[int]],
) -> float:
    """Compute a normalized [0.0, 1.0] parameter stability score across folds."""
    if not chosen_params_list:
        return 0.0
    if len(chosen_params_list) == 1:
        return 1.0

    scores: list[float] = []
    for key in ("fast_ma", "slow_ma", "rsi_buy", "rsi_sell"):
        vals = np.array([float(p[key]) for p in chosen_params_list], dtype="float64")
        grid_vals = grid.get(key, [])
        span = float(max(grid_vals) - min(grid_vals)) if grid_vals else float(np.ptp(vals))
        if span <= 0.0:
            scores.append(1.0)
            continue
        max_std = span / 2.0
        norm_dispersion = min(1.0, float(np.std(vals, ddof=0)) / max_std)
        scores.append(1.0 - norm_dispersion)

    return round(float(np.mean(scores)), 4)


def _select_recommended_params(folds: list[dict[str, Any]]) -> dict[str, int]:
    """Select the most consistent parameter set across folds, tie-broken by OOS Sharpe."""
    if not folds:
        return {}

    counts: Counter[tuple[int, int, int, int]] = Counter()
    best_sharpe_for_tuple: dict[tuple[int, int, int, int], float] = {}
    for fold in folds:
        p = fold["best_params"]
        key = (int(p["fast_ma"]), int(p["slow_ma"]), int(p["rsi_buy"]), int(p["rsi_sell"]))
        counts[key] += 1
        sharpe = float(fold["oos_sharpe_ratio"])
        if key not in best_sharpe_for_tuple or sharpe > best_sharpe_for_tuple[key]:
            best_sharpe_for_tuple[key] = sharpe

    best_key = max(counts.keys(), key=lambda k: (counts[k], best_sharpe_for_tuple[k]))
    return {
        "fast_ma": best_key[0],
        "slow_ma": best_key[1],
        "rsi_buy": best_key[2],
        "rsi_sell": best_key[3],
    }


def run_walk_forward_optimization(
    coin: str,
    period: str = "4h",
    candles_df: pd.DataFrame | None = None,
    param_grid: dict[str, list[int]] | None = None,
    in_sample_bars: int = 160,
    out_of_sample_bars: int = 60,
    initial_capital: float = 1000.0,
    slippage_bps: float = 0.0,
    trailing_stop_pct: float | None = None,
    trailing_buy_pct: float | None = None,
    entry_delay_bars: int = 3,
    smart_execution: bool = False,
) -> dict[str, Any]:
    """Run rolling In-Sample grid optimization with blind Out-Of-Sample validation."""
    if slippage_bps < 0:
        raise ValueError("slippage_bps must be non-negative")
    base_coin, symbol = _normalize_symbol(coin)
    required_bars = max(360, int(in_sample_bars) + int(out_of_sample_bars) * 3)

    data_source = "exchange"
    df: pd.DataFrame | None = None

    if candles_df is not None and not candles_df.empty:
        df = candles_df.copy()
    else:
        try:
            fetched = DATA.get_candle_data(base_coin, p_period=period, p_limit=required_bars)
            if fetched is not None and len(fetched) >= in_sample_bars + out_of_sample_bars:
                df = fetched.copy()
        except Exception as exc:
            LOGGER.info(
                "Falling back to synthetic demo candles for %s (%s): %s",
                symbol,
                period,
                exc,
            )

    if df is None or df.empty:
        data_source = "synthetic_demo"
        df = generate_synthetic_candles(symbol=symbol, period=period, bars=required_bars, seed=42)

    closes, timestamps = _extract_closes_and_timestamps(df)
    total_bars = len(closes)

    if total_bars <= in_sample_bars:
        raise ValueError(
            f"Insufficient candle bars ({total_bars}) for in_sample_bars={in_sample_bars}"
        )

    effective_grid = dict(DEFAULT_PARAM_GRID)
    if param_grid:
        for key, vals in param_grid.items():
            if vals is not None:
                effective_grid[key] = list(vals)

    fold_windows: list[tuple[int, int, int]] = []
    start = 0
    while start + in_sample_bars + out_of_sample_bars <= total_bars:
        is_end = start + in_sample_bars
        oos_end = is_end + out_of_sample_bars
        fold_windows.append((start, is_end, oos_end))
        start += out_of_sample_bars

    if not fold_windows and total_bars > in_sample_bars:
        fold_windows.append((0, in_sample_bars, total_bars))

    folds: list[dict[str, Any]] = []
    oos_equity_curve: list[dict[str, Any]] = []
    stitched_returns: list[np.ndarray] = []
    stitched_equities: list[np.ndarray] = []

    current_equity = float(initial_capital)

    for fold_idx, (is_start, is_end, oos_end) in enumerate(fold_windows, start=1):
        is_df = df.iloc[is_start:is_end].reset_index(drop=True)
        is_result = optimize_parameter_grid(
            is_df,
            period=period,
            param_grid=effective_grid,
            initial_capital=current_equity,
            slippage_bps=slippage_bps,
        )
        chosen = is_result["best_params"]

        # Compute causal indicators across [is_start:oos_end] so warmup precedes OOS,
        # then score strictly on the blind [is_end:oos_end] OOS bars.
        window_closes = closes.iloc[is_start:oos_end].reset_index(drop=True)
        fast_series = IND.ema(window_closes, int(chosen["fast_ma"]))
        slow_series = IND.sma(window_closes, int(chosen["slow_ma"]))
        rsi_series = IND.rsi(window_closes, length=14)

        oos_offset = is_end - is_start
        oos_sim = _simulate_strategy_window(
            fast_series=fast_series,
            slow_series=slow_series,
            rsi_series=rsi_series,
            closes=window_closes,
            rsi_buy=float(chosen["rsi_buy"]),
            rsi_sell=float(chosen["rsi_sell"]),
            period=period,
            initial_capital=current_equity,
            eval_start=oos_offset,
            slippage_bps=slippage_bps,
        )

        fold_end_equity = float(oos_sim["final_equity"])
        stitched_equities.append(oos_sim["equity_series"])
        stitched_returns.append(oos_sim["bar_returns"])

        for local_idx, eq_val in enumerate(oos_sim["equity_series"]):
            global_idx = is_end + local_idx
            oos_equity_curve.append(
                {
                    "bar_index": global_idx,
                    "timestamp": timestamps[global_idx],
                    "equity": round(float(eq_val), 4),
                    "fold": fold_idx,
                }
            )

        folds.append(
            {
                "fold": fold_idx,
                "is_start": is_start,
                "is_end": is_end,
                "oos_start": is_end,
                "oos_end": oos_end,
                "best_params": chosen,
                "is_sharpe_ratio": is_result["best_sharpe"],
                "is_roi_pct": is_result["best_roi_pct"],
                "oos_sharpe_ratio": oos_sim["sharpe_ratio"],
                "oos_roi_pct": oos_sim["roi_pct"],
                "oos_max_drawdown_pct": oos_sim["max_drawdown_pct"],
                "oos_trades": oos_sim["total_trades"],
                "oos_start_equity": round(current_equity, 4),
                "oos_end_equity": round(fold_end_equity, 4),
            }
        )
        current_equity = fold_end_equity

    all_equities = (
        np.concatenate(stitched_equities) if stitched_equities else np.array([], dtype="float64")
    )
    all_returns = (
        np.concatenate(stitched_returns) if stitched_returns else np.array([], dtype="float64")
    )
    overall = _compute_metrics(all_equities, all_returns, float(initial_capital), period)

    chosen_params_list = [f["best_params"] for f in folds]
    stability_score = _compute_parameter_stability(chosen_params_list, effective_grid)
    recommended = _select_recommended_params(folds)

    return {
        "symbol": symbol,
        "period": period,
        "data_source": data_source,
        "folds_count": len(folds),
        "in_sample_bars": int(in_sample_bars),
        "out_of_sample_bars": int(out_of_sample_bars),
        "initial_capital": round(float(initial_capital), 2),
        "slippage_bps": round(float(slippage_bps), 4),
        "oos_final_equity": overall["final_equity"],
        "oos_roi_pct": overall["roi_pct"],
        "oos_sharpe_ratio": overall["sharpe_ratio"],
        "oos_max_drawdown_pct": overall["max_drawdown_pct"],
        "parameter_stability_score": stability_score,
        "recommended_params": recommended,
        "folds": folds,
        "oos_equity_curve": oos_equity_curve,
    }
