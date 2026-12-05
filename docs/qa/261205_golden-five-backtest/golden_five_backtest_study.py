"""Golden-Five Historical Backtest, Walk-Forward, Regime, Drawdown, and VaR Study.

Fetches real historical OHLCV klines (~365 days + 160 warmup bars) from Binance
public endpoints for BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, and XRPUSDT across
1h, 4h, and 1d timeframes, runs src.trading.strategy.run_backtest (0.1% spot fee,
$10,000 initial capital, monthly_addition=0.0) and
src.trading.optimizer.run_walk_forward_optimization (6 rolling folds), and
saves structured JSON output to D:\\Self\\05_Temp\\golden_five_backtest_results.json.
"""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd

BOT_ROOT = Path(r"D:\Self\03_Product\Binance-Trading-Bot")
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))

# Ensure importing bot modules never writes into BOT_ROOT.
os.environ.setdefault("DATA_DIR", tempfile.gettempdir())

from src.constants import CANDLE_HEADERS, MA_LENGTHS, MIN_USDT_BALANCE, RSI_LENGTHS  # noqa: E402
from src.core import indicators as IND  # noqa: E402
from src.trading import optimizer as OPT  # noqa: E402
from src.trading import strategy as STRAT  # noqa: E402

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
PERIODS = ["1h", "4h", "1d"]
SPOT_FEE_FACTOR = 0.999  # 0.1% Binance spot fee (1 - 0.001)
INITIAL_CAPITAL = 10_000.0
WARMUP_BARS = MA_LENGTHS[3]  # 160 bars required by run_backtest

PRIMARY_ENDPOINTS = [
    "https://data-api.binance.vision/api/v3/klines",
    "https://api.binance.com/api/v3/klines",
]

PERIOD_MS = {
    "1h": 3_600_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}

