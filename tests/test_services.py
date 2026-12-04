from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.bot import handlers as BOT_HANDLERS
from src.bot import messenger as MSG
from src.services import binance_service as BINANCE_SVC
from src.services import market_data_service as M_DATA
from src.services import trading_service as TRADE
from src.trading import strategy as STRATEGY


# region Market Data Service Tests
@patch("src.services.market_data_service.API")
@patch("src.services.market_data_service.STORE")
def test_get_candle_data(mock_store, mock_api):
    mock_api.F_Get_Candle.return_value = []
    mock_store.load_candles.return_value = pd.DataFrame({"Close Price": [100.0]})

    df = M_DATA.get_candle_data("BTC")

    mock_api.F_Get_Candle.assert_called_once()
    mock_store.save_candles.assert_called_once()
    assert not df.empty
    assert df.iloc[0]["Close Price"] == 100.0


@patch("src.services.market_data_service.API")
@patch("src.services.market_data_service.STORE")
def test_update_wallet(mock_store, mock_api):
    mock_api.F_Get_Balances.return_value = [
        {"asset": "BTC", "free": "1.0"},
        {"asset": "USDT", "free": "100.0"},
    ]
    mock_api.F_Get_Open_Orders.return_value = []

    mock_store.load_wallet.return_value = pd.DataFrame(
        [{"Coin": "BTC", "Balance": 1.0, "USDT Balance": 50000.0}]
    )
    mock_store.load_candles.return_value = pd.DataFrame({"Close Price": [50000.0]})

    result = M_DATA.update_wallet()

    mock_store.save_wallet.assert_called_once()
    assert not result.empty


@patch("src.services.market_data_service.get_candle_data")
def test_analyze_coin(mock_get_candles):
    closes = [100.0 + float(i) * 0.5 for i in range(250)]
    mock_get_candles.return_value = pd.DataFrame(
        {
            "High Price": [c + 1.0 for c in closes],
            "Low Price": [c - 1.0 for c in closes],
            "Close Price": closes,
        }
    )

    result = M_DATA.analyze_coin("BTC", interval="1h", limit=250)

    mock_get_candles.assert_called_once_with("BTC", p_period="1h", p_limit=250)
    assert result["symbol"] == "BTCUSDT"
    assert result["coin"] == "BTC"
    assert result["interval"] == "1h"
    assert result["candles_count"] == 250
    assert result["price"] == closes[-1]
    assert result["change_pct"] > 0
    assert result["signal"] in {"BUY", "SELL", "HOLD"}
    assert "rsi" in result["indicators"]


@patch("src.services.market_data_service.API")
@patch("src.services.market_data_service.STORE")
def test_calculate_coinlist_changes(mock_store, mock_api):
    mock_store.load_coinlist.return_value = ["BTC"]
    # 366 daily candles rising from 100 to 465
    klines = [[0, 0, 0, 0, str(100 + i)] for i in range(366)]
    mock_api.F_Get_Candle.return_value = klines
    mock_store.load_coinlist_changes.return_value = pd.DataFrame(
        [{"Coin": "BTC", "AVG Percent": 100.0}]
    )

    df = M_DATA.calculate_coinlist_changes()

    mock_store.save_coinlist_changes.assert_called_once()
    saved_rows = mock_store.save_coinlist_changes.call_args[0][0]
    assert saved_rows[0][0] == "BTC"
    assert len(saved_rows[0]) == 7
    assert saved_rows[0][1] > 0
    assert not df.empty
# endregion


# region Trading Service Tests
@patch("src.services.trading_service.API")
@patch("src.services.trading_service.CALC")
def test_execute_market_buy(mock_calc, mock_api):
    mock_api.F_Get_Symbol_Info.return_value = "0.00001000"
    mock_calc.F_Virtual_Quantity.return_value = "0.123"

    result = TRADE.execute_market_buy("BTC", 0.5)

    assert result is True
    mock_api.F_Get_Binance.return_value.order_market.assert_called_with(
        symbol="BTCUSDT", side="BUY", quantity="0.123"
    )


@patch("src.services.trading_service.API")
def test_execute_market_buy_failure(mock_api):
    mock_api.F_Get_Symbol_Info.return_value = "0.00001000"
    mock_api.F_Get_Binance.return_value.order_market.side_effect = Exception("API Error")

    with patch("src.services.trading_service.CALC.F_Virtual_Quantity", return_value="0.1"):
        result = TRADE.execute_market_buy("BTC", 0.1)
        assert result is False


@patch("src.services.trading_service.API")
@patch("src.services.trading_service.DATA")
def test_place_stop_loss_uses_symbol_price_tick(mock_data, mock_api):
    mock_data.update_wallet.return_value = pd.DataFrame(
        [{"Coin": "SHIB", "Balance": 1000.0, "USDT Balance": 0.01}]
    )
    mock_data.get_candle_data.return_value = pd.DataFrame({"Close Price": [0.00001423]})
    mock_api.F_Get_Symbol_Info.side_effect = lambda coin, field, filter_type="LOT_SIZE": {
        "minQty": "1.00",
        "maxQty": "46116860414.00",
        "tickSize": "0.00000001",
    }[field]
    mock_api.F_Get_Binance.return_value = MagicMock()

    with patch("src.services.trading_service.CALC.F_Virtual_Quantity", return_value="1000"):
        result = TRADE.place_stop_loss("SHIB")

    assert result is True
    mock_api.F_Get_Symbol_Info.assert_any_call("SHIB", "tickSize", "PRICE_FILTER")
    mock_api.F_Get_Binance.return_value.create_order.assert_called_once_with(
        symbol="SHIBUSDT",
        type="STOP_LOSS_LIMIT",
        side="SELL",
        price="0.00001394",
        stopPrice="0.00001394",
        quantity="1000",
        timeInForce="GTC",
    )


