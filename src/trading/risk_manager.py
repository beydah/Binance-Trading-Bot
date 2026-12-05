"""Portfolio risk management and daily drawdown circuit breaker."""

from __future__ import annotations

import math
import statistics
import threading
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from src.config import get_settings
from src.data import ledger
from src.services import telemetry
from src.utils.logger import LOGGER

VALID_RISK_STATES = ("ACTIVE", "CIRCUIT_BREAKER_TRIGGERED", "MANUAL_HALT")
DEFAULT_VAR_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]

_BARS_PER_DAY: dict[str, float] = {
    "1m": 1440.0,
    "5m": 288.0,
    "15m": 96.0,
    "30m": 48.0,
    "1h": 24.0,
    "2h": 12.0,
    "4h": 6.0,
    "6h": 4.0,
    "12h": 2.0,
    "1d": 1.0,
    "1w": 1.0 / 7.0,
}

_BARS_PER_YEAR: dict[str, float] = {
    "1m": 525600.0,
    "5m": 105120.0,
    "15m": 35040.0,
    "30m": 17520.0,
    "1h": 8760.0,
    "2h": 4380.0,
    "4h": 2190.0,
    "6h": 1460.0,
    "12h": 730.0,
    "1d": 365.0,
    "1w": 52.0,
}


def _extract_base_coin(symbol: str) -> str:
    cleaned = symbol.strip().upper()
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned[:-4]
    return cleaned


def _resolve_var_symbols(
    symbols: list[str] | None,
    price_series_by_symbol: dict[str, list[float]] | None,
) -> list[str]:
    if symbols is None:
        if price_series_by_symbol:
            raw_symbols = list(price_series_by_symbol.keys())
        else:
            raw_symbols = list(DEFAULT_VAR_SYMBOLS)
    else:
        raw_symbols = list(symbols)

    normalized: list[str] = []
    seen: set[str] = set()
    for sym in raw_symbols:
        cleaned = str(sym or "").strip().upper()
        if not cleaned:
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)

    if not normalized:
        raise ValueError("At least one valid symbol is required for VaR calculation.")
    if len(normalized) > 12:
        raise ValueError("Maximum 12 symbols are supported for portfolio VaR.")
    return normalized


def _resolve_var_weights(
    symbols: list[str],
    weights: dict[str, float] | list[float] | None,
) -> dict[str, float]:
    if weights is None:
        equal_weight = 1.0 / len(symbols)
        return {sym: equal_weight for sym in symbols}

    raw_weights: list[float] = []
    if isinstance(weights, dict):
        norm_dict = {str(k).strip().upper(): v for k, v in weights.items()}
        for sym in symbols:
            base = _extract_base_coin(sym)
            if sym in norm_dict:
                val = norm_dict[sym]
            elif base in norm_dict:
                val = norm_dict[base]
            elif f"{sym}USDT" in norm_dict:
                val = norm_dict[f"{sym}USDT"]
            else:
                raise ValueError(f"Missing weight for symbol {sym}.")
            raw_weights.append(float(val))
    elif isinstance(weights, (list, tuple)):
        if len(weights) != len(symbols):
            raise ValueError(
                f"weights length ({len(weights)}) must match symbols length ({len(symbols)})."
            )
        raw_weights = [float(val) for val in weights]
    else:
        raise ValueError("weights must be a dict, list, or None.")

    for w in raw_weights:
        if not math.isfinite(w) or w <= 0.0:
            raise ValueError("All portfolio weights must be positive finite numbers.")

    total_weight = sum(raw_weights)
    if not math.isfinite(total_weight) or total_weight <= 0.0:
        raise ValueError("Sum of portfolio weights must be positive.")

    return {sym: w / total_weight for sym, w in zip(symbols, raw_weights)}


