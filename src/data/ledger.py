"""SQLAlchemy 2.0 PnL ledger models and persistence operations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from src.data.database import Base, ensure_initialized, get_session

_DUST_THRESHOLD = 1e-12


def _utc_now() -> datetime:
    """Return the current UTC datetime."""
    return datetime.now(timezone.utc)


def _format_dt(value: datetime | None) -> str | None:
    """Serialize a datetime to an ISO-8601 UTC string."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _parse_dt(value: datetime | str | None) -> datetime:
    """Parse an optional datetime or ISO-8601 string into a UTC datetime."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    return _utc_now()


class LedgerOrder(Base):
    """Persisted order execution or placement event."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exchange_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    order_list_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    order_type: Mapped[str] = mapped_column(String(32), nullable=False, default="MARKET")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="FILLED")
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    usdt_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fee_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    take_profit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    trailing_delta_bips: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )


class PositionState(Base):
    """Current open/closed position state per symbol."""

    __tablename__ = "positions"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_entry_price: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    realized_pnl_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_fees_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


class RealizedPnLEntry(Base):
    """Realized PnL audit record created when a filled SELL closes position quantity."""

    __tablename__ = "realized_pnl"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    exit_price: Mapped[float] = mapped_column(Float, nullable=False)
    gross_pnl_usdt: Mapped[float] = mapped_column(Float, nullable=False)
    fee_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_pnl_usdt: Mapped[float] = mapped_column(Float, nullable=False)
    pnl_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )


class DailyEquitySnapshot(Base):
    """Daily equity and drawdown circuit-breaker snapshot keyed by UTC trading day."""

    __tablename__ = "daily_equity"

    trading_day: Mapped[str] = mapped_column(String(10), primary_key=True)
    starting_equity_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    peak_equity_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    current_equity_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    realized_pnl_today_usdt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    circuit_breaker_tripped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tripped_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )


def _order_to_dict(order: LedgerOrder) -> dict[str, Any]:
    return {
        "id": order.id,
        "exchange_order_id": order.exchange_order_id,
        "order_list_id": order.order_list_id,
        "symbol": order.symbol,
        "side": order.side,
        "order_type": order.order_type,
        "status": order.status,
        "quantity": float(order.quantity),
        "price": float(order.price),
        "usdt_amount": float(order.usdt_amount),
        "fee_usdt": float(order.fee_usdt),
        "stop_price": float(order.stop_price) if order.stop_price is not None else None,
        "take_profit_price": (
            float(order.take_profit_price) if order.take_profit_price is not None else None
        ),
        "trailing_delta_bips": order.trailing_delta_bips,
        "created_at": _format_dt(order.created_at),
    }


def _position_to_dict(position: PositionState) -> dict[str, Any]:
    return {
        "symbol": position.symbol,
        "quantity": float(position.quantity),
        "avg_entry_price": float(position.avg_entry_price),
        "realized_pnl_usdt": float(position.realized_pnl_usdt),
        "total_fees_usdt": float(position.total_fees_usdt),
        "updated_at": _format_dt(position.updated_at),
    }


def _realized_pnl_to_dict(entry: RealizedPnLEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "symbol": entry.symbol,
        "order_id": entry.order_id,
        "quantity": float(entry.quantity),
        "entry_price": float(entry.entry_price),
        "exit_price": float(entry.exit_price),
        "gross_pnl_usdt": float(entry.gross_pnl_usdt),
        "fee_usdt": float(entry.fee_usdt),
        "net_pnl_usdt": float(entry.net_pnl_usdt),
        "pnl_pct": float(entry.pnl_pct),
        "closed_at": _format_dt(entry.closed_at),
    }