@patch("src.services.trading_service.API")
@patch("src.services.trading_service.DATA")
def test_place_stop_loss_surfaces_order_failure(mock_data, mock_api):
    mock_data.update_wallet.return_value = pd.DataFrame(
        [{"Coin": "SHIB", "Balance": 1000.0, "USDT Balance": 0.01}]
    )
    mock_data.get_candle_data.return_value = pd.DataFrame({"Close Price": [0.00001423]})
    mock_api.F_Get_Symbol_Info.side_effect = lambda coin, field, filter_type="LOT_SIZE": {
        "minQty": "1.00",
        "maxQty": "46116860414.00",
        "tickSize": "0.00000001",
    }[field]
    mock_api.F_Get_Binance.return_value.create_order.side_effect = Exception("exchange rejected order")

    with patch("src.services.trading_service.CALC.F_Virtual_Quantity", return_value="1000"):
        result = TRADE.place_stop_loss("SHIB")

    assert result is False


@patch("src.services.trading_service.STORE")
@patch("src.services.trading_service.API")
def test_place_market_order_step_size_min_notional_and_trade_log(mock_api, mock_store):
    mock_api.get_symbol_filters.return_value = {
        "symbol": "ETHUSDT",
        "min_qty": "0.001",
        "max_qty": "1000.0",
        "step_size": "0.01",
        "tick_size": "0.01",
        "min_notional": "10.0",
    }
    mock_api.get_ticker_price.return_value = 2000.0
    mock_client = MagicMock()
    mock_client.order_market.return_value = {"orderId": 98765, "status": "FILLED"}
    mock_api.F_Get_Binance.return_value = mock_client

    # 100 USDT / 2000 = 0.05 ETH (stepSize 0.01 -> "0.05", notional 100 >= 10)
    res = TRADE.place_market_order("ETH", "BUY", usdt_amount=100.0)

    assert res["success"] is True
    assert res["symbol"] == "ETHUSDT"
    assert res["quantity"] == "0.05"
    assert res["order_id"] == "98765"
    mock_client.order_market.assert_called_once_with(symbol="ETHUSDT", side="BUY", quantity="0.05")
    mock_store.save_trade.assert_called_once()

    # Reject order below minNotional
    mock_client.order_market.reset_mock()
    rejected = TRADE.place_market_order("ETH", "BUY", quantity=0.004)
    assert rejected["success"] is False
    mock_client.order_market.assert_not_called()
# endregion


# region Backtest & Strategy Tests
def test_run_backtest_synthetic_candles():
    dates = pd.date_range("2025-01-01", periods=400, freq="4h")
    # Oscillating uptrend so Golden Five triggers buy and sell transitions
    t = np.linspace(0, 8 * np.pi, 400)
    closes = 100.0 + np.sin(t) * 20.0 + np.linspace(0, 40.0, 400)
    df = pd.DataFrame({"Open Time": dates, "Close Price": closes})

    result = STRATEGY.run_backtest(
        coin="BTC",
        period="4h",
        initial_capital=1000.0,
        monthly_addition=100.0,
        candles_df=df,
    )

    expected_keys = {
        "symbol",
        "period",
        "initial_capital",
        "monthly_addition",
        "total_invested",
        "final_equity",
        "roi_pct",
        "total_trades",
        "buy_trades",
        "sell_trades",
        "win_rate_pct",
        "max_drawdown_pct",
        "sharpe_ratio",
    }
    assert expected_keys.issubset(result.keys())
    assert result["symbol"] == "BTCUSDT"
    assert result["period"] == "4h"
    assert result["total_invested"] > result["initial_capital"]
    assert result["total_trades"] == result["buy_trades"] + result["sell_trades"]
    assert result["final_equity"] > 0
# endregion


# region Binance Service & Bot Helpers Tests
def test_binance_service_bounded_retry():
    mock_client = MagicMock()
    mock_client.get_symbol_ticker.side_effect = [
        Exception("temporary 1"),
        Exception("temporary 2"),
        {"price": "42000.5"},
    ]
    with patch.object(BINANCE_SVC, "F_Get_Binance", return_value=mock_client):
        price = BINANCE_SVC.get_ticker_price("BTC", max_retries=3, retry_delay=0.0)
    assert price == 42000.5
    assert mock_client.get_symbol_ticker.call_count == 3


def test_messenger_post_and_nonblocking_error():
    with patch("src.bot.messenger.TELEGRAM_TOKEN", "tok"), patch(
        "src.bot.messenger.TELEGRAM_USER_ID", "123"
    ), patch("src.bot.messenger.requests.post") as mock_post:
        mock_post.return_value = MagicMock()
        MSG.send_error("boom")
        mock_post.assert_called_once()
        _, kwargs = mock_post.call_args
        assert kwargs["timeout"] == 10
        assert kwargs["json"]["chat_id"] == "123"
        assert "boom" in kwargs["json"]["text"]


def test_bot_background_state_helpers():
    BOT_HANDLERS.STATE.is_trading = False
    assert BOT_HANDLERS.stop_trading_background() is False
