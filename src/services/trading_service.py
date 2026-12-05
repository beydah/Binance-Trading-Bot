"""Order execution and stop-loss management service."""

import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from typing import Any

from src.config import get_settings
from src.constants import STOP_LOSS_RATE
from src.core import calculations as CALC
from src.data import ledger
from src.data import storage as STORE
from src.services import binance_service as API
from src.services import market_data_service as DATA
from src.services import telemetry
from src.trading.risk_manager import RISK_MANAGER
from src.utils.logger import LOGGER


def _normalize_coin(coin: str) -> tuple[str, str]:
    """Return `(base_coin, symbol)` pair for either `'BTC'` or `'BTCUSDT'`."""
    cleaned = coin.upper().strip()
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned[:-4], cleaned
    return cleaned, f"{cleaned}USDT"


def _get_qty_limits(p_coin: str):
    min_qty = API.F_Get_Symbol_Info(p_coin, "minQty")
    max_qty = API.F_Get_Symbol_Info(p_coin, "maxQty")
    return min_qty, max_qty


def place_market_order(
    coin: str,
    side: str,
    quantity: float | None = None,
    usdt_amount: float | None = None,
) -> dict[str, Any]:
    """Place a spot market BUY or SELL order with `stepSize` + `minNotional` alignment and trade logging."""
    start_time = time.perf_counter()
    base_coin, symbol = _normalize_coin(coin)
    normalized_side = side.upper().strip()
    if normalized_side not in ("BUY", "SELL"):
        telemetry.record_order_execution(symbol, normalized_side, "MARKET", "REJECTED", time.perf_counter() - start_time)
        return {"success": False, "symbol": symbol, "side": normalized_side, "error": f"Invalid order side: {side}"}

    if (quantity is None or quantity <= 0) and (usdt_amount is None or usdt_amount <= 0):
        telemetry.record_order_execution(symbol, normalized_side, "MARKET", "REJECTED", time.perf_counter() - start_time)
        return {
            "success": False,
            "symbol": symbol,
            "side": normalized_side,
            "error": "Provide a positive quantity or usdt_amount",
        }

    if normalized_side == "BUY":
        check = RISK_MANAGER.evaluate_order(
            symbol=symbol,
            side=normalized_side,
            notional_usdt=float(usdt_amount or 0.0),
        )
        if not check.get("allowed", False):
            LOGGER.warning(f"MARKET BUY blocked by risk manager for {symbol}: {check.get('reason')}")
            telemetry.record_order_execution(symbol, normalized_side, "MARKET", "BLOCKED", time.perf_counter() - start_time)
            return {
                "success": False,
                "executed": False,
                "circuit_breaker": True,
                "symbol": symbol,
                "side": normalized_side,
                "error": check.get("reason", "Order blocked by portfolio risk manager"),
            }

    try:
        with telemetry.trace_operation(
            "order.market",
            {"symbol": symbol, "side": normalized_side},
        ):
            filters = API.get_symbol_filters(base_coin)
            price = API.get_ticker_price(base_coin)
            if price <= 0:
                telemetry.record_order_execution(symbol, normalized_side, "MARKET", "REJECTED", time.perf_counter() - start_time)
                return {"success": False, "symbol": symbol, "side": normalized_side, "error": "Invalid ticker price"}

            raw_qty = float(quantity) if quantity is not None else CALC.F_Find_Coin_Quantity(float(usdt_amount), price)
            aligned_qty = CALC.align_order_quantity(
                quantity=raw_qty,
                min_qty=filters["min_qty"],
                max_qty=filters["max_qty"],
                step_size=filters.get("step_size"),
                min_notional=filters.get("min_notional"),
                price=price,
            )
            if aligned_qty is None:
                telemetry.record_order_execution(symbol, normalized_side, "MARKET", "REJECTED", time.perf_counter() - start_time)
                return {
                    "success": False,
                    "symbol": symbol,
                    "side": normalized_side,
                    "error": "Order quantity failed exchange filter alignment (minQty/maxQty/stepSize/minNotional)",
                }

            client = API.F_Get_Binance()
            if client is None:
                telemetry.record_order_execution(symbol, normalized_side, "MARKET", "FAILED", time.perf_counter() - start_time)
                return {"success": False, "symbol": symbol, "side": normalized_side, "error": "Binance client is not initialized"}

            order = client.order_market(symbol=symbol, side=normalized_side, quantity=aligned_qty)
            executed_usdt = round(float(aligned_qty) * float(price), 4)
            order_id = str(order.get("orderId", "")) if isinstance(order, dict) else ""
            status = str(order.get("status", "FILLED")) if isinstance(order, dict) else "FILLED"

            STORE.save_trade(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "symbol": symbol,
                    "side": normalized_side,
                    "quantity": aligned_qty,
                    "price": float(price),
                    "usdt_amount": executed_usdt,
                    "order_id": order_id,
                    "status": status,
                }
            )
            telemetry.record_order_execution(
                symbol,
                normalized_side,
                "MARKET",
                status,
                time.perf_counter() - start_time,
            )
            LOGGER.info(f"MARKET {normalized_side} executed: {aligned_qty} {symbol}")

            return {
                "success": True,
                "executed": True,
                "symbol": symbol,
                "side": normalized_side,
                "quantity": aligned_qty,
                "price": float(price),
                "usdt_amount": executed_usdt,
                "order_id": order_id,
                "status": status,
                "order": order,
            }
    except Exception as e:
        telemetry.record_order_execution(symbol, normalized_side, "MARKET", "ERROR", time.perf_counter() - start_time)
        LOGGER.error(f"MARKET {normalized_side} failed for {symbol}: {e}")
        return {"success": False, "symbol": symbol, "side": normalized_side, "error": str(e)}


