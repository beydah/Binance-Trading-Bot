"""Unit tests for the real-time WebSocket stream manager and price cache integration."""

from __future__ import annotations

import sys
import time
import types
from unittest.mock import MagicMock, patch

from src.services import binance_service as BINANCE_SVC
from src.services import websocket_service as WS


class FakeTWM:
    """In-memory fake ThreadedWebsocketManager for offline unit testing."""

    def __init__(self, api_key: str = "", api_secret: str = "", testnet: bool = False) -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.started = False
        self.stopped = False
        self.kline_calls: list[dict] = []
        self.user_calls: list[dict] = []

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def start_kline_socket(self, callback, symbol: str, interval: str = "1m") -> str:
        self.kline_calls.append({"callback": callback, "symbol": symbol, "interval": interval})
        return f"{symbol.lower()}@kline_{interval}"

    def start_user_socket(self, callback) -> str:
        self.user_calls.append({"callback": callback})
        return "user_data_stream"


def test_keyless_public_kline_mode_skips_user_socket():
    created_twms: list[FakeTWM] = []

    def factory(**kwargs):
        twm = FakeTWM(**kwargs)
        created_twms.append(twm)
        return twm

    manager = WS.RealtimeStreamManager(
        api_key="",
        api_secret="",
        testnet=False,
        twm_factory=factory,
    )

    status = manager.start(symbols=["BTC"], interval="1m", include_user_stream=True)

    assert len(created_twms) == 1
    twm = created_twms[0]
    assert twm.started is True
    assert len(twm.kline_calls) == 1
    assert twm.kline_calls[0]["symbol"] == "BTCUSDT"
    assert twm.kline_calls[0]["interval"] == "1m"
    assert twm.user_calls == []

    assert status["running"] is True
    assert status["mode"] == "public"
    assert status["subscribed_streams"] == ["btcusdt@kline_1m"]

    stopped_status = manager.stop()
    assert twm.stopped is True
    assert stopped_status["running"] is False
    assert stopped_status["mode"] == "stopped"


def test_authenticated_mode_starts_user_socket():
    created_twms: list[FakeTWM] = []

    def factory(**kwargs):
        twm = FakeTWM(**kwargs)
        created_twms.append(twm)
        return twm

    manager = WS.RealtimeStreamManager(
        api_key="test-key",
        api_secret="test-secret",
        testnet=True,
        twm_factory=factory,
    )

    status = manager.start(symbols=["eth"], interval="5m", include_user_stream=True)

    twm = created_twms[0]
    assert twm.testnet is True
    assert len(twm.kline_calls) == 1
    assert twm.kline_calls[0]["symbol"] == "ETHUSDT"
    assert len(twm.user_calls) == 1
    assert status["mode"] == "authenticated"
    assert status["subscribed_streams"] == ["ethusdt@kline_5m", "user_data_stream"]
    manager.stop()


def test_handle_kline_message_updates_price_cache_and_status():
    manager = WS.RealtimeStreamManager(api_key="", api_secret="")
    kline_msg = {
        "e": "kline",
        "E": 1700000000123,
        "s": "BTCUSDT",
        "k": {
            "t": 1700000000000,
            "T": 1700000059999,
            "s": "BTCUSDT",
            "i": "1m",
            "o": "64000.00",
            "c": "64250.75",
            "h": "64300.00",
            "l": "63950.00",
            "v": "12.5",
            "x": False,
        },
    }

    manager.handle_kline_message(kline_msg)

    assert manager.get_cached_price("BTC") == 64250.75
    assert manager.get_cached_price("BTCUSDT") == 64250.75
    assert ("BTCUSDT", "1m") in manager.latest_klines

    status = manager.get_status()
    assert status["cached_symbols"] == ["BTCUSDT"]
    assert status["messages_received"] == 1
    assert status["last_kline_ts"] is not None

    # Expired cache should return None
    manager.latest_price_ts["BTCUSDT"] = time.time() - 30.0
    assert manager.get_cached_price("BTC", max_age_seconds=15.0) is None


