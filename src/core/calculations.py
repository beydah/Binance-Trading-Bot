"""Order quantity, price tick, and portfolio calculation utilities."""

from decimal import Decimal, ROUND_DOWN
from typing import Optional

from src.constants import MIN_USDT_BALANCE
from src.utils.logger import LOGGER


def _to_decimal(value: float | int | str | Decimal | None) -> Optional[Decimal]:
    """Convert numeric input to Decimal safely, returning None on invalid input."""
    if value is None:
        return None
    try:
        dec = Decimal(str(value))
        if not dec.is_finite():
            return None
        return dec
    except Exception:
        return None


def _format_decimal(value: Decimal) -> str:
    """Format a Decimal in fixed-point notation without unnecessary trailing zeros."""
    normalized = value.normalize()
    if normalized == 0:
        return "0"
    return format(normalized, "f")


def round_down_to_tick(price: float | int | str | Decimal, tick_size: float | int | str | Decimal) -> Optional[str]:
    """Return a positive price rounded down to an exchange tick, or None if invalid."""
    try:
        price_dec = _to_decimal(price)
        tick_dec = _to_decimal(tick_size)
        if price_dec is None or tick_dec is None or price_dec <= 0 or tick_dec <= 0:
            return None

        tick_norm = tick_dec.normalize()
        rounded = (price_dec / tick_norm).to_integral_value(rounding=ROUND_DOWN) * tick_norm
        if rounded <= 0:
            return None
        return _format_decimal(rounded)
    except Exception as e:
        LOGGER.error(f"Error in round_down_to_tick: {e}")
        return None


def align_order_quantity(
    quantity: float | int | str | Decimal,
    min_qty: float | int | str | Decimal,
    max_qty: float | int | str | Decimal,
    step_size: Optional[float | int | str | Decimal] = None,
    min_notional: Optional[float | int | str | Decimal] = None,
    price: Optional[float | int | str | Decimal] = None,
) -> Optional[str]:
    """Align an order quantity to Binance LOT_SIZE and NOTIONAL exchange filters.

    Uses Decimal arithmetic with ROUND_DOWN so orders never exceed available
    balance or violate stepSize, minQty, maxQty, or minNotional constraints.
    """
    try:
        qty_dec = _to_decimal(quantity)
        min_dec = _to_decimal(min_qty)
        max_dec = _to_decimal(max_qty)
        if qty_dec is None or min_dec is None or max_dec is None:
            return None
        if qty_dec <= 0 or min_dec < 0 or max_dec <= 0:
            return None

        if qty_dec < min_dec:
            LOGGER.warning(f"Quantity Error: Min {min_dec} > Request {qty_dec}")
            return None

        if qty_dec > max_dec:
            qty_dec = max_dec

        if step_size is not None:
            step_dec = _to_decimal(step_size)
            if step_dec is None or step_dec <= 0:
                return None
            step_norm = step_dec.normalize()
        else:
            # Infer decimal step precision from min_qty when step_size is omitted.
            if min_dec > 0:
                exp = min(0, int(min_dec.normalize().as_tuple().exponent))
                step_norm = Decimal(10) ** exp
            else:
                step_norm = Decimal("1")

        aligned = (qty_dec / step_norm).to_integral_value(rounding=ROUND_DOWN) * step_norm
        if aligned <= 0 or aligned < min_dec:
            LOGGER.warning(f"Quantity Error after step alignment: {aligned} < Min {min_dec}")
            return None

        if min_notional is not None:
            min_notional_dec = _to_decimal(min_notional)
            if min_notional_dec is not None and min_notional_dec > 0 and price is not None:
                price_dec = _to_decimal(price)
                if price_dec is None or price_dec <= 0:
                    LOGGER.warning("Quantity Error: invalid price for minNotional check")
                    return None
                notional = aligned * price_dec
                if notional < min_notional_dec:
                    LOGGER.warning(
                        f"Notional Error: {notional} < minNotional {min_notional_dec}"
                    )
                    return None

        return _format_decimal(aligned)
    except Exception as e:
        LOGGER.error(f"Error in align_order_quantity: {e}")
        return None


def F_Virtual_Quantity(
    p_transaction: str,
    p_coin: str,
    p_quantity: float,
    p_min_qty: str,
    p_max_qty: str,
) -> Optional[str]:
    """Calculate a Binance-compatible quantity string based on minQty and maxQty limits."""
    return align_order_quantity(
        quantity=p_quantity,
        min_qty=p_min_qty,
        max_qty=p_max_qty,
    )


def F_Find_Coin_Quantity(p_usdt_quantity: float, p_coin_price: float) -> float:
    """Convert a USDT amount into coin quantity at the given price."""
    return float(round(p_usdt_quantity / p_coin_price, 9))


def F_Find_Usdt_Quantity(p_coin_quantity: float, p_coin_price: float) -> float:
    """Convert a coin quantity into USDT value at the given price."""
    return float(round(p_coin_quantity * p_coin_price, 9))


def F_Round_Down_To_Tick(p_price: float, p_tick_size: str) -> Optional[str]:
    """Return a positive price aligned to an exchange tick, or None if invalid."""
    return round_down_to_tick(p_price, p_tick_size)


def F_Find_Wallet_Change(p_now_balance: float, p_past_balance: float) -> float:
    """Compute percentage change between current and past balance."""
    try:
        if p_past_balance == 0:
            return 0
        return round((p_now_balance - p_past_balance) / p_past_balance * 100, 2)
    except Exception:
        return 0


def F_Usdt_Balance(p_balance: float, p_coin_price: float) -> float:
    """Calculate USDT equivalent of a coin balance using provided price."""
    usdt_balance = F_Find_Usdt_Quantity(p_coin_quantity=p_balance, p_coin_price=p_coin_price)
    if usdt_balance > MIN_USDT_BALANCE:
        return float(round(usdt_balance, 3))
    return 0