# Evaluation window: 2025-12-01 00:00 UTC to 2026-12-05 00:00 UTC (369 days = ~365 days)
# so that all 12 calendar months Dec 2025 .. Nov 2026 are complete, plus Dec 1-4 2026.
EVAL_START_DT = datetime(2025, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
EVAL_END_DT = datetime(2026, 12, 5, 0, 0, 0, tzinfo=timezone.utc)

OUT_PATH = Path(r"D:\Self\05_Temp\golden_five_backtest_results.json")


def fetch_klines(
    client: httpx.Client,
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int,
) -> pd.DataFrame:
    """Fetch paginated OHLCV klines from Binance public API with fallback."""
    step_ms = PERIOD_MS[interval]
    rows: list[list[Any]] = []
    cursor = start_ms

    while cursor < end_ms:
        params = {
            "symbol": symbol,
            "interval": interval,
            "startTime": cursor,
            "endTime": end_ms - 1,
            "limit": 1000,
        }
        batch = None
        last_exc: Exception | None = None
        for url in PRIMARY_ENDPOINTS:
            for attempt in range(3):
                try:
                    resp = client.get(url, params=params, timeout=20.0)
                    if resp.status_code == 200:
                        batch = resp.json()
                        break
                    last_exc = RuntimeError(f"HTTP {resp.status_code} from {url}")
                except Exception as exc:
                    last_exc = exc
                time.sleep(0.4 * (attempt + 1))
            if batch is not None:
                break

        if batch is None:
            raise RuntimeError(f"Failed fetching {symbol} {interval}: {last_exc}")

        if not batch:
            break

        rows.extend(batch)
        last_open_ms = int(batch[-1][0])
        next_cursor = last_open_ms + step_ms
        if next_cursor <= cursor:
            break
        cursor = next_cursor
        if len(batch) < 1000:
            break

    if not rows:
        raise RuntimeError(f"Zero candles returned for {symbol} {interval}")

    # Deduplicate by open_time and sort ascending.
    seen: dict[int, list[Any]] = {}
    for r in rows:
        seen[int(r[0])] = r
    ordered = [seen[k] for k in sorted(seen.keys())]

    df = pd.DataFrame(
        {
            "Open Time": pd.to_datetime([int(r[0]) for r in ordered], unit="ms", utc=True),
            "Open Price": [float(r[1]) for r in ordered],
            "High Price": [float(r[2]) for r in ordered],
            "Low Price": [float(r[3]) for r in ordered],
            "Close Price": [float(r[4]) for r in ordered],
            "Volume": [float(r[5]) for r in ordered],
            "Close Time": pd.to_datetime([int(r[6]) for r in ordered], unit="ms", utc=True),
            "QAV": [float(r[7]) for r in ordered],
            "NAT": [int(r[8]) for r in ordered],
            "TBBAV": [float(r[9]) for r in ordered],
            "TBQAV": [float(r[10]) for r in ordered],
            "Ignore": [int(r[11]) for r in ordered],
        },
        columns=CANDLE_HEADERS,
    )
    return df


def trace_backtest_curve(
    df: pd.DataFrame,
    period: str,
    initial_capital: float,
    fee_factor: float,
) -> dict[str, Any]:
    """Reproduce exact run_backtest bar-by-bar equity curve, signals, and buy-and-hold."""
    closes = pd.to_numeric(df["Close Price"], errors="coerce").dropna().reset_index(drop=True)
    timestamps = pd.to_datetime(df["Open Time"], utc=True).reset_index(drop=True)

    ema20 = IND.ema(closes, MA_LENGTHS[0])
    sma40 = IND.sma(closes, MA_LENGTHS[1])
    sma80 = IND.sma(closes, MA_LENGTHS[2])
    sma160 = IND.sma(closes, MA_LENGTHS[3])
    rsi_vals = IND.rsi(closes, RSI_LENGTHS[1])
    stoch_k = IND.stoch_rsi(
        closes,
        length=RSI_LENGTHS[0],
        rsi_length=RSI_LENGTHS[0],
        k=RSI_LENGTHS[0],
        d=RSI_LENGTHS[0],
    )["stochRSI_K"]

    warmup = WARMUP_BARS if len(closes) > WARMUP_BARS + 1 else 1
    cash = float(initial_capital)
    coin_qty = 0.0
    avg_entry_price = 0.0
    buy_trades = 0
    sell_trades = 0
    winning_trades = 0
    closed_trades = 0

    eval_ts: list[pd.Timestamp] = []
    eval_prices: list[float] = []
    equity_curve: list[float] = []
    in_position: list[bool] = []
    trade_events: list[dict[str, Any]] = []

    for i in range(warmup, len(closes)):
        price = float(closes.iloc[i])
        prev_price = float(closes.iloc[i - 1])
        ts = timestamps.iloc[i]

        gf_counts = IND.F_Golden_Five_Test(
            p_old_price=prev_price,
            p_price=price,
            p_old_ema25=ema20.iloc[i - 1],
            p_ema25=ema20.iloc[i],
            p_old_sma25=sma40.iloc[i - 1],
            p_sma25=sma40.iloc[i],
            p_old_sma50=sma80.iloc[i - 1],
            p_sma50=sma80.iloc[i],
            p_old_sma200=sma160.iloc[i - 1],
            p_sma200=sma160.iloc[i],
            p_rsi_num=rsi_vals.iloc[i],
            p_stoch_rsi_num=stoch_k.iloc[i],
        )
        signal = IND.F_Golden_Five_Signal(gf_counts)

        if signal == 1 and cash > MIN_USDT_BALANCE and price > 0:
            bought_qty = (cash / price) * fee_factor
            total_cost = (coin_qty * avg_entry_price) + cash
            coin_qty += bought_qty
            avg_entry_price = total_cost / coin_qty if coin_qty > 0 else price
            cash = 0.0
            buy_trades += 1
            trade_events.append({"ts": ts.isoformat(), "side": "BUY", "price": price})
        elif signal == -1 and coin_qty > 0 and price > 0:
            proceeds = coin_qty * price * fee_factor
            closed_trades += 1
            if (price * fee_factor) > avg_entry_price:
                winning_trades += 1
            cash += proceeds
            coin_qty = 0.0
            avg_entry_price = 0.0
            sell_trades += 1
            trade_events.append({"ts": ts.isoformat(), "side": "SELL", "price": price})

        equity = cash + (coin_qty * price)
        eval_ts.append(ts)
        eval_prices.append(price)
        equity_curve.append(equity)
        in_position.append(coin_qty > 0.0)

    # Buy & Hold baseline starting at first evaluated bar (with 0.1% entry fee or raw price ratio).
    # Standard benchmark: raw price appreciation of $10,000 invested at first bar close.
    p0 = eval_prices[0]
    bh_curve = [float(initial_capital) * (p / p0) for p in eval_prices]
    bh_roi_pct = ((bh_curve[-1] - initial_capital) / initial_capital) * 100.0

    # Buy & Hold Max Drawdown
    bh_peak = 0.0
    bh_max_dd = 0.0
    for v in bh_curve:
        if v > bh_peak:
            bh_peak = v
        if bh_peak > 0:
            dd = (bh_peak - v) / bh_peak * 100.0
            if dd > bh_max_dd:
                bh_max_dd = dd

    # Strategy exposure (% of bars holding coin)
    exposure_pct = (sum(1 for x in in_position if x) / len(in_position) * 100.0) if in_position else 0.0

    curve_df = pd.DataFrame(
        {
            "ts": eval_ts,
            "price": eval_prices,
            "strat_eq": equity_curve,
            "bh_eq": bh_curve,
            "in_pos": in_position,
        }
    )
    curve_df["date"] = curve_df["ts"].dt.strftime("%Y-%m-%d")

    return {
        "curve_df": curve_df,
        "bh_final_equity": round(bh_curve[-1], 2),
        "bh_roi_pct": round(bh_roi_pct, 2),
        "bh_max_drawdown_pct": round(bh_max_dd, 2),
        "exposure_pct": round(exposure_pct, 1),
        "closed_trades": closed_trades,
        "winning_trades": winning_trades,
        "trade_events": trade_events,
        "eval_start": eval_ts[0].isoformat(),
        "eval_end": eval_ts[-1].isoformat(),
        "eval_bars": len(eval_ts),
    }


def compute_var_cvar(returns: np.ndarray, alpha: float) -> dict[str, float]:
    """Compute Historical and Parametric (Gaussian) VaR & CVaR at confidence (1 - alpha)."""
    # Positive loss percentages (e.g. +4.25 means 4.25% daily loss)
    r = returns[~np.isnan(returns)]
    if len(r) < 5:
        return {"hist_var": 0.0, "hist_cvar": 0.0, "param_var": 0.0, "param_cvar": 0.0}

    q = float(np.quantile(r, alpha))
    tail = r[r <= q]
    hist_var = max(0.0, -q * 100.0)
    hist_cvar = max(0.0, -float(np.mean(tail)) * 100.0) if len(tail) > 0 else hist_var

    mu = float(np.mean(r))
    sigma = float(np.std(r, ddof=1))
    # Normal inverse CDF for alpha=0.05 (-1.6448536) and alpha=0.01 (-2.3263479)
    # Using exact scipy-free standard normal ppf / pdf constants
    z_map = {0.05: 1.6448536269514722, 0.01: 2.3263478740408408}
    z = z_map[alpha]
    phi_z = math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)
    param_var = max(0.0, (-mu + z * sigma) * 100.0)
    param_cvar = max(0.0, (-mu + sigma * (phi_z / alpha)) * 100.0)

    return {
        "hist_var": round(hist_var, 2),
        "hist_cvar": round(hist_cvar, 2),
        "param_var": round(param_var, 2),
        "param_cvar": round(param_cvar, 2),
    }