def place_oco_order(
    coin: str,
    quantity: float | None = None,
    usdt_amount: float | None = None,
    take_profit_price: float | None = None,
    take_profit_pct: float | None = None,
    stop_price: float | None = None,
    stop_limit_price: float | None = None,
    trailing_delta_bips: int | None = None,
) -> dict[str, Any]:
    """Place a Binance Spot OCO SELL order with take-profit limit and trailing stop-loss."""
    start_time = time.perf_counter()
    base_coin, symbol = _normalize_coin(coin)
    active_settings = get_settings()

    if (quantity is None or quantity <= 0) and (usdt_amount is None or usdt_amount <= 0):
        telemetry.record_order_execution(symbol, "SELL", "OCO", "REJECTED", time.perf_counter() - start_time)
        return {
            "success": False,
            "symbol": symbol,
            "error": "Provide a positive quantity or usdt_amount",
        }

    bips = (
        int(trailing_delta_bips)
        if trailing_delta_bips is not None
        else int(active_settings.default_trailing_delta_bips)
    )
    if bips < 10 or bips > 2000:
        telemetry.record_order_execution(symbol, "SELL", "OCO", "REJECTED", time.perf_counter() - start_time)
        return {
            "success": False,
            "symbol": symbol,
            "error": f"trailing_delta_bips must be between 10 and 2000, got {bips}",
        }

    try:
        client = API.F_Get_Binance()
        if client is None:
            telemetry.record_order_execution(symbol, "SELL", "OCO", "FAILED", time.perf_counter() - start_time)
            return {
                "success": False,
                "symbol": symbol,
                "error": "Binance client is not initialized",
            }

        filters = API.get_symbol_filters(base_coin)
        price = API.get_ticker_price(base_coin)
        if price <= 0:
            return {"success": False, "symbol": symbol, "error": "Invalid ticker price"}

        raw_qty = (
            float(quantity)
            if quantity is not None
            else CALC.F_Find_Coin_Quantity(float(usdt_amount), price)
        )
        aligned_qty = CALC.align_order_quantity(
            quantity=raw_qty,
            min_qty=filters["min_qty"],
            max_qty=filters["max_qty"],
            step_size=filters.get("step_size"),
            min_notional=filters.get("min_notional"),
            price=price,
        )
        if aligned_qty is None:
            return {
                "success": False,
                "symbol": symbol,
                "error": "Order quantity failed exchange filter alignment (minQty/maxQty/stepSize/minNotional)",
            }

        tick_size = filters.get("tick_size", "0")
        if take_profit_price is not None:
            raw_tp = float(take_profit_price)
        else:
            tp_pct = (
                float(take_profit_pct)
                if take_profit_pct is not None
                else float(active_settings.default_take_profit_pct)
            )
            raw_tp = float(price) * (1.0 + tp_pct / 100.0)

        aligned_tp = CALC.round_down_to_tick(raw_tp, tick_size)
        if aligned_tp is None:
            return {
                "success": False,
                "symbol": symbol,
                "error": f"take_profit_price cannot be aligned to tick size {tick_size}",
            }

        raw_stop = float(stop_price) if stop_price is not None else float(price) * STOP_LOSS_RATE
        aligned_stop = CALC.round_down_to_tick(raw_stop, tick_size)
        if aligned_stop is None:
            return {
                "success": False,
                "symbol": symbol,
                "error": f"stop_price cannot be aligned to tick size {tick_size}",
            }

        if stop_limit_price is not None:
            raw_stop_limit = float(stop_limit_price)
        else:
            raw_stop_limit = float(aligned_stop) * 0.995
        aligned_stop_limit = CALC.round_down_to_tick(raw_stop_limit, tick_size) or aligned_stop

        if float(aligned_tp) <= float(aligned_stop):
            return {
                "success": False,
                "symbol": symbol,
                "error": "take_profit_price must be greater than stop_price",
            }

        response = client.create_oco_order(
            symbol=symbol,
            side="SELL",
            quantity=aligned_qty,
            aboveType="LIMIT_MAKER",
            abovePrice=aligned_tp,
            belowType="STOP_LOSS_LIMIT",
            belowStopPrice=aligned_stop,
            belowPrice=aligned_stop_limit,
            belowTrailingDelta=bips,
            belowTimeInForce="GTC",
        )

        order_list_id = (
            str(response.get("orderListId", "")) if isinstance(response, dict) else ""
        )
        exchange_order_id: str | None = None
        if isinstance(response, dict):
            orders = response.get("orders") or response.get("orderReports") or []
            if orders and isinstance(orders[0], dict) and orders[0].get("orderId") is not None:
                exchange_order_id = str(orders[0]["orderId"])

        ledger.record_order_execution(
            symbol=symbol,
            side="SELL",
            quantity=float(aligned_qty),
            price=float(price),
            usdt_amount=round(float(aligned_qty) * float(price), 4),
            order_type="OCO",
            status="NEW",
            exchange_order_id=exchange_order_id,
            order_list_id=order_list_id or None,
            stop_price=float(aligned_stop),
            take_profit_price=float(aligned_tp),
            trailing_delta_bips=bips,
        )
        telemetry.record_order_execution(symbol, "SELL", "OCO", "NEW", time.perf_counter() - start_time)
        LOGGER.info(
            f"OCO SELL placed: {aligned_qty} {symbol} (tp={aligned_tp}, sl={aligned_stop}, delta={bips}bps)"
        )

        return {
            "success": True,
            "symbol": symbol,
            "side": "SELL",
            "order_type": "OCO",
            "status": "NEW",
            "quantity": aligned_qty,
            "price": float(price),
            "take_profit_price": aligned_tp,
            "stop_price": aligned_stop,
            "stop_limit_price": aligned_stop_limit,
            "trailing_delta_bips": bips,
            "order_list_id": order_list_id,
            "order": response,
        }
    except Exception as e:
        telemetry.record_order_execution(symbol, "SELL", "OCO", "ERROR", time.perf_counter() - start_time)
        LOGGER.error(f"OCO order failed for {symbol}: {e}")
        return {"success": False, "symbol": symbol, "error": str(e)}


