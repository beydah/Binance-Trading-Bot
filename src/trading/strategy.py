"""Trading strategy execution and vectorized backtest engine."""

from typing import Any

import numpy as np
import pandas as pd

from src.constants import (
    BINANCE_COMISSION_RATE,
    CANDLE_LIMIT,
    CANDLE_PERIODS,
    MA_LENGTHS,
    MIN_USDT_BALANCE,
    RSI_LENGTHS,
    STOP_LOSS_RATE,
    WALLET_HEADERS,
)
from src.core import calculations as CALC
from src.core import indicators as IND
from src.services import market_data_service as DATA
from src.services import trading_service as EXECUTE
from src.trading.risk_manager import RISK_MANAGER
from src.utils.logger import LOGGER

DEFAULT_RECOMMENDED_TRAILING_STOP_PCT = 8.0
DEFAULT_RECOMMENDED_TRAILING_BUY_PCT = 0.75
DEFAULT_RECOMMENDED_ENTRY_DELAY_BARS = 3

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

_BARS_PER_MONTH: dict[str, int] = {
    "1m": 43200,
    "5m": 8640,
    "15m": 2880,
    "30m": 1440,
    "1h": 720,
    "2h": 360,
    "4h": 180,
    "6h": 120,
    "12h": 60,
    "1d": 30,
}


def check_stop_loss(p_coin: str, p_price: float, p_stop_loss_price: float) -> bool:
    """Update trailing stop loss strictly upwards or clean up triggered stop-loss order."""
    try:
        current_price = float(p_price)
        stop_price = float(p_stop_loss_price)
        new_stop = current_price * float(STOP_LOSS_RATE)

        if new_stop > stop_price:
            LOGGER.info(f"Updating Stop Loss for {p_coin}")
            EXECUTE.remove_stop_loss(p_coin)
            EXECUTE.place_stop_loss(p_coin)
            return False

        if current_price <= stop_price:
            LOGGER.info(f"Stop Loss Triggered for {p_coin}")
            EXECUTE.remove_stop_loss(p_coin)
            return True

        return False
    except Exception as e:
        LOGGER.error(f"Error checking SL {p_coin}: {e}")
        return False


def process_sell_signals(p_wallet_df) -> None:
    """Evaluate stop-loss and Golden Five sell signals across active wallet holdings."""
    for _, row in p_wallet_df.iterrows():
        coin = row[WALLET_HEADERS[0]]
        qty = row[WALLET_HEADERS[1]]
        usd_val = row[WALLET_HEADERS[2]]

        if coin.startswith("LD") or coin == "USDT":
            continue
        if usd_val <= MIN_USDT_BALANCE:
            continue

        LOGGER.info(f"Checking Sell Signal for {coin}...")

        candles = DATA.get_candle_data(p_coin=coin, p_period="1m", p_limit=1)
        if candles is None or candles.empty:
            continue
        current_price = float(candles.iloc[-1]["Close Price"])

        import src.services.binance_service as API

        sl_order = API.F_Get_Stop_Loss_Order(coin)
        sl_price = current_price * 0.95
        if sl_order:
            sl_price = float(sl_order["stopPrice"])

        if check_stop_loss(coin, current_price, sl_price):
            continue

        long_candles = DATA.get_candle_data(coin, CANDLE_PERIODS[4], 205)
        if long_candles is None or len(long_candles) < 205:
            continue

        prices = long_candles["Close Price"].astype(float).tolist()
        gf = IND.F_Golden_Five(prices)
        if IND.F_Golden_Five_Signal(gf) == 1:
            continue

        short_candles = DATA.get_candle_data(coin, CANDLE_PERIODS[0], 205)
        if short_candles is None or len(short_candles) < 205:
            continue
        prices_s = short_candles["Close Price"].astype(float).tolist()
        if IND.F_Golden_Five_Signal(IND.F_Golden_Five(prices_s)) != -1:
            continue

        LOGGER.info(f"Sell Signal Confirmed: {coin}")
        EXECUTE.remove_stop_loss(coin)
        EXECUTE.execute_market_sell(coin, qty)