def main() -> None:
    # Patch module-level commission rate to real 0.1% Binance Spot fee (0.999)
    STRAT.BINANCE_COMISSION_RATE = SPOT_FEE_FACTOR
    OPT.BINANCE_COMISSION_RATE = SPOT_FEE_FACTOR

    eval_start_ms = int(EVAL_START_DT.timestamp() * 1000)
    eval_end_ms = int(EVAL_END_DT.timestamp() * 1000)

    raw_candles: dict[str, dict[str, pd.DataFrame]] = {s: {} for s in SYMBOLS}
    backtests: dict[str, dict[str, Any]] = {p: {} for p in PERIODS}
    daily_curves_4h: dict[str, pd.DataFrame] = {}

    print("Fetching real historical klines from Binance public API...")
    with httpx.Client(headers={"User-Agent": "GoldenFiveBacktestStudy/1.0"}) as client:
        for symbol in SYMBOLS:
            for period in PERIODS:
                # Fetch 160 warmup bars prior to EVAL_START_DT so run_backtest starts evaluating right at EVAL_START_DT
                fetch_start_ms = eval_start_ms - (WARMUP_BARS * PERIOD_MS[period])
                df = fetch_klines(client, symbol, period, fetch_start_ms, eval_end_ms)
                raw_candles[symbol][period] = df
                print(
                    f"  {symbol} {period}: {len(df)} bars "
                    f"({df['Open Time'].iloc[0].strftime('%Y-%m-%d')} -> {df['Open Time'].iloc[-1].strftime('%Y-%m-%d')})"
                )

    print("Running strategy.run_backtest (0.1% spot fee, $10,000, monthly_addition=0)...")
    for period in PERIODS:
        for symbol in SYMBOLS:
            df = raw_candles[symbol][period]
            STRAT.BINANCE_COMISSION_RATE = SPOT_FEE_FACTOR
            res = STRAT.run_backtest(
                coin=symbol,
                period=period,
                initial_capital=INITIAL_CAPITAL,
                monthly_addition=0.0,
                candles_df=df,
            )
            traced = trace_backtest_curve(df, period, INITIAL_CAPITAL, SPOT_FEE_FACTOR)
            curve_df = traced["curve_df"]

            # Assert exact match between trace and run_backtest
            assert abs(float(curve_df["strat_eq"].iloc[-1]) - res["final_equity"]) < 0.05, (
                f"Equity mismatch {symbol} {period}: {curve_df['strat_eq'].iloc[-1]} vs {res['final_equity']}"
            )
            assert (res["buy_trades"] + res["sell_trades"]) == res["total_trades"]

            backtests[period][symbol] = {
                **res,
                "bh_final_equity": traced["bh_final_equity"],
                "bh_roi_pct": traced["bh_roi_pct"],
                "bh_max_drawdown_pct": traced["bh_max_drawdown_pct"],
                "alpha_pct": round(res["roi_pct"] - traced["bh_roi_pct"], 2),
                "dd_reduction_pct": round(traced["bh_max_drawdown_pct"] - res["max_drawdown_pct"], 2),
                "exposure_pct": traced["exposure_pct"],
                "closed_trades": traced["closed_trades"],
                "winning_trades": traced["winning_trades"],
                "eval_start": traced["eval_start"],
                "eval_end": traced["eval_end"],
                "eval_bars": traced["eval_bars"],
            }

            if period == "4h":
                # Resample to daily close-of-day snapshots for charting, regime, drawdown, VaR
                daily = (
                    curve_df.groupby("date", as_index=False)
                    .last()[["date", "price", "strat_eq", "bh_eq", "in_pos"]]
                )
                daily_curves_4h[symbol] = daily

    # Walk-Forward Optimization (6 rolling folds on 4h evaluated window)
    print("Running optimizer.run_walk_forward_optimization (6 rolling folds on 4h)...")
    walk_forward: dict[str, Any] = {}
    for symbol in SYMBOLS:
        df_4h = raw_candles[symbol]["4h"]
        # Slice from EVAL_START_DT onward so WF runs over the ~365-day evaluation period
        wf_df = df_4h[df_4h["Open Time"] >= EVAL_START_DT].reset_index(drop=True)
        n_bars = len(wf_df)
        oos_bars = 240  # 40 days per fold
        is_bars = n_bars - 6 * oos_bars
        assert is_bars >= 160, f"Too few bars for 6 folds: {n_bars}"
        OPT.BINANCE_COMISSION_RATE = SPOT_FEE_FACTOR
        wf_res = OPT.run_walk_forward_optimization(
            coin=symbol,
            period="4h",
            candles_df=wf_df,
            in_sample_bars=is_bars,
            out_of_sample_bars=oos_bars,
            initial_capital=INITIAL_CAPITAL,
        )
        assert wf_res["folds_count"] == 6, f"Expected 6 folds, got {wf_res['folds_count']}"
        # Summarize IS vs OOS averages across the 6 folds
        is_rois = [f["is_roi_pct"] for f in wf_res["folds"]]
        oos_rois = [f["oos_roi_pct"] for f in wf_res["folds"]]
        is_sharpes = [f["is_sharpe_ratio"] for f in wf_res["folds"]]
        oos_sharpes = [f["oos_sharpe_ratio"] for f in wf_res["folds"]]
        # Extract fold date ranges
        fold_rows = []
        for f in wf_res["folds"]:
            oos_start_ts = wf_df["Open Time"].iloc[f["oos_start"]].strftime("%Y-%m-%d")
            oos_end_ts = wf_df["Open Time"].iloc[f["oos_end"] - 1].strftime("%Y-%m-%d")
            fold_rows.append(
                {
                    "fold": f["fold"],
                    "oos_start": oos_start_ts,
                    "oos_end": oos_end_ts,
                    "best_params": f["best_params"],
                    "is_roi_pct": f["is_roi_pct"],
                    "oos_roi_pct": f["oos_roi_pct"],
                    "is_sharpe_ratio": f["is_sharpe_ratio"],
                    "oos_sharpe_ratio": f["oos_sharpe_ratio"],
                    "oos_max_drawdown_pct": f["oos_max_drawdown_pct"],
                    "oos_trades": f["oos_trades"],
                }
            )
        walk_forward[symbol] = {
            "folds_count": wf_res["folds_count"],
            "in_sample_bars": wf_res["in_sample_bars"],
            "out_of_sample_bars": wf_res["out_of_sample_bars"],
            "oos_final_equity": round(wf_res["oos_final_equity"], 2),
            "oos_roi_pct": wf_res["oos_roi_pct"],
            "oos_sharpe_ratio": wf_res["oos_sharpe_ratio"],
            "oos_max_drawdown_pct": wf_res["oos_max_drawdown_pct"],
            "avg_is_roi_pct": round(float(np.mean(is_rois)), 2),
            "avg_oos_roi_pct": round(float(np.mean(oos_rois)), 2),
            "avg_is_sharpe": round(float(np.mean(is_sharpes)), 2),
            "avg_oos_sharpe": round(float(np.mean(oos_sharpes)), 2),
            "parameter_stability_score": wf_res["parameter_stability_score"],
            "recommended_params": wf_res["recommended_params"],
            "folds": fold_rows,
        }

    # 12-Month Regime Returns (Dec 2025 .. Nov 2026 complete calendar months on 4h)
    print("Computing 12-month regime returns...")
    regime_months = [
        ("2025-12", "Ara '25"),
        ("2026-01", "Oca '26"),
        ("2026-02", "Şub '26"),
        ("2026-03", "Mar '26"),
        ("2026-04", "Nis '26"),
        ("2026-05", "May '26"),
        ("2026-06", "Haz '26"),
        ("2026-07", "Tem '26"),
        ("2026-08", "Ağu '26"),
        ("2026-09", "Eyl '26"),
        ("2026-10", "Eki '26"),
        ("2026-11", "Kas '26"),
    ]
    monthly_regimes: dict[str, Any] = {
        "months": [m[0] for m in regime_months],
        "labels": [m[1] for m in regime_months],
        "strategy_pct": {s: [] for s in SYMBOLS},
        "bh_pct": {s: [] for s in SYMBOLS},
        "alpha_pct": {s: [] for s in SYMBOLS},
    }
    for symbol in SYMBOLS:
        daily = daily_curves_4h[symbol].copy()
        daily["ym"] = daily["date"].str.slice(0, 7)
        for idx, (ym, _) in enumerate(regime_months):
            sub = daily[daily["ym"] == ym]
            prev_sub = daily[daily["ym"] < ym]
            start_strat = float(prev_sub["strat_eq"].iloc[-1]) if not prev_sub.empty else INITIAL_CAPITAL
            start_bh = float(prev_sub["bh_eq"].iloc[-1]) if not prev_sub.empty else INITIAL_CAPITAL
            end_strat = float(sub["strat_eq"].iloc[-1])
            end_bh = float(sub["bh_eq"].iloc[-1])
            s_ret = round(((end_strat - start_strat) / start_strat) * 100.0, 2)
            b_ret = round(((end_bh - start_bh) / start_bh) * 100.0, 2)
            monthly_regimes["strategy_pct"][symbol].append(s_ret)
            monthly_regimes["bh_pct"][symbol].append(b_ret)
            monthly_regimes["alpha_pct"][symbol].append(round(s_ret - b_ret, 2))

    # Align common daily dates across all 5 assets for curves, drawdown window, correlation & VaR
    common_dates = sorted(set.intersection(*(set(daily_curves_4h[s]["date"]) for s in SYMBOLS)))
    aligned_strat = pd.DataFrame({"date": common_dates})
    aligned_bh = pd.DataFrame({"date": common_dates})
    for s in SYMBOLS:
        d = daily_curves_4h[s].set_index("date").loc[common_dates]
        aligned_strat[s] = d["strat_eq"].to_numpy(dtype=float)
        aligned_bh[s] = d["bh_eq"].to_numpy(dtype=float)

    # Worst Market Drawdown Window (using equal-weight Buy & Hold index across the 5 pairs)
    print("Finding worst market drawdown window...")
    eq_bh_index = aligned_bh[SYMBOLS].mean(axis=1).to_numpy(dtype=float)
    peaks = np.maximum.accumulate(eq_bh_index)
    dd_series = (peaks - eq_bh_index) / peaks * 100.0
    trough_idx = int(np.argmax(dd_series))
    peak_val = peaks[trough_idx]
    peak_idx = int(np.where(eq_bh_index[: trough_idx + 1] == peak_val)[0][0])

    # Include small buffer around the crash window for visualization context (e.g. -5 days to +15 days)
    win_start = max(0, peak_idx - 5)
    win_end = min(len(common_dates) - 1, trough_idx + 20)

    crash_peak_date = common_dates[peak_idx]
    crash_trough_date = common_dates[trough_idx]
    crash_bh_dd = round(float(dd_series[trough_idx]), 2)

    eq_strat_index = aligned_strat[SYMBOLS].mean(axis=1).to_numpy(dtype=float)
    strat_peak_in_win = float(np.max(eq_strat_index[peak_idx : trough_idx + 1]))
    # Drawdown of strategy from peak_idx (or max peak within crash window) to trough within [peak_idx..trough_idx]
    strat_win_slice = eq_strat_index[peak_idx : trough_idx + 1]
    strat_win_peaks = np.maximum.accumulate(strat_win_slice)
    strat_win_dds = (strat_win_peaks - strat_win_slice) / strat_win_peaks * 100.0
    crash_strat_dd = round(float(np.max(strat_win_dds)), 2)

    crash_per_asset: list[dict[str, Any]] = []
    for s in SYMBOLS:
        b_slice = aligned_bh[s].to_numpy(dtype=float)[peak_idx : trough_idx + 1]
        s_slice = aligned_strat[s].to_numpy(dtype=float)[peak_idx : trough_idx + 1]
        b_ret = (b_slice[-1] - b_slice[0]) / b_slice[0] * 100.0
        s_ret = (s_slice[-1] - s_slice[0]) / s_slice[0] * 100.0
        b_dd = float(np.max((np.maximum.accumulate(b_slice) - b_slice) / np.maximum.accumulate(b_slice) * 100.0))
        s_dd = float(np.max((np.maximum.accumulate(s_slice) - s_slice) / np.maximum.accumulate(s_slice) * 100.0))
        crash_per_asset.append(
            {
                "symbol": s,
                "bh_window_ret_pct": round(b_ret, 2),
                "strat_window_ret_pct": round(s_ret, 2),
                "bh_window_dd_pct": round(b_dd, 2),
                "strat_window_dd_pct": round(s_dd, 2),
                "dd_saved_pct": round(b_dd - s_dd, 2),
            }
        )

    crash_window = {
        "peak_date": crash_peak_date,
        "trough_date": crash_trough_date,
        "duration_days": trough_idx - peak_idx,
        "portfolio_bh_dd_pct": crash_bh_dd,
        "portfolio_strat_dd_pct": crash_strat_dd,
        "dates": common_dates[win_start : win_end + 1],
        "peak_offset": peak_idx - win_start,
        "trough_offset": trough_idx - win_start,
        "portfolio_bh_indexed": [
            round(float(v / eq_bh_index[peak_idx] * 100.0), 2)
            for v in eq_bh_index[win_start : win_end + 1]
        ],
        "portfolio_strat_indexed": [
            round(float(v / eq_strat_index[peak_idx] * 100.0), 2)
            for v in eq_strat_index[win_start : win_end + 1]
        ],
        "per_asset": crash_per_asset,
    }

    # 5-Asset Pearson Correlation & 95%/99% Parametric & Historical VaR / CVaR
    print("Computing Pearson correlation, VaR/CVaR, and commission sensitivity...")
    bh_daily_rets = aligned_bh[SYMBOLS].pct_change().dropna()
    strat_daily_rets = aligned_strat[SYMBOLS].pct_change().dropna()

    corr_matrix = bh_daily_rets.corr(method="pearson").round(2)
    corr_dict = {
        s1: {s2: float(corr_matrix.loc[s1, s2]) for s2 in SYMBOLS} for s1 in SYMBOLS
    }

    var_cvar: dict[str, Any] = {}
    for s in SYMBOLS:
        sr = strat_daily_rets[s].to_numpy(dtype=float)
        br = bh_daily_rets[s].to_numpy(dtype=float)
        var_cvar[s] = {
            "strategy_95": compute_var_cvar(sr, 0.05),
            "strategy_99": compute_var_cvar(sr, 0.01),
            "bh_95": compute_var_cvar(br, 0.05),
            "bh_99": compute_var_cvar(br, 0.01),
            "strategy_daily_vol_pct": round(float(np.std(sr, ddof=1) * 100.0), 2),
            "bh_daily_vol_pct": round(float(np.std(br, ddof=1) * 100.0), 2),
        }

    # Equal-weight 5-asset portfolio daily VaR/CVaR
    port_sr = strat_daily_rets[SYMBOLS].mean(axis=1).to_numpy(dtype=float)
    port_br = bh_daily_rets[SYMBOLS].mean(axis=1).to_numpy(dtype=float)
    var_cvar["PORTFOLIO_EW"] = {
        "strategy_95": compute_var_cvar(port_sr, 0.05),
        "strategy_99": compute_var_cvar(port_sr, 0.01),
        "bh_95": compute_var_cvar(port_br, 0.05),
        "bh_99": compute_var_cvar(port_br, 0.01),
        "strategy_daily_vol_pct": round(float(np.std(port_sr, ddof=1) * 100.0), 2),
        "bh_daily_vol_pct": round(float(np.std(port_br, ddof=1) * 100.0), 2),
    }

    # Commission sensitivity on 4h
    fee_tiers = [
        ("0.00% (Sıfır)", 1.0000),
        ("0.075% (BNB İndirim)", 0.99925),
        ("0.10% (Spot Baz)", 0.9990),
        ("1.00% (Bot 0.99 Sabit)", 0.9900),
    ]
    commission_sensitivity: list[dict[str, Any]] = []
    for label, factor in fee_tiers:
        STRAT.BINANCE_COMISSION_RATE = factor
        tier_row: dict[str, Any] = {"label": label, "fee_factor": factor, "assets": {}}
        eqs = []
        rois = []
        for s in SYMBOLS:
            r = STRAT.run_backtest(
                coin=s,
                period="4h",
                initial_capital=INITIAL_CAPITAL,
                monthly_addition=0.0,
                candles_df=raw_candles[s]["4h"],
            )
            tier_row["assets"][s] = {
                "final_equity": r["final_equity"],
                "roi_pct": r["roi_pct"],
                "total_trades": r["total_trades"],
            }
            eqs.append(r["final_equity"])
            rois.append(r["roi_pct"])
        tier_row["avg_roi_pct"] = round(float(np.mean(rois)), 2)
        tier_row["portfolio_final_equity"] = round(float(np.sum(eqs)), 2)
        commission_sensitivity.append(tier_row)

    # Restore 0.1% spot fee constant in memory
    STRAT.BINANCE_COMISSION_RATE = SPOT_FEE_FACTOR

    # Compact daily equity series for Slide 4 interactive chart
    equity_series_4h = {
        "dates": common_dates,
        "strategy": {
            s: [round(float(v), 2) for v in aligned_strat[s].tolist()] for s in SYMBOLS
        },
        "bh": {
            s: [round(float(v), 2) for v in aligned_bh[s].tolist()] for s in SYMBOLS
        },
    }

    output = {
        "meta": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "eval_start": EVAL_START_DT.strftime("%Y-%m-%d"),
            "eval_end": (EVAL_END_DT - timedelta(days=1)).strftime("%Y-%m-%d"),
            "eval_days": (EVAL_END_DT - EVAL_START_DT).days,
            "initial_capital": INITIAL_CAPITAL,
            "monthly_addition": 0.0,
            "spot_fee_pct": 0.1,
            "spot_fee_factor": SPOT_FEE_FACTOR,
            "warmup_bars": WARMUP_BARS,
            "symbols": SYMBOLS,
            "periods": PERIODS,
            "primary_period": "4h",
            "data_source": "Binance Public Spot Klines (data-api.binance.vision)",
        },
        "backtests": backtests,
        "equity_series_4h": equity_series_4h,
        "walk_forward_4h": walk_forward,
        "monthly_regimes_4h": monthly_regimes,
        "crash_window_4h": crash_window,
        "correlation_daily": corr_dict,
        "var_cvar_daily": var_cvar,
        "commission_sensitivity_4h": commission_sensitivity,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved results to {OUT_PATH}")
    print("\n=== SUMMARY (4h, 0.1% spot fee, $10,000) ===")
    for s in SYMBOLS:
        b = backtests["4h"][s]
        wf = walk_forward[s]
        print(
            f"{s:8s} | Final: ${b['final_equity']:9.2f} ({b['roi_pct']:+6.2f}%) | "
            f"B&H: {b['bh_roi_pct']:+6.2f}% | DD: {b['max_drawdown_pct']:5.2f}% (B&H {b['bh_max_drawdown_pct']:5.2f}%) | "
            f"Sharpe: {b['sharpe_ratio']:+5.2f} | Trades: {b['total_trades']:3d} (Win {b['win_rate_pct']:5.1f}%) | "
            f"WF OOS: {wf['oos_roi_pct']:+6.2f}% (Stab {wf['parameter_stability_score']:.2f})"
        )


if __name__ == "__main__":
    main()
