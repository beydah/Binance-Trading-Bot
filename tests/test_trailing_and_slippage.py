"""Static tests for trailing stop-loss, descending trailing-buy, slippage, and API/MCP wiring."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.constants import BINANCE_COMISSION_RATE, STOP_LOSS_RATE
from src.mcp.server import mcp
from src.trading import optimizer as OPT
from src.trading import strategy as STRATEGY

pytestmark = pytest.mark.static


def _make_ohlc_df(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    """Build an OHLC DataFrame from `(open, high, low, close)` tuples."""
    dates = pd.date_range("2026-01-01", periods=len(rows), freq="4h")
    return pd.DataFrame(
        {
            "Open Time": dates,
            "Open Price": [r[0] for r in rows],
            "High Price": [r[1] for r in rows],
            "Low Price": [r[2] for r in rows],
            "Close Price": [r[3] for r in rows],
        }
    )


def _make_oscillating_ohlcv(bars: int = 360) -> pd.DataFrame:
    """Build deterministic oscillating OHLCV candles that generate multiple trades."""
    return OPT.generate_synthetic_candles(symbol="BTCUSDT", period="4h", bars=bars, seed=17)


def test_defaults_and_backward_compatibility() -> None:
    """Recommended constants exist and smart_execution=False preserves baseline behavior."""
    assert STRATEGY.DEFAULT_RECOMMENDED_TRAILING_STOP_PCT == 8.0
    assert STRATEGY.DEFAULT_RECOMMENDED_TRAILING_BUY_PCT == 0.75
    assert STRATEGY.DEFAULT_RECOMMENDED_ENTRY_DELAY_BARS == 3

    df = _make_oscillating_ohlcv(bars=320)
    baseline = STRATEGY.run_backtest(
        coin="BTC",
        period="4h",
        initial_capital=1000.0,
        monthly_addition=0.0,
        candles_df=df,
    )
    assert baseline["slippage_bps"] == 0.0
    assert baseline["trailing_stop_pct"] == 0.0
    assert baseline["trailing_buy_pct"] == 0.0
    assert baseline["entry_delay_bars"] == 3
    assert baseline["trailing_stop_exits"] == 0
    assert baseline["avg_entry_improvement_bps"] == 0.0

    # Close-only DataFrame still runs cleanly with smart_execution=True.
    close_only_df = df[["Open Time", "Close Price"]].copy()
    smart = STRATEGY.run_backtest(
        coin="BTC",
        period="4h",
        initial_capital=1000.0,
        monthly_addition=0.0,
        candles_df=close_only_df,
        smart_execution=True,
    )
    assert smart["trailing_stop_pct"] == STRATEGY.DEFAULT_RECOMMENDED_TRAILING_STOP_PCT
    assert smart["trailing_buy_pct"] == STRATEGY.DEFAULT_RECOMMENDED_TRAILING_BUY_PCT
    assert smart["entry_delay_bars"] == STRATEGY.DEFAULT_RECOMMENDED_ENTRY_DELAY_BARS


def test_conservative_intrabar_ordering_and_gap_down_stop() -> None:
    """Stop check executes before peak high update and exits at min(open, stop) on gap-downs."""
    # Bars 0..1 are warmup (warmup=1 when len <= 161).
    # Bar 2: BUY signal at Close=100 -> stop initialized at 100 * 0.95 = 95.0.
    # Bar 3: Open=100, High=120, Low=96, Close=118 -> Low(96) > 95 so NOT stopped out;
    #        afterwards peak updates to 120 -> stop ratchets to 120 * 0.95 = 114.0.
    # Bar 4: Gap-down Open=90, High=115, Low=89, Close=110 -> stopped out at min(90, 114) = 90.0.
    df = _make_ohlc_df(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 120.0, 96.0, 118.0),
            (90.0, 115.0, 89.0, 110.0),
        ]
    )
    signals = iter([0, 1, 0, 0])

    with (
        patch("src.trading.strategy.IND.F_Golden_Five_Test", return_value=[]),
        patch("src.trading.strategy.IND.F_Golden_Five_Signal", side_effect=lambda _: next(signals)),
    ):
        res = STRATEGY.run_backtest(
            coin="BTC",
            period="4h",
            initial_capital=1000.0,
            monthly_addition=0.0,
            candles_df=df,
            trailing_stop_pct=5.0,
            trailing_buy_pct=0.0,
            slippage_bps=0.0,
        )

    fee = float(BINANCE_COMISSION_RATE)
    expected_equity = (1000.0 / 100.0 * fee) * 90.0 * fee
    assert res["buy_trades"] == 1
    assert res["sell_trades"] == 1
    assert res["trailing_stop_exits"] == 1
    assert res["final_equity"] == pytest.approx(round(expected_equity, 2), abs=0.02)


def test_ratchet_trailing_stop_never_lowers_and_check_stop_loss() -> None:
    """Trailing stop ratchets strictly upward in both backtest and live check_stop_loss."""
    # Backtest: Bar 2 enters at 100 (stop=95). Bar 3 rallies to High=120 (stop=114).
    # Bar 4 pulls back with High=116, Low=114.5 (still > 114 -> stop remains 114, NOT lowered).
    # Bar 5 drops to Open=115, High=116, Low=113.5 <= 114 -> exits at min(115, 114) = 114.
    df = _make_ohlc_df(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 120.0, 99.0, 118.0),
            (118.0, 116.0, 114.5, 115.0),
            (115.0, 116.0, 113.5, 114.0),
        ]
    )
    signals = iter([0, 1, 0, 0, 0])

    with (
        patch("src.trading.strategy.IND.F_Golden_Five_Test", return_value=[]),
        patch("src.trading.strategy.IND.F_Golden_Five_Signal", side_effect=lambda _: next(signals)),
    ):
        res = STRATEGY.run_backtest(
            coin="ETH",
            period="4h",
            initial_capital=1000.0,
            monthly_addition=0.0,
            candles_df=df,
            trailing_stop_pct=5.0,
            trailing_buy_pct=0.0,
        )

    fee = float(BINANCE_COMISSION_RATE)
    expected_equity = (1000.0 / 100.0 * fee) * 114.0 * fee
    assert res["trailing_stop_exits"] == 1
    assert res["final_equity"] == pytest.approx(round(expected_equity, 2), abs=0.02)

    # Live check_stop_loss strictly ratchets upward only.
    with patch("src.trading.strategy.EXECUTE") as mock_exec:
        # new_stop = 110 * STOP_LOSS_RATE (107.8) > 100 -> updates stop loss
        assert STRATEGY.check_stop_loss("BTC", 110.0, 100.0) is False
        mock_exec.remove_stop_loss.assert_called_once_with("BTC")
        mock_exec.place_stop_loss.assert_called_once_with("BTC")

        mock_exec.reset_mock()
        # new_stop = 101 * STOP_LOSS_RATE (98.98) <= 100 and 101 > 100 -> keeps existing stop
        assert STRATEGY.check_stop_loss("BTC", 101.0, 100.0) is False
        mock_exec.remove_stop_loss.assert_not_called()
        mock_exec.place_stop_loss.assert_not_called()

        mock_exec.reset_mock()
        # price <= stop_price -> triggered
        assert STRATEGY.check_stop_loss("BTC", 99.0, 100.0) is True
        mock_exec.remove_stop_loss.assert_called_once_with("BTC")
        mock_exec.place_stop_loss.assert_not_called()
        assert STOP_LOSS_RATE > 0


def test_descending_trailing_buy_rebound_and_final_delay_confirmation() -> None:
    """Descending trailing-buy enters cheaper on rebound or confirms on the final delay bar."""
    # Case 1: Rebound trigger after dip
    # Bar 2: signal == 1, Close=100 -> PENDING_BUY, lowest=100, buy_trigger=102.0
    # Bar 3: O=99, H=99.5, L=92, C=93 -> H < 102, lowers lowest=92, buy_trigger=92*1.02=93.84
    # Bar 4: O=93.2, H=95.0, L=93.0, C=94.5 -> H(95) >= 93.84 -> fill at max(93.2, 93.84) = 93.84
    df_rebound = _make_ohlc_df(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (99.0, 99.5, 92.0, 93.0),
            (93.2, 95.0, 93.0, 94.5),
        ]
    )
    signals_1 = iter([0, 1, 0, 0])
    with (
        patch("src.trading.strategy.IND.F_Golden_Five_Test", return_value=[]),
        patch("src.trading.strategy.IND.F_Golden_Five_Signal", side_effect=lambda _: next(signals_1)),
    ):
        res_rebound = STRATEGY.run_backtest(
            coin="SOL",
            period="4h",
            initial_capital=1000.0,
            monthly_addition=0.0,
            candles_df=df_rebound,
            trailing_buy_pct=2.0,
            entry_delay_bars=3,
        )

    signals_1_base = iter([0, 1, 0, 0])
    with (
        patch("src.trading.strategy.IND.F_Golden_Five_Test", return_value=[]),
        patch("src.trading.strategy.IND.F_Golden_Five_Signal", side_effect=lambda _: next(signals_1_base)),
    ):
        res_immediate = STRATEGY.run_backtest(
            coin="SOL",
            period="4h",
            initial_capital=1000.0,
            monthly_addition=0.0,
            candles_df=df_rebound,
            trailing_buy_pct=0.0,
            entry_delay_bars=0,
        )

    assert res_rebound["buy_trades"] == 1
    expected_imp_bps = ((100.0 - 93.84) / 100.0) * 10000.0
    assert res_rebound["avg_entry_improvement_bps"] == pytest.approx(expected_imp_bps, rel=1e-4)
    assert res_rebound["final_equity"] > res_immediate["final_equity"]

    # Case 2: Final delay bar confirmation when no rebound trigger fires within delay window
    df_delay = _make_ohlc_df(
        [
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (100.0, 101.0, 99.0, 100.0),
            (99.0, 99.5, 98.5, 98.8),
            (98.8, 99.0, 98.0, 98.5),
        ]
    )
    signals_2 = iter([0, 1, 0, 0])
    with (
        patch("src.trading.strategy.IND.F_Golden_Five_Test", return_value=[]),
        patch("src.trading.strategy.IND.F_Golden_Five_Signal", side_effect=lambda _: next(signals_2)),
    ):
        res_delay = STRATEGY.run_backtest(
            coin="SOL",
            period="4h",
            initial_capital=1000.0,
            monthly_addition=0.0,
            candles_df=df_delay,
            trailing_buy_pct=5.0,
            entry_delay_bars=2,
        )

    assert res_delay["buy_trades"] == 1
    assert res_delay["avg_entry_improvement_bps"] == pytest.approx(150.0, rel=1e-4)


def test_slippage_bps_monotonicity_across_backtest_and_optimizer() -> None:
    """Increasing slippage_bps monotonically reduces final equity in strategy and optimizer."""
    df = _make_oscillating_ohlcv(bars=360)

    r0 = STRATEGY.run_backtest("BTC", "4h", 1000.0, 0.0, candles_df=df, slippage_bps=0.0)
    r10 = STRATEGY.run_backtest("BTC", "4h", 1000.0, 0.0, candles_df=df, slippage_bps=10.0)
    r50 = STRATEGY.run_backtest("BTC", "4h", 1000.0, 0.0, candles_df=df, slippage_bps=50.0)

    assert r0["total_trades"] > 0
    assert r0["final_equity"] >= r10["final_equity"] >= r50["final_equity"]
    assert r0["final_equity"] > r50["final_equity"]

    # Optimizer _simulate_strategy / _simulate_strategy_window and run_walk_forward_optimization
    closes = df["Close Price"].astype(float)
    from src.core import indicators as IND

    fast = IND.ema(closes, 12)
    slow = IND.sma(closes, 50)
    rsi_s = IND.rsi(closes, 14)

    sim0 = OPT._simulate_strategy(fast, slow, rsi_s, closes, 30.0, 70.0, "4h", 1000.0, slippage_bps=0.0)
    sim25 = OPT._simulate_strategy(fast, slow, rsi_s, closes, 30.0, 70.0, "4h", 1000.0, slippage_bps=25.0)
    assert sim0["total_trades"] > 0
    assert sim0["final_equity"] > sim25["final_equity"]

    wf0 = OPT.run_walk_forward_optimization(
        coin="BTC",
        period="4h",
        candles_df=df,
        param_grid={"fast_ma": [12], "slow_ma": [50], "rsi_buy": [30], "rsi_sell": [70]},
        in_sample_bars=160,
        out_of_sample_bars=60,
        slippage_bps=0.0,
    )
    wf30 = OPT.run_walk_forward_optimization(
        coin="BTC",
        period="4h",
        candles_df=df,
        param_grid={"fast_ma": [12], "slow_ma": [50], "rsi_buy": [30], "rsi_sell": [70]},
        in_sample_bars=160,
        out_of_sample_bars=60,
        slippage_bps=30.0,
    )
    assert wf30["slippage_bps"] == 30.0
    assert wf0["oos_final_equity"] >= wf30["oos_final_equity"]

    with pytest.raises(ValueError, match="non-negative"):
        STRATEGY.run_backtest("BTC", candles_df=df, slippage_bps=-1.0)
    with pytest.raises(ValueError, match="non-negative"):
        OPT.run_walk_forward_optimization("BTC", candles_df=df, slippage_bps=-5.0)


async def test_api_and_mcp_expose_and_forward_execution_params(tmp_path) -> None:
    """REST /backtest, /backtest/optimize and MCP tools expose smart execution and slippage params."""
    fake_settings = SimpleNamespace(
        binance_key="k",
        binance_secret="s",
        binance_testnet=True,
        gemini_api_key="g",
        gemini_model="gemini-3.8-flash",
        api_secret_key="",
        data_dir=str(tmp_path),
    )

    sample_bt = {
        "symbol": "BTCUSDT",
        "period": "4h",
        "initial_capital": 1000.0,
        "monthly_addition": 0.0,
        "total_invested": 1000.0,
        "final_equity": 1120.0,
        "roi_pct": 12.0,
        "total_trades": 4,
        "buy_trades": 2,
        "sell_trades": 2,
        "win_rate_pct": 50.0,
        "max_drawdown_pct": 6.0,
        "sharpe_ratio": 1.1,
        "slippage_bps": 10.0,
        "trailing_stop_pct": 8.0,
        "trailing_buy_pct": 0.75,
        "entry_delay_bars": 2,
        "trailing_stop_exits": 1,
        "avg_entry_improvement_bps": 45.0,
    }

    with (
        patch("src.api.app.get_settings", return_value=fake_settings),
        patch("src.api.routes.get_settings", return_value=fake_settings),
    ):
        app = create_app()
        with TestClient(app) as client:
            with patch("src.api.routes.strategy.run_backtest", return_value=sample_bt) as mock_bt:
                bt_resp = client.post(
                    "/api/v1/backtest",
                    json={
                        "symbol": "BTC",
                        "period": "4h",
                        "initial_capital": 1000.0,
                        "monthly_addition": 0.0,
                        "slippage_bps": 10.0,
                        "trailing_stop_pct": 8.0,
                        "trailing_buy_pct": 0.75,
                        "entry_delay_bars": 2,
                        "smart_execution": True,
                    },
                )
            assert bt_resp.status_code == 200
            mock_bt.assert_called_once_with(
                coin="BTC",
                period="4h",
                initial_capital=1000.0,
                monthly_addition=0.0,
                slippage_bps=10.0,
                trailing_stop_pct=8.0,
                trailing_buy_pct=0.75,
                entry_delay_bars=2,
                smart_execution=True,
            )
            assert bt_resp.json()["trailing_stop_exits"] == 1

            mock_opt = MagicMock()
            mock_opt.run_walk_forward_optimization.return_value = {"symbol": "BTCUSDT", "slippage_bps": 15.0}
            with patch("src.api.routes.optimizer", mock_opt):
                opt_resp = client.post(
                    "/api/v1/backtest/optimize",
                    json={
                        "symbol": "BTC",
                        "period": "4h",
                        "slippage_bps": 15.0,
                        "smart_execution": True,
                    },
                )
            assert opt_resp.status_code == 200
            mock_opt.run_walk_forward_optimization.assert_called_once_with(
                symbol="BTC",
                period="4h",
                in_sample_bars=160,
                out_of_sample_bars=60,
                initial_capital=1000.0,
                slippage_bps=15.0,
                smart_execution=True,
            )

    # Verify MCP tool count remains 17 and both tools forward parameters
    tools = await mcp.list_tools()
    assert len(tools) == 17

    with patch("src.mcp.server.strategy.run_backtest", return_value=sample_bt) as mock_mcp_bt:
        bt_tool_res = await mcp.call_tool(
            "run_strategy_backtest",
            {
                "symbol": "BTC",
                "period": "4h",
                "slippage_bps": 10.0,
                "trailing_stop_pct": 8.0,
                "trailing_buy_pct": 0.75,
                "entry_delay_bars": 2,
                "smart_execution": True,
            },
        )
    assert bt_tool_res.is_error is False
    mock_mcp_bt.assert_called_once_with(
        coin="BTC",
        period="4h",
        initial_capital=1000.0,
        monthly_addition=100.0,
        slippage_bps=10.0,
        trailing_stop_pct=8.0,
        trailing_buy_pct=0.75,
        entry_delay_bars=2,
        smart_execution=True,
    )

    mock_mcp_opt = MagicMock()
    mock_mcp_opt.run_walk_forward_optimization.return_value = {"symbol": "BTCUSDT", "slippage_bps": 12.0}
    with patch("src.mcp.server.optimizer", mock_mcp_opt):
        opt_tool_res = await mcp.call_tool(
            "optimize_strategy_parameters",
            {
                "symbol": "BTC",
                "period": "4h",
                "slippage_bps": 12.0,
                "smart_execution": True,
            },
        )
    assert opt_tool_res.is_error is False
    parsed = (
        dict(opt_tool_res.structured_content)
        if getattr(opt_tool_res, "structured_content", None) is not None
        else json.loads(opt_tool_res.content[0].text)
    )
    assert parsed["slippage_bps"] == 12.0
    mock_mcp_opt.run_walk_forward_optimization.assert_called_once_with(
        symbol="BTC",
        period="4h",
        in_sample_bars=160,
        out_of_sample_bars=60,
        initial_capital=1000.0,
        slippage_bps=12.0,
        smart_execution=True,
    )
