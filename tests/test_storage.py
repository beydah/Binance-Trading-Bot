import copy

import pytest

from src.data import storage as STORE


@pytest.fixture
def temp_data_dir(tmp_path):
    original_dir = STORE.DATA_DIR
    STORE.DATA_DIR = str(tmp_path)
    yield tmp_path
    STORE.DATA_DIR = original_dir


def test_save_load_coinlist(temp_data_dir):
    coins = ["BTC", "ETH", "BNB"]
    STORE.save_coinlist(coins)

    loaded = STORE.load_coinlist()
    assert loaded == coins

    STORE.append_coinlist("SOL")
    loaded = STORE.load_coinlist()
    assert "SOL" in loaded
    assert len(loaded) == 4


def test_save_load_wallet(temp_data_dir):
    wallet = [
        ["BTC", 1.5, 75000.0],
        ["ETH", 10.0, 30000.0],
    ]
    STORE.save_wallet(wallet)

    loaded = STORE.load_wallet()
    assert not loaded.empty
    assert len(loaded) == 2
    assert loaded.iloc[0]["Coin"] == "BTC"
    assert float(loaded.iloc[0]["Balance"]) == 1.5


def test_save_load_candles_does_not_mutate_input(temp_data_dir):
    candles = [
        [1600000000000, "100", "110", "90", "105", "1000", 1600000060000, 0, 0, 0, 0, 0]
    ]
    original_snapshot = copy.deepcopy(candles)

    STORE.save_candles("BTC", "15m", candles)

    # Caller's input list must remain unmodified
    assert candles == original_snapshot

    loaded = STORE.load_candles("BTC", "15m")
    assert not loaded.empty
    assert isinstance(loaded.iloc[0]["Open Time"], str)
    assert float(loaded.iloc[0]["Open Price"]) == 100.0


def test_save_load_trades(temp_data_dir):
    empty_df = STORE.load_trades()
    assert empty_df.empty

    STORE.save_trade(
        {
            "symbol": "BTCUSDT",
            "side": "BUY",
            "quantity": "0.01",
            "price": 50000.0,
            "usdt_amount": 500.0,
            "order_id": "111",
            "status": "FILLED",
        }
    )

    loaded = STORE.load_trades()
    assert len(loaded) == 1
    assert loaded.iloc[0]["Symbol"] == "BTCUSDT"
    assert loaded.iloc[0]["Side"] == "BUY"
    assert float(loaded.iloc[0]["Price"]) == 50000.0
