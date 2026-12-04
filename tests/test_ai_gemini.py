"""Unit tests for Wave 2 Gemini structured signal and risk engine."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from src.ai.gemini_service import (
    TRADING_RISK_SYSTEM_PROMPT,
    AISignalInterpretation,
    evaluate_coin_signal,
)
from src.config import get_settings

pytestmark = pytest.mark.static


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    """Ensure cached Settings does not leak across tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _sample_analysis(symbol: str = "BTCUSDT", interval: str = "1h") -> dict:
    return {
        "symbol": symbol,
        "coin": symbol.removesuffix("USDT"),
        "interval": interval,
        "candles_count": 250,
        "price": 65000.0,
        "change_pct": 2.45,
        "signal": "BUY",
        "signal_score": 1,
        "golden_five": [4, 1],
        "indicators": {
            "price": 65000.0,
            "ema_20": 64200.0,
            "sma_40": 63800.0,
            "sma_80": 62900.0,
            "sma_160": 61000.0,
            "rsi": 58.4,
            "rsi_14": 57.1,
            "stoch_rsi_k": 62.0,
            "stoch_rsi_d": 59.5,
            "macd": 310.0,
            "macd_signal": 250.0,
            "macd_histogram": 60.0,
            "bb_upper": 66200.0,
            "bb_middle": 64100.0,
            "bb_lower": 62000.0,
            "atr": 850.0,
            "golden_five": [4, 1],
            "signal_score": 1,
            "signal": "BUY",
        },
    }


def _sample_signal_payload(action: str = "BUY") -> dict:
    return {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "action": action,
        "confidence": 0.82,
        "risk_level": "MEDIUM",
        "suggested_position_pct": 15.0 if action != "HOLD" else 0.0,
        "stop_loss_price": 63300.0 if action == "BUY" else None,
        "take_profit_price": 68500.0 if action == "BUY" else None,
        "rationale": "Golden Five bullish alignment with supportive MACD momentum.",
        "key_factors": [
            "Price holds above EMA20 and SMA40/80/160",
            "Positive MACD histogram expansion",
        ],
        "risk_warnings": [
            "Elevated intraday ATR volatility",
        ],
    }


def test_ai_signal_interpretation_schema_validation():
    payload = _sample_signal_payload("BUY")
    model = AISignalInterpretation.model_validate(payload)

    assert model.symbol == "BTCUSDT"
    assert model.interval == "1h"
    assert model.action == "BUY"
    assert model.confidence == pytest.approx(0.82)
    assert model.risk_level == "MEDIUM"
    assert model.suggested_position_pct == pytest.approx(15.0)
    assert model.stop_loss_price == pytest.approx(63300.0)
    assert model.take_profit_price == pytest.approx(68500.0)
    assert len(model.key_factors) == 2
    assert len(model.risk_warnings) == 1

    # Optional price targets default to None when omitted
    hold_payload = _sample_signal_payload("HOLD")
    hold_payload.pop("stop_loss_price")
    hold_payload.pop("take_profit_price")
    hold_model = AISignalInterpretation.model_validate(hold_payload)
    assert hold_model.stop_loss_price is None
    assert hold_model.take_profit_price is None

    schema = AISignalInterpretation.model_json_schema()
    assert "properties" in schema
    for expected_field in (
        "symbol",
        "interval",
        "action",
        "confidence",
        "risk_level",
        "suggested_position_pct",
        "stop_loss_price",
        "take_profit_price",
        "rationale",
        "key_factors",
        "risk_warnings",
    ):
        assert expected_field in schema["properties"]


@pytest.mark.parametrize(
    ("overrides", "desc"),
    [
        ({"action": "SHORT"}, "invalid action"),
        ({"risk_level": "CRITICAL"}, "invalid risk_level"),
        ({"confidence": 1.25}, "confidence above 1.0"),
        ({"confidence": -0.1}, "confidence below 0.0"),
        ({"suggested_position_pct": 105.0}, "position pct above 100.0"),
        ({"suggested_position_pct": -1.0}, "position pct below 0.0"),
    ],
)
def test_ai_signal_interpretation_rejects_invalid_values(overrides: dict, desc: str):
    payload = {**_sample_signal_payload("BUY"), **overrides}
    with pytest.raises(ValidationError, match=r".+"):
        AISignalInterpretation.model_validate(payload)


def test_evaluate_coin_signal_calls_interactions_create_and_parses_output(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    get_settings.cache_clear()

    analysis = _sample_analysis("BTCUSDT", "1h")
    expected_signal = _sample_signal_payload("HOLD")

    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(expected_signal)
    )

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client) as mock_client_cls,
        patch(
            "src.ai.gemini_service.market_data_service.analyze_coin",
            return_value=analysis,
        ) as mock_analyze,
        patch("src.ai.gemini_service.trading_service.place_market_order") as mock_order,
    ):
        result = evaluate_coin_signal("BTC", interval="1h", execute=False)

    mock_analyze.assert_called_once_with("BTC", interval="1h")
    mock_client_cls.assert_called_once_with(api_key="test-gemini-key")
    mock_client.interactions.create.assert_called_once()

    _, kwargs = mock_client.interactions.create.call_args
    assert kwargs["model"] == "gemini-3.8-flash"
    assert kwargs["system_instruction"] == TRADING_RISK_SYSTEM_PROMPT
    assert "BTC" in kwargs["input"]
    assert "65000.0" in kwargs["input"]
    assert kwargs["response_format"]["type"] == "text"
    assert kwargs["response_format"]["mime_type"] == "application/json"
    assert kwargs["response_format"]["schema"] == AISignalInterpretation.model_json_schema()
    assert kwargs["store"] is False

    assert result["analysis"] == analysis
    assert result["ai_signal"] == expected_signal
    assert result["execution"]["executed"] is False
    mock_order.assert_not_called()


