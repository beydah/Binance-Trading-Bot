"""Static async unit tests for the Binance Trading Bot MCP server."""

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.mcp.server import mcp

pytestmark = pytest.mark.static

EXPECTED_TOOLS = {
    "get_bot_status",
    "analyze_market",
    "interpret_signal_with_gemini",
    "run_strategy_backtest",
    "get_wallet_balances",
    "manage_coinlist",
    "place_spot_order",
    "manage_stop_loss",
    "place_oco_order",
    "get_pnl_ledger",
    "get_risk_status",
    "reset_circuit_breaker",
    "calculate_portfolio_var",
    "manage_websocket_streams",
    "optimize_strategy_parameters",
    "list_supported_exchanges",
    "get_telemetry_summary",
}


def _parse_tool_result(result: Any) -> dict[str, Any]:
    """Extract JSON dict payload from an MCP CallToolResult."""
    assert result.is_error is False
    if getattr(result, "structured_content", None) is not None:
        return dict(result.structured_content)
    assert result.content, "Expected non-empty content from call_tool"
    text = result.content[0].text
    return json.loads(text)


async def test_mcp_lists_all_seventeen_expected_tools() -> None:
    """mcp.list_tools() must expose all 17 expected trading, telemetry, optimization, exchange, risk, ledger, and stream tools."""
    tools = await mcp.list_tools()
    tool_names = {tool.name for tool in tools}
    assert len(tool_names) == 17
    assert tool_names == EXPECTED_TOOLS


async def test_mcp_call_get_bot_status() -> None:
    """get_bot_status returns runtime state and readiness flags without exposing secrets."""
    with (
        patch("src.mcp.server.storage.load_coinlist", return_value=["BTC", "ETH"]),
        patch("src.mcp.server.binance_service.F_Get_Binance", return_value=object()),
        patch("src.mcp.server.handlers.STATE.is_trading", True),
        patch("src.mcp.server.handlers.STATE.write_mode", None),
    ):
        result = await mcp.call_tool("get_bot_status", {})

    payload = _parse_tool_result(result)
    assert payload["status"] == "ok"
    assert payload["server"] == "Binance Trading Bot"
    assert payload["is_trading"] is True
    assert payload["binance_connected"] is True
    assert payload["coinlist_count"] == 2


async def test_mcp_call_analyze_market() -> None:
    """analyze_market delegates to market_data_service.analyze_coin."""
    mock_analysis = {
        "symbol": "BTCUSDT",
        "coin": "BTC",
        "interval": "4h",
        "candles_count": 250,
        "price": 65000.0,
        "change_pct": 3.2,
        "signal": "BUY",
        "signal_score": 1,
        "golden_five": [4, 1],
        "indicators": {"rsi": 28.4},
    }
    with patch(
        "src.mcp.server.market_data_service.analyze_coin",
        return_value=mock_analysis,
    ) as mock_analyze:
        result = await mcp.call_tool("analyze_market", {"symbol": "BTC", "interval": "4h"})

    mock_analyze.assert_called_once_with("BTC", interval="4h")
    payload = _parse_tool_result(result)
    assert payload["symbol"] == "BTCUSDT"
    assert payload["interval"] == "4h"
    assert payload["signal"] == "BUY"
    assert payload["price"] == 65000.0


async def test_mcp_call_run_strategy_backtest() -> None:
    """run_strategy_backtest delegates to strategy.run_backtest with custom parameters."""
    mock_backtest = {
        "symbol": "ETHUSDT",
        "period": "1h",
        "initial_capital": 2000.0,
        "monthly_addition": 250.0,
        "total_invested": 3000.0,
        "final_equity": 3600.0,
        "roi_pct": 20.0,
        "total_trades": 12,
        "buy_trades": 6,
        "sell_trades": 6,
        "win_rate_pct": 66.67,
        "max_drawdown_pct": 8.5,
        "sharpe_ratio": 1.42,
    }
    with patch(
        "src.mcp.server.strategy.run_backtest",
        return_value=mock_backtest,
    ) as mock_run:
        result = await mcp.call_tool(
            "run_strategy_backtest",
            {
                "symbol": "ETH",
                "period": "1h",
                "initial_capital": 2000.0,
                "monthly_addition": 250.0,
            },
        )

    mock_run.assert_called_once_with(
        coin="ETH",
        period="1h",
        initial_capital=2000.0,
        monthly_addition=250.0,
    )
    payload = _parse_tool_result(result)
    assert payload["symbol"] == "ETHUSDT"
    assert payload["roi_pct"] == 20.0
    assert payload["total_trades"] == 12