def cancel_oco_order(coin: str, order_list_id: int | None = None) -> dict[str, Any]:
    """Cancel an open Binance Spot OCO order list for `coin`."""
    _, symbol = _normalize_coin(coin)
    try:
        client = API.F_Get_Binance()
        if client is None:
            return {
                "success": False,
                "symbol": symbol,
                "order_list_id": str(order_list_id) if order_list_id is not None else None,
                "error": "Binance client is not initialized",
            }

        target_list_id = order_list_id
        if target_list_id is None:
            open_lists = client.get_open_oco_orders() or []
            for entry in open_lists:
                if isinstance(entry, dict) and str(entry.get("symbol", "")).upper() == symbol:
                    if entry.get("orderListId") is not None:
                        target_list_id = int(entry["orderListId"])
                        break

        if target_list_id is None:
            return {
                "success": False,
                "symbol": symbol,
                "order_list_id": None,
                "error": f"No open OCO order list found for {symbol}",
            }

        if hasattr(client, "v3_delete_order_list"):
            response = client.v3_delete_order_list(
                symbol=symbol,
                orderListId=int(target_list_id),
            )
        else:
            response = client.cancel_order_list(
                symbol=symbol,
                orderListId=int(target_list_id),
            )

        LOGGER.info(f"OCO order list cancelled: {symbol} orderListId={target_list_id}")
        return {
            "success": True,
            "symbol": symbol,
            "order_list_id": str(target_list_id),
            "order": response,
        }
    except Exception as e:
        LOGGER.error(f"Cancel OCO failed for {symbol}: {e}")
        return {
            "success": False,
            "symbol": symbol,
            "order_list_id": str(order_list_id) if order_list_id is not None else None,
            "error": str(e),
        }


