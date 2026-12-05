"""Versioned FastAPI REST control plane routes (`/api/v1`)."""

from __future__ import annotations

import inspect
import math
import re
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.bot import handlers
from src.config import get_settings
from src.data import ledger, storage
from src.services import market_data_service, trading_service, websocket_service
from src.trading import strategy
from src.trading.risk_manager import RISK_MANAGER

try:
    from src.ai import gemini_service
except ImportError:  # pragma: no cover - optional when AI module is unavailable
    gemini_service = None  # type: ignore[assignment]

try:
    from src.trading import optimizer
except ImportError:  # pragma: no cover - optional when optimizer module is unavailable
    optimizer = None  # type: ignore[assignment]

try:
    from src.services import exchange_adapter
except ImportError:  # pragma: no cover - optional when exchange adapter module is unavailable
    exchange_adapter = None  # type: ignore[assignment]

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_bearer_scheme = HTTPBearer(auto_error=False)

_SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,12}([/_-][A-Z0-9]{2,12})?\Z")
_TIMEFRAME_RE = re.compile(r"^[0-9]{1,3}[mhdwM]\Z")


def validate_symbol(symbol: str) -> str:
    """Validate and normalize a trading symbol, rejecting traversal or special characters."""
    cleaned = (symbol or "").strip().upper()
    if not _SYMBOL_RE.fullmatch(cleaned):
        raise HTTPException(
            status_code=422,
            detail="Invalid symbol format.",
        )
    return cleaned


def validate_timeframe(timeframe: str) -> str:
    """Validate a candlestick timeframe string (e.g. `1m`, `4h`, `1d`, `1M`)."""
    cleaned = (timeframe or "").strip()
    if not _TIMEFRAME_RE.fullmatch(cleaned):
        raise HTTPException(
            status_code=422,
            detail="Invalid timeframe format.",
        )
    return cleaned


def _normalize_base_coin(symbol: str) -> str:
    """Return the uppercase base asset ticker without a trailing `USDT` suffix."""
    cleaned = symbol.upper().strip()
    if cleaned.endswith("USDT") and len(cleaned) > 4:
        return cleaned[:-4]
    return cleaned


def _get_gemini_service() -> Any:
    """Return the `gemini_service` module or raise HTTP 503 if unavailable."""
    if gemini_service is not None:
        return gemini_service
    try:
        from src.ai import gemini_service as imported_service

        return imported_service
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gemini AI service is not available",
        ) from exc


def _get_optimizer_module() -> Any:
    """Return the `optimizer` module or raise HTTP 503 if unavailable."""
    if optimizer is not None:
        return optimizer
    try:
        from src.trading import optimizer as imported_optimizer

        return imported_optimizer
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Walk-forward optimizer service is not available",
        ) from exc


def _get_exchange_adapter_module() -> Any:
    """Return the `exchange_adapter` module or raise HTTP 503 if unavailable."""
    if exchange_adapter is not None:
        return exchange_adapter
    try:
        from src.services import exchange_adapter as imported_adapter

        return imported_adapter
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Exchange adapter service is not available",
        ) from exc