def process_buy_signals() -> None:
    """Evaluate Golden Five buy signals for favorite coins using available USDT balance."""
    try:
        favorites = DATA.STORE.load_favoritelist()
        if favorites is None or favorites.empty:
            return

        wallet = DATA.update_wallet()
        if wallet is None or wallet.empty:
            return
        usdt_row = wallet[wallet[WALLET_HEADERS[0]] == "USDT"]
        if usdt_row.empty:
            return
        usdt_balance = float(usdt_row.iloc[0][WALLET_HEADERS[1]])

        invest_amount = usdt_balance / 2
        if invest_amount <= MIN_USDT_BALANCE:
            return

        total_equity: float | None = None
        if WALLET_HEADERS[2] in wallet.columns:
            equity_sum = float(wallet[WALLET_HEADERS[2]].sum())
            if equity_sum > 0:
                total_equity = equity_sum

        open_positions_count = 0
        for _, w_row in wallet.iterrows():
            w_coin = str(w_row[WALLET_HEADERS[0]])
            w_usd = float(w_row[WALLET_HEADERS[2]]) if WALLET_HEADERS[2] in wallet.columns else 0.0
            if not w_coin.startswith("LD") and w_coin != "USDT" and w_usd > MIN_USDT_BALANCE:
                open_positions_count += 1

        for _, row in favorites.iterrows():
            coin = row[WALLET_HEADERS[0]]

            long_candles = DATA.get_candle_data(coin, CANDLE_PERIODS[4], 205)
            if long_candles is None or len(long_candles) < 205:
                continue

            prices = long_candles["Close Price"].astype(float).tolist()
            if IND.F_Golden_Five_Signal(IND.F_Golden_Five(prices)) == -1:
                continue

            short_candles = DATA.get_candle_data(coin, CANDLE_PERIODS[0], 205)
            if short_candles is None or len(short_candles) < 205:
                continue
            prices_s = short_candles["Close Price"].astype(float).tolist()
            if IND.F_Golden_Five_Signal(IND.F_Golden_Five(prices_s)) != 1:
                continue

            LOGGER.info(f"Buy Signal Confirmed: {coin}")
            current_candles = DATA.get_candle_data(coin, "1m", 1)
            if current_candles is None or current_candles.empty:
                continue
            price = float(current_candles.iloc[-1]["Close Price"])
            qty = CALC.F_Find_Coin_Quantity(invest_amount, price)

            cleaned_coin = str(coin).upper().strip()
            symbol = (
                cleaned_coin
                if cleaned_coin.endswith("USDT") and len(cleaned_coin) > 4
                else f"{cleaned_coin}USDT"
            )
            risk_check = RISK_MANAGER.evaluate_order(
                symbol=symbol,
                side="BUY",
                notional_usdt=invest_amount,
                current_equity_usdt=total_equity,
                open_positions_count=open_positions_count,
            )
            if not risk_check.get("allowed", False):
                LOGGER.warning(
                    f"Buy blocked by PortfolioRiskManager for {symbol}: {risk_check.get('reason')}"
                )
                continue

            result = EXECUTE.execute_market_buy(coin, qty)
            if result:
                open_positions_count += 1
                EXECUTE.remove_stop_loss(coin)
                EXECUTE.place_stop_loss(coin)
    except Exception as e:
        LOGGER.error(f"Process Buy Signals Error: {e}")


def _extract_ohlc_column(
    frame: pd.DataFrame,
    candidates: tuple[str, ...],
    fallback: pd.Series,
) -> pd.Series:
    """Return numeric OHLC column aligned to `fallback`, falling back to close prices."""
    for col in candidates:
        if col in frame.columns:
            series = pd.to_numeric(frame[col], errors="coerce")
            return series.fillna(fallback).astype("float64")
    return fallback


