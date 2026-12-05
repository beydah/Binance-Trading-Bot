"""Gemini Interactions API service for structured trading signal and risk evaluation."""

from __future__ import annotations

import json
import time
from typing import Any, Literal

from google import genai
from pydantic import BaseModel, Field

from src.config import get_settings
from src.services import market_data_service, telemetry, trading_service
from src.utils.logger import LOGGER

TRADING_RISK_SYSTEM_PROMPT = """You are an institutional cryptocurrency spot-market quantitative analyst and risk manager.
Your task is to evaluate technical indicator snapshots (price, moving averages such as EMA20/SMA40/SMA80/SMA160, RSI, Stochastic RSI, MACD, Bollinger Bands, ATR, and Golden Five composite scores) and produce a disciplined, risk-aware trading signal.

Guidelines:
- Output strictly valid JSON conforming to the provided schema.
- Recommend BUY only when trend, momentum, and Golden Five alignment support upside with manageable downside risk.
- Recommend SELL when momentum/trend deterioration or overbought exhaustion indicates exiting or reducing exposure.
- Default to HOLD when signals are mixed, low-conviction, or volatility/ATR risk is excessive.
- Scale confidence (0.0 to 1.0) and suggested_position_pct (0.0 to 100.0) conservatively based on signal alignment and risk_level.
- Provide concrete stop_loss_price and take_profit_price levels whenever action is BUY or SELL (or null if data is insufficient).
- Always list concise, objective key_factors and explicit risk_warnings."""


class AISignalInterpretation(BaseModel):
    """Structured trading signal and risk assessment produced by Gemini."""

    symbol: str
    interval: str
    action: Literal["BUY", "SELL", "HOLD"]
    confidence: float = Field(ge=0.0, le=1.0)
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "EXTREME"]
    suggested_position_pct: float = Field(ge=0.0, le=100.0)
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    rationale: str
    key_factors: list[str]
    risk_warnings: list[str]


def _build_signal_prompt(symbol: str, interval: str, analysis: dict[str, Any]) -> str:
    """Format market analysis metrics into a prompt payload for Gemini."""
    payload = {
        "symbol": symbol,
        "interval": interval,
        "analysis": analysis,
    }
    return (
        "Analyze the following cryptocurrency market snapshot and produce a structured "
        "spot-trading signal and risk interpretation.\n\n"
        f"{json.dumps(payload, indent=2, default=str)}"
    )


def evaluate_coin_signal(
    symbol: str,
    interval: str = "1h",
    execute: bool = False,
    usdt_amount: float | None = None,
    analysis_data: dict[str, Any] | None = None,
    quantity: float | None = None,
) -> dict[str, Any]:
    """Evaluate a coin with Gemini structured output and optionally execute spot orders.

    Args:
        symbol: Base ticker or USDT trading pair (e.g., ``"BTC"`` or ``"BTCUSDT"``).
        interval: Kline interval string (e.g., ``"1h"``, ``"4h"``).
        execute: When ``True`` and AI recommends ``BUY`` or ``SELL``, submits a market order.
        usdt_amount: Quote USDT notional to allocate when executing an order.
        analysis_data: Optional precomputed technical analysis snapshot to avoid re-fetching candles.
        quantity: Optional base asset quantity to allocate when executing an order.

    Returns:
        Dictionary containing ``analysis``, ``ai_signal``, and ``execution`` details.

    Raises:
        RuntimeError: If ``GEMINI_API_KEY`` is not configured.
        ValueError: If Gemini returns an empty or invalid structured payload.
    """
    active_settings = get_settings()
    api_key = (active_settings.gemini_api_key or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    analysis = analysis_data or market_data_service.analyze_coin(symbol, interval=interval)
    prompt_payload = _build_signal_prompt(symbol=symbol, interval=interval, analysis=analysis)

    model_name = active_settings.gemini_model
    start_time = time.perf_counter()
    try:
        with telemetry.trace_operation(
            "gemini.evaluate_signal",
            {"symbol": symbol, "interval": interval, "model": model_name},
        ):
            client = genai.Client(api_key=api_key)
            interaction = client.interactions.create(
                model=model_name,
                system_instruction=TRADING_RISK_SYSTEM_PROMPT,
                input=prompt_payload,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": AISignalInterpretation.model_json_schema(),
                },
                store=False,
            )

            output_text = getattr(interaction, "output_text", None)
            if not output_text:
                raise ValueError("Gemini interaction returned empty output_text")

            parsed = AISignalInterpretation.model_validate_json(output_text)
    except Exception:
        telemetry.record_gemini_call(model_name, "error", time.perf_counter() - start_time)
        raise

    telemetry.record_gemini_call(model_name, "success", time.perf_counter() - start_time)
    LOGGER.info(
        f"AI signal evaluated for {symbol} ({interval}): "
        f"action={parsed.action}, confidence={parsed.confidence:.2f}, risk={parsed.risk_level}"
    )

    execution_result: dict[str, Any] = {
        "executed": False,
        "reason": "Dry-run mode (execute=False)" if not execute else "AI action is HOLD",
    }

    if execute and parsed.action in ("BUY", "SELL"):
        effective_usdt = usdt_amount
        if effective_usdt is None and quantity is None:
            default_usdt = getattr(active_settings, "default_trade_usdt", None)
            if default_usdt is not None and float(default_usdt) > 0:
                effective_usdt = float(default_usdt)

        order_kwargs: dict[str, Any] = {
            "coin": symbol,
            "side": parsed.action,
            "usdt_amount": effective_usdt,
        }
        if quantity is not None:
            order_kwargs["quantity"] = quantity

        order_response = trading_service.place_market_order(**order_kwargs)
        order_dict = order_response if isinstance(order_response, dict) else {"result": order_response}
        executed_flag = bool(order_dict.get("executed", order_dict.get("success", False)))
        execution_result = {
            **order_dict,
            "executed": executed_flag,
        }

        if parsed.action == "BUY" and execution_result.get("executed"):
            stop_loss_placed = trading_service.place_stop_loss(symbol)
            execution_result["stop_loss_placed"] = bool(stop_loss_placed)

    return {
        "analysis": analysis,
        "ai_signal": parsed.model_dump(),
        "execution": execution_result,
    }
