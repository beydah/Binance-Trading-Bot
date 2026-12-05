"""Official Model Context Protocol (MCP) server for Binance Trading Bot."""

import argparse
import inspect
from typing import Any

from mcp.server.mcpserver import MCPServer

from src.ai import gemini_service
from src.bot import handlers
from src.config import get_settings
from src.data import ledger, storage
from src.services import binance_service, market_data_service, telemetry, trading_service, websocket_service
from src.trading import strategy
from src.trading.risk_manager import RISK_MANAGER

try:
    from src.trading import optimizer
except ImportError:  # pragma: no cover - optional when optimizer module is unavailable
    optimizer = None  # type: ignore[assignment]

try:
    from src.services import exchange_adapter
except ImportError:  # pragma: no cover - optional when exchange adapter module is unavailable
    exchange_adapter = None  # type: ignore[assignment]

mcp = MCPServer("Binance Trading Bot")


def _get_optimizer_module() -> Any:
    """Return the `src.trading.optimizer` module or raise RuntimeError if unavailable."""
    if optimizer is not None:
        return optimizer
    try:
        from src.trading import optimizer as imported_optimizer

        return imported_optimizer
    except ImportError as exc:
        raise RuntimeError("Walk-forward optimizer module is not available.") from exc


def _get_exchange_adapter_module() -> Any:
    """Return the `src.services.exchange_adapter` module or raise RuntimeError if unavailable."""
    if exchange_adapter is not None:
        return exchange_adapter
    try:
        from src.services import exchange_adapter as imported_adapter

        return imported_adapter
    except ImportError as exc:
        raise RuntimeError("Exchange adapter module is not available.") from exc