def _align_legacy_decimal_quantity(base_coin: str, virtual_qty: Any) -> str | None:
    """Align a legacy order quantity string using Decimal arithmetic and optional stepSize."""
    try:
        qty_dec = Decimal(str(virtual_qty))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not qty_dec.is_finite() or qty_dec <= 0:
        return None

    try:
        raw_step = API.F_Get_Symbol_Info(base_coin, "stepSize")
        if isinstance(raw_step, (str, int, float, Decimal)):
            step_dec = Decimal(str(raw_step)).normalize()
            if step_dec.is_finite() and step_dec > 0:
                qty_dec = (qty_dec / step_dec).to_integral_value(rounding=ROUND_DOWN) * step_dec
    except Exception:
        pass

    if qty_dec <= 0:
        return None
    normalized = qty_dec.normalize()
    return "0" if normalized == 0 else format(normalized, "f")


def _extract_fill_details(base_coin: str, order: Any, aligned_qty: str) -> tuple[float, float, str, str]:
    """Extract `(price, usdt_amount, order_id, status)` safely from an exchange order payload."""
    qty_dec = Decimal(aligned_qty)
    qty_float = float(qty_dec)
    price = 0.0
    order_id = ""
    status = "FILLED"

    if isinstance(order, dict):
        order_id = str(order.get("orderId", "") or "")
        status = str(order.get("status", "FILLED") or "FILLED")
        fills = order.get("fills")
        if isinstance(fills, list) and fills and isinstance(fills[0], dict):
            try:
                price = float(fills[0].get("price") or 0.0)
            except (TypeError, ValueError):
                price = 0.0
        if price <= 0 and order.get("price") is not None:
            try:
                price = float(order["price"])
            except (TypeError, ValueError):
                price = 0.0
        if price <= 0 and order.get("cummulativeQuoteQty") is not None and qty_float > 0:
            try:
                price = float(order["cummulativeQuoteQty"]) / qty_float
            except (TypeError, ValueError, ZeroDivisionError):
                price = 0.0

    if price <= 0:
        try:
            ticker_price = API.get_ticker_price(base_coin)
            if isinstance(ticker_price, (int, float)) and not isinstance(ticker_price, bool):
                price = float(ticker_price)
        except Exception:
            price = 0.0

    usdt_amount = round(qty_float * price, 4) if price > 0 else 0.0
    return price, usdt_amount, order_id, status