def test_evaluate_coin_signal_uses_precomputed_analysis_data(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    get_settings.cache_clear()

    custom_analysis = _sample_analysis("ETHUSDT", "4h")
    expected_signal = {**_sample_signal_payload("HOLD"), "symbol": "ETHUSDT", "interval": "4h"}

    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(expected_signal)
    )

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch("src.ai.gemini_service.market_data_service.analyze_coin") as mock_analyze,
    ):
        result = evaluate_coin_signal(
            "ETH",
            interval="4h",
            execute=False,
            analysis_data=custom_analysis,
        )

    mock_analyze.assert_not_called()
    assert result["analysis"] == custom_analysis
    assert result["ai_signal"]["symbol"] == "ETHUSDT"


@pytest.mark.parametrize("bad_key", ["", "   "])
def test_evaluate_coin_signal_raises_when_gemini_api_key_missing(monkeypatch, bad_key: str):
    monkeypatch.setenv("GEMINI_API_KEY", bad_key)
    get_settings.cache_clear()

    with (
        patch("src.ai.gemini_service.genai.Client") as mock_client_cls,
        patch("src.ai.gemini_service.market_data_service.analyze_coin") as mock_analyze,
    ):
        with pytest.raises((ValueError, RuntimeError), match="GEMINI_API_KEY is not configured"):
            evaluate_coin_signal("BTC", interval="1h")

    mock_client_cls.assert_not_called()
    mock_analyze.assert_not_called()


def test_evaluate_coin_signal_raises_on_empty_output_text(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    get_settings.cache_clear()

    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(output_text="")

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch(
            "src.ai.gemini_service.market_data_service.analyze_coin",
            return_value=_sample_analysis(),
        ),
    ):
        with pytest.raises(ValueError, match="empty output_text"):
            evaluate_coin_signal("BTC")


def test_evaluate_coin_signal_execute_true_buy_places_order_and_stop_loss(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    get_settings.cache_clear()

    buy_signal = _sample_signal_payload("BUY")
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(buy_signal)
    )

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch(
            "src.ai.gemini_service.market_data_service.analyze_coin",
            return_value=_sample_analysis(),
        ),
        patch(
            "src.ai.gemini_service.trading_service.place_market_order",
            return_value={"success": True, "symbol": "BTCUSDT", "side": "BUY", "order_id": "101"},
        ) as mock_order,
        patch(
            "src.ai.gemini_service.trading_service.place_stop_loss",
            return_value=True,
        ) as mock_sl,
    ):
        result = evaluate_coin_signal("BTC", interval="1h", execute=True, usdt_amount=150.0)

    mock_order.assert_called_once_with(coin="BTC", side="BUY", usdt_amount=150.0)
    mock_sl.assert_called_once_with("BTC")
    assert result["execution"]["executed"] is True
    assert result["execution"]["stop_loss_placed"] is True


def test_evaluate_coin_signal_execute_true_buy_failed_order_skips_stop_loss(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    get_settings.cache_clear()

    buy_signal = _sample_signal_payload("BUY")
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(buy_signal)
    )

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch(
            "src.ai.gemini_service.market_data_service.analyze_coin",
            return_value=_sample_analysis(),
        ),
        patch(
            "src.ai.gemini_service.trading_service.place_market_order",
            return_value={"success": False, "error": "Insufficient balance"},
        ) as mock_order,
        patch("src.ai.gemini_service.trading_service.place_stop_loss") as mock_sl,
    ):
        result = evaluate_coin_signal("BTC", interval="1h", execute=True, usdt_amount=150.0)

    mock_order.assert_called_once_with(coin="BTC", side="BUY", usdt_amount=150.0)
    mock_sl.assert_not_called()
    assert result["execution"]["executed"] is False


def test_evaluate_coin_signal_execute_true_sell_places_order_without_stop_loss(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    get_settings.cache_clear()

    sell_signal = _sample_signal_payload("SELL")
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(sell_signal)
    )

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch(
            "src.ai.gemini_service.market_data_service.analyze_coin",
            return_value=_sample_analysis(),
        ),
        patch(
            "src.ai.gemini_service.trading_service.place_market_order",
            return_value={"success": True, "symbol": "BTCUSDT", "side": "SELL", "order_id": "102"},
        ) as mock_order,
        patch("src.ai.gemini_service.trading_service.place_stop_loss") as mock_sl,
    ):
        result = evaluate_coin_signal("BTC", interval="1h", execute=True, usdt_amount=150.0)

    mock_order.assert_called_once_with(coin="BTC", side="SELL", usdt_amount=150.0)
    mock_sl.assert_not_called()
    assert result["execution"]["executed"] is True


def test_evaluate_coin_signal_execute_false_does_not_place_orders_even_on_buy(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    get_settings.cache_clear()

    buy_signal = _sample_signal_payload("BUY")
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text=json.dumps(buy_signal)
    )

    with (
        patch("src.ai.gemini_service.genai.Client", return_value=mock_client),
        patch(
            "src.ai.gemini_service.market_data_service.analyze_coin",
            return_value=_sample_analysis(),
        ),
        patch("src.ai.gemini_service.trading_service.place_market_order") as mock_order,
        patch("src.ai.gemini_service.trading_service.place_stop_loss") as mock_sl,
    ):
        result = evaluate_coin_signal("BTC", interval="1h", execute=False, usdt_amount=150.0)

    mock_order.assert_not_called()
    mock_sl.assert_not_called()
    assert result["execution"]["executed"] is False