async def test_mcp_call_interpret_signal_with_gemini() -> None:
    """interpret_signal_with_gemini delegates to gemini_service.evaluate_coin_signal."""
    mock_eval = {
        "analysis": {"symbol": "SOLUSDT", "signal": "BUY"},
        "ai_signal": {
            "symbol": "SOLUSDT",
            "interval": "1h",
            "action": "BUY",
            "confidence": 0.85,
            "risk_level": "MEDIUM",
            "suggested_position_pct": 20.0,
            "stop_loss_price": 140.0,
            "take_profit_price": 165.0,
            "rationale": "Strong bullish trend alignment.",
            "key_factors": ["Golden Five bullish"],
            "risk_warnings": ["Watch volatility"],
        },
        "execution": {"executed": True, "order_id": "555", "stop_loss_placed": True},
    }
    with patch(
        "src.mcp.server.gemini_service.evaluate_coin_signal",
        return_value=mock_eval,
    ) as mock_gemini:
        result = await mcp.call_tool(
            "interpret_signal_with_gemini",
            {
                "symbol": "SOL",
                "interval": "1h",
                "execute": True,
                "usdt_amount": 150.0,
            },
        )

    mock_gemini.assert_called_once_with(
        symbol="SOL",
        interval="1h",
        execute=True,
        usdt_amount=150.0,
    )
    payload = _parse_tool_result(result)
    assert payload["ai_signal"]["action"] == "BUY"
    assert payload["execution"]["executed"] is True
    assert payload["execution"]["order_id"] == "555"


async def test_mcp_call_place_spot_order() -> None:
    """place_spot_order delegates to trading_service.place_market_order."""
    mock_order = {
        "success": True,
        "symbol": "BTCUSDT",
        "side": "BUY",
        "quantity": "0.002",
        "price": 65000.0,
        "usdt_amount": 130.0,
        "order_id": "9001",
        "status": "FILLED",
    }
    with patch(
        "src.mcp.server.trading_service.place_market_order",
        return_value=mock_order,
    ) as mock_place:
        result = await mcp.call_tool(
            "place_spot_order",
            {
                "symbol": "BTC",
                "side": "BUY",
                "usdt_amount": 130.0,
            },
        )

    mock_place.assert_called_once_with(
        coin="BTC",
        side="BUY",
        quantity=None,
        usdt_amount=130.0,
    )
    payload = _parse_tool_result(result)
    assert payload["success"] is True
    assert payload["symbol"] == "BTCUSDT"
    assert payload["order_id"] == "9001"


async def test_mcp_call_wallet_coinlist_and_stop_loss() -> None:
    """Verify wallet balance formatting, coinlist CRUD, and stop-loss management tools."""
    wallet_df = pd.DataFrame(
        [
            {"Coin": "BTC", "Balance": 0.5, "USDT Balance": 32500.0},
            {"Coin": "USDT", "Balance": 500.0, "USDT Balance": 500.0},
        ]
    )
    with patch("src.mcp.server.market_data_service.update_wallet", return_value=wallet_df):
        wallet_res = _parse_tool_result(await mcp.call_tool("get_wallet_balances", {}))
    assert wallet_res["count"] == 2
    assert wallet_res["total_usdt"] == 33000.0

    with (
        patch("src.mcp.server.storage.load_coinlist", return_value=["BTC", "ETH"]),
        patch("src.mcp.server.storage.append_coinlist") as mock_append,
        patch("src.mcp.server.storage.save_coinlist") as mock_save,
    ):
        add_res = _parse_tool_result(
            await mcp.call_tool("manage_coinlist", {"action": "add", "symbol": "SOLUSDT"})
        )
        assert add_res["success"] is True
        assert add_res["symbol"] == "SOL"
        mock_append.assert_called_once_with("SOL")

        rem_res = _parse_tool_result(
            await mcp.call_tool("manage_coinlist", {"action": "remove", "symbol": "ETH"})
        )
        assert rem_res["success"] is True
        assert rem_res["removed"] is True
        mock_save.assert_called_once_with(["BTC"])

    with (
        patch("src.mcp.server.trading_service.place_stop_loss", return_value=True) as mock_place_sl,
        patch("src.mcp.server.trading_service.remove_stop_loss", return_value=True) as mock_cancel_sl,
    ):
        sl_place = _parse_tool_result(
            await mcp.call_tool("manage_stop_loss", {"symbol": "BTCUSDT", "action": "place"})
        )
        assert sl_place == {"action": "place", "symbol": "BTCUSDT", "coin": "BTC", "success": True}
        mock_place_sl.assert_called_once_with("BTC")

        sl_cancel = _parse_tool_result(
            await mcp.call_tool("manage_stop_loss", {"symbol": "BTC", "action": "cancel"})
        )
        assert sl_cancel == {"action": "cancel", "symbol": "BTCUSDT", "coin": "BTC", "success": True}
        mock_cancel_sl.assert_called_once_with("BTC")