def _load_close_series_for_symbol(
    symbol: str,
    period: str,
    lookback_bars: int,
) -> tuple[list[float], str]:
    from src.data import storage
    from src.services import market_data_service

    base_coin = _extract_base_coin(symbol)
    df: pd.DataFrame | None = None
    source = "market_data"

    try:
        df = market_data_service.get_candle_data(base_coin, p_period=period, p_limit=lookback_bars)
    except Exception:
        df = None

    if df is None or df.empty:
        source = "local_csv"
        df = storage.load_candles(base_coin, period)

    if df is None or df.empty:
        raise ValueError(f"No historical candle data available for {symbol} ({period}).")

    close_col = "Close Price" if "Close Price" in df.columns else ("close" if "close" in df.columns else None)
    if close_col is None:
        raise ValueError(f"Candle data for {symbol} does not contain a Close Price column.")

    closes = pd.to_numeric(df[close_col], errors="coerce").dropna().astype(float)
    closes = closes[np.isfinite(closes) & (closes > 0.0)]
    values = closes.iloc[-lookback_bars:].tolist()
    if len(values) < 3:
        raise ValueError(
            f"Insufficient candle observations for {symbol} ({period}): need at least 3, got {len(values)}."
        )
    return values, source


class PortfolioRiskManager:
    """Manage daily drawdown circuit breaker, position limits, and order risk gating."""

    def __init__(
        self,
        max_daily_drawdown_pct: float | None = None,
        max_single_position_pct: float | None = None,
        max_open_positions: int | None = None,
        db_url: str | None = None,
    ) -> None:
        """Initialize the portfolio risk manager with optional threshold overrides."""
        self._lock = threading.RLock()
        self._max_daily_drawdown_pct = max_daily_drawdown_pct
        self._max_single_position_pct = max_single_position_pct
        self._max_open_positions = max_open_positions
        self._db_url = db_url
        self._state: str = "ACTIVE"
        self._tripped_reason: str | None = None

    def _resolve_db_url(self, db_url: str | None = None) -> str | None:
        return db_url if db_url is not None else self._db_url

    def _limits(self) -> tuple[float, float, int]:
        active_settings = get_settings()
        max_dd = (
            float(self._max_daily_drawdown_pct)
            if self._max_daily_drawdown_pct is not None
            else float(active_settings.max_daily_drawdown_pct)
        )
        max_pos_pct = (
            float(self._max_single_position_pct)
            if self._max_single_position_pct is not None
            else float(active_settings.max_single_position_pct)
        )
        max_open = (
            int(self._max_open_positions)
            if self._max_open_positions is not None
            else int(active_settings.max_open_positions)
        )
        return max_dd, max_pos_pct, max_open

    @staticmethod
    def _compute_drawdown_pct(peak_equity: float, current_equity: float) -> float:
        if peak_equity <= 0:
            return 0.0
        drawdown = ((peak_equity - current_equity) / peak_equity) * 100.0
        return max(0.0, round(drawdown, 4))

    def _sync_state_from_snapshot(
        self,
        snapshot: dict[str, Any] | None,
        explicit_db_url: str | None,
    ) -> tuple[str, str | None]:
        """Synchronize effective risk state with persisted daily equity state."""
        if self._state == "MANUAL_HALT":
            return "MANUAL_HALT", self._tripped_reason

        if snapshot is not None:
            tripped = bool(snapshot.get("circuit_breaker_tripped", False))
            reason = snapshot.get("tripped_reason") or None
            if tripped:
                if explicit_db_url is None or explicit_db_url == self._db_url:
                    self._state = "CIRCUIT_BREAKER_TRIGGERED"
                    self._tripped_reason = reason
                return "CIRCUIT_BREAKER_TRIGGERED", reason
            if explicit_db_url is None or explicit_db_url == self._db_url:
                self._state = "ACTIVE"
                self._tripped_reason = None
            return "ACTIVE", None

        if explicit_db_url is not None and explicit_db_url != self._db_url:
            return "ACTIVE", None

        return self._state, self._tripped_reason

    def set_manual_halt(self, halted: bool = True, reason: str | None = None) -> dict[str, Any]:
        """Enable or clear a manual trading halt."""
        with self._lock:
            if halted:
                self._state = "MANUAL_HALT"
                self._tripped_reason = reason or "Manual trading halt enabled"
            else:
                self._state = "ACTIVE"
                self._tripped_reason = None
            return self.get_risk_status()

    def update_equity(
        self,
        current_equity_usdt: float,
        db_url: str | None = None,
    ) -> dict[str, Any]:
        """Update intraday equity tracking and trip the circuit breaker on drawdown breach."""
        resolved_db_url = self._resolve_db_url(db_url)
        current_eq = float(current_equity_usdt)
        max_dd_pct, _, _ = self._limits()

        with self._lock:
            existing = ledger.get_daily_equity(db_url=resolved_db_url)
            existing_peak = float(existing["peak_equity_usdt"]) if existing else current_eq
            starting_eq = float(existing["starting_equity_usdt"]) if existing else current_eq
            peak_eq = max(existing_peak, starting_eq, current_eq)
            drawdown_pct = self._compute_drawdown_pct(peak_eq, current_eq)

            already_tripped = bool(existing and existing.get("circuit_breaker_tripped")) or (
                (resolved_db_url is None or resolved_db_url == self._db_url)
                and self._state == "CIRCUIT_BREAKER_TRIGGERED"
            )

            if already_tripped:
                tripped = True
                reason = (
                    (existing.get("tripped_reason") if existing else None)
                    or self._tripped_reason
                    or f"Daily drawdown circuit breaker active ({drawdown_pct:.2f}%)"
                )
            elif max_dd_pct > 0 and drawdown_pct >= max_dd_pct:
                tripped = True
                reason = (
                    f"Daily drawdown {drawdown_pct:.2f}% breached max limit {max_dd_pct:.2f}%"
                )
                LOGGER.warning(f"PortfolioRiskManager circuit breaker triggered: {reason}")
            else:
                tripped = False
                reason = None

            snapshot = ledger.upsert_daily_equity(
                current_equity_usdt=current_eq,
                peak_equity_usdt=peak_eq,
                circuit_breaker_tripped=tripped,
                tripped_reason=reason,
                db_url=resolved_db_url,
            )

            if self._state != "MANUAL_HALT":
                if resolved_db_url is None or resolved_db_url == self._db_url:
                    self._state = "CIRCUIT_BREAKER_TRIGGERED" if tripped else "ACTIVE"
                    self._tripped_reason = reason

            effective_state = (
                "MANUAL_HALT"
                if self._state == "MANUAL_HALT"
                else ("CIRCUIT_BREAKER_TRIGGERED" if tripped else "ACTIVE")
            )
            telemetry.update_risk_gauges(
                daily_drawdown_pct=drawdown_pct,
                circuit_breaker_tripped=(effective_state == "CIRCUIT_BREAKER_TRIGGERED"),
            )
            return {
                **snapshot,
                "state": effective_state,
                "drawdown_pct": drawdown_pct,
                "max_daily_drawdown_pct": max_dd_pct,
            }

    def check_execution_allowed(
        self,
        side: str = "BUY",
        symbol: str = "MARKET",
        db_url: str | None = None,
    ) -> bool:
        """Return True if an order of `side` is allowed under current risk rules."""
        decision = self.evaluate_order(symbol=symbol, side=side, db_url=db_url)
        return bool(decision.get("allowed", False))

    def evaluate_order(
        self,
        symbol: str,
        side: str,
        notional_usdt: float = 0.0,
        current_equity_usdt: float | None = None,
        open_positions_count: int | None = None,
        db_url: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate whether an order passes portfolio risk and circuit-breaker rules."""
        norm_symbol = symbol.upper().strip()
        norm_side = side.upper().strip()
        resolved_db_url = self._resolve_db_url(db_url)
        _, max_single_pos_pct, max_open_pos = self._limits()

        with self._lock:
            snapshot = ledger.get_daily_equity(db_url=resolved_db_url)
            effective_state, reason = self._sync_state_from_snapshot(snapshot, db_url)

            if norm_side == "SELL":
                return {
                    "allowed": True,
                    "symbol": norm_symbol,
                    "side": norm_side,
                    "state": effective_state,
                    "reason": "SELL orders are always allowed",
                }

            if effective_state != "ACTIVE":
                return {
                    "allowed": False,
                    "symbol": norm_symbol,
                    "side": norm_side,
                    "state": effective_state,
                    "reason": reason or f"Trading blocked because risk state is {effective_state}",
                }

            if open_positions_count is not None and int(open_positions_count) >= max_open_pos:
                return {
                    "allowed": False,
                    "symbol": norm_symbol,
                    "side": norm_side,
                    "state": effective_state,
                    "reason": (
                        f"Open positions ({open_positions_count}) reached max limit ({max_open_pos})"
                    ),
                }

            if current_equity_usdt is not None:
                equity = float(current_equity_usdt)
                max_notional = equity * (max_single_pos_pct / 100.0)
                if float(notional_usdt) > max_notional:
                    return {
                        "allowed": False,
                        "symbol": norm_symbol,
                        "side": norm_side,
                        "state": effective_state,
                        "reason": (
                            f"Order notional {float(notional_usdt):.2f} USDT exceeds max single "
                            f"position {max_notional:.2f} USDT ({max_single_pos_pct:.1f}%)"
                        ),
                    }

            return {
                "allowed": True,
                "symbol": norm_symbol,
                "side": norm_side,
                "state": effective_state,
                "reason": "Order passed portfolio risk checks",
            }

    def reset_circuit_breaker(
        self,
        current_equity_usdt: float | None = None,
        db_url: str | None = None,
    ) -> dict[str, Any]:
        """Reset a triggered circuit breaker or manual halt back to `ACTIVE`."""
        resolved_db_url = self._resolve_db_url(db_url)
        with self._lock:
            self._state = "ACTIVE"
            self._tripped_reason = None

            existing = ledger.get_daily_equity(db_url=resolved_db_url)
            equity_val = (
                float(current_equity_usdt)
                if current_equity_usdt is not None
                else (float(existing["current_equity_usdt"]) if existing else 0.0)
            )
            snapshot = ledger.upsert_daily_equity(
                current_equity_usdt=equity_val,
                circuit_breaker_tripped=False,
                tripped_reason="",
                db_url=resolved_db_url,
            )

            max_dd_pct, max_single_pos_pct, max_open_pos = self._limits()
            drawdown_pct = self._compute_drawdown_pct(
                float(snapshot["peak_equity_usdt"]),
                float(snapshot["current_equity_usdt"]),
            )
            telemetry.update_risk_gauges(
                daily_drawdown_pct=drawdown_pct,
                circuit_breaker_tripped=False,
            )
            return {
                **snapshot,
                "tripped_reason": None,
                "state": "ACTIVE",
                "drawdown_pct": drawdown_pct,
                "max_daily_drawdown_pct": max_dd_pct,
                "max_single_position_pct": max_single_pos_pct,
                "max_open_positions": max_open_pos,
            }

    def get_risk_status(self, db_url: str | None = None) -> dict[str, Any]:
        """Return current risk state, drawdown metrics, and configured portfolio limits."""
        resolved_db_url = self._resolve_db_url(db_url)
        max_dd_pct, max_single_pos_pct, max_open_pos = self._limits()

        with self._lock:
            snapshot = ledger.get_daily_equity(db_url=resolved_db_url)
            effective_state, reason = self._sync_state_from_snapshot(snapshot, db_url)
            open_positions = ledger.get_positions(only_open=True, db_url=resolved_db_url)

            if snapshot is not None:
                peak_eq = float(snapshot["peak_equity_usdt"])
                current_eq = float(snapshot["current_equity_usdt"])
                starting_eq = float(snapshot["starting_equity_usdt"])
                realized_today = float(snapshot["realized_pnl_today_usdt"])
                trading_day = snapshot["trading_day"]
                updated_at = snapshot["updated_at"]
            else:
                peak_eq = 0.0
                current_eq = 0.0
                starting_eq = 0.0
                realized_today = 0.0
                trading_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                updated_at = None

            drawdown_pct = self._compute_drawdown_pct(peak_eq, current_eq)
            telemetry.update_risk_gauges(
                daily_drawdown_pct=drawdown_pct,
                circuit_breaker_tripped=(effective_state == "CIRCUIT_BREAKER_TRIGGERED"),
            )
            return {
                "state": effective_state,
                "circuit_breaker_tripped": effective_state == "CIRCUIT_BREAKER_TRIGGERED",
                "tripped_reason": reason or None,
                "trading_day": trading_day,
                "starting_equity_usdt": starting_eq,
                "peak_equity_usdt": peak_eq,
                "current_equity_usdt": current_eq,
                "realized_pnl_today_usdt": realized_today,
                "drawdown_pct": drawdown_pct,
                "max_daily_drawdown_pct": max_dd_pct,
                "max_single_position_pct": max_single_pos_pct,
                "max_open_positions": max_open_pos,
                "open_positions_count": len(open_positions),
                "updated_at": updated_at,
            }

    def calculate_portfolio_var(
        self,
        symbols: list[str] | None = None,
        weights: dict[str, float] | list[float] | None = None,
        portfolio_value_usdt: float = 10000.0,
        horizon_days: int = 1,
        period: str = "1d",
        lookback_bars: int = 180,
        price_series_by_symbol: dict[str, list[float]] | None = None,
    ) -> dict[str, Any]:
        """Compute multi-asset Pearson correlation, covariance, parametric & historical VaR/CVaR."""
        portfolio_val = float(portfolio_value_usdt)
        if not math.isfinite(portfolio_val) or portfolio_val <= 0.0:
            raise ValueError("portfolio_value_usdt must be a positive finite number.")

        horizon = int(horizon_days)
        if horizon < 1:
            raise ValueError("horizon_days must be at least 1.")

        lookback = int(lookback_bars)
        if lookback < 3 or lookback > 1000:
            raise ValueError("lookback_bars must be between 3 and 1000.")

        clean_period = str(period or "1d").strip()
        resolved_symbols = _resolve_var_symbols(symbols, price_series_by_symbol)
        resolved_weights = _resolve_var_weights(resolved_symbols, weights)

        raw_series: dict[str, list[float]] = {}
        sources: set[str] = set()
        if price_series_by_symbol is not None:
            norm_prices = {
                str(k).strip().upper(): v for k, v in price_series_by_symbol.items()
            }
            for sym in resolved_symbols:
                base = _extract_base_coin(sym)
                if sym in norm_prices:
                    seq = norm_prices[sym]
                elif base in norm_prices:
                    seq = norm_prices[base]
                elif f"{sym}USDT" in norm_prices:
                    seq = norm_prices[f"{sym}USDT"]
                else:
                    raise ValueError(f"Missing price series for symbol {sym}.")
                vals = [float(x) for x in seq][-lookback:]
                if len(vals) < 3:
                    raise ValueError(
                        f"Price series for {sym} must contain at least 3 observations."
                    )
                if any((not math.isfinite(x) or x <= 0.0) for x in vals):
                    raise ValueError(f"Price series for {sym} must contain positive finite prices.")
                raw_series[sym] = vals
            sources.add("provided")
        else:
            for sym in resolved_symbols:
                vals, src = _load_close_series_for_symbol(sym, clean_period, lookback)
                raw_series[sym] = vals
                sources.add(src)

        common_len = min(len(vals) for vals in raw_series.values())
        if common_len < 3:
            raise ValueError("Aligned price history must contain at least 3 observations.")

        aligned_prices = pd.DataFrame(
            {sym: raw_series[sym][-common_len:] for sym in resolved_symbols},
            dtype="float64",
        )
        log_returns = np.log(aligned_prices / aligned_prices.shift(1)).dropna()
        if len(log_returns) < 2:
            raise ValueError("At least 2 return observations are required to estimate VaR.")

        corr_df = log_returns.corr(method="pearson")
        cov_df = log_returns.cov(ddof=1)

        correlation_matrix: dict[str, dict[str, float]] = {}
        for s1 in resolved_symbols:
            correlation_matrix[s1] = {}
            for s2 in resolved_symbols:
                if s1 == s2:
                    correlation_matrix[s1][s2] = 1.0
                else:
                    raw_corr = float(corr_df.loc[s1, s2])
                    if not math.isfinite(raw_corr):
                        raw_corr = 0.0
                    raw_corr = max(-1.0, min(1.0, raw_corr))
                    correlation_matrix[s1][s2] = round(raw_corr, 6)
        for i, s1 in enumerate(resolved_symbols):
            for s2 in resolved_symbols[i + 1 :]:
                sym_val = correlation_matrix[s1][s2]
                correlation_matrix[s2][s1] = sym_val

        cov_mat = np.nan_to_num(cov_df.to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0)
        covariance_matrix: dict[str, dict[str, float]] = {
            s1: {
                s2: round(float(cov_mat[i, j]), 10)
                for j, s2 in enumerate(resolved_symbols)
            }
            for i, s1 in enumerate(resolved_symbols)
        }

        w_vec = np.array([resolved_weights[sym] for sym in resolved_symbols], dtype="float64")
        bars_per_day = _BARS_PER_DAY.get(clean_period, 1.0)
        bars_per_year = _BARS_PER_YEAR.get(clean_period, 365.0)
        horizon_bars = float(horizon) * bars_per_day
        horizon_scale = math.sqrt(horizon_bars)

        port_var_bar = max(0.0, float(w_vec @ cov_mat @ w_vec))
        port_vol_bar = math.sqrt(port_var_bar)
        port_vol_h = port_vol_bar * horizon_scale

        nd = statistics.NormalDist()
        z_95 = nd.inv_cdf(0.95)
        z_99 = nd.inv_cdf(0.99)
        es_factor_95 = nd.pdf(z_95) / 0.05
        es_factor_99 = nd.pdf(z_99) / 0.01

        param_var_95_frac = z_95 * port_vol_h
        param_cvar_95_frac = es_factor_95 * port_vol_h
        param_var_99_frac = z_99 * port_vol_h
        param_cvar_99_frac = es_factor_99 * port_vol_h

        port_returns = log_returns.to_numpy(dtype="float64") @ w_vec
        port_losses = -(port_returns * horizon_scale)
        q_95 = float(np.quantile(port_losses, 0.95))
        q_99 = float(np.quantile(port_losses, 0.99))
        tail_95 = port_losses[port_losses >= q_95]
        tail_99 = port_losses[port_losses >= q_99]
        raw_hist_cvar_95 = float(tail_95.mean()) if len(tail_95) > 0 else q_95
        raw_hist_cvar_99 = float(tail_99.mean()) if len(tail_99) > 0 else q_99

        hist_var_95_frac = max(0.0, q_95)
        hist_cvar_95_frac = max(hist_var_95_frac, raw_hist_cvar_95)
        hist_var_99_frac = max(hist_var_95_frac, q_99)
        hist_cvar_99_frac = max(hist_var_99_frac, raw_hist_cvar_99)

        asset_vols_h = np.sqrt(np.maximum(0.0, np.diag(cov_mat))) * horizon_scale
        standalone_var_95_frac = float(np.sum(w_vec * (z_95 * asset_vols_h)))
        div_savings_frac = max(0.0, standalone_var_95_frac - param_var_95_frac)
        div_benefit_pct = (
            (div_savings_frac / standalone_var_95_frac) * 100.0
            if standalone_var_95_frac > 0.0
            else 0.0
        )

        parametric_var_95_pct = round(param_var_95_frac * 100.0, 4)
        telemetry.update_portfolio_var_gauge(parametric_var_95_pct)

        data_source = "provided" if "provided" in sources else (
            "market_data" if sources == {"market_data"} else "local_csv"
        )

        return {
            "symbols": resolved_symbols,
            "weights": {sym: round(resolved_weights[sym], 6) for sym in resolved_symbols},
            "portfolio_value_usdt": round(portfolio_val, 2),
            "horizon_days": horizon,
            "period": clean_period,
            "lookback_bars": lookback,
            "observations": int(len(log_returns)),
            "data_source": data_source,
            "portfolio_volatility_pct": round(port_vol_h * 100.0, 4),
            "annualized_volatility_pct": round(port_vol_bar * math.sqrt(bars_per_year) * 100.0, 4),
            "parametric": {
                "var_95_pct": parametric_var_95_pct,
                "var_95_usdt": round(portfolio_val * param_var_95_frac, 2),
                "cvar_95_pct": round(param_cvar_95_frac * 100.0, 4),
                "cvar_95_usdt": round(portfolio_val * param_cvar_95_frac, 2),
                "var_99_pct": round(param_var_99_frac * 100.0, 4),
                "var_99_usdt": round(portfolio_val * param_var_99_frac, 2),
                "cvar_99_pct": round(param_cvar_99_frac * 100.0, 4),
                "cvar_99_usdt": round(portfolio_val * param_cvar_99_frac, 2),
            },
            "historical": {
                "var_95_pct": round(hist_var_95_frac * 100.0, 4),
                "var_95_usdt": round(portfolio_val * hist_var_95_frac, 2),
                "cvar_95_pct": round(hist_cvar_95_frac * 100.0, 4),
                "cvar_95_usdt": round(portfolio_val * hist_cvar_95_frac, 2),
                "var_99_pct": round(hist_var_99_frac * 100.0, 4),
                "var_99_usdt": round(portfolio_val * hist_var_99_frac, 2),
                "cvar_99_pct": round(hist_cvar_99_frac * 100.0, 4),
                "cvar_99_usdt": round(portfolio_val * hist_cvar_99_frac, 2),
            },
            "diversification": {
                "standalone_var_95_pct": round(standalone_var_95_frac * 100.0, 4),
                "standalone_var_95_usdt": round(portfolio_val * standalone_var_95_frac, 2),
                "diversified_var_95_pct": parametric_var_95_pct,
                "diversified_var_95_usdt": round(portfolio_val * param_var_95_frac, 2),
                "diversification_benefit_pct": round(div_benefit_pct, 4),
                "diversification_savings_usdt": round(portfolio_val * div_savings_frac, 2),
            },
            "diversification_benefit_pct": round(div_benefit_pct, 4),
            "standalone_var_95_pct": round(standalone_var_95_frac * 100.0, 4),
            "diversified_var_95_pct": parametric_var_95_pct,
            "asset_volatilities_pct": {
                sym: round(float(asset_vols_h[idx] * 100.0), 4)
                for idx, sym in enumerate(resolved_symbols)
            },
            "correlation_matrix": correlation_matrix,
            "covariance_matrix": covariance_matrix,
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }


RISK_MANAGER = PortfolioRiskManager()


def calculate_portfolio_var(
    symbols: list[str] | None = None,
    weights: dict[str, float] | list[float] | None = None,
    portfolio_value_usdt: float = 10000.0,
    horizon_days: int = 1,
    period: str = "1d",
    lookback_bars: int = 180,
    price_series_by_symbol: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    """Module-level helper delegating to `RISK_MANAGER.calculate_portfolio_var`."""
    return RISK_MANAGER.calculate_portfolio_var(
        symbols=symbols,
        weights=weights,
        portfolio_value_usdt=portfolio_value_usdt,
        horizon_days=horizon_days,
        period=period,
        lookback_bars=lookback_bars,
        price_series_by_symbol=price_series_by_symbol,
    )
