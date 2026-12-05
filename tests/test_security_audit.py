"""Adversarial security audit, input validation, telemetry, and hardening tests."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.data import database as DB
from src.data import storage as STORE
from src.services import telemetry
from src.services import trading_service as TRADE
from src.services import websocket_service as WS
from src.trading.risk_manager import PortfolioRiskManager

pytestmark = pytest.mark.static


@pytest.fixture
def secured_settings(tmp_path):
    """Return Settings-like namespace with API_SECRET_KEY enabled and isolated data_dir."""
    return SimpleNamespace(
        binance_key="test-binance-key",
        binance_secret="test-binance-secret",
        binance_testnet=True,
        gemini_api_key="test-gemini-key",
        gemini_model="gemini-3.8-flash",
        api_secret_key="audit-secret-key",
        data_dir=str(tmp_path),
        metrics_enabled=True,
        cors_origins_list=["http://localhost:3000", "http://127.0.0.1:3000"],
    )


@pytest.fixture
def secured_client(secured_settings):
    """Create a FastAPI TestClient with an auth-protected MCP subapp mounted."""
    mcp_subapp = FastAPI()

    @mcp_subapp.get("/ping")
    def mcp_ping():
        return {"mcp": "ok"}

    mock_mcp = MagicMock()
    mock_mcp.streamable_http_app.return_value = mcp_subapp

    with (
        patch("src.api.app.get_settings", return_value=secured_settings),
        patch("src.api.routes.get_settings", return_value=secured_settings),
        patch("src.api.app._build_mcp_subapp", return_value=(mock_mcp, mcp_subapp)),
    ):
        app = create_app()
        with TestClient(app) as test_client:
            yield test_client


def test_mcp_auth_bypass_blocked_when_secret_configured(secured_client):
    """/mcp and /mcp/* must reject missing/invalid keys and allow X-API-Key or Bearer."""
    for path in ("/mcp/ping", "/mcp"):
        unauth = secured_client.get(path)
        assert unauth.status_code == 401
        assert unauth.json() == {"detail": "Invalid or missing API key."}

        wrong_api_key = secured_client.get(path, headers={"X-API-Key": "wrong"})
        assert wrong_api_key.status_code == 401
        assert wrong_api_key.json() == {"detail": "Invalid or missing API key."}

        wrong_bearer = secured_client.get(path, headers={"Authorization": "Bearer wrong"})
        assert wrong_bearer.status_code == 401

    ok_api_key = secured_client.get("/mcp/ping", headers={"X-API-Key": "audit-secret-key"})
    assert ok_api_key.status_code == 200
    assert ok_api_key.json() == {"mcp": "ok"}

    ok_bearer = secured_client.get(
        "/mcp/ping",
        headers={"Authorization": "Bearer audit-secret-key"},
    )
    assert ok_bearer.status_code == 200
    assert ok_bearer.json() == {"mcp": "ok"}


def test_all_api_v1_endpoints_and_telemetry_require_auth_while_health_is_public(secured_client):
    """Health probes remain public while /api/v1/* and /metrics require API_SECRET_KEY."""
    assert secured_client.get("/health/live").status_code == 200
    assert secured_client.get("/health/ready").status_code == 200

    assert secured_client.get("/api/v1/status").status_code == 401
    assert secured_client.get("/api/v1/wallet").status_code == 401
    assert secured_client.get("/api/v1/market/BTC/analysis").status_code == 401
    assert secured_client.post("/api/v1/backtest", json={"symbol": "BTC"}).status_code == 401
    assert secured_client.post("/api/v1/backtest/optimize", json={"symbol": "BTC"}).status_code == 401
    assert secured_client.get("/api/v1/exchanges").status_code == 401
    assert secured_client.get("/api/v1/telemetry").status_code == 401
    assert secured_client.get("/metrics").status_code == 401

    headers = {"X-API-Key": "audit-secret-key"}
    assert secured_client.get("/api/v1/status", headers=headers).status_code == 200
    assert secured_client.get("/api/v1/telemetry", headers=headers).status_code == 200
    metrics_resp = secured_client.get("/metrics", headers=headers)
    assert metrics_resp.status_code == 200
    assert "bot_http_requests_total" in metrics_resp.text


def test_metrics_returns_404_when_disabled(secured_client, secured_settings):
    """GET /metrics returns 404 when METRICS_ENABLED is False."""
    secured_settings.metrics_enabled = False
    resp = secured_client.get("/metrics", headers={"X-API-Key": "audit-secret-key"})
    assert resp.status_code == 404


def test_metrics_low_cardinality_route_labels(secured_client):
    """HTTP metrics use normalized route templates and 'unmatched', never raw request paths."""
    headers = {"X-API-Key": "audit-secret-key"}
    telemetry.configure_telemetry(metrics_enabled=True)

    with patch(
        "src.api.routes.market_data_service.analyze_coin",
        return_value={
            "symbol": "BTCUSDT",
            "coin": "BTC",
            "interval": "1h",
            "candles_count": 10,
            "price": 65000.0,
            "change_pct": 1.0,
            "signal": "HOLD",
            "signal_score": 0,
            "golden_five": [0, 0],
            "indicators": {},
        },
    ):
        assert secured_client.get("/api/v1/market/BTC/analysis", headers=headers).status_code == 200
        assert secured_client.get("/api/v1/market/ETH/analysis", headers=headers).status_code == 200

    assert secured_client.get("/nonexistent-unique-probe-98765", headers=headers).status_code == 404

    metrics_text = secured_client.get("/metrics", headers=headers).text
    assert 'route="/api/v1/market/{symbol}/analysis"' in metrics_text
    assert 'route="unmatched"' in metrics_text
    assert "/api/v1/market/BTC/analysis" not in metrics_text
    assert "/api/v1/market/ETH/analysis" not in metrics_text
    assert "/nonexistent-unique-probe-98765" not in metrics_text


def test_cors_wildcard_disables_credentials(tmp_path):
    """When CORS origins include '*', allow_credentials must be False."""
    wildcard_settings = SimpleNamespace(
        binance_key="",
        binance_secret="",
        binance_testnet=True,
        gemini_api_key="",
        gemini_model="gemini-3.8-flash",
        api_secret_key="",
        data_dir=str(tmp_path),
        metrics_enabled=True,
        cors_origins_list=["*"],
    )
    with (
        patch("src.api.app.get_settings", return_value=wildcard_settings),
        patch("src.api.routes.get_settings", return_value=wildcard_settings),
    ):
        app = create_app()
        with TestClient(app) as client:
            resp = client.get("/health/live", headers={"Origin": "https://any.example.com"})
            assert resp.status_code == 200
            assert resp.headers.get("access-control-allow-origin") == "*"
            assert resp.headers.get("access-control-allow-credentials") != "true"


@pytest.mark.parametrize(
    "bad_symbol",
    [
        "..",
        "../etc",
        "..\\windows",
        "/etc/passwd",
        "BTC;rm",
        "A",
        "BTC$1",
    ],
)
def test_api_rejects_invalid_and_traversal_symbols_with_422(secured_client, bad_symbol):
    """Path traversal and malformed symbols are rejected with HTTP 422."""
    headers = {"X-API-Key": "audit-secret-key"}
    post_resp = secured_client.post(
        "/api/v1/backtest",
        json={"symbol": bad_symbol, "period": "4h"},
        headers=headers,
    )
    assert post_resp.status_code == 422
    assert post_resp.json()["detail"] == "Invalid symbol format."

    get_resp = secured_client.get(
        f"/api/v1/ledger/orders?symbol={bad_symbol}",
        headers=headers,
    )
    assert get_resp.status_code == 422
    assert get_resp.json()["detail"] == "Invalid symbol format."


def test_api_rejects_invalid_timeframe_with_422(secured_client):
    """Malformed timeframes are rejected with HTTP 422."""
    headers = {"X-API-Key": "audit-secret-key"}
    resp = secured_client.post(
        "/api/v1/backtest",
        json={"symbol": "BTC", "period": "4h;id"},
        headers=headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Invalid timeframe format."


def test_storage_rejects_path_traversal(tmp_path):
    """Storage helpers reject path separators and '..' traversal with ValueError."""
    original_dir = STORE.DATA_DIR
    STORE.DATA_DIR = str(tmp_path)
    try:
        for bad_name in ("../secret.csv", "..\\secret.csv", "foo..bar.csv", "sub/file.csv"):
            with pytest.raises(ValueError, match="Unsafe storage path rejected"):
                STORE._safe_data_path(bad_name)
            with pytest.raises(ValueError, match="Unsafe storage path rejected"):
                STORE.save_csv(bad_name, [["a"]])
            with pytest.raises(ValueError, match="Unsafe storage path rejected"):
                STORE.load_csv(bad_name)

        with pytest.raises(ValueError, match="Unsafe storage path rejected"):
            STORE.save_candles("../evil", "1h", [])
        with pytest.raises(ValueError, match="Unsafe storage path rejected"):
            STORE.load_candles("..\\evil", "1h")
    finally:
        STORE.DATA_DIR = original_dir


def test_backtest_optimize_rejects_oversized_grid_and_folds(secured_client):
    """POST /api/v1/backtest/optimize rejects >64 combinations and >10 folds with 422."""
    headers = {"X-API-Key": "audit-secret-key"}

    oversized_grid = {
        "symbol": "BTC",
        "period": "4h",
        "param_grid": {
            "fast_ma": [5, 10, 15, 20, 25],
            "slow_ma": [50, 80, 100, 120, 150],
            "rsi_buy": [20, 25, 30],
        },  # 5 * 5 * 3 = 75 > 64
    }
    resp_grid = secured_client.post("/api/v1/backtest/optimize", json=oversized_grid, headers=headers)
    assert resp_grid.status_code == 422
    assert "64 combinations" in resp_grid.json()["detail"]

    oversized_folds = {
        "symbol": "BTC",
        "period": "4h",
        "folds": 11,
    }
    resp_folds = secured_client.post("/api/v1/backtest/optimize", json=oversized_folds, headers=headers)
    assert resp_folds.status_code == 422

    tiny_step_folds = {
        "symbol": "BTC",
        "period": "4h",
        "in_sample_bars": 20,
        "out_of_sample_bars": 5,  # (360 - 20) // 5 = 68 folds > 10
    }
    resp_tiny = secured_client.post("/api/v1/backtest/optimize", json=tiny_step_folds, headers=headers)
    assert resp_tiny.status_code == 422


def test_legacy_execute_market_buy_sell_hardening(tmp_path):
    """Legacy execute_market_buy/sell check client=None, circuit breaker, Decimal stepSize, and persistence."""
    DB.reset_engine_cache()
    db_path = tmp_path / "legacy_exec.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    DB.init_db(db_url)
    rm = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=db_url)

    try:
        # 1. client=None returns False safely without raising
        with (
            patch("src.services.trading_service.RISK_MANAGER", rm),
            patch("src.services.trading_service.API") as mock_api,
        ):
            mock_api.F_Get_Binance.return_value = None
            assert TRADE.execute_market_buy("BTC", 0.1) is False
            assert TRADE.execute_market_sell("BTC", 0.1) is False

        # 2. Circuit breaker tripped blocks BUY, allows SELL with Decimal alignment & persistence
        rm.update_equity(10000.0)
        rm.update_equity(9500.0)

        mock_client = MagicMock()
        mock_client.order_market.return_value = {
            "orderId": 777,
            "status": "FILLED",
            "fills": [{"price": "60000.0"}],
        }

        with (
            patch("src.services.trading_service.RISK_MANAGER", rm),
            patch("src.services.trading_service.API") as mock_api,
            patch("src.services.trading_service.ledger.record_order_execution") as mock_ledger,
            patch("src.services.trading_service.STORE.save_trade") as mock_save_trade,
        ):
            mock_api.F_Get_Binance.return_value = mock_client
            mock_api.F_Get_Symbol_Info.side_effect = lambda coin, field: {
                "minQty": "0.001",
                "maxQty": "100.0",
                "stepSize": "0.01",
            }[field]

            assert TRADE.execute_market_buy("BTC", 0.1234) is False
            mock_client.order_market.assert_not_called()

            assert TRADE.execute_market_sell("BTC", 0.129) is True
            mock_client.order_market.assert_called_once_with(
                symbol="BTCUSDT",
                side="SELL",
                quantity="0.12",
            )
            mock_ledger.assert_called_once()
            mock_save_trade.assert_called_once()
    finally:
        DB.reset_engine_cache()


def test_gemini_fallback_default_trade_usdt(monkeypatch):
    """evaluate_coin_signal falls back to default_trade_usdt when execute=True and usdt_amount=None."""
    from src.ai.gemini_service import evaluate_coin_signal

    fake_settings = SimpleNamespace(
        gemini_api_key="test-gemini-key",
        gemini_model="gemini-3.8-flash",
        default_trade_usdt=75.0,
    )
    buy_payload = {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "action": "BUY",
        "confidence": 0.9,
        "risk_level": "LOW",
        "suggested_position_pct": 10.0,
        "stop_loss_price": 60000.0,
        "take_profit_price": 68000.0,
        "rationale": "Strong trend",
        "key_factors": ["EMA20 > SMA40"],
        "risk_warnings": ["None"],
    }
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(buy_payload)
    )

    with (
        patch("src.ai.gemini_service.get_settings", return_value=fake_settings),
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch(
            "src.ai.gemini_service.trading_service.place_market_order",
            return_value={"success": True, "executed": True},
        ) as mock_order,
        patch("src.ai.gemini_service.trading_service.place_stop_loss", return_value=True),
    ):
        res = evaluate_coin_signal(
            "BTC",
            interval="1h",
            execute=True,
            usdt_amount=None,
            analysis_data={"symbol": "BTCUSDT", "price": 64000.0},
        )

    mock_order.assert_called_once_with(coin="BTC", side="BUY", usdt_amount=75.0)
    assert res["execution"]["executed"] is True


def test_risk_manager_update_equity_respects_starting_equity_and_updates_gauges(tmp_path):
    """update_equity keeps peak >= starting_equity and updates Prometheus risk gauges."""
    DB.reset_engine_cache()
    db_path = tmp_path / "peak_equity.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    DB.init_db(db_url)
    try:
        from src.data import ledger

        ledger.upsert_daily_equity(
            current_equity_usdt=9800.0,
            starting_equity_usdt=10000.0,
            peak_equity_usdt=9800.0,
            db_url=db_url,
        )
        rm = PortfolioRiskManager(max_daily_drawdown_pct=3.0, db_url=db_url)
        status = rm.update_equity(9650.0)
        assert status["peak_equity_usdt"] == pytest.approx(10000.0)
        assert status["circuit_breaker_tripped"] is True
        assert telemetry.bot_circuit_breaker_tripped._value.get() == pytest.approx(1.0)
    finally:
        DB.reset_engine_cache()


def test_websocket_telemetry_gauges_and_reconnect_counter():
    """RealtimeStreamManager wires active stream gauges and reconnect counters."""
    class DummyTWM:
        def start(self):
            pass

        def stop(self):
            pass

        def start_kline_socket(self, callback, symbol, interval="1m"):
            return f"{symbol.lower()}@kline_{interval}"

    manager = WS.RealtimeStreamManager(
        api_key="",
        api_secret="",
        stale_timeout=10.0,
        twm_factory=lambda **_: DummyTWM(),
    )
    before_reconnects = telemetry.bot_ws_reconnects_total.labels(stream_type="kline")._value.get()
    manager.start(symbols=["BTC", "ETH"], interval="1m", include_user_stream=False)
    assert telemetry.bot_ws_active_streams.labels(stream_type="kline")._value.get() == pytest.approx(2.0)

    assert manager.check_watchdog(now=manager.last_activity_ts + 25.0) is True
    after_reconnects = telemetry.bot_ws_reconnects_total.labels(stream_type="kline")._value.get()
    assert after_reconnects == pytest.approx(before_reconnects + 1.0)

    manager.stop()
    assert telemetry.bot_ws_active_streams.labels(stream_type="kline")._value.get() == pytest.approx(0.0)