async def test_mcp_tool_validation_edge_cases() -> None:
    """Verify invalid actions and missing symbols return structured errors cleanly."""
    with patch("src.mcp.server.storage.load_coinlist", return_value=["BTC"]):
        bad_action = _parse_tool_result(
            await mcp.call_tool("manage_coinlist", {"action": "purge"})
        )
        assert bad_action["success"] is False
        assert "Unsupported action" in bad_action["error"]

        missing_sym = _parse_tool_result(
            await mcp.call_tool("manage_coinlist", {"action": "add", "symbol": None})
        )
        assert missing_sym["success"] is False
        assert "symbol is required" in missing_sym["error"]

        not_found = _parse_tool_result(
            await mcp.call_tool("manage_coinlist", {"action": "remove", "symbol": "DOGE"})
        )
        assert not_found["success"] is False
        assert not_found["removed"] is False

    bad_sl = _parse_tool_result(
        await mcp.call_tool("manage_stop_loss", {"symbol": "BTC", "action": "invalid"})
    )
    assert bad_sl["success"] is False
    assert "Unsupported action" in bad_sl["error"]


async def test_mcp_call_wave2_oco_ledger_risk_and_streams() -> None:
    """Verify the 5 Wave 2 MCP tools: OCO, PnL ledger, risk status/reset, and WebSocket streams."""
    with patch(
        "src.mcp.server.trading_service.place_oco_order",
        return_value={
            "success": True,
            "symbol": "BTCUSDT",
            "order_type": "OCO",
            "order_list_id": "501",
            "trailing_delta_bips": 200,
        },
    ) as mock_oco:
        oco_res = _parse_tool_result(
            await mcp.call_tool(
                "place_oco_order",
                {
                    "symbol": "BTC",
                    "quantity": 0.05,
                    "take_profit_price": 70000.0,
                    "stop_price": 62000.0,
                    "trailing_delta_bips": 200,
                },
            )
        )
    mock_oco.assert_called_once_with(
        coin="BTC",
        quantity=0.05,
        take_profit_price=70000.0,
        take_profit_pct=None,
        stop_price=62000.0,
        trailing_delta_bips=200,
    )
    assert oco_res["success"] is True
    assert oco_res["order_list_id"] == "501"

    sample_summary = {
        "days": 30,
        "trades_count": 3,
        "winning_trades": 2,
        "losing_trades": 1,
        "win_rate_pct": 66.67,
        "gross_pnl_usdt": 210.0,
        "total_fees_usdt": 3.0,
        "net_pnl_usdt": 207.0,
        "open_positions_count": 1,
        "by_symbol": {},
    }
    with (
        patch("src.mcp.server.ledger.get_pnl_summary", return_value=sample_summary),
        patch("src.mcp.server.ledger.get_positions", return_value=[{"symbol": "ETHUSDT"}]),
        patch("src.mcp.server.ledger.get_recent_orders", return_value=[{"id": 10}]) as mock_recent,
    ):
        ledger_res = _parse_tool_result(
            await mcp.call_tool("get_pnl_ledger", {"days": 30, "include_orders": True})
        )
    mock_recent.assert_called_once_with(limit=50)
    assert ledger_res["net_pnl_usdt"] == 207.0
    assert len(ledger_res["open_positions"]) == 1
    assert len(ledger_res["recent_orders"]) == 1

    with patch(
        "src.mcp.server.RISK_MANAGER.get_risk_status",
        return_value={"state": "ACTIVE", "circuit_breaker_tripped": False},
    ):
        risk_res = _parse_tool_result(await mcp.call_tool("get_risk_status", {}))
    assert risk_res["state"] == "ACTIVE"

    with patch(
        "src.mcp.server.RISK_MANAGER.reset_circuit_breaker",
        return_value={"state": "ACTIVE", "circuit_breaker_tripped": False},
    ) as mock_reset:
        reset_res = _parse_tool_result(
            await mcp.call_tool("reset_circuit_breaker", {"current_equity_usdt": 8500.0})
        )
    mock_reset.assert_called_once_with(current_equity_usdt=8500.0)
    assert reset_res["state"] == "ACTIVE"

    sample_var = {
        "symbols": ["BTCUSDT", "ETHUSDT"],
        "portfolio_value_usdt": 10000.0,
        "horizon_days": 1,
        "parametric": {"var_95_pct": 4.2, "var_95_usdt": 420.0},
        "historical": {"var_95_pct": 4.5, "var_95_usdt": 450.0},
        "diversification_benefit_pct": 11.5,
    }
    with patch(
        "src.mcp.server.RISK_MANAGER.calculate_portfolio_var",
        return_value=sample_var,
    ) as mock_var:
        var_res = _parse_tool_result(
            await mcp.call_tool(
                "calculate_portfolio_var",
                {
                    "symbols": ["BTCUSDT", "ETHUSDT"],
                    "portfolio_value_usdt": 10000.0,
                    "horizon_days": 1,
                    "period": "1d",
                    "lookback_bars": 120,
                },
            )
        )
    mock_var.assert_called_once_with(
        symbols=["BTCUSDT", "ETHUSDT"],
        weights=None,
        portfolio_value_usdt=10000.0,
        horizon_days=1,
        period="1d",
        lookback_bars=120,
        price_series_by_symbol=None,
    )
    assert var_res["parametric"]["var_95_pct"] == 4.2
    assert var_res["diversification_benefit_pct"] == 11.5

    with (
        patch("src.mcp.server.websocket_service.get_stream_status", return_value={"running": False}),
        patch(
            "src.mcp.server.websocket_service.start_streams",
            return_value={"running": True, "mode": "public"},
        ) as mock_ws_start,
        patch(
            "src.mcp.server.websocket_service.stop_streams",
            return_value={"running": False, "mode": "stopped"},
        ) as mock_ws_stop,
    ):
        ws_status = _parse_tool_result(
            await mcp.call_tool("manage_websocket_streams", {"action": "status"})
        )
        assert ws_status["running"] is False

        ws_start = _parse_tool_result(
            await mcp.call_tool(
                "manage_websocket_streams",
                {"action": "start", "symbols": ["BTC", "ETH"], "interval": "5m"},
            )
        )
        mock_ws_start.assert_called_once_with(symbols=["BTC", "ETH"], interval="5m")
        assert ws_start["running"] is True

        ws_stop = _parse_tool_result(
            await mcp.call_tool("manage_websocket_streams", {"action": "stop"})
        )
        mock_ws_stop.assert_called_once_with()
        assert ws_stop["mode"] == "stopped"

        ws_bad = _parse_tool_result(
            await mcp.call_tool("manage_websocket_streams", {"action": "restart"})
        )
        assert ws_bad["success"] is False
        assert "Unsupported action" in ws_bad["error"]


