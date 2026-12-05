"""Unit tests for walk-forward parameter optimization and CCXT multi-exchange adapter."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.config import Settings
from src.constants import CANDLE_HEADERS
from src.services import exchange_adapter as ADAPTER
from src.trading import optimizer as OPT

pytestmark = pytest.mark.static


# region Settings & Synthetic Candle Tests
def test_settings_exchange_fields_defaults():
    """Settings exposes the multi-exchange CCXT configuration fields with safe defaults."""
    cfg = Settings(_env_file=None)
    assert cfg.exchange_provider == "binance"
    assert cfg.exchange_api_key == ""
    assert cfg.exchange_api_secret == ""
    assert cfg.exchange_passphrase == ""
    assert cfg.exchange_sandbox is False


def test_generate_synthetic_candles_deterministic_and_valid():
    """generate_synthetic_candles produces deterministic OHLCV data matching CANDLE_HEADERS."""
    df1 = OPT.generate_synthetic_candles(symbol="BTCUSDT", period="4h", bars=360, seed=42)
    df2 = OPT.generate_synthetic_candles(symbol="BTCUSDT", period="4h", bars=360, seed=42)

    assert list(df1.columns) == CANDLE_HEADERS
    assert len(df1) == 360
    pd.testing.assert_frame_equal(df1, df2)

    assert (df1["High Price"] >= df1[["Open Price", "Close Price"]].max(axis=1)).all()
    assert (df1["Low Price"] <= df1[["Open Price", "Close Price"]].min(axis=1)).all()
    assert (df1["Close Price"] > 0).all()
    assert (df1["Volume"] > 0).all()
    assert (df1["Close Time"] > df1["Open Time"]).all()
# endregion


# region Parameter Grid & Walk-Forward Optimizer Tests
def test_optimize_parameter_grid_sweeps_valid_combos_and_ranks_by_sharpe():
    """Grid optimizer evaluates all 81 default combinations (fast_ma < slow_ma) and ranks top 5."""
    df = OPT.generate_synthetic_candles(symbol="BTCUSDT", period="4h", bars=240, seed=7)
    result = OPT.optimize_parameter_grid(df, period="4h", initial_capital=1000.0)

    assert result["evaluated_combinations"] == 81
    assert len(result["top_candidates"]) == 5

    best = result["best_params"]
    assert best["fast_ma"] < best["slow_ma"]
    assert best["rsi_buy"] < best["rsi_sell"]
    assert result["best_sharpe"] == result["top_candidates"][0]["sharpe_ratio"]
    assert result["best_roi_pct"] == result["top_candidates"][0]["roi_pct"]

    sort_keys = [(c["sharpe_ratio"], c["roi_pct"]) for c in result["top_candidates"]]
    assert sort_keys == sorted(sort_keys, reverse=True)


def test_optimize_parameter_grid_no_lookahead_bias():
    """Perturbing the final bar must not alter executed positions up to the second-to-last bar."""
    df = OPT.generate_synthetic_candles(symbol="ETHUSDT", period="4h", bars=180, seed=11)
    closes = df["Close Price"].astype(float)

    from src.core import indicators as IND

    fast = IND.ema(closes, 12)
    slow = IND.sma(closes, 50)
    rsi_s = IND.rsi(closes, 14)
    sim_orig = OPT._simulate_strategy_window(
        fast_series=fast,
        slow_series=slow,
        rsi_series=rsi_s,
        closes=closes,
        rsi_buy=30.0,
        rsi_sell=70.0,
        period="4h",
        initial_capital=1000.0,
    )

    df_perturbed = df.copy()
    df_perturbed.loc[df_perturbed.index[-1], "Close Price"] = float(closes.iloc[-1]) * 3.0
    closes_p = df_perturbed["Close Price"].astype(float)
    sim_perturbed = OPT._simulate_strategy_window(
        fast_series=IND.ema(closes_p, 12),
        slow_series=IND.sma(closes_p, 50),
        rsi_series=IND.rsi(closes_p, 14),
        closes=closes_p,
        rsi_buy=30.0,
        rsi_sell=70.0,
        period="4h",
        initial_capital=1000.0,
    )

    # All returns strictly before the final bar must be identical.
    np.testing.assert_allclose(sim_orig["bar_returns"][:-1], sim_perturbed["bar_returns"][:-1])


def test_optimize_parameter_grid_rejects_invalid_grid():
    """Raises ValueError when no combination satisfies fast_ma < slow_ma."""
    df = OPT.generate_synthetic_candles(bars=120)
    with pytest.raises(ValueError, match="fast_ma < slow_ma"):
        OPT.optimize_parameter_grid(
            df,
            param_grid={"fast_ma": [80], "slow_ma": [50], "rsi_buy": [30], "rsi_sell": [70]},
        )


def test_run_walk_forward_optimization_supplied_candles():
    """Walk-forward optimization stitches OOS folds chronologically and computes stability."""
    df = OPT.generate_synthetic_candles(symbol="BTCUSDT", period="4h", bars=360, seed=42)
    result = OPT.run_walk_forward_optimization(
        coin="BTC",
        period="4h",
        candles_df=df,
        in_sample_bars=160,
        out_of_sample_bars=60,
        initial_capital=1000.0,
    )

    assert result["symbol"] == "BTCUSDT"
    assert result["period"] == "4h"
    assert result["data_source"] == "exchange"
    assert result["folds_count"] == 3
    assert result["in_sample_bars"] == 160
    assert result["out_of_sample_bars"] == 60
    assert result["initial_capital"] == 1000.0
    assert 0.0 <= result["parameter_stability_score"] <= 1.0
    assert result["oos_max_drawdown_pct"] >= 0.0
    assert isinstance(result["oos_sharpe_ratio"], float)
    assert isinstance(result["oos_roi_pct"], float)
    assert result["recommended_params"]["fast_ma"] < result["recommended_params"]["slow_ma"]

    folds = result["folds"]
    assert len(folds) == 3
    for idx in range(1, len(folds)):
        assert folds[idx]["oos_start_equity"] == pytest.approx(folds[idx - 1]["oos_end_equity"])
        assert folds[idx]["oos_start"] == folds[idx - 1]["oos_end"]

    curve = result["oos_equity_curve"]
    assert len(curve) == 180
    bar_indices = [point["bar_index"] for point in curve]
    assert bar_indices == sorted(bar_indices)
    assert curve[-1]["equity"] == pytest.approx(result["oos_final_equity"])


def test_run_walk_forward_optimization_synthetic_demo_fallback():
    """Falls back to deterministic synthetic_demo candles when exchange data is unavailable."""
    with patch("src.trading.optimizer.DATA.get_candle_data", side_effect=RuntimeError("no keys")):
        result = OPT.run_walk_forward_optimization(
            coin="ETHUSDT",
            period="4h",
            in_sample_bars=160,
            out_of_sample_bars=60,
            initial_capital=1000.0,
        )

    assert result["symbol"] == "ETHUSDT"
    assert result["data_source"] == "synthetic_demo"
    assert result["folds_count"] == 3
    assert 0.0 <= result["parameter_stability_score"] <= 1.0
    assert len(result["oos_equity_curve"]) == 180


def test_run_walk_forward_optimization_exchange_data_path():
    """Uses market_data_service.get_candle_data when available and marks data_source='exchange'."""
    exchange_df = OPT.generate_synthetic_candles(symbol="SOLUSDT", period="1h", bars=340, seed=99)
    with patch("src.trading.optimizer.DATA.get_candle_data", return_value=exchange_df) as mock_get:
        result = OPT.run_walk_forward_optimization(
            coin="SOL",
            period="1h",
            in_sample_bars=160,
            out_of_sample_bars=60,
        )

    mock_get.assert_called_once()
    assert result["symbol"] == "SOLUSDT"
    assert result["data_source"] == "exchange"
    assert result["folds_count"] == 3


def test_parameter_stability_score_bounds():
    """Stability score is 1.0 for identical params and < 1.0 for dispersed params."""
    grid = OPT.DEFAULT_PARAM_GRID
    identical = [
        {"fast_ma": 20, "slow_ma": 80, "rsi_buy": 30, "rsi_sell": 70},
        {"fast_ma": 20, "slow_ma": 80, "rsi_buy": 30, "rsi_sell": 70},
    ]
    dispersed = [
        {"fast_ma": 12, "slow_ma": 50, "rsi_buy": 25, "rsi_sell": 65},
        {"fast_ma": 30, "slow_ma": 120, "rsi_buy": 35, "rsi_sell": 75},
    ]
    assert OPT._compute_parameter_stability(identical, grid) == pytest.approx(1.0)
    assert OPT._compute_parameter_stability(dispersed, grid) == pytest.approx(0.0)
# endregion


# region CCXT Multi-Exchange Adapter Tests
def test_normalize_ccxt_symbol_variants():
    """normalize_ccxt_symbol handles coin tickers, concatenated pairs, slashes, and hyphens."""
    assert ADAPTER.normalize_ccxt_symbol("BTC") == "BTC/USDT"
    assert ADAPTER.normalize_ccxt_symbol("btcusdt") == "BTC/USDT"
    assert ADAPTER.normalize_ccxt_symbol("BTC/USDT") == "BTC/USDT"
    assert ADAPTER.normalize_ccxt_symbol("eth-usdt") == "ETH/USDT"
    assert ADAPTER.normalize_ccxt_symbol("ETH", quote="USD") == "ETH/USD"
    assert ADAPTER.normalize_ccxt_symbol("WBTC") == "WBTC/USDT"

    with pytest.raises(ValueError):
        ADAPTER.normalize_ccxt_symbol("")


def test_list_supported_exchanges_metadata():
    """list_supported_exchanges returns all 5 supported exchanges with metadata."""
    exchanges = ADAPTER.list_supported_exchanges()
    ids = tuple(item["id"] for item in exchanges)
    assert ids == ADAPTER.SUPPORTED_EXCHANGES
    assert ids == ("binance", "bybit", "okx", "kraken", "coinbase")
    okx_meta = next(item for item in exchanges if item["id"] == "okx")
    assert okx_meta["requires_passphrase"] is True


def test_unsupported_exchange_raises_value_error():
    """CCXTExchangeAdapter rejects unknown exchange identifiers."""
    with pytest.raises(ValueError, match="Unsupported exchange"):
        ADAPTER.CCXTExchangeAdapter(exchange_id="unknown_dex")


@pytest.mark.parametrize("exchange_id", ADAPTER.SUPPORTED_EXCHANGES)
def test_ccxt_adapter_constructor_and_sandbox_mode(exchange_id):
    """CCXTExchangeAdapter instantiates ccxt.<exchange_id> with rate limit and sandbox mode."""
    mock_instance = MagicMock()
    mock_cls = MagicMock(return_value=mock_instance)

    with patch.object(ADAPTER.ccxt, exchange_id, mock_cls):
        adapter = ADAPTER.CCXTExchangeAdapter(
            exchange_id=exchange_id,
            api_key="key123",
            api_secret="sec123",
            passphrase="pass" if exchange_id == "okx" else "",
            sandbox=True,
        )

    assert adapter.exchange_id == exchange_id
    mock_cls.assert_called_once()
    cfg = mock_cls.call_args[0][0]
    assert cfg["enableRateLimit"] is True
    assert cfg["apiKey"] == "key123"
    assert cfg["secret"] == "sec123"
    if exchange_id == "okx":
        assert cfg["password"] == "pass"
    mock_instance.set_sandbox_mode.assert_called_once_with(True)


@pytest.mark.parametrize("exchange_id", ADAPTER.SUPPORTED_EXCHANGES)
def test_ccxt_adapter_operations_across_all_exchanges(exchange_id):
    """All adapter operations normalize responses identically across all 5 exchanges."""
    mock_client = MagicMock()
    mock_client.fetch_ticker.return_value = {
        "symbol": "BTC/USDT",
        "last": 64250.5,
        "bid": 64250.0,
        "ask": 64251.0,
        "high": 65000.0,
        "low": 63000.0,
        "baseVolume": 1234.56,
        "timestamp": 1700000000000,
    }
    mock_client.fetch_ohlcv.return_value = [
        [1700000000000, 64000.0, 64300.0, 63900.0, 64200.0, 120.5],
        [1700003600000, 64200.0, 64500.0, 64100.0, 64450.0, 145.0],
    ]
    mock_client.markets = {}
    mock_client.load_markets.return_value = {
        "BTC/USDT": {
            "base": "BTC",
            "quote": "USDT",
            "active": True,
            "limits": {
                "amount": {"min": 0.0001, "max": 100.0},
                "price": {"min": 0.01, "max": 1000000.0},
                "cost": {"min": 10.0, "max": None},
            },
            "precision": {"amount": 4, "price": 2},
        }
    }
    mock_client.fetch_balance.return_value = {
        "free": {"USDT": 1500.0, "BTC": 0.25, "ETH": 0.0},
        "used": {"USDT": 100.0, "BTC": 0.0},
        "total": {"USDT": 1600.0, "BTC": 0.25},
    }
    mock_client.create_order.return_value = {
        "id": "ord-999",
        "symbol": "BTC/USDT",
        "side": "buy",
        "type": "market",
        "status": "closed",
        "amount": 0.05,
        "filled": 0.05,
        "price": 64250.5,
        "average": 64250.5,
    }

    adapter = ADAPTER.get_exchange_adapter(
        exchange_id=exchange_id,
        sandbox=True,
        exchange_client=mock_client,
    )

    mock_client.set_sandbox_mode.assert_called_once_with(True)

    ticker = adapter.fetch_ticker("BTCUSDT")
    assert ticker["exchange"] == exchange_id
    assert ticker["symbol"] == "BTC/USDT"
    assert ticker["last"] == 64250.5
    assert ticker["volume"] == 1234.56

    ohlcv = adapter.fetch_ohlcv("BTC", timeframe="1h", limit=2)
    assert isinstance(ohlcv, pd.DataFrame)
    assert len(ohlcv) == 2
    assert list(ohlcv.columns) == [
        "Open Time",
        "Open Price",
        "High Price",
        "Low Price",
        "Close Price",
        "Volume",
    ]
    assert ohlcv["Close Price"].iloc[-1] == pytest.approx(64450.0)

    limits = adapter.get_market_limits("BTC/USDT")
    mock_client.load_markets.assert_called_once()
    assert limits["min_amount"] == 0.0001
    assert limits["min_cost"] == 10.0
    assert limits["amount_precision"] == 4

    balance = adapter.fetch_balance()
    assert balance["free"] == {"USDT": 1500.0, "BTC": 0.25}
    assert "ETH" not in balance["free"]
    assert balance["total"]["USDT"] == 1600.0

    order = adapter.create_order("BTCUSDT", side="BUY", order_type="market", amount=0.05)
    mock_client.create_order.assert_called_once_with("BTC/USDT", "market", "buy", 0.05)
    assert order["id"] == "ord-999"
    assert order["side"] == "buy"
    assert order["status"] == "closed"


def test_create_order_limit_and_validation():
    """Limit orders forward price, and invalid order inputs raise ValueError."""
    mock_client = MagicMock()
    mock_client.create_order.return_value = {"id": "lim-1", "status": "open"}
    adapter = ADAPTER.CCXTExchangeAdapter(exchange_id="bybit", exchange_client=mock_client)

    res = adapter.create_order("ETH", side="SELL", order_type="limit", amount=1.5, price=3200.0)
    mock_client.create_order.assert_called_once_with("ETH/USDT", "limit", "sell", 1.5, 3200.0)
    assert res["id"] == "lim-1"

    with pytest.raises(ValueError, match="side"):
        adapter.create_order("ETH", side="HOLD", amount=1.0)
    with pytest.raises(ValueError, match="type"):
        adapter.create_order("ETH", side="buy", order_type="stop", amount=1.0)
    with pytest.raises(ValueError, match="amount"):
        adapter.create_order("ETH", side="buy", order_type="market", amount=0.0)
    with pytest.raises(ValueError, match="positive price"):
        adapter.create_order("ETH", side="buy", order_type="limit", amount=1.0, price=None)
# endregion
