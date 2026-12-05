"""Portfolio risk management and daily drawdown circuit breaker."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from src.config import get_settings
from src.data import ledger
from src.services import telemetry
from src.utils.logger import LOGGER

VALID_RISK_STATES = ("ACTIVE", "CIRCUIT_BREAKER_TRIGGERED", "MANUAL_HALT")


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


RISK_MANAGER = PortfolioRiskManager()