async def test_mcp_call_optimize_strategy_parameters_and_exchanges() -> None:
    """Verify the 2 Wave 1 MCP tools: optimize_strategy_parameters and list_supported_exchanges."""
    mock_optimizer = MagicMock()
    mock_optimizer.run_walk_forward_optimization.return_value = {
        "symbol": "BTCUSDT",
        "period": "4h",
        "in_sample_bars": 120,
        "out_of_sample_bars": 40,
        "initial_capital": 2500.0,
        "out_of_sample_roi_pct": 14.25,
        "folds_count": 4,
    }
    with patch("src.mcp.server.optimizer", mock_optimizer):
        opt_res = _parse_tool_result(
            await mcp.call_tool(
                "optimize_strategy_parameters",
                {
                    "symbol": "BTC",
                    "period": "4h",
                    "in_sample_bars": 120,
                    "out_of_sample_bars": 40,
                    "initial_capital": 2500.0,
                },
            )
        )
    mock_optimizer.run_walk_forward_optimization.assert_called_once_with(
        symbol="BTC",
        period="4h",
        in_sample_bars=120,
        out_of_sample_bars=40,
        initial_capital=2500.0,
    )
    assert opt_res["out_of_sample_roi_pct"] == 14.25
    assert opt_res["folds_count"] == 4

    mock_adapter_module = MagicMock()
    mock_adapter_module.list_supported_exchanges.return_value = [
        {"id": "binance", "name": "Binance"},
        {"id": "kraken", "name": "Kraken"},
    ]
    mock_adapter = MagicMock()
    mock_adapter.fetch_ticker.return_value = {
        "symbol": "ETHUSDT",
        "last": 3450.0,
    }
    mock_adapter_module.get_exchange_adapter.return_value = mock_adapter

    with patch("src.mcp.server.exchange_adapter", mock_adapter_module):
        list_res = _parse_tool_result(await mcp.call_tool("list_supported_exchanges", {}))
        ticker_res = _parse_tool_result(
            await mcp.call_tool(
                "list_supported_exchanges",
                {"exchange_id": "binance", "symbol": "ETHUSDT"},
            )
        )

    mock_adapter_module.list_supported_exchanges.assert_called_once_with()
    assert list_res["count"] == 2
    assert list_res["exchanges"][0]["id"] == "binance"

    mock_adapter_module.get_exchange_adapter.assert_called_once_with("binance")
    mock_adapter.fetch_ticker.assert_called_once_with("ETHUSDT")
    assert ticker_res["exchange_id"] == "binance"
    assert ticker_res["last"] == 3450.0


