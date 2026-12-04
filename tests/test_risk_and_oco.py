"""Unit tests for PortfolioRiskManager circuit breaker, risk gating, and Spot OCO orders."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.config import get_settings
from src.constants import WALLET_HEADERS
from src.data import database as DB
from src.data import ledger as LEDGER
from src.services import trading_service as TRADE
from src.trading import strategy as STRATEGY
from src.trading.risk_manager import PortfolioRiskManager

pytestmark = pytest.mark.static


@pytest.fixture
def isolated_db(tmp_path):
    """Provide an isolated SQLite database URL under tmp_path."""
    DB.reset_engine_cache()
    db_path = tmp_path / "risk_oco_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    DB.init_db(db_url)
    yield db_url
    DB.reset_engine_cache()


def test_circuit_breaker_trips_on_drawdown_blocks_buy_allows_sell(isolated_db):
    """Drawdown >= max_daily_drawdown_pct trips circuit breaker, blocking BUY while allowing SELL."""
    rm = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=isolated_db)

    s1 = rm.update_equity(10000.0)
    assert s1["state"] == "ACTIVE"
    assert s1["circuit_breaker_tripped"] is False
    assert s1["drawdown_pct"] == pytest.approx(0.0)

    # Intraday high-water mark rises to 10,500
    s2 = rm.update_equity(10500.0)
    assert s2["state"] == "ACTIVE"
    assert s2["peak_equity_usdt"] == pytest.approx(10500.0)

    # Drop to 10,100 -> 3.8095% drawdown from 10,500 peak -> triggers 3.0% breaker
    s3 = rm.update_equity(10100.0)
    assert s3["state"] == "CIRCUIT_BREAKER_TRIGGERED"
    assert s3["circuit_breaker_tripped"] is True
    assert s3["drawdown_pct"] > 3.0

    buy_eval = rm.evaluate_order("BTCUSDT", "BUY", notional_usdt=100.0)
    assert buy_eval["allowed"] is False
    assert buy_eval["state"] == "CIRCUIT_BREAKER_TRIGGERED"

    sell_eval = rm.evaluate_order("BTCUSDT", "SELL", notional_usdt=100.0)
    assert sell_eval["allowed"] is True
    assert sell_eval["state"] == "CIRCUIT_BREAKER_TRIGGERED"


def test_circuit_breaker_persists_across_instances_and_resets(isolated_db):
    """Triggered state persists in SQL ledger across PortfolioRiskManager instances until reset."""
    rm1 = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=isolated_db)
    rm1.update_equity(10000.0)
    rm1.update_equity(9600.0)

    # Fresh instance must read persisted tripped state from DB
    rm2 = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=isolated_db)
    status = rm2.get_risk_status()
    assert status["state"] == "CIRCUIT_BREAKER_TRIGGERED"
    assert status["circuit_breaker_tripped"] is True
    assert rm2.evaluate_order("ETHUSDT", "BUY")["allowed"] is False
    assert rm2.evaluate_order("ETHUSDT", "SELL")["allowed"] is True

    # Reset via second instance must clear DB state for first instance too
    reset_res = rm2.reset_circuit_breaker(current_equity_usdt=9600.0)
    assert reset_res["state"] == "ACTIVE"
    assert reset_res["circuit_breaker_tripped"] is False
    assert rm1.evaluate_order("ETHUSDT", "BUY")["allowed"] is True


def test_evaluate_order_position_notional_and_manual_halt(isolated_db):
    """evaluate_order enforces max_open_positions, max_single_position_pct, and MANUAL_HALT."""
    rm = PortfolioRiskManager(
        max_daily_drawdown_pct=3.0,
        max_single_position_pct=25.0,
        max_open_positions=5,
        db_url=isolated_db,
    )

    # When current_equity_usdt is None and ACTIVE, normal orders pass
    assert rm.evaluate_order("BTCUSDT", "BUY")["allowed"] is True

    # Open position cap enforcement
    assert rm.evaluate_order("BTCUSDT", "BUY", open_positions_count=4)["allowed"] is True
    pos_block = rm.evaluate_order("BTCUSDT", "BUY", open_positions_count=5)
    assert pos_block["allowed"] is False
    assert "max limit" in pos_block["reason"].lower()

    # Single position notional cap enforcement (25% of 1000 = 250 USDT)
    assert (
        rm.evaluate_order("BTCUSDT", "BUY", notional_usdt=250.0, current_equity_usdt=1000.0)[
            "allowed"
        ]
        is True
    )
    notional_block = rm.evaluate_order(
        "BTCUSDT", "BUY", notional_usdt=260.0, current_equity_usdt=1000.0
    )
    assert notional_block["allowed"] is False
    assert "notional" in notional_block["reason"].lower()

    # Manual halt blocks BUY while still allowing SELL
    halt_status = rm.set_manual_halt(True, reason="Maintenance window")
    assert halt_status["state"] == "MANUAL_HALT"
    assert rm.evaluate_order("BTCUSDT", "BUY")["allowed"] is False
    assert rm.evaluate_order("BTCUSDT", "SELL")["allowed"] is True

    rm.set_manual_halt(False)
    assert rm.evaluate_order("BTCUSDT", "BUY")["allowed"] is True


def test_place_market_order_gated_by_risk_manager(isolated_db):
    """place_market_order blocks BUY when circuit breaker is tripped and includes executed flag."""
    rm = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=isolated_db)
    mock_client = MagicMock()
    mock_client.order_market.return_value = {"orderId": 5001, "status": "FILLED"}

    with (
        patch("src.services.trading_service.RISK_MANAGER", rm),
        patch("src.services.trading_service.STORE"),
        patch("src.services.trading_service.API") as mock_api,
    ):
        mock_api.get_symbol_filters.return_value = {
            "symbol": "ETHUSDT",
            "min_qty": "0.001",
            "max_qty": "1000.0",
            "step_size": "0.01",
            "tick_size": "0.01",
            "min_notional": "10.0",
        }
        mock_api.get_ticker_price.return_value = 2000.0
        mock_api.F_Get_Binance.return_value = mock_client

        ok_buy = TRADE.place_market_order("ETH", "BUY", usdt_amount=100.0)
        assert ok_buy["success"] is True
        assert ok_buy["executed"] is True

        # Trip circuit breaker
        rm.update_equity(10000.0)
        rm.update_equity(9500.0)
        mock_client.order_market.reset_mock()

        blocked_buy = TRADE.place_market_order("ETH", "BUY", usdt_amount=100.0)
        assert blocked_buy["success"] is False
        assert blocked_buy["executed"] is False
        assert blocked_buy["circuit_breaker"] is True
        assert blocked_buy["symbol"] == "ETHUSDT"
        assert blocked_buy["side"] == "BUY"
        mock_client.order_market.assert_not_called()

        # SELL must still execute even when circuit breaker is tripped
        ok_sell = TRADE.place_market_order("ETH", "SELL", quantity=0.05)
        assert ok_sell["success"] is True
        assert ok_sell["executed"] is True
        mock_client.order_market.assert_called_once()


def test_strategy_process_buy_signals_respects_risk_manager(isolated_db):
    """strategy.process_buy_signals checks RISK_MANAGER.evaluate_order before placing buys."""
    rm = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=isolated_db)
    rm.update_equity(10000.0)
    rm.update_equity(9500.0)

    favorites_df = pd.DataFrame([{WALLET_HEADERS[0]: "BTC"}])
    wallet_df = pd.DataFrame(
        [{WALLET_HEADERS[0]: "USDT", WALLET_HEADERS[1]: 500.0, WALLET_HEADERS[2]: 500.0}]
    )
    candles_df = pd.DataFrame({"Close Price": [100.0 + i for i in range(210)]})

    with (
        patch("src.trading.strategy.RISK_MANAGER", rm),
        patch("src.trading.strategy.DATA") as mock_data,
        patch("src.trading.strategy.IND.F_Golden_Five", return_value=[5, 0]),
        patch("src.trading.strategy.IND.F_Golden_Five_Signal", return_value=1),
        patch("src.trading.strategy.EXECUTE") as mock_execute,
    ):
        mock_data.STORE.load_favoritelist.return_value = favorites_df
        mock_data.update_wallet.return_value = wallet_df
        mock_data.get_candle_data.return_value = candles_df

        STRATEGY.process_buy_signals()
        mock_execute.execute_market_buy.assert_not_called()

        rm.reset_circuit_breaker(current_equity_usdt=9500.0)
        # Keep notional (250) <= 25% of total equity (1000) by providing higher equity
        wallet_df_large = pd.DataFrame(
            [{WALLET_HEADERS[0]: "USDT", WALLET_HEADERS[1]: 500.0, WALLET_HEADERS[2]: 2000.0}]
        )
        mock_data.update_wallet.return_value = wallet_df_large
        mock_execute.execute_market_buy.return_value = True

        STRATEGY.process_buy_signals()
        mock_execute.execute_market_buy.assert_called_once()


def test_place_oco_order_with_trailing_delta_and_ledger(isolated_db, monkeypatch):
    """place_oco_order aligns prices/qty, passes belowTrailingDelta, and persists OCO to ledger."""
    monkeypatch.setenv("DATABASE_URL", isolated_db)
    get_settings.cache_clear()

    try:
        mock_client = MagicMock()
        mock_client.create_oco_order.return_value = {
            "orderListId": 777,
            "contingencyType": "OCO",
            "listOrderStatus": "EXECUTING",
            "orders": [{"symbol": "BTCUSDT", "orderId": 1001}, {"symbol": "BTCUSDT", "orderId": 1002}],
        }

        with patch("src.services.trading_service.API") as mock_api:
            mock_api.F_Get_Binance.return_value = mock_client
            mock_api.get_symbol_filters.return_value = {
                "symbol": "BTCUSDT",
                "min_qty": "0.0001",
                "max_qty": "100.0",
                "step_size": "0.0001",
                "tick_size": "0.10",
                "min_notional": "10.0",
            }
            mock_api.get_ticker_price.return_value = 60000.0

            res = TRADE.place_oco_order(
                coin="BTC",
                quantity=0.01559,
                take_profit_price=63000.47,
                stop_price=58500.39,
                trailing_delta_bips=250,
            )

        assert res["success"] is True
        assert res["symbol"] == "BTCUSDT"
        assert res["order_type"] == "OCO"
        assert res["status"] == "NEW"
        assert res["quantity"] == "0.0155"
        assert res["take_profit_price"] == "63000.4"
        assert res["stop_price"] == "58500.3"
        assert res["trailing_delta_bips"] == 250
        assert res["order_list_id"] == "777"

        mock_client.create_oco_order.assert_called_once()
        _, kwargs = mock_client.create_oco_order.call_args
        assert kwargs["symbol"] == "BTCUSDT"
        assert kwargs["side"] == "SELL"
        assert kwargs["quantity"] == "0.0155"
        assert kwargs["aboveType"] == "LIMIT_MAKER"
        assert kwargs["abovePrice"] == "63000.4"
        assert kwargs["belowType"] == "STOP_LOSS_LIMIT"
        assert kwargs["belowStopPrice"] == "58500.3"
        assert kwargs["belowTrailingDelta"] == 250
        assert kwargs["belowTimeInForce"] == "GTC"

        orders = LEDGER.get_recent_orders(limit=5, symbol="BTCUSDT", db_url=isolated_db)
        assert len(orders) == 1
        assert orders[0]["order_type"] == "OCO"
        assert orders[0]["status"] == "NEW"
        assert orders[0]["order_list_id"] == "777"
        assert orders[0]["trailing_delta_bips"] == 250

        # Invalid BIPS outside 10..2000 must fail validation
        bad_bips = TRADE.place_oco_order(coin="BTC", quantity=0.01, trailing_delta_bips=5)
        assert bad_bips["success"] is False
        assert "trailing_delta_bips" in bad_bips["error"]
    finally:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        get_settings.cache_clear()


def test_cancel_oco_order_explicit_and_auto_lookup():
    """cancel_oco_order cancels by explicit order_list_id or auto-discovers open OCO order list."""
    mock_client = MagicMock()
    mock_client.get_open_oco_orders.return_value = [
        {"orderListId": 888, "symbol": "ETHUSDT"},
        {"orderListId": 999, "symbol": "BTCUSDT"},
    ]
    mock_client.v3_delete_order_list.return_value = {"orderListId": 999, "listOrderStatus": "ALL_DONE"}

    with patch("src.services.trading_service.API") as mock_api:
        mock_api.F_Get_Binance.return_value = mock_client

        auto_res = TRADE.cancel_oco_order("BTC")
        assert auto_res["success"] is True
        assert auto_res["symbol"] == "BTCUSDT"
        assert auto_res["order_list_id"] == "999"
        mock_client.v3_delete_order_list.assert_called_once_with(symbol="BTCUSDT", orderListId=999)

        mock_client.v3_delete_order_list.reset_mock()
        explicit_res = TRADE.cancel_oco_order("ETH", order_list_id=888)
        assert explicit_res["success"] is True
        assert explicit_res["order_list_id"] == "888"
        mock_client.v3_delete_order_list.assert_called_once_with(symbol="ETHUSDT", orderListId=888)