def _call_walk_forward_optimization(
    opt_mod: Any,
    *,
    symbol: str,
    period: str,
    in_sample_bars: int,
    out_of_sample_bars: int,
    initial_capital: float,
    execution_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke `run_walk_forward_optimization` supporting `symbol` or `coin` first arg."""
    fn = opt_mod.run_walk_forward_optimization
    kwargs: dict[str, Any] = {
        "period": period,
        "in_sample_bars": in_sample_bars,
        "out_of_sample_bars": out_of_sample_bars,
        "initial_capital": initial_capital,
    }
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}

    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if execution_kwargs:
        for key, value in execution_kwargs.items():
            if key in params or has_var_kw:
                kwargs[key] = value

    if "symbol" in params or has_var_kw or not params:
        kwargs = {"symbol": symbol, **kwargs}
    elif "coin" in params:
        kwargs = {"coin": symbol, **kwargs}
    else:
        kwargs = {"symbol": symbol, **kwargs}

    return fn(**kwargs)


def _normalize_coin(symbol: str) -> str:
    """Normalize a coin ticker or `<BASE>USDT` pair to its uppercase base asset."""
    cleaned = symbol.upper().strip()
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned[:-4]
    return cleaned


@mcp.tool()
def get_bot_status() -> dict[str, Any]:
    """Return current bot runtime status, trading loop state, and integration readiness."""
    active_settings = get_settings()
    coinlist = storage.load_coinlist()
    return {
        "status": "ok",
        "server": mcp.name,
        "is_trading": bool(handlers.STATE.is_trading),
        "write_mode": handlers.STATE.write_mode,
        "binance_connected": binance_service.F_Get_Binance() is not None,
        "binance_testnet": bool(active_settings.binance_testnet),
        "gemini_configured": bool((active_settings.gemini_api_key or "").strip()),
        "gemini_model": active_settings.gemini_model,
        "telegram_enabled": bool(
            active_settings.enable_telegram_bot and (active_settings.telegram_token or "").strip()
        ),
        "scheduler_enabled": bool(active_settings.enable_scheduler),
        "data_dir": active_settings.data_dir,
        "coinlist_count": len(coinlist),
    }


@mcp.tool()
def analyze_market(symbol: str, interval: str = "1h") -> dict[str, Any]:
    """Compute Golden Five and technical indicator analysis for a spot market symbol."""
    return market_data_service.analyze_coin(symbol, interval=interval)


@mcp.tool()
def interpret_signal_with_gemini(
    symbol: str,
    interval: str = "1h",
    execute: bool = False,
    usdt_amount: float | None = None,
) -> dict[str, Any]:
    """Evaluate a symbol using Gemini structured risk analysis and optionally execute spot orders."""
    return gemini_service.evaluate_coin_signal(
        symbol=symbol,
        interval=interval,
        execute=execute,
        usdt_amount=usdt_amount,
    )


@mcp.tool()
def run_strategy_backtest(
    symbol: str,
    period: str = "4h",
    initial_capital: float = 1000.0,
    monthly_addition: float = 100.0,
    slippage_bps: float = 0.0,
    trailing_stop_pct: float | None = None,
    trailing_buy_pct: float | None = None,
    entry_delay_bars: int = 3,
    smart_execution: bool = False,
) -> dict[str, Any]:
    """Run the Golden Five DCA strategy backtest on historical candles for a symbol."""
    extra_kwargs: dict[str, Any] = {}
    if slippage_bps != 0.0:
        extra_kwargs["slippage_bps"] = slippage_bps
    if trailing_stop_pct is not None:
        extra_kwargs["trailing_stop_pct"] = trailing_stop_pct
    if trailing_buy_pct is not None:
        extra_kwargs["trailing_buy_pct"] = trailing_buy_pct
    if entry_delay_bars != 3:
        extra_kwargs["entry_delay_bars"] = entry_delay_bars
    if smart_execution:
        extra_kwargs["smart_execution"] = smart_execution
    return strategy.run_backtest(
        coin=symbol,
        period=period,
        initial_capital=initial_capital,
        monthly_addition=monthly_addition,
        **extra_kwargs,
    )


@mcp.tool()
def get_wallet_balances() -> dict[str, Any]:
    """Synchronize Binance spot balances and return asset holdings with USDT valuations."""
    wallet = market_data_service.update_wallet()
    balances: list[dict[str, Any]] = []
    total_usdt = 0.0

    if wallet is not None:
        if hasattr(wallet, "iterrows"):
            if not wallet.empty:
                for _, row in wallet.iterrows():
                    coin = str(row["Coin"])
                    balance = float(row["Balance"])
                    usdt_balance = float(row["USDT Balance"])
                    total_usdt += usdt_balance
                    balances.append(
                        {
                            "coin": coin,
                            "balance": balance,
                            "usdt_balance": round(usdt_balance, 4),
                        }
                    )
        elif isinstance(wallet, list):
            for entry in wallet:
                if isinstance(entry, dict):
                    coin = str(entry.get("coin", entry.get("Coin", "")))
                    balance = float(entry.get("balance", entry.get("Balance", 0.0)))
                    usdt_balance = float(entry.get("usdt_balance", entry.get("USDT Balance", 0.0)))
                else:
                    coin = str(entry[0])
                    balance = float(entry[1])
                    usdt_balance = float(entry[2])
                total_usdt += usdt_balance
                balances.append(
                    {
                        "coin": coin,
                        "balance": balance,
                        "usdt_balance": round(usdt_balance, 4),
                    }
                )

    return {
        "balances": balances,
        "count": len(balances),
        "total_usdt": round(total_usdt, 4),
    }


@mcp.tool()
def manage_coinlist(action: str = "list", symbol: str | None = None) -> dict[str, Any]:
    """List, add, or remove symbols in the tracked watchlist (`coinlist.txt`)."""
    normalized_action = action.strip().lower()
    coins = list(storage.load_coinlist())

    if normalized_action == "list":
        return {
            "action": "list",
            "success": True,
            "coins": coins,
            "count": len(coins),
        }

    if normalized_action not in {"add", "remove"}:
        return {
            "action": normalized_action,
            "success": False,
            "error": f"Unsupported action: {action}. Expected 'list', 'add', or 'remove'.",
            "coins": coins,
            "count": len(coins),
        }

    if not symbol or not symbol.strip():
        return {
            "action": normalized_action,
            "success": False,
            "error": f"symbol is required for '{normalized_action}' action.",
            "coins": coins,
            "count": len(coins),
        }

    base_coin = _normalize_coin(symbol)

    if normalized_action == "add":
        if base_coin not in coins:
            storage.append_coinlist(base_coin)
            coins.append(base_coin)
        return {
            "action": "add",
            "success": True,
            "symbol": base_coin,
            "coins": coins,
            "count": len(coins),
        }

    if base_coin not in coins:
        return {
            "action": "remove",
            "success": False,
            "removed": False,
            "symbol": base_coin,
            "error": f"{base_coin} not found in coinlist.",
            "coins": coins,
            "count": len(coins),
        }

    updated = [coin for coin in coins if coin != base_coin]
    storage.save_coinlist(updated)
    return {
        "action": "remove",
        "success": True,
        "removed": True,
        "symbol": base_coin,
        "coins": updated,
        "count": len(updated),
    }


@mcp.tool()
def place_spot_order(
    symbol: str,
    side: str,
    quantity: float | None = None,
    usdt_amount: float | None = None,
) -> dict[str, Any]:
    """Place a Binance spot market BUY or SELL order with exchange filter alignment."""
    return trading_service.place_market_order(
        coin=symbol,
        side=side,
        quantity=quantity,
        usdt_amount=usdt_amount,
    )


@mcp.tool()
def manage_stop_loss(symbol: str, action: str = "place") -> dict[str, Any]:
    """Place or cancel a STOP_LOSS_LIMIT sell order for the specified symbol."""
    base_coin = _normalize_coin(symbol)
    pair_symbol = f"{base_coin}USDT"
    normalized_action = action.strip().lower()

    if normalized_action == "place":
        placed = bool(trading_service.place_stop_loss(base_coin))
        return {
            "action": "place",
            "symbol": pair_symbol,
            "coin": base_coin,
            "success": placed,
        }

    if normalized_action == "cancel":
        cancelled = bool(trading_service.remove_stop_loss(base_coin))
        return {
            "action": "cancel",
            "symbol": pair_symbol,
            "coin": base_coin,
            "success": cancelled,
        }

    return {
        "action": normalized_action,
        "symbol": pair_symbol,
        "coin": base_coin,
        "success": False,
        "error": f"Unsupported action: {action}. Expected 'place' or 'cancel'.",
    }


@mcp.tool()
def place_oco_order(
    symbol: str,
    quantity: float | None = None,
    take_profit_price: float | None = None,
    take_profit_pct: float | None = None,
    stop_price: float | None = None,
    trailing_delta_bips: int | None = 200,
) -> dict[str, Any]:
    """Place a spot OCO SELL order with take-profit limit and trailing stop delta (BIPS)."""
    return trading_service.place_oco_order(
        coin=symbol,
        quantity=quantity,
        take_profit_price=take_profit_price,
        take_profit_pct=take_profit_pct,
        stop_price=stop_price,
        trailing_delta_bips=trailing_delta_bips,
    )


@mcp.tool()
def get_pnl_ledger(days: int = 30, include_orders: bool = True) -> dict[str, Any]:
    """Return realized PnL summary, open positions, and recent ledger orders."""
    summary = ledger.get_pnl_summary(days=days)
    positions = ledger.get_positions(only_open=True)
    orders = ledger.get_recent_orders(limit=50) if include_orders else []
    return {
        **summary,
        "summary": summary,
        "open_positions": positions,
        "recent_orders": orders,
    }


@mcp.tool()
def get_risk_status() -> dict[str, Any]:
    """Return portfolio risk manager state, drawdown metrics, and circuit-breaker limits."""
    return RISK_MANAGER.get_risk_status()


@mcp.tool()
def reset_circuit_breaker(current_equity_usdt: float | None = None) -> dict[str, Any]:
    """Reset the daily drawdown circuit breaker back to ACTIVE."""
    return RISK_MANAGER.reset_circuit_breaker(current_equity_usdt=current_equity_usdt)


@mcp.tool()
def calculate_portfolio_var(
    symbols: list[str] | None = None,
    weights: dict[str, float] | list[float] | None = None,
    portfolio_value_usdt: float = 10000.0,
    horizon_days: int = 1,
    period: str = "1d",
    lookback_bars: int = 180,
    price_series_by_symbol: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    """Compute multi-asset Pearson correlation, parametric & historical VaR/CVaR, and diversification benefit."""
    return RISK_MANAGER.calculate_portfolio_var(
        symbols=symbols,
        weights=weights,
        portfolio_value_usdt=portfolio_value_usdt,
        horizon_days=horizon_days,
        period=period,
        lookback_bars=lookback_bars,
        price_series_by_symbol=price_series_by_symbol,
    )


@mcp.tool()
def manage_websocket_streams(
    action: str = "status",
    symbols: list[str] | None = None,
    interval: str = "1m",
) -> dict[str, Any]:
    """Inspect, start, or stop real-time Binance WebSocket kline and user-data streams."""
    normalized_action = action.strip().lower()
    if normalized_action == "status":
        return websocket_service.get_stream_status()
    if normalized_action == "start":
        return websocket_service.start_streams(symbols=symbols, interval=interval)
    if normalized_action == "stop":
        return websocket_service.stop_streams()
    return {
        "action": normalized_action,
        "success": False,
        "error": f"Unsupported action: {action}. Expected 'status', 'start', or 'stop'.",
    }


@mcp.tool()
def optimize_strategy_parameters(
    symbol: str,
    period: str = "4h",
    in_sample_bars: int = 160,
    out_of_sample_bars: int = 60,
    initial_capital: float = 1000.0,
    slippage_bps: float = 0.0,
    trailing_stop_pct: float | None = None,
    trailing_buy_pct: float | None = None,
    entry_delay_bars: int = 3,
    smart_execution: bool = False,
) -> dict[str, Any]:
    """Run walk-forward Golden Five parameter optimization across historical candles."""
    opt_mod = _get_optimizer_module()
    extra_kwargs: dict[str, Any] = {}
    if slippage_bps != 0.0:
        extra_kwargs["slippage_bps"] = slippage_bps
    if trailing_stop_pct is not None:
        extra_kwargs["trailing_stop_pct"] = trailing_stop_pct
    if trailing_buy_pct is not None:
        extra_kwargs["trailing_buy_pct"] = trailing_buy_pct
    if entry_delay_bars != 3:
        extra_kwargs["entry_delay_bars"] = entry_delay_bars
    if smart_execution:
        extra_kwargs["smart_execution"] = smart_execution
    return _call_walk_forward_optimization(
        opt_mod,
        symbol=symbol,
        period=period,
        in_sample_bars=in_sample_bars,
        out_of_sample_bars=out_of_sample_bars,
        initial_capital=initial_capital,
        execution_kwargs=extra_kwargs or None,
    )


@mcp.tool()
def list_supported_exchanges(
    exchange_id: str | None = None,
    symbol: str | None = None,
) -> dict[str, Any]:
    """List supported CCXT/native exchanges or fetch a normalized ticker for an exchange and symbol."""
    adapter_mod = _get_exchange_adapter_module()
    if exchange_id is not None and exchange_id.strip():
        normalized_exchange = exchange_id.strip().lower()
        adapter = adapter_mod.get_exchange_adapter(normalized_exchange)
        if symbol is not None and symbol.strip():
            ticker = adapter.fetch_ticker(symbol.strip())
            if isinstance(ticker, dict):
                return {"exchange_id": normalized_exchange, **ticker}
            return {
                "exchange_id": normalized_exchange,
                "symbol": symbol.strip(),
                "ticker": ticker,
            }
        return {
            "exchange_id": normalized_exchange,
            "adapter": type(adapter).__name__,
            "available": True,
        }

    exchanges = adapter_mod.list_supported_exchanges()
    if isinstance(exchanges, dict):
        result = dict(exchanges)
    else:
        items = list(exchanges)
        result = {"exchanges": items, "count": len(items)}
    if symbol is not None and symbol.strip():
        result["symbol"] = symbol.strip()
    return result


@mcp.tool()
def get_telemetry_summary() -> dict[str, Any]:
    """Return a JSON summary of Prometheus metrics and recent OpenTelemetry spans."""
    return telemetry.get_telemetry_snapshot()


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for running the MCP server over stdio or streamable-http."""
    active_settings = get_settings()
    parser = argparse.ArgumentParser(description="Binance Trading Bot MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="Transport protocol to serve MCP over (default: stdio).",
    )
    parser.add_argument(
        "--host",
        default=active_settings.api_host,
        help="Host address for streamable-http transport.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=active_settings.api_port,
        help="Port number for streamable-http transport.",
    )
    args = parser.parse_args(argv)

    if args.transport == "streamable-http":
        mcp.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
