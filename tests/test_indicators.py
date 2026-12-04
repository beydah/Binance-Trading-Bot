import numpy as np
import pandas as pd
import pytest

from src.core import indicators as IND


@pytest.fixture
def sample_prices():
    # 250 monotonically increasing points for MA200/MA160 tests
    return pd.Series([float(i) for i in range(250)])


def test_rsi_signal():
    assert IND.F_Rsi_Signal(20) == 1
    assert IND.F_Rsi_Signal(80) == -1
    assert IND.F_Rsi_Signal(50) == 0


def test_dca_signal():
    assert IND.F_Dca_Signal(100, 110, 100, 105) == 1
    assert IND.F_Dca_Signal(100, 90, 100, 100) == -1


def test_golden_cross_signal():
    assert IND.F_Golden_Cross_Signal(50, 200, 50, 100) == 1
    assert IND.F_Golden_Cross_Signal(50, 50, 50, 100) == -1


def test_wrappers_with_series_and_list(sample_prices):
    sma20 = IND.F_Sma(20, sample_prices)
    assert len(sma20) == 250
    assert pd.isna(sma20[18])
    assert not pd.isna(sma20[19])

    # Also support plain Python lists
    price_list = sample_prices.tolist()
    ema20 = IND.F_Ema(20, price_list)
    assert len(ema20) == 250
    assert pd.isna(ema20.iloc[18])
    assert not pd.isna(ema20.iloc[19])


def test_rsi_edge_cases():
    # Strictly rising -> loss == 0 -> RSI == 100.0
    rising = [float(i) for i in range(1, 40)]
    rsi_up = IND.rsi(rising, length=10)
    assert rsi_up.iloc[-1] == pytest.approx(100.0)

    # Strictly falling -> gain == 0 -> RSI == 0.0
    falling = [float(40 - i) for i in range(40)]
    rsi_down = IND.rsi(falling, length=10)
    assert rsi_down.iloc[-1] == pytest.approx(0.0)

    # Flat series -> both gain and loss == 0 -> neutral 50.0
    flat = [100.0] * 30
    rsi_flat = IND.rsi(flat, length=10)
    assert rsi_flat.iloc[-1] == pytest.approx(50.0)


def test_pure_indicators_shapes_and_columns(sample_prices):
    stoch = IND.stoch_rsi(sample_prices, length=5, rsi_length=5, k=5, d=5)
    assert list(stoch.columns) == ["stochRSI_K", "stochRSI_D"]
    assert len(stoch) == 250

    macd_df = IND.macd(sample_prices)
    assert set(["macd", "signal", "histogram"]).issubset(macd_df.columns)
    assert macd_df["macd"].iloc[-1] > 0

    bb_df = IND.bollinger_bands(sample_prices, length=20, std_dev=2.0)
    assert set(["upper", "middle", "lower"]).issubset(bb_df.columns)
    assert bb_df["upper"].iloc[-1] > bb_df["middle"].iloc[-1] > bb_df["lower"].iloc[-1]

    high = sample_prices + 2.0
    low = sample_prices - 2.0
    atr_series = IND.atr(high, low, sample_prices, length=14)
    assert len(atr_series) == 250
    assert atr_series.iloc[-1] > 0


def test_golden_five(sample_prices):
    signals = IND.F_Golden_Five(sample_prices)
    assert isinstance(signals, list)
    assert len(signals) == 2
    assert isinstance(signals[0], int)
    assert isinstance(signals[1], int)

    signals_from_list = IND.F_Golden_Five(sample_prices.tolist())
    assert signals == signals_from_list


def test_compute_indicator_snapshot():
    n = 220
    t = np.linspace(0, 6 * np.pi, n)
    close = 100.0 + np.sin(t) * 10.0 + np.linspace(0, 20, n)
    df = pd.DataFrame(
        {
            "High Price": close + 2.0,
            "Low Price": close - 2.0,
            "Close Price": close,
        }
    )

    snapshot = IND.compute_indicator_snapshot(df)
    expected_keys = {
        "price",
        "ema_20",
        "sma_40",
        "sma_80",
        "sma_160",
        "rsi",
        "rsi_14",
        "stoch_rsi_k",
        "stoch_rsi_d",
        "macd",
        "macd_signal",
        "macd_histogram",
        "bb_upper",
        "bb_middle",
        "bb_lower",
        "atr",
        "golden_five",
        "signal_score",
        "signal",
    }
    assert expected_keys.issubset(snapshot.keys())
    assert snapshot["signal"] in {"BUY", "SELL", "HOLD"}
    assert snapshot["atr"] is not None and snapshot["atr"] > 0
    assert isinstance(snapshot["golden_five"], list) and len(snapshot["golden_five"]) == 2