def _call_walk_forward_optimization(
    opt_mod: Any,
    *,
    symbol: str,
    period: str,
    in_sample_bars: int,
    out_of_sample_bars: int,
    initial_capital: float,
    param_grid: dict[str, list[int]] | None = None,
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
    if param_grid is not None and ("param_grid" in params or has_var_kw):
        kwargs["param_grid"] = param_grid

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


def verify_api_key(
    api_key: str | None = Security(_api_key_header),
    bearer: HTTPAuthorizationCredentials | None = Security(_bearer_scheme),
) -> None:
    """Validate `X-API-Key` or Bearer token using constant-time comparison when configured."""
    expected_key = get_settings().api_secret_key
    if not expected_key:
        return
    provided = api_key if api_key is not None else (bearer.credentials if bearer else None)
    if not provided or not secrets.compare_digest(
        provided.encode("utf-8"), expected_key.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )


api_router = APIRouter(
    prefix="/api/v1",
    tags=["trading"],
    dependencies=[Depends(verify_api_key)],
)


# region Pydantic Schemas
class StatusResponse(BaseModel):
    """Runtime status and configuration summary."""

    is_trading: bool
    binance_configured: bool
    testnet: bool
    gemini_configured: bool
    mcp_mounted: bool


class BotControlResponse(BaseModel):
    """Response payload for background trading loop control endpoints."""

    status: str
    changed: bool
    is_trading: bool


class MarketAnalysisResponse(BaseModel):
    """Technical indicator and Golden Five analysis snapshot."""

    model_config = ConfigDict(extra="allow")

    symbol: str
    coin: str | None = None
    interval: str | None = None
    candles_count: int | None = None
    price: float | None = None
    change_pct: float | None = None
    signal: str | None = None
    signal_score: int | None = None
    golden_five: list[int] | None = None
    indicators: dict[str, Any] | None = None


class AISignalRequest(BaseModel):
    """Request payload for Gemini AI signal evaluation."""

    symbol: str = Field(..., min_length=1, description="Base ticker or USDT pair (e.g. BTC or BTCUSDT)")
    interval: str = Field(default="1h", min_length=1, description="Candlestick timeframe")
    execute: bool = Field(default=False, description="Execute spot market order when AI suggests BUY/SELL")
    usdt_amount: float | None = Field(default=None, gt=0, description="Optional USDT notional to allocate")


class AISignalResponse(BaseModel):
    """Structured Gemini AI evaluation and execution outcome."""

    model_config = ConfigDict(extra="allow")

    analysis: dict[str, Any]
    ai_signal: dict[str, Any]
    execution: dict[str, Any]


class BacktestRequest(BaseModel):
    """Request payload for running a historical Golden Five strategy backtest."""

    symbol: str = Field(..., min_length=1, description="Base ticker or USDT pair (e.g. BTC or BTCUSDT)")
    period: str = Field(default="4h", min_length=1, description="Candlestick timeframe")
    initial_capital: float = Field(default=1000.0, gt=0, description="Starting capital in USDT")
    monthly_addition: float = Field(default=100.0, ge=0, description="Monthly DCA contribution in USDT")
    slippage_bps: float = Field(default=0.0, ge=0.0, description="Simulated execution slippage in basis points")
    trailing_stop_pct: float | None = Field(default=None, ge=0.0, description="Optional trailing stop-loss percentage")
    trailing_buy_pct: float | None = Field(default=None, ge=0.0, description="Optional trailing-buy rebound percentage")
    entry_delay_bars: int = Field(default=3, ge=0, description="Maximum bars to wait in trailing-buy entry delay")
    smart_execution: bool = Field(default=False, description="Apply recommended trailing stop/buy defaults when unset")


class BacktestOptimizeRequest(BaseModel):
    """Request payload for walk-forward Golden Five strategy parameter optimization."""

    symbol: str = Field(..., min_length=1, description="Base ticker or USDT pair (e.g. BTC or BTCUSDT)")
    period: str = Field(default="4h", min_length=1, description="Candlestick timeframe")
    in_sample_bars: int = Field(default=160, gt=0, description="In-sample candle count per fold")
    out_of_sample_bars: int = Field(default=60, gt=0, description="Out-of-sample candle count per fold")
    initial_capital: float = Field(default=1000.0, gt=0, description="Starting capital in USDT")
    param_grid: dict[str, list[int]] | None = Field(
        default=None,
        description="Optional parameter grid overrides (capped at 64 combinations)",
    )
    folds: int | None = Field(
        default=None,
        ge=1,
        description="Optional walk-forward fold limit (capped at 10)",
    )
    slippage_bps: float = Field(default=0.0, ge=0.0, description="Simulated execution slippage in basis points")
    trailing_stop_pct: float | None = Field(default=None, ge=0.0, description="Optional trailing stop-loss percentage")
    trailing_buy_pct: float | None = Field(default=None, ge=0.0, description="Optional trailing-buy rebound percentage")
    entry_delay_bars: int = Field(default=3, ge=0, description="Maximum bars to wait in trailing-buy entry delay")
    smart_execution: bool = Field(default=False, description="Apply recommended trailing stop/buy defaults when unset")


class BacktestResponse(BaseModel):
    """Summary metrics produced by the strategy backtest engine."""

    model_config = ConfigDict(extra="allow")

    symbol: str
    period: str
    initial_capital: float
    monthly_addition: float
    total_invested: float
    final_equity: float
    roi_pct: float
    total_trades: int
    buy_trades: int
    sell_trades: int
    win_rate_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    slippage_bps: float | None = None
    trailing_stop_pct: float | None = None
    trailing_buy_pct: float | None = None
    entry_delay_bars: int | None = None
    trailing_stop_exits: int | None = None
    avg_entry_improvement_bps: float | None = None


class WalletResponse(BaseModel):
    """Synchronized spot wallet balances and total USDT valuation."""

    records: list[dict[str, Any]]
    count: int
    total_usdt: float


class CoinlistResponse(BaseModel):
    """Tracked coin watchlist payload."""

    coins: list[str]
    count: int


class CoinlistUpdateRequest(BaseModel):
    """Request payload for replacing the tracked coin watchlist."""

    coins: list[str] = Field(..., description="List of base tickers to track")


class MarketOrderRequest(BaseModel):
    """Request payload for placing a spot market order."""

    symbol: str = Field(..., min_length=1, description="Base ticker or USDT pair (e.g. BTC or BTCUSDT)")
    side: Literal["BUY", "SELL"]
    quantity: float | None = Field(default=None, gt=0, description="Base asset quantity")
    usdt_amount: float | None = Field(default=None, gt=0, description="Quote USDT notional amount")

    @field_validator("side", mode="before")
    @classmethod
    def _normalize_side(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.upper().strip()
        return value


class MarketOrderResponse(BaseModel):
    """Market order execution response."""

    model_config = ConfigDict(extra="allow")

    success: bool
    symbol: str
    side: str
    quantity: str | float | None = None
    price: float | None = None
    usdt_amount: float | None = None
    order_id: str | None = None
    status: str | None = None


class StopLossRequest(BaseModel):
    """Request payload for placing a trailing STOP_LOSS_LIMIT order."""

    symbol: str = Field(..., min_length=1, description="Base ticker or USDT pair (e.g. BTC or BTCUSDT)")


class StopLossResponse(BaseModel):
    """Stop-loss order placement or removal response."""

    symbol: str
    action: Literal["placed", "removed"]
    success: bool


class OCOOrderRequest(BaseModel):
    """Request payload for placing a spot OCO order with trailing stop delta."""

    symbol: str = Field(..., min_length=1, description="Base ticker or USDT pair (e.g. BTC or BTCUSDT)")
    quantity: float | None = Field(default=None, gt=0, description="Base asset quantity")
    usdt_amount: float | None = Field(default=None, gt=0, description="Quote USDT notional amount")
    take_profit_price: float | None = Field(default=None, gt=0, description="Limit-maker take-profit price")
    take_profit_pct: float | None = Field(default=None, gt=0, description="Take-profit percentage above spot")
    stop_price: float | None = Field(default=None, gt=0, description="Stop-loss trigger price")
    stop_limit_price: float | None = Field(default=None, gt=0, description="Stop-loss limit execution price")
    trailing_delta_bips: int | None = Field(
        default=None,
        ge=10,
        le=2000,
        description="Trailing stop delta in basis points (10..2000)",
    )


class OCOOrderResponse(BaseModel):
    """Spot OCO order placement or cancellation response."""

    model_config = ConfigDict(extra="allow")

    success: bool
    symbol: str
    order_type: str = "OCO"
    status: str | None = None
    quantity: str | float | None = None
    take_profit_price: str | float | None = None
    stop_price: str | float | None = None
    trailing_delta_bips: int | None = None
    order_list_id: str | None = None


class RiskResetRequest(BaseModel):
    """Optional request payload to reset the portfolio drawdown circuit breaker."""

    current_equity_usdt: float | None = Field(default=None, ge=0)


class PortfolioVarRequest(BaseModel):
    """Request payload for multi-asset portfolio VaR, CVaR, and correlation calculation."""

    symbols: list[str] = Field(
        default_factory=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        min_length=1,
        max_length=12,
        description="List of spot symbols to evaluate (up to 12)",
    )
    weights: dict[str, float] | list[float] | None = Field(
        default=None,
        description="Optional positive weights (dict by symbol or ordered list); defaults to equal weights",
    )
    portfolio_value_usdt: float = Field(default=10000.0, gt=0)
    horizon_days: int = Field(default=1, ge=1, le=365)
    period: str = Field(default="1d", min_length=1)
    lookback_bars: int = Field(default=180, ge=3, le=1000)
    price_series_by_symbol: dict[str, list[float]] | None = Field(
        default=None,
        description="Optional custom historical close price series keyed by symbol",
    )


class StreamStartRequest(BaseModel):
    """Optional request payload for starting Binance WebSocket streams."""

    symbols: list[str] | None = None
    interval: str = Field(default="1m", min_length=1)
    include_user_stream: bool = True


# endregion


@api_router.get("/status", response_model=StatusResponse)
def get_status(request: Request) -> StatusResponse:
    """Return bot runtime state, credential readiness, and MCP mount status."""
    active_settings = get_settings()
    return StatusResponse(
        is_trading=bool(handlers.STATE.is_trading),
        binance_configured=bool(active_settings.binance_key and active_settings.binance_secret),
        testnet=bool(active_settings.binance_testnet),
        gemini_configured=bool(active_settings.gemini_api_key),
        mcp_mounted=bool(getattr(request.app.state, "mcp_mounted", False)),
    )


@api_router.post(
    "/bot/start",
    response_model=BotControlResponse,
    dependencies=[Depends(verify_api_key)],
)
def start_bot() -> BotControlResponse:
    """Start the background trading loop if it is not already running."""
    started = bool(handlers.start_trading_background())
    return BotControlResponse(
        status="started" if started else "already_running",
        changed=started,
        is_trading=bool(handlers.STATE.is_trading),
    )


@api_router.post(
    "/bot/stop",
    response_model=BotControlResponse,
    dependencies=[Depends(verify_api_key)],
)
def stop_bot() -> BotControlResponse:
    """Signal the background trading loop to stop."""
    stopped = bool(handlers.stop_trading_background())
    return BotControlResponse(
        status="stopped" if stopped else "not_running",
        changed=stopped,
        is_trading=bool(handlers.STATE.is_trading),
    )


@api_router.get("/market/{symbol}/analysis", response_model=MarketAnalysisResponse)
def get_market_analysis(
    symbol: str,
    interval: str = Query(default="1h", min_length=1),
) -> MarketAnalysisResponse:
    """Compute technical indicator snapshot and Golden Five signal for `symbol`."""
    clean_symbol = validate_symbol(symbol)
    clean_interval = validate_timeframe(interval)
    try:
        result = market_data_service.analyze_coin(clean_symbol, interval=clean_interval)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return MarketAnalysisResponse(**result)


@api_router.post(
    "/ai/signal",
    response_model=AISignalResponse,
    dependencies=[Depends(verify_api_key)],
)
def evaluate_ai_signal(payload: AISignalRequest) -> AISignalResponse:
    """Evaluate a trading signal with Gemini and optionally execute a spot order."""
    clean_symbol = validate_symbol(payload.symbol)
    clean_interval = validate_timeframe(payload.interval)
    svc = _get_gemini_service()
    try:
        result = svc.evaluate_coin_signal(
            symbol=clean_symbol,
            interval=clean_interval,
            execute=payload.execute,
            usdt_amount=payload.usdt_amount,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return AISignalResponse(**result)


@api_router.post("/backtest", response_model=BacktestResponse)
def run_coin_backtest(payload: BacktestRequest) -> BacktestResponse:
    """Run a vectorized Golden Five strategy backtest for `payload.symbol`."""
    clean_symbol = validate_symbol(payload.symbol)
    clean_period = validate_timeframe(payload.period)
    extra_kwargs: dict[str, Any] = {}
    for field_name in (
        "slippage_bps",
        "trailing_stop_pct",
        "trailing_buy_pct",
        "entry_delay_bars",
        "smart_execution",
    ):
        if field_name in payload.model_fields_set:
            extra_kwargs[field_name] = getattr(payload, field_name)
    try:
        result = strategy.run_backtest(
            coin=clean_symbol,
            period=clean_period,
            initial_capital=payload.initial_capital,
            monthly_addition=payload.monthly_addition,
            **extra_kwargs,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return BacktestResponse(**result)


@api_router.get("/wallet", response_model=WalletResponse)
def get_wallet() -> WalletResponse:
    """Synchronize Binance spot balances and return JSON records."""
    try:
        wallet = market_data_service.update_wallet()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    if wallet is None:
        records: list[dict[str, Any]] = []
    elif hasattr(wallet, "to_dict"):
        records = wallet.to_dict(orient="records")
    elif isinstance(wallet, list):
        records = wallet
    else:
        records = list(wallet)

    total_usdt = sum(
        float(row.get("USDT Balance", 0.0) or 0.0)
        for row in records
        if isinstance(row, dict)
    )
    return WalletResponse(
        records=records,
        count=len(records),
        total_usdt=round(total_usdt, 4),
    )


@api_router.get(
    "/coinlist",
    response_model=CoinlistResponse,
    dependencies=[Depends(verify_api_key)],
)
def get_coinlist() -> CoinlistResponse:
    """Return the persisted watchlist symbols from `coinlist.txt`."""
    coins = list(storage.load_coinlist() or [])
    return CoinlistResponse(coins=coins, count=len(coins))


@api_router.put(
    "/coinlist",
    response_model=CoinlistResponse,
    dependencies=[Depends(verify_api_key)],
)
def update_coinlist(payload: CoinlistUpdateRequest) -> CoinlistResponse:
    """Replace the persisted watchlist symbols in `coinlist.txt`."""
    cleaned = [validate_symbol(coin) for coin in payload.coins if coin and coin.strip()]
    storage.save_coinlist(cleaned)
    return CoinlistResponse(coins=cleaned, count=len(cleaned))


@api_router.post(
    "/orders/market",
    response_model=MarketOrderResponse,
    dependencies=[Depends(verify_api_key)],
)
def create_market_order(payload: MarketOrderRequest) -> MarketOrderResponse:
    """Place a spot market BUY or SELL order."""
    clean_symbol = validate_symbol(payload.symbol)
    result = trading_service.place_market_order(
        coin=clean_symbol,
        side=payload.side,
        quantity=payload.quantity,
        usdt_amount=payload.usdt_amount,
    )
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unexpected response from trading service",
        )
    if not result.get("success", False):
        error_msg = str(result.get("error", "Market order failed"))
        status_code = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if "not initialized" in error_msg.lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=error_msg)
    return MarketOrderResponse(**result)


@api_router.post(
    "/orders/stop-loss",
    response_model=StopLossResponse,
    dependencies=[Depends(verify_api_key)],
)
def create_stop_loss(payload: StopLossRequest) -> StopLossResponse:
    """Place a STOP_LOSS_LIMIT sell order for the current wallet balance of `symbol`."""
    clean_symbol = validate_symbol(payload.symbol)
    base_coin = _normalize_base_coin(clean_symbol)
    placed = bool(trading_service.place_stop_loss(base_coin))
    return StopLossResponse(
        symbol=f"{base_coin}USDT",
        action="placed",
        success=placed,
    )


@api_router.delete(
    "/orders/stop-loss/{symbol}",
    response_model=StopLossResponse,
    dependencies=[Depends(verify_api_key)],
)
def delete_stop_loss(symbol: str) -> StopLossResponse:
    """Cancel an active STOP_LOSS_LIMIT sell order for `symbol`."""
    clean_symbol = validate_symbol(symbol)
    base_coin = _normalize_base_coin(clean_symbol)
    removed = bool(trading_service.remove_stop_loss(base_coin))
    return StopLossResponse(
        symbol=f"{base_coin}USDT",
        action="removed",
        success=removed,
    )


@api_router.post(
    "/orders/oco",
    response_model=OCOOrderResponse,
    dependencies=[Depends(verify_api_key)],
)
def create_oco_order(payload: OCOOrderRequest) -> OCOOrderResponse:
    """Place a spot OCO SELL order with take-profit and trailing stop-loss delta."""
    clean_symbol = validate_symbol(payload.symbol)
    result = trading_service.place_oco_order(
        coin=clean_symbol,
        quantity=payload.quantity,
        usdt_amount=payload.usdt_amount,
        take_profit_price=payload.take_profit_price,
        take_profit_pct=payload.take_profit_pct,
        stop_price=payload.stop_price,
        stop_limit_price=payload.stop_limit_price,
        trailing_delta_bips=payload.trailing_delta_bips,
    )
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unexpected response from trading service",
        )
    if not result.get("success", False):
        error_msg = str(result.get("error", "OCO order failed"))
        status_code = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if "not initialized" in error_msg.lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=error_msg)
    return OCOOrderResponse(**result)