def _daily_equity_to_dict(snapshot: DailyEquitySnapshot) -> dict[str, Any]:
    return {
        "trading_day": snapshot.trading_day,
        "starting_equity_usdt": float(snapshot.starting_equity_usdt),
        "peak_equity_usdt": float(snapshot.peak_equity_usdt),
        "current_equity_usdt": float(snapshot.current_equity_usdt),
        "realized_pnl_today_usdt": float(snapshot.realized_pnl_today_usdt),
        "circuit_breaker_tripped": bool(snapshot.circuit_breaker_tripped),
        "tripped_reason": snapshot.tripped_reason,
        "updated_at": _format_dt(snapshot.updated_at),
    }


def record_order_execution(
    symbol: str,
    side: str,
    quantity: float,
    price: float,
    usdt_amount: float | None = None,
    order_type: str = "MARKET",
    status: str = "FILLED",
    exchange_order_id: str | None = None,
    order_list_id: str | None = None,
    fee_usdt: float = 0.0,
    stop_price: float | None = None,
    take_profit_price: float | None = None,
    trailing_delta_bips: int | None = None,
    created_at: datetime | str | None = None,
    db_url: str | None = None,
) -> dict[str, Any]:
    """Record an order execution and update position/realized PnL state on FILLED orders."""
    resolved_url = ensure_initialized(db_url)
    norm_symbol = symbol.strip().upper()
    norm_side = side.strip().upper()
    norm_type = (order_type or "MARKET").strip().upper()
    norm_status = (status or "FILLED").strip().upper()
    qty = float(quantity)
    px = float(price)
    amt = float(usdt_amount) if usdt_amount is not None else qty * px
    fee = float(fee_usdt or 0.0)
    ts = _parse_dt(created_at)

    ex_order_id = (
        str(exchange_order_id).strip()
        if exchange_order_id is not None and str(exchange_order_id).strip() != ""
        else None
    )
    list_id = (
        str(order_list_id).strip()
        if order_list_id is not None and str(order_list_id).strip() != ""
        else None
    )

    with get_session(resolved_url) as session:
        order = LedgerOrder(
            exchange_order_id=ex_order_id,
            order_list_id=list_id,
            symbol=norm_symbol,
            side=norm_side,
            order_type=norm_type,
            status=norm_status,
            quantity=qty,
            price=px,
            usdt_amount=amt,
            fee_usdt=fee,
            stop_price=float(stop_price) if stop_price is not None else None,
            take_profit_price=float(take_profit_price) if take_profit_price is not None else None,
            trailing_delta_bips=(
                int(trailing_delta_bips) if trailing_delta_bips is not None else None
            ),
            created_at=ts,
        )
        session.add(order)
        session.flush()

        realized_entry: RealizedPnLEntry | None = None

        if norm_status == "FILLED" and qty > 0:
            position = session.get(PositionState, norm_symbol)
            if position is None:
                position = PositionState(
                    symbol=norm_symbol,
                    quantity=0.0,
                    avg_entry_price=0.0,
                    realized_pnl_usdt=0.0,
                    total_fees_usdt=0.0,
                    updated_at=ts,
                )
                session.add(position)

            position.total_fees_usdt = float(position.total_fees_usdt or 0.0) + fee

            if norm_side == "BUY":
                prev_qty = float(position.quantity or 0.0)
                prev_avg = float(position.avg_entry_price or 0.0)
                new_qty = prev_qty + qty
                position.avg_entry_price = (
                    ((prev_qty * prev_avg) + (qty * px)) / new_qty if new_qty > 0 else 0.0
                )
                position.quantity = new_qty
                position.updated_at = ts

            elif norm_side == "SELL":
                prev_qty = float(position.quantity or 0.0)
                entry_px = float(position.avg_entry_price or 0.0)

                if prev_qty > _DUST_THRESHOLD:
                    closed_qty = min(qty, prev_qty)
                    gross_pnl = (px - entry_px) * closed_qty
                    net_pnl = gross_pnl - fee
                    cost_basis = entry_px * closed_qty
                    pnl_pct = (net_pnl / cost_basis * 100.0) if cost_basis > 0 else 0.0

                    remaining_qty = max(0.0, prev_qty - qty)
                    if remaining_qty <= _DUST_THRESHOLD:
                        position.quantity = 0.0
                        position.avg_entry_price = 0.0
                    else:
                        position.quantity = remaining_qty

                    position.realized_pnl_usdt = float(position.realized_pnl_usdt or 0.0) + net_pnl
                    position.updated_at = ts

                    realized_entry = RealizedPnLEntry(
                        symbol=norm_symbol,
                        order_id=order.id,
                        quantity=closed_qty,
                        entry_price=entry_px,
                        exit_price=px,
                        gross_pnl_usdt=gross_pnl,
                        fee_usdt=fee,
                        net_pnl_usdt=net_pnl,
                        pnl_pct=pnl_pct,
                        closed_at=ts,
                    )
                    session.add(realized_entry)
                    session.flush()
                else:
                    position.updated_at = ts

        payload = _order_to_dict(order)
        if realized_entry is not None:
            payload["realized_pnl"] = _realized_pnl_to_dict(realized_entry)
        return payload