async def test_mcp_call_get_telemetry_summary() -> None:
    """get_telemetry_summary returns the structured telemetry snapshot."""
    sample_snapshot = {
        "metrics_enabled": True,
        "service_name": "binance-trading-bot",
        "otlp_configured": False,
        "otlp_active": False,
        "metrics": {},
        "recent_spans": [],
        "span_count": 0,
    }
    with patch(
        "src.mcp.server.telemetry.get_telemetry_snapshot",
        return_value=sample_snapshot,
    ) as mock_snap:
        res = _parse_tool_result(await mcp.call_tool("get_telemetry_summary", {}))
    mock_snap.assert_called_once_with()
    assert res["service_name"] == "binance-trading-bot"
    assert res["metrics_enabled"] is True


def test_mcp_server_cli_transports() -> None:
    """Verify MCP server CLI dispatches stdio and streamable-http transports."""
    from src.mcp import server as mcp_server

    with patch.object(mcp_server.mcp, "run") as mock_run:
        mcp_server.main([])
        mock_run.assert_called_once_with(transport="stdio")

    with patch.object(mcp_server.mcp, "run") as mock_run:
        mcp_server.main(["--transport", "streamable-http", "--host", "127.0.0.1", "--port", "9001"])
        mock_run.assert_called_once_with(
            transport="streamable-http",
            host="127.0.0.1",
            port=9001,
        )


def test_unified_cli_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify src.main dispatches all, api, bot, and mcp modes without live network calls."""
    from src import main as app_main
    from src.config import get_settings

    get_settings.cache_clear()

    # --mode mcp
    with patch.object(app_main.mcp, "run") as mock_mcp_run:
        app_main.main(["--mode", "mcp"])
        mock_mcp_run.assert_called_once_with(transport="stdio")

    # --mode bot
    with patch.object(app_main.BOT, "run") as mock_bot_run:
        app_main.main(["--mode", "bot"])
        mock_bot_run.assert_called_once_with()

    # --mode api
    with patch.object(app_main.uvicorn, "run") as mock_uvicorn_run:
        app_main.main(["--mode", "api", "--host", "127.0.0.1", "--port", "8123"])
        mock_uvicorn_run.assert_called_once_with(app_main.app, host="127.0.0.1", port=8123)

    # --mode all without telegram enabled
    monkeypatch.setenv("ENABLE_TELEGRAM_BOT", "false")
    monkeypatch.setenv("TELEGRAM_TOKEN", "")
    monkeypatch.setenv("ENABLE_WEBSOCKET", "false")
    get_settings.cache_clear()
    with (
        patch.object(app_main.uvicorn, "run") as mock_uvicorn_run,
        patch("src.main.threading.Thread") as mock_thread,
        patch.object(app_main.STREAM_MANAGER, "start") as mock_ws_start,
    ):
        app_main.main(["--mode", "all", "--host", "0.0.0.0", "--port", "8000"])
        mock_thread.assert_not_called()
        mock_ws_start.assert_not_called()
        mock_uvicorn_run.assert_called_once_with(app_main.app, host="0.0.0.0", port=8000)

    # --mode all with telegram and websocket enabled
    monkeypatch.setenv("ENABLE_TELEGRAM_BOT", "true")
    monkeypatch.setenv("TELEGRAM_TOKEN", "dummy-telegram-token")
    monkeypatch.setenv("ENABLE_WEBSOCKET", "true")
    get_settings.cache_clear()
    with (
        patch.object(app_main.uvicorn, "run") as mock_uvicorn_run,
        patch("src.main.threading.Thread") as mock_thread,
        patch.object(app_main.STREAM_MANAGER, "start") as mock_ws_start,
        patch.object(app_main.STREAM_MANAGER, "stop") as mock_ws_stop,
    ):
        app_main.main(["--mode", "all"])
        mock_thread.assert_called_once_with(
            target=app_main.BOT.run,
            name="telegram-bot",
            daemon=True,
        )
        mock_thread.return_value.start.assert_called_once_with()
        mock_ws_start.assert_called_once_with()
        mock_ws_stop.assert_called_once_with()
        mock_uvicorn_run.assert_called_once()
    get_settings.cache_clear()

