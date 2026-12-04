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
    with patch("src.api.routes.market_data_service.update_wallet", return_value=wallet_df):
        wallet_resp = client.get("/api/v1/wallet")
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
