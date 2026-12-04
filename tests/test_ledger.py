"""Unit tests for SQLAlchemy 2.0 database configuration and PnL ledger."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from src.config import get_settings
from src.data import database as DB
from src.data import ledger as LEDGER
from src.data import storage as STORE


@pytest.fixture
def isolated_db(tmp_path):
    """Provide an isolated SQLite database URL under tmp_path and clean up engines."""
    DB.reset_engine_cache()
    db_path = tmp_path / "ledger_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    DB.init_db(db_url)
    yield db_url
    DB.reset_engine_cache()


def test_sqlite_wal_mode_pragma(isolated_db):
    """SQLite engine must enable WAL journal mode and foreign key constraints."""
    engine = DB.get_engine(isolated_db)
    with engine.connect() as conn:
        journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar()
        foreign_keys = conn.execute(text("PRAGMA foreign_keys;")).scalar()

    assert str(journal_mode).lower() == "wal"
    assert int(foreign_keys) == 1


def test_resolve_database_url_postgresql_and_sqlite_fallback(tmp_path, monkeypatch):
    """resolve_database_url should support PostgreSQL URLs and fall back to SQLite."""
    pg_url = "postgresql://trader:secret@localhost:5432/binance_bot"
    assert DB.resolve_database_url(db_url=pg_url) == pg_url
    assert (
        DB.resolve_database_url(db_url="postgres://trader:secret@localhost:5432/binance_bot")
        == pg_url
    )

    monkeypatch.setenv("DATABASE_URL", "postgresql://env_user:pass@db:5432/prod")
    get_settings.cache_clear()
    try:
        assert DB.resolve_database_url() == "postgresql://env_user:pass@db:5432/prod"
    finally:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        get_settings.cache_clear()

    sqlite_url = DB.resolve_database_url(data_dir=str(tmp_path))
    assert sqlite_url.startswith("sqlite:///")
    assert sqlite_url.endswith("/trading_bot.db")


def test_buy_sell_realized_pnl_and_positions(isolated_db):
    """Weighted average entry on BUY and realized gross/net PnL on SELL should match."""
    # Non-FILLED order must be recorded in orders without modifying positions.
    LEDGER.record_order_execution(
        symbol="BTCUSDT",
        side="BUY",
        quantity=1.0,
        price=48000.0,
        status="NEW",
        exchange_order_id="ord-new",
        db_url=isolated_db,
    )
    assert LEDGER.get_positions(only_open=True, db_url=isolated_db) == []

    # First BUY: 1.0 BTC @ 50,000 (fee 5.0)
    LEDGER.record_order_execution(
        symbol="btcusdt",
        side="buy",
        quantity=1.0,
        price=50000.0,
        fee_usdt=5.0,
        exchange_order_id="ord-1",
        db_url=isolated_db,
    )
    # Second BUY: 1.0 BTC @ 60,000 (fee 6.0) -> weighted avg = 55,000
    LEDGER.record_order_execution(
        symbol="BTCUSDT",
        side="BUY",
        quantity=1.0,
        price=60000.0,
        fee_usdt=6.0,
        exchange_order_id="ord-2",
        db_url=isolated_db,
    )

    open_positions = LEDGER.get_positions(only_open=True, db_url=isolated_db)
    assert len(open_positions) == 1
    assert open_positions[0]["symbol"] == "BTCUSDT"
    assert open_positions[0]["quantity"] == pytest.approx(2.0)
    assert open_positions[0]["avg_entry_price"] == pytest.approx(55000.0)
    assert open_positions[0]["total_fees_usdt"] == pytest.approx(11.0)

    # Partial SELL: 1.0 BTC @ 65,000 (fee 10.0) -> gross = 10,000, net = 9,990
    sell_partial = LEDGER.record_order_execution(
        symbol="BTCUSDT",
        side="SELL",
        quantity=1.0,
        price=65000.0,
        fee_usdt=10.0,
        exchange_order_id="ord-3",
        db_url=isolated_db,
    )
    assert sell_partial["realized_pnl"]["entry_price"] == pytest.approx(55000.0)
    assert sell_partial["realized_pnl"]["exit_price"] == pytest.approx(65000.0)
    assert sell_partial["realized_pnl"]["gross_pnl_usdt"] == pytest.approx(10000.0)
    assert sell_partial["realized_pnl"]["fee_usdt"] == pytest.approx(10.0)
    assert sell_partial["realized_pnl"]["net_pnl_usdt"] == pytest.approx(9990.0)
    assert sell_partial["realized_pnl"]["pnl_pct"] == pytest.approx(9990.0 / 55000.0 * 100.0)

    # Remaining position keeps avg_entry_price = 55,000
    open_after_partial = LEDGER.get_positions(only_open=True, db_url=isolated_db)
    assert len(open_after_partial) == 1
    assert open_after_partial[0]["quantity"] == pytest.approx(1.0)
    assert open_after_partial[0]["avg_entry_price"] == pytest.approx(55000.0)

    # Final SELL: 1.0 BTC @ 50,000 (fee 5.0) -> gross = -5,000, net = -5,005
    sell_close = LEDGER.record_order_execution(
        symbol="BTCUSDT",
        side="SELL",
        quantity=1.0,
        price=50000.0,
        fee_usdt=5.0,
        exchange_order_id="ord-4",
        db_url=isolated_db,
    )
    assert sell_close["realized_pnl"]["gross_pnl_usdt"] == pytest.approx(-5000.0)
    assert sell_close["realized_pnl"]["net_pnl_usdt"] == pytest.approx(-5005.0)

    assert LEDGER.get_positions(only_open=True, db_url=isolated_db) == []
    all_positions = LEDGER.get_positions(only_open=False, db_url=isolated_db)
    assert len(all_positions) == 1
    assert all_positions[0]["quantity"] == pytest.approx(0.0)
    assert all_positions[0]["avg_entry_price"] == pytest.approx(0.0)
    assert all_positions[0]["realized_pnl_usdt"] == pytest.approx(4985.0)
    assert all_positions[0]["total_fees_usdt"] == pytest.approx(26.0)


def test_get_recent_orders_and_pnl_summary(isolated_db):
    """get_recent_orders filters/orders properly and get_pnl_summary aggregates within window."""
    now = datetime.now(timezone.utc)
    old_ts = now - timedelta(days=45)

    # Old ETH round trip outside 30-day window
    LEDGER.record_order_execution(
        symbol="ETHUSDT",
        side="BUY",
        quantity=2.0,
        price=2000.0,
        created_at=old_ts,
        db_url=isolated_db,
    )
    LEDGER.record_order_execution(
        symbol="ETHUSDT",
        side="SELL",
        quantity=2.0,
        price=2500.0,
        fee_usdt=4.0,
        created_at=old_ts,
        db_url=isolated_db,
    )

    # Recent SOL round trip inside 30-day window
    LEDGER.record_order_execution(
        symbol="SOLUSDT",
        side="BUY",
        quantity=10.0,
        price=100.0,
        created_at=now - timedelta(days=1),
        db_url=isolated_db,
    )
    LEDGER.record_order_execution(
        symbol="SOLUSDT",
        side="SELL",
        quantity=10.0,
        price=120.0,
        fee_usdt=2.0,
        created_at=now,
        db_url=isolated_db,
    )

    recent_all = LEDGER.get_recent_orders(limit=3, db_url=isolated_db)
    assert len(recent_all) == 3
    assert recent_all[0]["symbol"] == "SOLUSDT"
    assert recent_all[0]["side"] == "SELL"

    eth_orders = LEDGER.get_recent_orders(limit=10, symbol="ethusdt", db_url=isolated_db)
    assert len(eth_orders) == 2
    assert all(order["symbol"] == "ETHUSDT" for order in eth_orders)

    summary_30 = LEDGER.get_pnl_summary(days=30, db_url=isolated_db)
    assert summary_30["trades_count"] == 1
    assert summary_30["winning_trades"] == 1
    assert summary_30["losing_trades"] == 0
    assert summary_30["win_rate_pct"] == pytest.approx(100.0)
    assert summary_30["gross_pnl_usdt"] == pytest.approx(200.0)
    assert summary_30["total_fees_usdt"] == pytest.approx(2.0)
    assert summary_30["net_pnl_usdt"] == pytest.approx(198.0)
    assert summary_30["open_positions_count"] == 0
    assert "SOLUSDT" in summary_30["by_symbol"]
    assert "ETHUSDT" not in summary_30["by_symbol"]


def test_daily_equity_persistence(isolated_db):
    """upsert_daily_equity and get_daily_equity persist and update peak/circuit breaker state."""
    day = "2026-12-04"
    assert LEDGER.get_daily_equity(trading_day=day, db_url=isolated_db) is None

    created = LEDGER.upsert_daily_equity(
        current_equity_usdt=10000.0,
        starting_equity_usdt=10000.0,
        trading_day=day,
        db_url=isolated_db,
    )
    assert created["trading_day"] == day
    assert created["starting_equity_usdt"] == pytest.approx(10000.0)
    assert created["peak_equity_usdt"] == pytest.approx(10000.0)
    assert created["circuit_breaker_tripped"] is False

    # Equity rises to new intraday peak
    LEDGER.upsert_daily_equity(
        current_equity_usdt=10500.0,
        realized_pnl_today_usdt=500.0,
        trading_day=day,
        db_url=isolated_db,
    )
    # Equity drops and trips circuit breaker; peak must remain 10,500
    LEDGER.upsert_daily_equity(
        current_equity_usdt=9650.0,
        realized_pnl_today_usdt=-350.0,
        circuit_breaker_tripped=True,
        tripped_reason="Max daily drawdown 3.0% breached",
        trading_day=day,
        db_url=isolated_db,
    )

    fetched = LEDGER.get_daily_equity(trading_day=day, db_url=isolated_db)
    assert fetched is not None
    assert fetched["starting_equity_usdt"] == pytest.approx(10000.0)
    assert fetched["peak_equity_usdt"] == pytest.approx(10500.0)
    assert fetched["current_equity_usdt"] == pytest.approx(9650.0)
    assert fetched["realized_pnl_today_usdt"] == pytest.approx(-350.0)
    assert fetched["circuit_breaker_tripped"] is True
    assert fetched["tripped_reason"] == "Max daily drawdown 3.0% breached"


def test_storage_save_trade_mirrors_and_remains_resilient(tmp_path, monkeypatch):
    """storage.save_trade writes CSV and best-effort mirrors to the SQL ledger."""
    DB.reset_engine_cache()
    original_dir = STORE.DATA_DIR
    STORE.DATA_DIR = str(tmp_path)
    try:
        csv_path = STORE.save_trade(
            {
                "symbol": "BNBUSDT",
                "side": "BUY",
                "quantity": "2.5",
                "price": 600.0,
                "usdt_amount": 1500.0,
                "order_id": "bnb-1",
                "status": "FILLED",
            }
        )
        assert csv_path is not None

        db_url = DB.resolve_database_url(data_dir=str(tmp_path))
        orders = LEDGER.get_recent_orders(limit=10, symbol="BNBUSDT", db_url=db_url)
        assert len(orders) == 1
        assert orders[0]["quantity"] == pytest.approx(2.5)

        # Even if ledger mirroring raises, CSV write still succeeds.
        def _boom(*_args, **_kwargs):
            raise RuntimeError("simulated db failure")

        monkeypatch.setattr(LEDGER, "record_order_execution", _boom)
        csv_path_2 = STORE.save_trade(
            {
                "symbol": "BNBUSDT",
                "side": "SELL",
                "quantity": 1.0,
                "price": 620.0,
                "usdt_amount": 620.0,
                "order_id": "bnb-2",
                "status": "FILLED",
            }
        )
        assert csv_path_2 is not None
        loaded = STORE.load_trades()
        assert len(loaded) == 2
    finally:
        STORE.DATA_DIR = original_dir
        DB.reset_engine_cache()