def get_positions(only_open: bool = True, db_url: str | None = None) -> list[dict[str, Any]]:
    """Return tracked positions, optionally filtering out flat/closed positions."""
    resolved_url = ensure_initialized(db_url)
    with get_session(resolved_url) as session:
        stmt = select(PositionState).order_by(PositionState.symbol.asc())
        if only_open:
            stmt = stmt.where(PositionState.quantity > _DUST_THRESHOLD)
        rows = session.scalars(stmt).all()
        return [_position_to_dict(row) for row in rows]


def get_recent_orders(
    limit: int = 50,
    symbol: str | None = None,
    db_url: str | None = None,
) -> list[dict[str, Any]]:
    """Return recent orders sorted newest-first, optionally filtered by symbol."""
    if limit <= 0:
        return []
    resolved_url = ensure_initialized(db_url)
    with get_session(resolved_url) as session:
        stmt = select(LedgerOrder)
        if symbol and symbol.strip():
            stmt = stmt.where(LedgerOrder.symbol == symbol.strip().upper())
        stmt = stmt.order_by(LedgerOrder.created_at.desc(), LedgerOrder.id.desc()).limit(int(limit))
        rows = session.scalars(stmt).all()
        return [_order_to_dict(row) for row in rows]


def get_pnl_summary(days: int = 30, db_url: str | None = None) -> dict[str, Any]:
    """Aggregate realized PnL, win rate, fees, and per-symbol breakdown over a day window."""
    resolved_url = ensure_initialized(db_url)
    window_days = max(0, int(days))
    cutoff = _utc_now() - timedelta(days=window_days)

    with get_session(resolved_url) as session:
        stmt = select(RealizedPnLEntry)
        if window_days > 0:
            stmt = stmt.where(RealizedPnLEntry.closed_at >= cutoff)
        entries = session.scalars(stmt).all()

        open_positions_count = len(
            session.scalars(
                select(PositionState).where(PositionState.quantity > _DUST_THRESHOLD)
            ).all()
        )

        trades_count = len(entries)
        winning_trades = sum(1 for entry in entries if entry.net_pnl_usdt > 0)
        losing_trades = sum(1 for entry in entries if entry.net_pnl_usdt < 0)
        gross_pnl = sum(float(entry.gross_pnl_usdt) for entry in entries)
        total_fees = sum(float(entry.fee_usdt) for entry in entries)
        net_pnl = sum(float(entry.net_pnl_usdt) for entry in entries)
        win_rate_pct = (winning_trades / trades_count * 100.0) if trades_count > 0 else 0.0

        by_symbol: dict[str, dict[str, Any]] = {}
        for entry in entries:
            bucket = by_symbol.setdefault(
                entry.symbol,
                {
                    "trades_count": 0,
                    "gross_pnl_usdt": 0.0,
                    "fee_usdt": 0.0,
                    "net_pnl_usdt": 0.0,
                },
            )
            bucket["trades_count"] += 1
            bucket["gross_pnl_usdt"] += float(entry.gross_pnl_usdt)
            bucket["fee_usdt"] += float(entry.fee_usdt)
            bucket["net_pnl_usdt"] += float(entry.net_pnl_usdt)

        return {
            "days": window_days,
            "trades_count": trades_count,
            "winning_trades": winning_trades,
            "losing_trades": losing_trades,
            "win_rate_pct": win_rate_pct,
            "gross_pnl_usdt": gross_pnl,
            "total_fees_usdt": total_fees,
            "net_pnl_usdt": net_pnl,
            "open_positions_count": open_positions_count,
            "by_symbol": by_symbol,
        }