@api_router.delete(
    "/orders/oco/{symbol}",
    response_model=OCOOrderResponse,
    dependencies=[Depends(verify_api_key)],
)
def delete_oco_order(
    symbol: str,
    order_list_id: int | None = Query(default=None),
) -> OCOOrderResponse:
    """Cancel an active spot OCO order list for `symbol`."""
    clean_symbol = validate_symbol(symbol)
    result = trading_service.cancel_oco_order(
        coin=clean_symbol,
        order_list_id=order_list_id,
    )
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unexpected response from trading service",
        )
    if not result.get("success", False):
        error_msg = str(result.get("error", "Cancel OCO failed"))
        status_code = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if "not initialized" in error_msg.lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=error_msg)
    return OCOOrderResponse(**result)


@api_router.get(
    "/ledger/pnl",
    dependencies=[Depends(verify_api_key)],
)
def get_ledger_pnl(days: int = Query(default=30, ge=0)) -> dict[str, Any]:
    """Return realized PnL summary and open position states from the SQL ledger."""
    summary = ledger.get_pnl_summary(days=days)
    positions = ledger.get_positions(only_open=True)
    return {
        **summary,
        "open_positions": positions,
    }


@api_router.get(
    "/ledger/orders",
    dependencies=[Depends(verify_api_key)],
)
def get_ledger_orders(
    limit: int = Query(default=50, ge=1, le=500),
    symbol: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return recent order execution records from the SQL ledger."""
    clean_symbol = validate_symbol(symbol) if symbol is not None and symbol.strip() else None
    orders = ledger.get_recent_orders(limit=limit, symbol=clean_symbol)
    return {
        "orders": orders,
        "count": len(orders),
    }


@api_router.get("/risk/status")
def get_risk_status() -> dict[str, Any]:
    """Return current portfolio risk manager and circuit-breaker status."""
    return RISK_MANAGER.get_risk_status()


@api_router.post(
    "/risk/reset",
    dependencies=[Depends(verify_api_key)],
)
def reset_risk_circuit_breaker(
    payload: RiskResetRequest | None = Body(default=None),
) -> dict[str, Any]:
    """Reset a triggered daily drawdown circuit breaker back to ACTIVE."""
    equity = payload.current_equity_usdt if payload is not None else None
    return RISK_MANAGER.reset_circuit_breaker(current_equity_usdt=equity)


@api_router.get("/risk/var")
def get_portfolio_var(
    symbols: list[str] | None = Query(
        default=None,
        description="Symbols as repeated query params or comma-separated tickers",
    ),
    portfolio_value_usdt: float = Query(default=10000.0, gt=0),
    horizon_days: int = Query(default=1, ge=1, le=365),
    period: str = Query(default="1d", min_length=1),
    lookback_bars: int = Query(default=180, ge=3, le=1000),
) -> dict[str, Any]:
    """Compute multi-asset Pearson correlation and parametric/historical VaR & CVaR."""
    clean_period = validate_timeframe(period)
    if symbols is None:
        clean_symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    else:
        raw_items: list[str] = []
        for entry in symbols:
            for part in entry.split(","):
                if part.strip():
                    raw_items.append(part)
        if not raw_items:
            raise HTTPException(status_code=422, detail="At least one symbol is required.")
        if len(raw_items) > 12:
            raise HTTPException(status_code=422, detail="Maximum 12 symbols are allowed.")
        clean_symbols = [validate_symbol(item) for item in raw_items]

    try:
        return RISK_MANAGER.calculate_portfolio_var(
            symbols=clean_symbols,
            portfolio_value_usdt=portfolio_value_usdt,
            horizon_days=horizon_days,
            period=clean_period,
            lookback_bars=lookback_bars,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@api_router.post("/risk/var")
def calculate_portfolio_var_route(payload: PortfolioVarRequest) -> dict[str, Any]:
    """Compute multi-asset portfolio VaR/CVaR and correlation matrix from custom or market data."""
    if len(payload.symbols) > 12:
        raise HTTPException(status_code=422, detail="Maximum 12 symbols are allowed.")
    clean_symbols = [validate_symbol(sym) for sym in payload.symbols]
    clean_period = validate_timeframe(payload.period)

    clean_series = (
        {validate_symbol(sym): series for sym, series in payload.price_series_by_symbol.items()}
        if payload.price_series_by_symbol is not None
        else None
    )
    clean_weights: dict[str, float] | list[float] | None = (
        {validate_symbol(sym): weight for sym, weight in payload.weights.items()}
        if isinstance(payload.weights, dict)
        else payload.weights
    )

    try:
        return RISK_MANAGER.calculate_portfolio_var(
            symbols=clean_symbols,
            weights=clean_weights,
            portfolio_value_usdt=payload.portfolio_value_usdt,
            horizon_days=payload.horizon_days,
            period=clean_period,
            lookback_bars=payload.lookback_bars,
            price_series_by_symbol=clean_series,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@api_router.get("/streams/status")
def get_streams_status() -> dict[str, Any]:
    """Return current Binance WebSocket stream status and telemetry counters."""
    return websocket_service.get_stream_status()


@api_router.post(
    "/streams/start",
    dependencies=[Depends(verify_api_key)],
)
def start_websocket_streams(
    payload: StreamStartRequest | None = Body(default=None),
) -> dict[str, Any]:
    """Start Binance WebSocket kline and optional user-data streams."""
    raw_symbols = payload.symbols if payload is not None else None
    symbols = [validate_symbol(s) for s in raw_symbols] if raw_symbols is not None else None
    interval = validate_timeframe(payload.interval if payload is not None else "1m")
    include_user = payload.include_user_stream if payload is not None else True
    return websocket_service.start_streams(
        symbols=symbols,
        interval=interval,
        include_user_stream=include_user,
    )


@api_router.post(
    "/streams/stop",
    dependencies=[Depends(verify_api_key)],
)
def stop_websocket_streams() -> dict[str, Any]:
    """Stop all active Binance WebSocket streams."""
    return websocket_service.stop_streams()


@api_router.post("/backtest/optimize")
def optimize_backtest(payload: BacktestOptimizeRequest) -> dict[str, Any]:
    """Run walk-forward Golden Five parameter optimization for `payload.symbol`."""
    clean_symbol = validate_symbol(payload.symbol)
    clean_period = validate_timeframe(payload.period)

    if payload.folds is not None and payload.folds > 10:
        raise HTTPException(
            status_code=422,
            detail="Parameter grid exceeds maximum 64 combinations per request.",
        )

    required_bars = max(360, int(payload.in_sample_bars) + int(payload.out_of_sample_bars) * 3)
    implied_folds = (
        max(1, (required_bars - int(payload.in_sample_bars)) // int(payload.out_of_sample_bars))
        if required_bars >= int(payload.in_sample_bars) + int(payload.out_of_sample_bars)
        else 1
    )
    if implied_folds > 10:
        raise HTTPException(
            status_code=422,
            detail="Parameter grid exceeds maximum 64 combinations per request.",
        )

    if payload.param_grid is not None:
        if not payload.param_grid:
            raise HTTPException(
                status_code=422,
                detail="Parameter grid exceeds maximum 64 combinations per request.",
            )
        total_combinations = math.prod(len(vals) for vals in payload.param_grid.values())
        if total_combinations <= 0 or total_combinations > 64:
            raise HTTPException(
                status_code=422,
                detail="Parameter grid exceeds maximum 64 combinations per request.",
            )

    extra_kwargs: dict[str, Any] = {}
    for field_name in (
        "slippage_bps",
        "trailing_stop_pct",
        "trailing_buy_pct",
        "entry_delay_bars",
        "smart_execution",
    ):
        if field_name in payload.model_fields_set:
            extra_kwargs[field_name] = getattr(payload, field_name)

    opt_mod = _get_optimizer_module()
    try:
        result = _call_walk_forward_optimization(
            opt_mod,
            symbol=clean_symbol,
            period=clean_period,
            in_sample_bars=payload.in_sample_bars,
            out_of_sample_bars=payload.out_of_sample_bars,
            initial_capital=payload.initial_capital,
            param_grid=payload.param_grid,
            execution_kwargs=extra_kwargs or None,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(result, dict):
        return result
    return {"result": result}


@api_router.get("/exchanges")
def get_supported_exchanges() -> dict[str, Any]:
    """Return supported CCXT and native exchange adapters."""
    adapter_mod = _get_exchange_adapter_module()
    try:
        exchanges = adapter_mod.list_supported_exchanges()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exchanges, dict):
        return exchanges
    items = list(exchanges)
    return {"exchanges": items, "count": len(items)}


@api_router.get("/exchanges/{exchange_id}/ticker/{symbol}")
def get_exchange_ticker(exchange_id: str, symbol: str) -> dict[str, Any]:
    """Fetch normalized spot ticker data for `symbol` from `exchange_id`."""
    clean_symbol = validate_symbol(symbol)
    adapter_mod = _get_exchange_adapter_module()
    try:
        adapter = adapter_mod.get_exchange_adapter(exchange_id)
        ticker = adapter.fetch_ticker(clean_symbol)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(ticker, dict):
        return ticker
    return {"exchange_id": exchange_id, "symbol": clean_symbol, "ticker": ticker}
