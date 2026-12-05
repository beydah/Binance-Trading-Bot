"""Tests for the FastAPI control plane, health probes, auth, and MCP mounting."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.app import create_app

pytestmark = pytest.mark.static


@pytest.fixture
def fake_settings(tmp_path):
    """Return isolated Settings-like namespace backed by a temporary data directory."""
    return SimpleNamespace(
        binance_key="test-binance-key",
        binance_secret="test-binance-secret",
        binance_testnet=True,
        gemini_api_key="test-gemini-key",
        gemini_model="gemini-3.8-flash",
        api_secret_key="",
        data_dir=str(tmp_path),
    )


@pytest.fixture
def client(fake_settings):
    """Create a fresh FastAPI TestClient with mocked settings and MCP disabled by default."""
    with (
        patch("src.api.app.get_settings", return_value=fake_settings),
        patch("src.api.routes.get_settings", return_value=fake_settings),
    ):
        app = create_app()
        with TestClient(app) as test_client:
            yield test_client


def test_health_live(client):
    resp = client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "alive"}


def test_health_ready_ok(client, fake_settings):
    resp = client.get("/health/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["data_dir"] == fake_settings.data_dir
    assert isinstance(data["mcp_mounted"], bool)


def test_health_ready_returns_503_when_data_dir_not_writable(client, fake_settings):
    with patch("src.api.app.tempfile.TemporaryFile", side_effect=PermissionError("read-only")):
        resp = client.get("/health/ready")
    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "not_ready"
    assert "read-only" in data["detail"]


def test_openapi_schema_available(client):
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert schema["info"]["title"] == "Binance Trading Bot Control Plane"
    assert "/api/v1/status" in schema["paths"]
    assert "/api/v1/ai/signal" in schema["paths"]
    assert "/api/v1/orders/market" in schema["paths"]
    assert "/api/v1/orders/oco" in schema["paths"]
    assert "/api/v1/orders/oco/{symbol}" in schema["paths"]
    assert "/api/v1/ledger/pnl" in schema["paths"]
    assert "/api/v1/ledger/orders" in schema["paths"]
    assert "/api/v1/risk/status" in schema["paths"]
    assert "/api/v1/risk/reset" in schema["paths"]
    assert "/api/v1/streams/status" in schema["paths"]
    assert "/api/v1/streams/start" in schema["paths"]
    assert "/api/v1/streams/stop" in schema["paths"]
    assert "/api/v1/backtest/optimize" in schema["paths"]
    assert "/api/v1/exchanges" in schema["paths"]
    assert "/api/v1/exchanges/{exchange_id}/ticker/{symbol}" in schema["paths"]


def test_api_key_auth_enforcement(client, fake_settings):
    fake_settings.api_secret_key = "super-secret-token"

    with patch("src.api.routes.storage.load_coinlist", return_value=["BTC", "ETH"]):
        missing_resp = client.get("/api/v1/coinlist")
        assert missing_resp.status_code == 401

        wrong_resp = client.get("/api/v1/coinlist", headers={"X-API-Key": "wrong-key"})
        assert wrong_resp.status_code == 401

        valid_resp = client.get("/api/v1/coinlist", headers={"X-API-Key": "super-secret-token"})
        assert valid_resp.status_code == 200
        assert valid_resp.json() == {"coins": ["BTC", "ETH"], "count": 2}


def test_api_key_open_when_secret_empty(client, fake_settings):
    fake_settings.api_secret_key = ""
    with patch("src.api.routes.storage.load_coinlist", return_value=["SOL"]):
        resp = client.get("/api/v1/coinlist")
    assert resp.status_code == 200
    assert resp.json()["coins"] == ["SOL"]


def test_get_status(client, fake_settings):
    with patch("src.api.routes.handlers.STATE", SimpleNamespace(is_trading=True)):
        resp = client.get("/api/v1/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["is_trading"] is True
    assert data["binance_configured"] is True
    assert data["testnet"] is True
    assert data["gemini_configured"] is True
    assert isinstance(data["mcp_mounted"], bool)


def test_bot_start_and_stop(client, fake_settings):
    fake_settings.api_secret_key = "bot-key"
    headers = {"X-API-Key": "bot-key"}

    assert client.post("/api/v1/bot/start").status_code == 401

    with (
        patch("src.api.routes.handlers.start_trading_background", return_value=True) as mock_start,
        patch("src.api.routes.handlers.STATE", SimpleNamespace(is_trading=True)),
    ):
        start_resp = client.post("/api/v1/bot/start", headers=headers)
    assert start_resp.status_code == 200
    assert start_resp.json() == {"status": "started", "changed": True, "is_trading": True}
    mock_start.assert_called_once()

    with (
        patch("src.api.routes.handlers.stop_trading_background", return_value=True) as mock_stop,
        patch("src.api.routes.handlers.STATE", SimpleNamespace(is_trading=False)),
    ):
        stop_resp = client.post("/api/v1/bot/stop", headers=headers)
    assert stop_resp.status_code == 200
    assert stop_resp.json() == {"status": "stopped", "changed": True, "is_trading": False}
    mock_stop.assert_called_once()


def test_market_analysis(client):
    sample_analysis = {
        "symbol": "BTCUSDT",
        "coin": "BTC",
        "interval": "1h",
        "candles_count": 250,
        "price": 65000.0,
        "change_pct": 2.5,
        "signal": "BUY",
        "signal_score": 4,
        "golden_five": [4, 1],
        "indicators": {"rsi": 32.1},
    }
    with patch("src.api.routes.market_data_service.analyze_coin", return_value=sample_analysis) as mock_analyze:
        resp = client.get("/api/v1/market/BTC/analysis?interval=4h")
    assert resp.status_code == 200
    mock_analyze.assert_called_once_with("BTC", interval="4h")
    data = resp.json()
    assert data["symbol"] == "BTCUSDT"
    assert data["signal"] == "BUY"
    assert data["price"] == 65000.0


def test_backtest_endpoint(client):
    sample_backtest = {
        "symbol": "BTCUSDT",
        "period": "4h",
        "initial_capital": 1000.0,
        "monthly_addition": 100.0,
        "total_invested": 1400.0,
        "final_equity": 1850.5,
        "roi_pct": 32.18,
        "total_trades": 6,
        "buy_trades": 3,
        "sell_trades": 3,
        "win_rate_pct": 66.67,
        "max_drawdown_pct": 8.2,
        "sharpe_ratio": 1.45,
    }
    with patch("src.api.routes.strategy.run_backtest", return_value=sample_backtest) as mock_bt:
        resp = client.post(
            "/api/v1/backtest",
            json={
                "symbol": "BTC",
                "period": "4h",
                "initial_capital": 1000.0,
                "monthly_addition": 100.0,
            },
        )
    assert resp.status_code == 200
    mock_bt.assert_called_once_with(
        coin="BTC",
        period="4h",
        initial_capital=1000.0,
        monthly_addition=100.0,
    )
    assert resp.json()["roi_pct"] == 32.18


def test_ai_signal_endpoint(client, fake_settings):
    fake_settings.api_secret_key = "ai-secret"
    payload = {"symbol": "BTC", "interval": "1h", "execute": False}

    unauth = client.post("/api/v1/ai/signal", json=payload)
    assert unauth.status_code == 401

    mock_gemini = MagicMock()
    mock_gemini.evaluate_coin_signal.return_value = {
        "analysis": {"symbol": "BTCUSDT", "signal": "HOLD"},
        "ai_signal": {
            "symbol": "BTCUSDT",
            "interval": "1h",
            "action": "HOLD",
            "confidence": 0.61,
            "risk_level": "MEDIUM",
            "suggested_position_pct": 0.0,
            "stop_loss_price": None,
            "take_profit_price": None,
            "rationale": "Mixed momentum",
            "key_factors": ["RSI neutral"],
            "risk_warnings": ["Range-bound action"],
        },
        "execution": {"executed": False, "reason": "Dry-run mode (execute=False)"},
    }
    with patch("src.api.routes.gemini_service", mock_gemini):
        resp = client.post(
            "/api/v1/ai/signal",
            json=payload,
            headers={"X-API-Key": "ai-secret"},
        )
    assert resp.status_code == 200
    mock_gemini.evaluate_coin_signal.assert_called_once_with(
        symbol="BTC",
        interval="1h",
        execute=False,
        usdt_amount=None,
    )
    assert resp.json()["ai_signal"]["action"] == "HOLD"


def test_wallet_and_coinlist_endpoints(client, fake_settings):
    fake_settings.api_secret_key = "wallet-secret"
    headers = {"X-API-Key": "wallet-secret"}

    wallet_df = pd.DataFrame(
        [
            {"Coin": "BTC", "Balance": 0.5, "USDT Balance": 30000.0},
            {"Coin": "USDT", "Balance": 500.0, "USDT Balance": 500.0},
        ]
    )
    assert client.get("/api/v1/wallet").status_code == 401
    with patch("src.api.routes.market_data_service.update_wallet", return_value=wallet_df):
        wallet_resp = client.get("/api/v1/wallet", headers=headers)
    assert wallet_resp.status_code == 200
    wallet_data = wallet_resp.json()
    assert wallet_data["count"] == 2
    assert wallet_data["total_usdt"] == 30500.0

    with patch("src.api.routes.storage.save_coinlist") as mock_save:
        put_resp = client.put(
            "/api/v1/coinlist",
            json={"coins": ["btc", " eth ", ""]},
            headers=headers,
        )
    assert put_resp.status_code == 200
    mock_save.assert_called_once_with(["BTC", "ETH"])
    assert put_resp.json() == {"coins": ["BTC", "ETH"], "count": 2}


def test_orders_market_and_stop_loss(client, fake_settings):
    fake_settings.api_secret_key = "trade-secret"
    headers = {"X-API-Key": "trade-secret"}

    order_payload = {"symbol": "ETH", "side": "buy", "usdt_amount": 100.0}
    assert client.post("/api/v1/orders/market", json=order_payload).status_code == 401

    with patch(
        "src.api.routes.trading_service.place_market_order",
        return_value={
            "success": True,
            "symbol": "ETHUSDT",
            "side": "BUY",
            "quantity": "0.05",
            "price": 2000.0,
            "usdt_amount": 100.0,
            "order_id": "101",
            "status": "FILLED",
        },
    ) as mock_order:
        ok_resp = client.post("/api/v1/orders/market", json=order_payload, headers=headers)
    assert ok_resp.status_code == 200
    mock_order.assert_called_once_with(
        coin="ETH",
        side="BUY",
        quantity=None,
        usdt_amount=100.0,
    )
    assert ok_resp.json()["order_id"] == "101"

    with patch(
        "src.api.routes.trading_service.place_market_order",
        return_value={"success": False, "symbol": "ETHUSDT", "side": "BUY", "error": "Insufficient balance"},
    ):
        err_resp = client.post("/api/v1/orders/market", json=order_payload, headers=headers)
    assert err_resp.status_code == 400
    assert "Insufficient balance" in err_resp.json()["detail"]

    with patch("src.api.routes.trading_service.place_stop_loss", return_value=True) as mock_sl:
        sl_post = client.post("/api/v1/orders/stop-loss", json={"symbol": "BTCUSDT"}, headers=headers)
    assert sl_post.status_code == 200
    mock_sl.assert_called_once_with("BTC")
    assert sl_post.json() == {"symbol": "BTCUSDT", "action": "placed", "success": True}

    with patch("src.api.routes.trading_service.remove_stop_loss", return_value=True) as mock_rm:
        sl_del = client.delete("/api/v1/orders/stop-loss/BTCUSDT", headers=headers)
    assert sl_del.status_code == 200
    mock_rm.assert_called_once_with("BTC")
    assert sl_del.json() == {"symbol": "BTCUSDT", "action": "removed", "success": True}


def test_mcp_mount_graceful_handling(fake_settings):
    subapp = FastAPI()

    @subapp.get("/ping")
    def ping():
        return {"mcp": "ok"}

    mock_mcp = MagicMock()
    mock_mcp.streamable_http_app.return_value = subapp
    mock_module = SimpleNamespace(mcp=mock_mcp)

    with (
        patch("src.api.app.get_settings", return_value=fake_settings),
        patch("src.api.routes.get_settings", return_value=fake_settings),
        patch("src.api.app.importlib.import_module", return_value=mock_module),
    ):
        app = create_app()
        assert app.state.mcp_mounted is True
        with TestClient(app) as test_client:
            resp = test_client.get("/mcp/ping")
            assert resp.status_code == 200
            assert resp.json() == {"mcp": "ok"}

    with (
        patch("src.api.app.get_settings", return_value=fake_settings),
        patch("src.api.routes.get_settings", return_value=fake_settings),
        patch("src.api.app.importlib.import_module", side_effect=ImportError("no mcp")),
    ):
        app_no_mcp = create_app()
        assert app_no_mcp.state.mcp_mounted is False


def test_oco_orders_endpoints(client, fake_settings):
    fake_settings.api_secret_key = "oco-secret"
    headers = {"X-API-Key": "oco-secret"}

    oco_payload = {
        "symbol": "BTC",
        "quantity": 0.01,
        "take_profit_price": 66000.0,
        "stop_price": 62000.0,
        "trailing_delta_bips": 200,
    }
    assert client.post("/api/v1/orders/oco", json=oco_payload).status_code == 401
    assert client.delete("/api/v1/orders/oco/BTCUSDT").status_code == 401

    with patch(
        "src.api.routes.trading_service.place_oco_order",
        return_value={
            "success": True,
            "symbol": "BTCUSDT",
            "order_type": "OCO",
            "status": "NEW",
            "quantity": "0.01",
            "take_profit_price": "66000",
            "stop_price": "62000",
            "trailing_delta_bips": 200,
            "order_list_id": "321",
        },
    ) as mock_place_oco:
        post_resp = client.post("/api/v1/orders/oco", json=oco_payload, headers=headers)
    assert post_resp.status_code == 200
    mock_place_oco.assert_called_once_with(
        coin="BTC",
        quantity=0.01,
        usdt_amount=None,
        take_profit_price=66000.0,
        take_profit_pct=None,
        stop_price=62000.0,
        stop_limit_price=None,
        trailing_delta_bips=200,
    )
    assert post_resp.json()["order_list_id"] == "321"

    with patch(
        "src.api.routes.trading_service.cancel_oco_order",
        return_value={"success": True, "symbol": "BTCUSDT", "order_list_id": "321"},
    ) as mock_cancel_oco:
        del_resp = client.delete("/api/v1/orders/oco/BTCUSDT?order_list_id=321", headers=headers)
    assert del_resp.status_code == 200
    mock_cancel_oco.assert_called_once_with(coin="BTCUSDT", order_list_id=321)
    assert del_resp.json()["success"] is True


def test_ledger_endpoints(client, fake_settings):
    fake_settings.api_secret_key = "ledger-secret"
    headers = {"X-API-Key": "ledger-secret"}

    assert client.get("/api/v1/ledger/pnl").status_code == 401
    assert client.get("/api/v1/ledger/orders").status_code == 401

    sample_summary = {
        "days": 14,
        "trades_count": 2,
        "winning_trades": 2,
        "losing_trades": 0,
        "win_rate_pct": 100.0,
        "gross_pnl_usdt": 150.0,
        "total_fees_usdt": 1.5,
        "net_pnl_usdt": 148.5,
        "open_positions_count": 1,
        "by_symbol": {"BTCUSDT": {"trades_count": 2, "net_pnl_usdt": 148.5}},
    }
    sample_positions = [{"symbol": "BTCUSDT", "quantity": 0.1, "avg_entry_price": 60000.0}]
    sample_orders = [{"id": 1, "symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET"}]

    with (
        patch("src.api.routes.ledger.get_pnl_summary", return_value=sample_summary) as mock_pnl,
        patch("src.api.routes.ledger.get_positions", return_value=sample_positions) as mock_pos,
    ):
        pnl_resp = client.get("/api/v1/ledger/pnl?days=14", headers=headers)
    assert pnl_resp.status_code == 200
    mock_pnl.assert_called_once_with(days=14)
    mock_pos.assert_called_once_with(only_open=True)
    assert pnl_resp.json()["net_pnl_usdt"] == 148.5
    assert len(pnl_resp.json()["open_positions"]) == 1

    with patch("src.api.routes.ledger.get_recent_orders", return_value=sample_orders) as mock_orders:
        ord_resp = client.get("/api/v1/ledger/orders?limit=10&symbol=BTCUSDT", headers=headers)
    assert ord_resp.status_code == 200
    mock_orders.assert_called_once_with(limit=10, symbol="BTCUSDT")
    assert ord_resp.json()["count"] == 1


def test_risk_and_streams_endpoints(client, fake_settings):
    fake_settings.api_secret_key = "ctrl-secret"
    headers = {"X-API-Key": "ctrl-secret"}

    assert client.get("/api/v1/risk/status").status_code == 401
    assert client.post("/api/v1/risk/reset").status_code == 401
    assert client.get("/api/v1/streams/status").status_code == 401
    assert client.post("/api/v1/streams/start").status_code == 401
    assert client.post("/api/v1/streams/stop").status_code == 401

    with patch(
        "src.api.routes.RISK_MANAGER.get_risk_status",
        return_value={"state": "ACTIVE", "circuit_breaker_tripped": False},
    ):
        risk_get = client.get("/api/v1/risk/status", headers=headers)
    assert risk_get.status_code == 200
    assert risk_get.json()["state"] == "ACTIVE"

    with patch(
        "src.api.routes.RISK_MANAGER.reset_circuit_breaker",
        return_value={"state": "ACTIVE", "circuit_breaker_tripped": False, "current_equity_usdt": 5000.0},
    ) as mock_reset:
        risk_post = client.post(
            "/api/v1/risk/reset",
            json={"current_equity_usdt": 5000.0},
            headers=headers,
        )
    assert risk_post.status_code == 200
    mock_reset.assert_called_once_with(current_equity_usdt=5000.0)
    assert risk_post.json()["state"] == "ACTIVE"

    with patch(
        "src.api.routes.websocket_service.get_stream_status",
        return_value={"running": False, "mode": "stopped"},
    ):
        ws_get = client.get("/api/v1/streams/status", headers=headers)
    assert ws_get.status_code == 200
    assert ws_get.json()["mode"] == "stopped"

    with patch(
        "src.api.routes.websocket_service.start_streams",
        return_value={"running": True, "mode": "public", "subscribed_streams": ["btcusdt@kline_5m"]},
    ) as mock_ws_start:
        ws_start = client.post(
            "/api/v1/streams/start",
            json={"symbols": ["BTC"], "interval": "5m", "include_user_stream": False},
            headers=headers,
        )
    assert ws_start.status_code == 200
    mock_ws_start.assert_called_once_with(
        symbols=["BTC"],
        interval="5m",
        include_user_stream=False,
    )
    assert ws_start.json()["running"] is True

    with patch(
        "src.api.routes.websocket_service.stop_streams",
        return_value={"running": False, "mode": "stopped"},
    ) as mock_ws_stop:
        ws_stop = client.post("/api/v1/streams/stop", headers=headers)
    assert ws_stop.status_code == 200
    mock_ws_stop.assert_called_once_with()
    assert ws_stop.json()["running"] is False


def test_cors_middleware_allows_local_nextjs_origins(client):
    for origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
        preflight = client.options(
            "/api/v1/status",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-API-Key, Content-Type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == origin

        get_resp = client.get("/api/v1/status", headers={"Origin": origin})
        assert get_resp.status_code == 200
        assert get_resp.headers.get("access-control-allow-origin") == origin

    disallowed = client.get("/api/v1/status", headers={"Origin": "https://untrusted.example.com"})
    assert disallowed.status_code == 200
    assert "access-control-allow-origin" not in disallowed.headers


def test_backtest_optimize_endpoint(client):
    sample_optimization = {
        "symbol": "BTCUSDT",
        "period": "4h",
        "in_sample_bars": 160,
        "out_of_sample_bars": 60,
        "initial_capital": 1000.0,
        "best_params": {"ema_fast": 20, "sma_slow": 160},
        "out_of_sample_roi_pct": 18.4,
        "folds_count": 3,
    }
    mock_optimizer = MagicMock()
    mock_optimizer.run_walk_forward_optimization.return_value = sample_optimization

    with patch("src.api.routes.optimizer", mock_optimizer):
        resp = client.post(
            "/api/v1/backtest/optimize",
            json={
                "symbol": "BTC",
                "period": "4h",
                "in_sample_bars": 160,
                "out_of_sample_bars": 60,
                "initial_capital": 1000.0,
            },
        )
    assert resp.status_code == 200
    mock_optimizer.run_walk_forward_optimization.assert_called_once_with(
        symbol="BTC",
        period="4h",
        in_sample_bars=160,
        out_of_sample_bars=60,
        initial_capital=1000.0,
    )
    assert resp.json()["out_of_sample_roi_pct"] == 18.4

    mock_optimizer.run_walk_forward_optimization.side_effect = ValueError("Insufficient candles")
    with patch("src.api.routes.optimizer", mock_optimizer):
        bad_resp = client.post("/api/v1/backtest/optimize", json={"symbol": "BTC"})
    assert bad_resp.status_code == 400
    assert "Insufficient candles" in bad_resp.json()["detail"]


def test_exchanges_and_ticker_endpoints(client):
    mock_adapter_module = MagicMock()
    mock_adapter_module.list_supported_exchanges.return_value = [
        {"id": "binance", "name": "Binance", "ccxt": True},
        {"id": "bybit", "name": "Bybit", "ccxt": True},
    ]
    mock_adapter = MagicMock()
    mock_adapter.fetch_ticker.return_value = {
        "exchange": "binance",
        "symbol": "BTCUSDT",
        "last": 65250.0,
        "bid": 65249.0,
        "ask": 65251.0,
    }
    mock_adapter_module.get_exchange_adapter.return_value = mock_adapter

    with patch("src.api.routes.exchange_adapter", mock_adapter_module):
        exchanges_resp = client.get("/api/v1/exchanges")
        ticker_resp = client.get("/api/v1/exchanges/binance/ticker/BTCUSDT")

    assert exchanges_resp.status_code == 200
    assert exchanges_resp.json()["count"] == 2
    assert exchanges_resp.json()["exchanges"][0]["id"] == "binance"
    mock_adapter_module.list_supported_exchanges.assert_called_once_with()

    assert ticker_resp.status_code == 200
    assert ticker_resp.json()["last"] == 65250.0
    mock_adapter_module.get_exchange_adapter.assert_called_once_with("binance")
    mock_adapter.fetch_ticker.assert_called_once_with("BTCUSDT")

    mock_adapter_module.get_exchange_adapter.side_effect = ValueError("Unsupported exchange: unknown")
    with patch("src.api.routes.exchange_adapter", mock_adapter_module):
        unknown_resp = client.get("/api/v1/exchanges/unknown/ticker/BTCUSDT")
    assert unknown_resp.status_code == 400
    assert "Unsupported exchange" in unknown_resp.json()["detail"]