def run_backtest(
    coin: str,
    period: str = "4h",
    initial_capital: float = 1000.0,
    monthly_addition: float = 100.0,
    candles_df: pd.DataFrame | None = None,
    slippage_bps: float = 0.0,
    trailing_stop_pct: float | None = None,
    trailing_buy_pct: float | None = None,
    entry_delay_bars: int = DEFAULT_RECOMMENDED_ENTRY_DELAY_BARS,
    smart_execution: bool = False,
) -> dict[str, Any]:
    """Run a Golden Five strategy backtest over historical or supplied candles."""
    if slippage_bps < 0:
        raise ValueError("slippage_bps must be non-negative")
    if trailing_stop_pct is not None and trailing_stop_pct < 0:
        raise ValueError("trailing_stop_pct must be non-negative")
    if trailing_buy_pct is not None and trailing_buy_pct < 0:
        raise ValueError("trailing_buy_pct must be non-negative")
    if entry_delay_bars < 0:
        raise ValueError("entry_delay_bars must be non-negative")

    eff_slippage_bps = float(slippage_bps)
    eff_trailing_stop_pct = (
        float(DEFAULT_RECOMMENDED_TRAILING_STOP_PCT)
        if (smart_execution and trailing_stop_pct is None)
        else (0.0 if trailing_stop_pct is None else float(trailing_stop_pct))
    )
    eff_trailing_buy_pct = (
        float(DEFAULT_RECOMMENDED_TRAILING_BUY_PCT)
        if (smart_execution and trailing_buy_pct is None)
        else (0.0 if trailing_buy_pct is None else float(trailing_buy_pct))
    )
    eff_entry_delay_bars = int(entry_delay_bars)

    cleaned_coin = coin.upper().strip()
    if cleaned_coin.endswith("USDT") and len(cleaned_coin) > 4:
        base_coin = cleaned_coin[:-4]
        symbol = cleaned_coin
    else:
        base_coin = cleaned_coin
        symbol = f"{cleaned_coin}USDT"

    def _empty_result() -> dict[str, Any]:
        return {
            "symbol": symbol,
            "period": period,
            "initial_capital": round(float(initial_capital), 2),
            "monthly_addition": round(float(monthly_addition), 2),
            "total_invested": round(float(initial_capital), 2),
            "final_equity": round(float(initial_capital), 2),
            "roi_pct": 0.0,
            "total_trades": 0,
            "buy_trades": 0,
            "sell_trades": 0,
            "win_rate_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "sharpe_ratio": 0.0,
            "slippage_bps": round(eff_slippage_bps, 4),
            "trailing_stop_pct": round(eff_trailing_stop_pct, 4),
            "trailing_buy_pct": round(eff_trailing_buy_pct, 4),
            "entry_delay_bars": eff_entry_delay_bars,
            "trailing_stop_exits": 0,
            "avg_entry_improvement_bps": 0.0,
        }

    df = candles_df.copy() if candles_df is not None else DATA.get_candle_data(base_coin, period, CANDLE_LIMIT)
    if df is None or df.empty:
        return _empty_result()

    close_col = "Close Price" if "Close Price" in df.columns else "close"
    working = df.copy()
    working["_close_num"] = pd.to_numeric(working[close_col], errors="coerce")
    working = working.dropna(subset=["_close_num"]).reset_index(drop=True)
    closes = working["_close_num"].astype("float64")
    if len(closes) < 3:
        return _empty_result()

    opens = _extract_ohlc_column(working, ("Open Price", "open"), closes)
    highs = _extract_ohlc_column(working, ("High Price", "high"), closes)
    lows = _extract_ohlc_column(working, ("Low Price", "low"), closes)

    # Parse optional timestamp column for calendar-month DCA additions.
    timestamps: pd.Series | None = None
    for ts_col in ("Open Time", "Close Time", "timestamp", "open_time"):
        if ts_col in working.columns:
            parsed = pd.to_datetime(working[ts_col], errors="coerce")
            if parsed.notna().all():
                timestamps = parsed.reset_index(drop=True)
                break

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

    cash = float(initial_capital)
    coin_qty = 0.0
    total_invested = float(initial_capital)
    avg_entry_price = 0.0
    buy_trades = 0
    sell_trades = 0
    winning_trades = 0
    closed_trades = 0
    trailing_stop_exits = 0
    fee_factor = float(BINANCE_COMISSION_RATE)

    highest_since_entry = 0.0
    current_trailing_stop = 0.0
    pending_buy = False
    pending_bars_elapsed = 0
    signal_ref_price = 0.0
    lowest_since_signal = 0.0
    buy_trigger = 0.0
    entry_improvements_bps: list[float] = []

    def _execute_buy(base_price: float) -> None:
        nonlocal cash, coin_qty, avg_entry_price, buy_trades
        nonlocal highest_since_entry, current_trailing_stop
        actual_buy_price = base_price * (1.0 + eff_slippage_bps / 10000.0)
        if actual_buy_price <= 0:
            return
        bought_qty = (cash / actual_buy_price) * fee_factor
        total_cost = (coin_qty * avg_entry_price) + cash
        coin_qty += bought_qty
        avg_entry_price = total_cost / coin_qty if coin_qty > 0 else actual_buy_price
        cash = 0.0
        buy_trades += 1
        if eff_trailing_stop_pct > 0:
            highest_since_entry = max(highest_since_entry, actual_buy_price)
            candidate_stop = highest_since_entry * (1.0 - eff_trailing_stop_pct / 100.0)
            current_trailing_stop = max(current_trailing_stop, candidate_stop)

    def _execute_sell(base_price: float, is_trailing_stop: bool = False) -> None:
        nonlocal cash, coin_qty, avg_entry_price, sell_trades, winning_trades, closed_trades
        nonlocal trailing_stop_exits, highest_since_entry, current_trailing_stop
        actual_sell_price = max(0.0, base_price * (1.0 - eff_slippage_bps / 10000.0))
        proceeds = coin_qty * actual_sell_price * fee_factor
        closed_trades += 1
        if (actual_sell_price * fee_factor) > avg_entry_price:
            winning_trades += 1
        cash += proceeds
        coin_qty = 0.0
        avg_entry_price = 0.0
        sell_trades += 1
        if is_trailing_stop:
            trailing_stop_exits += 1
        highest_since_entry = 0.0
        current_trailing_stop = 0.0

    warmup = MA_LENGTHS[3] if len(closes) > MA_LENGTHS[3] + 1 else 1
    bars_per_month = _BARS_PER_MONTH.get(period, 180)
    last_month = (
        (timestamps.iloc[warmup].year, timestamps.iloc[warmup].month)
        if timestamps is not None
        else None
    )

    equity_curve: list[float] = []
    bar_returns: list[float] = []
    prev_equity: float | None = None

    for i in range(warmup, len(closes)):
        open_p = float(opens.iloc[i])
        high_p = float(highs.iloc[i])
        low_p = float(lows.iloc[i])
        price = float(closes.iloc[i])
        prev_price = float(closes.iloc[i - 1])
        added_capital = 0.0

        if monthly_addition > 0:
            if timestamps is not None:
                curr_month = (timestamps.iloc[i].year, timestamps.iloc[i].month)
                if last_month is not None and curr_month != last_month:
                    added_capital = float(monthly_addition)
                    cash += added_capital
                    total_invested += added_capital
                last_month = curr_month
            elif i > warmup and ((i - warmup) % bars_per_month == 0):
                added_capital = float(monthly_addition)
                cash += added_capital
                total_invested += added_capital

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

        stopped_out_this_bar = False
        sold_signal_this_bar = False

        if coin_qty > 0:
            # Conservative worst-case intrabar ordering: check stop-loss before updating peak high.
            if eff_trailing_stop_pct > 0 and current_trailing_stop > 0 and low_p <= current_trailing_stop:
                stop_base_price = min(open_p, current_trailing_stop)
                _execute_sell(stop_base_price, is_trailing_stop=True)
                pending_buy = False
                pending_bars_elapsed = 0
                stopped_out_this_bar = True
            elif signal == -1 and price > 0:
                _execute_sell(price, is_trailing_stop=False)
                pending_buy = False
                pending_bars_elapsed = 0
                sold_signal_this_bar = True
            elif eff_trailing_stop_pct > 0:
                highest_since_entry = max(highest_since_entry, high_p)
                candidate_stop = highest_since_entry * (1.0 - eff_trailing_stop_pct / 100.0)
                current_trailing_stop = max(current_trailing_stop, candidate_stop)

        if not stopped_out_this_bar and not sold_signal_this_bar and cash > MIN_USDT_BALANCE and price > 0:
            if pending_buy:
                if high_p >= buy_trigger and buy_trigger > 0:
                    fill_base = max(open_p, buy_trigger)
                    _execute_buy(fill_base)
                    if signal_ref_price > 0:
                        entry_improvements_bps.append(
                            ((signal_ref_price - fill_base) / signal_ref_price) * 10000.0
                        )
                    pending_buy = False
                    pending_bars_elapsed = 0
                else:
                    lowest_since_signal = min(lowest_since_signal, low_p)
                    buy_trigger = min(
                        buy_trigger,
                        lowest_since_signal * (1.0 + eff_trailing_buy_pct / 100.0),
                    )
                    pending_bars_elapsed += 1
                    if signal == -1:
                        pending_buy = False
                        pending_bars_elapsed = 0
                    elif pending_bars_elapsed >= eff_entry_delay_bars:
                        _execute_buy(price)
                        if signal_ref_price > 0:
                            entry_improvements_bps.append(
                                ((signal_ref_price - price) / signal_ref_price) * 10000.0
                            )
                        pending_buy = False
                        pending_bars_elapsed = 0
            elif signal == 1:
                if eff_trailing_buy_pct > 0 and eff_entry_delay_bars > 0:
                    pending_buy = True
                    pending_bars_elapsed = 0
                    signal_ref_price = price
                    lowest_since_signal = price
                    buy_trigger = price * (1.0 + eff_trailing_buy_pct / 100.0)
                else:
                    _execute_buy(price)

        equity = cash + (coin_qty * price)
        equity_curve.append(equity)

        if prev_equity is not None and prev_equity > 0:
            # Exclude external monthly deposits from strategy bar return.
            bar_returns.append((equity - added_capital - prev_equity) / prev_equity)
        prev_equity = equity

    final_equity = equity_curve[-1] if equity_curve else float(initial_capital)
    roi_pct = (
        round(((final_equity - total_invested) / total_invested) * 100.0, 2)
        if total_invested > 0
        else 0.0
    )
    total_trades = buy_trades + sell_trades
    win_rate_pct = round((winning_trades / closed_trades) * 100.0, 2) if closed_trades > 0 else 0.0

    max_dd = 0.0
    peak = 0.0
    for eq in equity_curve:
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = ((peak - eq) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd

    sharpe_ratio = 0.0
    if len(bar_returns) > 1:
        returns_arr = np.asarray(bar_returns, dtype=float)
        std = float(np.std(returns_arr, ddof=1))
        if std > 0:
            periods_per_year = _PERIODS_PER_YEAR.get(period, 2190)
            sharpe_ratio = float((np.mean(returns_arr) / std) * np.sqrt(periods_per_year))

    avg_entry_improvement_bps = (
        float(np.mean(entry_improvements_bps)) if entry_improvements_bps else 0.0
    )

    return {
        "symbol": symbol,
        "period": period,
        "initial_capital": round(float(initial_capital), 2),
        "monthly_addition": round(float(monthly_addition), 2),
        "total_invested": round(float(total_invested), 2),
        "final_equity": round(float(final_equity), 2),
        "roi_pct": roi_pct,
        "total_trades": total_trades,
        "buy_trades": buy_trades,
        "sell_trades": sell_trades,
        "win_rate_pct": win_rate_pct,
        "max_drawdown_pct": round(float(max_dd), 2),
        "sharpe_ratio": round(sharpe_ratio, 4),
        "slippage_bps": round(eff_slippage_bps, 4),
        "trailing_stop_pct": round(eff_trailing_stop_pct, 4),
        "trailing_buy_pct": round(eff_trailing_buy_pct, 4),
        "entry_delay_bars": eff_entry_delay_bars,
        "trailing_stop_exits": trailing_stop_exits,
        "avg_entry_improvement_bps": round(avg_entry_improvement_bps, 4),
    }


def backtest(
    p_coin: str,
    p_period: str = CANDLE_PERIODS[4],
    p_wallet_u: float = 1000.0,
    p_monthly: float = 100.0,
) -> dict[str, Any]:
    """Run `run_backtest` and dispatch a Telegram summary report."""
    result = run_backtest(
        coin=p_coin,
        period=p_period,
        initial_capital=p_wallet_u,
        monthly_addition=p_monthly,
    )
    try:
        from src.bot import messenger as MSG

        summary = (
            f"Backtest {result['symbol']} ({result['period']})\n"
            f"Invested: {result['total_invested']} USDT | Final: {result['final_equity']} USDT\n"
            f"ROI: {result['roi_pct']}% | Trades: {result['total_trades']} "
            f"(B:{result['buy_trades']}/S:{result['sell_trades']})\n"
            f"Win Rate: {result['win_rate_pct']}% | Max DD: {result['max_drawdown_pct']}% | "
            f"Sharpe: {result['sharpe_ratio']}"
        )
        MSG.send_message(summary)
    except Exception as e:
        LOGGER.warning(f"Failed sending backtest report: {e}")
    return result
