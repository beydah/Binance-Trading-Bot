"""Static unit and API tests for multi-asset Portfolio VaR, CVaR, correlation, and telemetry."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.constants import CANDLE_HEADERS
from src.mcp.server import mcp
from src.services import telemetry
from src.trading.risk_manager import PortfolioRiskManager, calculate_portfolio_var

pytestmark = pytest.mark.static


def _sample_price_series(n: int = 120) -> dict[str, list[float]]:
    """Generate deterministic, imperfectly correlated positive price series for 3 assets."""
    rng = np.random.default_rng(2026)
    common = rng.normal(0.0005, 0.015, size=n)
    btc_ret = common + rng.normal(0.0, 0.010, size=n)
    eth_ret = 0.85 * common + rng.normal(0.0, 0.018, size=n)
    sol_ret = -0.35 * common + rng.normal(0.0, 0.025, size=n)

    def _to_prices(start: float, rets: np.ndarray) -> list[float]:
        prices = [start]
        for r in rets:
            prices.append(float(prices[-1] * np.exp(r)))
        return prices

    return {
        "BTCUSDT": _to_prices(60000.0, btc_ret),
        "ETHUSDT": _to_prices(3200.0, eth_ret),
        "SOLUSDT": _to_prices(150.0, sol_ret),
    }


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
        metrics_enabled=True,
        otel_service_name="binance-trading-bot",
        otel_exporter_otlp_endpoint="",
    )


@pytest.fixture
def client(fake_settings):
    """Create a FastAPI TestClient with mocked settings."""
    telemetry.configure_telemetry(
        service_name="binance-trading-bot",
        otlp_endpoint="",
        metrics_enabled=True,
    )
    with (
        patch("src.api.app.get_settings", return_value=fake_settings),
        patch("src.api.routes.get_settings", return_value=fake_settings),
    ):
        app = create_app()
        with TestClient(app) as test_client:
            yield test_client


def test_portfolio_var_correlation_cvar_confidence_and_diversification() -> None:
    """Correlation matrix is symmetric with 1.0 diagonal; CVaR >= VaR; 99% >= 95%; diversification > 0."""
    series = _sample_price_series(150)
    rm = PortfolioRiskManager()

    result = rm.calculate_portfolio_var(
        symbols=["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        weights={"BTCUSDT": 2.0, "ETHUSDT": 1.0, "SOLUSDT": 1.0},
        portfolio_value_usdt=20000.0,
        horizon_days=1,
        period="1d",
        lookback_bars=180,
        price_series_by_symbol=series,
    )

    assert result["symbols"] == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    assert sum(result["weights"].values()) == pytest.approx(1.0, abs=1e-5)
    assert result["weights"]["BTCUSDT"] == pytest.approx(0.5, abs=1e-5)
    assert result["weights"]["ETHUSDT"] == pytest.approx(0.25, abs=1e-5)
    assert result["weights"]["SOLUSDT"] == pytest.approx(0.25, abs=1e-5)

    corr = result["correlation_matrix"]
    for s1 in result["symbols"]:
        assert corr[s1][s1] == pytest.approx(1.0)
        for s2 in result["symbols"]:
            assert corr[s1][s2] == pytest.approx(corr[s2][s1])
            assert -1.0 <= corr[s1][s2] <= 1.0

    # Parametric ordering invariants
    p = result["parametric"]
    assert p["cvar_95_pct"] >= p["var_95_pct"] > 0.0
    assert p["cvar_99_pct"] >= p["var_99_pct"] > 0.0
    assert p["var_99_pct"] >= p["var_95_pct"]
    assert p["cvar_99_pct"] >= p["cvar_95_pct"]
    assert p["cvar_95_usdt"] >= p["var_95_usdt"]
    assert p["var_99_usdt"] >= p["var_95_usdt"]

    # Historical Simulation ordering invariants
    h = result["historical"]
    assert h["cvar_95_pct"] >= h["var_95_pct"] >= 0.0
    assert h["cvar_99_pct"] >= h["var_99_pct"] >= 0.0
    assert h["var_99_pct"] >= h["var_95_pct"]
    assert h["cvar_99_pct"] >= h["cvar_95_pct"]

    # Diversification benefit: imperfectly correlated portfolio VaR < standalone weighted sum VaR
    div = result["diversification"]
    assert div["standalone_var_95_pct"] > div["diversified_var_95_pct"]
    assert div["diversification_benefit_pct"] > 0.0
    assert div["diversification_savings_usdt"] > 0.0
    assert result["diversification_benefit_pct"] == pytest.approx(div["diversification_benefit_pct"])


def test_portfolio_var_updates_prometheus_gauge_and_snapshot() -> None:
    """calculate_portfolio_var updates bot_portfolio_var_95_pct gauge and telemetry snapshot."""
    telemetry.configure_telemetry(
        service_name="binance-trading-bot",
        otlp_endpoint="",
        metrics_enabled=True,
    )
    series = _sample_price_series(90)
    res = calculate_portfolio_var(
        symbols=["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        portfolio_value_usdt=15000.0,
        price_series_by_symbol=series,
    )

    expected_var_95 = res["parametric"]["var_95_pct"]
    assert telemetry.PORTFOLIO_VAR_95_PCT._value.get() == pytest.approx(expected_var_95)

    snapshot = telemetry.get_telemetry_snapshot()
    assert snapshot["portfolio_var_95_pct"] == pytest.approx(expected_var_95)
    assert "bot_portfolio_var_95_pct" in snapshot["metrics"]

    payload, _ = telemetry.render_prometheus_metrics()
    text = payload.decode("utf-8")
    assert "# TYPE bot_portfolio_var_95_pct gauge" in text


def test_api_risk_var_get_post_validation_and_auth(client, fake_settings) -> None:
    """GET/POST /api/v1/risk/var enforce auth (401), symbol validation (422), and compute VaR."""
    fake_settings.api_secret_key = "var-secret-key"
    headers = {"X-API-Key": "var-secret-key"}
    series = _sample_price_series(60)

    # 401 when X-API-Key is missing or invalid
    assert client.get("/api/v1/risk/var").status_code == 401
    assert client.post("/api/v1/risk/var", json={"symbols": ["BTCUSDT"]}).status_code == 401
    assert (
        client.post(
            "/api/v1/risk/var",
            json={"symbols": ["BTCUSDT"]},
            headers={"X-API-Key": "wrong"},
        ).status_code
        == 401
    )

    # 422 on invalid symbol (path traversal / special characters)
    bad_get = client.get("/api/v1/risk/var?symbols=../etc", headers=headers)
    assert bad_get.status_code == 422

    bad_post = client.post(
        "/api/v1/risk/var",
        json={"symbols": ["BTC$BAD"], "price_series_by_symbol": {"BTC$BAD": series["BTCUSDT"]}},
        headers=headers,
    )
    assert bad_post.status_code == 422

    # 422 on > 12 symbols or lookback_bars > 1000
    too_many_symbols = [f"COIN{i}USDT" for i in range(13)]
    assert (
        client.post("/api/v1/risk/var", json={"symbols": too_many_symbols}, headers=headers).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/risk/var",
            json={"symbols": ["BTCUSDT"], "lookback_bars": 1001},
            headers=headers,
        ).status_code
        == 422
    )

    # Valid POST /api/v1/risk/var with custom price series
    post_resp = client.post(
        "/api/v1/risk/var",
        json={
            "symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
            "weights": [0.5, 0.3, 0.2],
            "portfolio_value_usdt": 25000.0,
            "horizon_days": 1,
            "period": "1d",
            "lookback_bars": 180,
            "price_series_by_symbol": series,
        },
        headers=headers,
    )
    assert post_resp.status_code == 200
    post_data = post_resp.json()
    assert post_data["symbols"] == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    assert post_data["parametric"]["cvar_95_pct"] >= post_data["parametric"]["var_95_pct"]
    assert post_data["correlation_matrix"]["BTCUSDT"]["BTCUSDT"] == pytest.approx(1.0)

    # Valid GET /api/v1/risk/var loading candles from mocked market_data_service
    def _mock_get_candle_data(p_coin: str, p_period: str = "1d", p_limit: int = 180):
        sym = f"{p_coin}USDT" if not p_coin.endswith("USDT") else p_coin
        closes = series[sym]
        rows = [
            [i, c, c, c, c, 100.0, i + 1, 0.0, 10, 0.0, 0.0, 0.0]
            for i, c in enumerate(closes)
        ]
        return pd.DataFrame(rows, columns=CANDLE_HEADERS)

    with patch("src.services.market_data_service.get_candle_data", side_effect=_mock_get_candle_data):
        get_resp = client.get(
            "/api/v1/risk/var?symbols=BTCUSDT,ETHUSDT,SOLUSDT&portfolio_value_usdt=10000",
            headers=headers,
        )
    assert get_resp.status_code == 200
    get_data = get_resp.json()
    assert get_data["symbols"] == ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    assert get_data["diversification_benefit_pct"] > 0.0


async def test_mcp_calculate_portfolio_var_tool() -> None:
    """MCP server exposes 17 tools including calculate_portfolio_var."""
    tools = await mcp.list_tools()
    tool_names = {tool.name for tool in tools}
    assert len(tool_names) == 17
    assert "calculate_portfolio_var" in tool_names

    series = _sample_price_series(50)
    result = await mcp.call_tool(
        "calculate_portfolio_var",
        {
            "symbols": ["BTCUSDT", "ETHUSDT"],
            "portfolio_value_usdt": 12000.0,
            "price_series_by_symbol": {
                "BTCUSDT": series["BTCUSDT"],
                "ETHUSDT": series["ETHUSDT"],
            },
        },
    )
    assert result.is_error is False
    if getattr(result, "structured_content", None) is not None:
        payload = dict(result.structured_content)
    else:
        payload = json.loads(result.content[0].text)
    assert payload["symbols"] == ["BTCUSDT", "ETHUSDT"]
    assert payload["parametric"]["cvar_95_pct"] >= payload["parametric"]["var_95_pct"]