def upsert_daily_equity(
    current_equity_usdt: float,
    trading_day: str | None = None,
    starting_equity_usdt: float | None = None,
    peak_equity_usdt: float | None = None,
    realized_pnl_today_usdt: float | None = None,
    circuit_breaker_tripped: bool | None = None,
    tripped_reason: str | None = None,
    db_url: str | None = None,
) -> dict[str, Any]:
    """Insert or update the daily equity and drawdown circuit-breaker snapshot."""
    resolved_url = ensure_initialized(db_url)
    day = (trading_day or _utc_now().strftime("%Y-%m-%d")).strip()
    current_eq = float(current_equity_usdt)
    now = _utc_now()

    with get_session(resolved_url) as session:
        snapshot = session.get(DailyEquitySnapshot, day)
        if snapshot is None:
            start_eq = (
                float(starting_equity_usdt)
                if starting_equity_usdt is not None
                else current_eq
            )
            peak_eq = (
                max(float(peak_equity_usdt), current_eq)
                if peak_equity_usdt is not None
                else max(start_eq, current_eq)
            )
            snapshot = DailyEquitySnapshot(
                trading_day=day,
                starting_equity_usdt=start_eq,
                peak_equity_usdt=peak_eq,
                current_equity_usdt=current_eq,
                realized_pnl_today_usdt=(
                    float(realized_pnl_today_usdt)
                    if realized_pnl_today_usdt is not None
                    else 0.0
                ),
                circuit_breaker_tripped=(
                    bool(circuit_breaker_tripped)
                    if circuit_breaker_tripped is not None
                    else False
                ),
                tripped_reason=tripped_reason,
                updated_at=now,
            )
            session.add(snapshot)
        else:
            snapshot.current_equity_usdt = current_eq
            if starting_equity_usdt is not None:
                snapshot.starting_equity_usdt = float(starting_equity_usdt)
            candidate_peak = (
                max(float(snapshot.peak_equity_usdt), float(peak_equity_usdt), current_eq)
                if peak_equity_usdt is not None
                else max(float(snapshot.peak_equity_usdt), current_eq)
            )
            snapshot.peak_equity_usdt = candidate_peak
            if realized_pnl_today_usdt is not None:
                snapshot.realized_pnl_today_usdt = float(realized_pnl_today_usdt)
            if circuit_breaker_tripped is not None:
                snapshot.circuit_breaker_tripped = bool(circuit_breaker_tripped)
            if tripped_reason is not None:
                snapshot.tripped_reason = tripped_reason
            snapshot.updated_at = now

        session.flush()
        return _daily_equity_to_dict(snapshot)


def get_daily_equity(
    trading_day: str | None = None,
    db_url: str | None = None,
) -> dict[str, Any] | None:
    """Fetch the daily equity snapshot for the specified UTC trading day, or None if absent."""
    resolved_url = ensure_initialized(db_url)
    day = (trading_day or _utc_now().strftime("%Y-%m-%d")).strip()
    with get_session(resolved_url) as session:
        snapshot = session.get(DailyEquitySnapshot, day)
        if snapshot is None:
            return None
        return _daily_equity_to_dict(snapshot)