def test_handle_user_message_execution_report_and_account_position(monkeypatch):
    manager = WS.RealtimeStreamManager(api_key="k", api_secret="s")
    mock_record = MagicMock()
    import src.data.ledger as real_ledger

    monkeypatch.setattr(real_ledger, "record_order_execution", mock_record)

    # Non-FILLED executionReport should not trigger ledger recording
    manager.handle_user_message(
        {
            "e": "executionReport",
            "s": "BTCUSDT",
            "S": "BUY",
            "X": "NEW",
            "i": 1001,
            "q": "0.01",
            "p": "64000.0",
        }
    )
    mock_record.assert_not_called()

    # FILLED executionReport should record via src.data.ledger.record_order_execution
    manager.handle_user_message(
        {
            "e": "executionReport",
            "s": "BTCUSDT",
            "S": "BUY",
            "X": "FILLED",
            "i": 1002,
            "q": "0.01",
            "z": "0.01",
            "L": "64100.0",
            "n": "0.00001",
            "N": "BTC",
        }
    )
    mock_record.assert_called_once()
    _, call_kwargs = mock_record.call_args
    assert call_kwargs["symbol"] == "BTCUSDT"
    assert call_kwargs["side"] == "BUY"
    assert call_kwargs["quantity"] == 0.01
    assert call_kwargs["price"] == 64100.0
    assert call_kwargs["order_id"] == "1002"
    assert call_kwargs["status"] == "FILLED"

    # outboundAccountPosition should update live_balances
    manager.handle_user_message(
        {
            "e": "outboundAccountPosition",
            "E": 1700000001000,
            "B": [
                {"a": "BTC", "f": "0.25", "l": "0.05"},
                {"a": "USDT", "f": "1200.5", "l": "0.0"},
            ],
        }
    )
    assert manager.live_balances["BTC"] == {"free": 0.25, "locked": 0.05, "total": 0.3}
    assert manager.live_balances["USDT"] == {"free": 1200.5, "locked": 0.0, "total": 1200.5}

    status = manager.get_status()
    assert status["messages_received"] == 3
    assert status["last_user_ts"] is not None


def test_check_watchdog_triggers_reconnect_when_stale():
    created_twms: list[FakeTWM] = []

    def factory(**kwargs):
        twm = FakeTWM(**kwargs)
        created_twms.append(twm)
        return twm

    manager = WS.RealtimeStreamManager(
        api_key="",
        api_secret="",
        stale_timeout=30.0,
        twm_factory=factory,
    )
    manager.start(symbols=["BTC"], interval="1m", include_user_stream=False)
    first_twm = created_twms[0]
    base_ts = manager.last_activity_ts
    assert base_ts is not None

    # Not stale yet
    assert manager.check_watchdog(now=base_ts + 10.0) is False
    assert manager.reconnect_count == 0
    assert len(created_twms) == 1

    # Stale past timeout -> stops old TWM, starts new TWM, increments reconnect_count
    assert manager.check_watchdog(now=base_ts + 45.0) is True
    assert first_twm.stopped is True
    assert len(created_twms) == 2
    assert created_twms[1].started is True
    assert manager.reconnect_count == 1
    assert manager.get_status()["reconnect_count"] == 1
    manager.stop()


def test_get_ticker_price_prefers_fresh_websocket_cache_and_falls_back_to_rest():
    try:
        WS.STREAM_MANAGER.latest_prices.clear()
        WS.STREAM_MANAGER.latest_price_ts.clear()

        # Populate fresh cached price; REST client isn't even needed
        WS.STREAM_MANAGER.handle_kline_message(
            {"e": "kline", "s": "BTCUSDT", "k": {"i": "1m", "c": "65500.25"}}
        )
        with patch.object(BINANCE_SVC, "F_Get_Binance", return_value=None):
            assert BINANCE_SVC.get_ticker_price("BTC") == 65500.25

        # Expire cache -> falls back to REST client
        WS.STREAM_MANAGER.latest_price_ts["BTCUSDT"] = time.time() - 120.0
        mock_client = MagicMock()
        mock_client.get_symbol_ticker.return_value = {"price": "65400.00"}
        with patch.object(BINANCE_SVC, "F_Get_Binance", return_value=mock_client):
            assert BINANCE_SVC.get_ticker_price("BTC", max_retries=1, retry_delay=0.0) == 65400.00
        mock_client.get_symbol_ticker.assert_called_once_with(symbol="BTCUSDT")
    finally:
        WS.STREAM_MANAGER.latest_prices.clear()
        WS.STREAM_MANAGER.latest_price_ts.clear()
        WS.STREAM_MANAGER.latest_klines.clear()
        WS.STREAM_MANAGER.messages_received = 0
        WS.STREAM_MANAGER.last_kline_ts = None
        WS.STREAM_MANAGER.last_activity_ts = None