def _execute_legacy_market_order(p_coin: str, p_quantity: float, side: str) -> bool:
    """Execute a hardened spot market BUY or SELL order with risk gating and persistence."""
    start_time = time.perf_counter()
    base_coin, symbol = _normalize_coin(p_coin)

    if not RISK_MANAGER.check_execution_allowed(side=side, symbol=symbol):
        LOGGER.warning(f"MARKET {side} blocked by risk manager for {symbol}")
        telemetry.record_order_execution(symbol, side, "MARKET", "BLOCKED", time.perf_counter() - start_time)
        return False

    try:
        client = API.F_Get_Binance()
        if client is None:
            LOGGER.error(f"MARKET {side} failed for {symbol}: Binance client is not initialized")
            telemetry.record_order_execution(symbol, side, "MARKET", "FAILED", time.perf_counter() - start_time)
            return False

        min_qty, max_qty = _get_qty_limits(base_coin)
        action_label = "Market Buy" if side == "BUY" else "Market Sell"
        virtual_qty = CALC.F_Virtual_Quantity(action_label, base_coin, p_quantity, min_qty, max_qty)
        if virtual_qty is None:
            telemetry.record_order_execution(symbol, side, "MARKET", "REJECTED", time.perf_counter() - start_time)
            return False

        aligned_qty = _align_legacy_decimal_quantity(base_coin, virtual_qty)
        if aligned_qty is None:
            telemetry.record_order_execution(symbol, side, "MARKET", "REJECTED", time.perf_counter() - start_time)
            return False

        order = client.order_market(symbol=symbol, side=side, quantity=aligned_qty)
        price, usdt_amount, order_id, status = _extract_fill_details(base_coin, order, aligned_qty)
        now_iso = datetime.now(timezone.utc).isoformat()

        try:
            ledger.record_order_execution(
                symbol=symbol,
                side=side,
                quantity=float(Decimal(aligned_qty)),
                price=price,
                usdt_amount=usdt_amount,
                order_type="MARKET",
                status=status,
                exchange_order_id=order_id or None,
                created_at=now_iso,
            )
        except Exception as exc:
            LOGGER.warning(f"Legacy MARKET {side} ledger persistence failed: {exc}")

        try:
            STORE.save_trade(
                {
                    "timestamp": now_iso,
                    "symbol": symbol,
                    "side": side,
                    "quantity": aligned_qty,
                    "price": price,
                    "usdt_amount": usdt_amount,
                    "order_id": order_id,
                    "status": status,
                }
            )
        except Exception as exc:
            LOGGER.warning(f"Legacy MARKET {side} CSV trade persistence failed: {exc}")

        telemetry.record_order_execution(symbol, side, "MARKET", status, time.perf_counter() - start_time)
        LOGGER.info(f"MARKET {side} executed: {aligned_qty} {base_coin}")
        return True
    except Exception as e:
        telemetry.record_order_execution(symbol, side, "MARKET", "ERROR", time.perf_counter() - start_time)
        LOGGER.error(f"MARKET {side} failed: {e}")
        return False


def execute_market_buy(p_coin: str, p_quantity: float) -> bool:
    """Execute a spot market BUY order for `p_quantity` of `p_coin`."""
    return _execute_legacy_market_order(p_coin, p_quantity, side="BUY")


def execute_market_sell(p_coin: str, p_quantity: float) -> bool:
    """Execute a spot market SELL order for `p_quantity` of `p_coin`."""
    return _execute_legacy_market_order(p_coin, p_quantity, side="SELL")


def place_stop_loss(p_coin: str) -> bool:
    """Place a STOP_LOSS_LIMIT sell order for the current wallet balance of `p_coin`."""
    try:
        wallet = DATA.update_wallet()
        balance = 0.0
        min_qty, max_qty = _get_qty_limits(p_coin)

        if hasattr(wallet, "iterrows"):
            rows = (row.tolist() for _, row in wallet.iterrows())
        else:
            rows = iter(wallet)
        for row in rows:
            if row[0] == p_coin:
                balance = float(row[1])
                break

        if balance == 0:
            return False

        virtual_qty = CALC.F_Virtual_Quantity("Stop Loss", p_coin, balance, min_qty, max_qty)
        if virtual_qty is None:
            return False

        price = DATA.get_candle_data(p_coin, "1m", 1).iloc[-1]["Close Price"]
        tick_size = API.F_Get_Symbol_Info(p_coin, "tickSize", "PRICE_FILTER")
        stop_price = CALC.F_Round_Down_To_Tick(float(price) * STOP_LOSS_RATE, tick_size)
        if stop_price is None:
            LOGGER.error(f"STOP LOSS failed for {p_coin}: price cannot be aligned to tick size {tick_size}")
            return False

        client = API.F_Get_Binance()
        client.create_order(
            symbol=p_coin + "USDT",
            type="STOP_LOSS_LIMIT",
            side="SELL",
            price=str(stop_price),
            stopPrice=str(stop_price),
            quantity=virtual_qty,
            timeInForce="GTC",
        )
        LOGGER.info(f"STOP LOSS placed for {p_coin} at {stop_price}")
        return True
    except Exception as e:
        LOGGER.error(f"STOP LOSS failed for {p_coin}: {e}")
        return False


def remove_stop_loss(p_coin: str) -> bool:
    """Cancel an active STOP_LOSS_LIMIT sell order for `p_coin`, if one exists."""
    try:
        order = API.F_Get_Stop_Loss_Order(p_coin)
        if order:
            client = API.F_Get_Binance()
            client.cancel_order(symbol=p_coin + "USDT", orderId=order["orderId"])
            LOGGER.info(f"STOP LOSS removed for {p_coin}")
            return True
        return False
    except Exception as e:
        LOGGER.error(f"REMOVE STOP LOSS failed: {e}")
        return False
