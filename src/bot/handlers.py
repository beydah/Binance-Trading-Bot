"""Telegram message command router and background trading loop state."""

import threading
import time

from src.bot import messenger as MSG
from src.constants import HELP_MESSAGE, INFO_MESSAGE, START_MESSAGE, TRADE_MESSAGE
from src.data import storage as STORE
from src.services import market_data_service as DATA
from src.trading import strategy as STRATEGY
from src.utils.logger import LOGGER


class BotState:
    """Mutable runtime state for interactive bot commands and background trading."""

    is_trading: bool = False
    write_mode: str | None = None


STATE = BotState()
_TRADE_LOCK = threading.Lock()


def _start_trading_loop() -> None:
    STATE.is_trading = True
    MSG.send_message("Trade Bot Started")

    while STATE.is_trading:
        try:
            wallet = DATA.update_wallet()
            if wallet is not None:
                STRATEGY.process_sell_signals(wallet)
            STRATEGY.process_buy_signals()
        except Exception as e:
            LOGGER.error(f"Trade Loop Error: {e}")

        time.sleep(5)

    MSG.send_message("Trade Bot Stopped")


def start_trading_background() -> bool:
    """Start the background trading loop thread if not already running."""
    with _TRADE_LOCK:
        if STATE.is_trading:
            return False
        STATE.is_trading = True
        thread = threading.Thread(target=_start_trading_loop, daemon=True)
        thread.start()
        return True


def stop_trading_background() -> bool:
    """Signal the background trading loop to stop."""
    with _TRADE_LOCK:
        if not STATE.is_trading:
            return False
        STATE.is_trading = False
        return True


def handle_message(user_name: str, raw_text: str) -> None:
    """Dispatch incoming Telegram text commands and interactive write modes."""
    text = raw_text.upper().strip()

    if STATE.write_mode:
        if text in ("/EXIT", "EXIT"):
            STATE.write_mode = None
            MSG.send_message("Exited Write Mode")
            return

        if STATE.write_mode == "COINLIST":
            coins = [c.strip() for c in text.split("\n") if c.strip()]
            STORE.save_coinlist(coins)
            DATA.optimize_coinlist()
            MSG.send_message("Coinlist Saved")

        elif STATE.write_mode == "INSERT":
            STORE.append_coinlist(text)
            MSG.send_message(f"Inserted {text}")

        elif STATE.write_mode == "DROP":
            current = STORE.load_coinlist()
            if text in current:
                current.remove(text)
                STORE.save_coinlist(current)
                MSG.send_message(f"Dropped {text}")
            else:
                MSG.send_message(f"{text} not found")

        elif STATE.write_mode == "BACKTEST":
            parts = [p.strip() for p in text.split(",")]
            coin = parts[0]
            entry = float(parts[1]) if len(parts) > 1 else 1000.0
            monthly = float(parts[2]) if len(parts) > 2 else 100.0
            MSG.send_message(f"Running Backtest for {coin}...")
            STRATEGY.backtest(coin, p_wallet_u=entry, p_monthly=monthly)

        STATE.write_mode = None
        return

    if text in ("START", "/START"):
        MSG.send_message(f"Hello {user_name}! {START_MESSAGE}")
    elif text in ("INFO", "/INFO"):
        MSG.send_message(INFO_MESSAGE)
    elif text in ("HELP", "/HELP"):
        MSG.send_message(HELP_MESSAGE)
    elif text in ("TRADE", "/TRADE"):
        MSG.send_message(TRADE_MESSAGE)
    elif text == "WRITE COINLIST":
        STATE.write_mode = "COINLIST"
        MSG.send_message("Enter Coinlist (one per line). Type '/exit' to cancel.")
    elif text == "INSERT COINLIST":
        STATE.write_mode = "INSERT"
        MSG.send_message("Enter Coin to Insert. Type '/exit' to cancel.")
    elif text == "DROP COINLIST":
        STATE.write_mode = "DROP"
        MSG.send_message("Enter Coin to Drop. Type '/exit' to cancel.")
    elif text == "BACKTEST COIN":
        STATE.write_mode = "BACKTEST"
        MSG.send_message("Enter Coin, Initial Capital, Monthly Addition (e.g. BTC, 1000, 100).")
    elif text == "ANALYSIS WALLET":
        DATA.calculate_wallet_changes()
        MSG.send_message("Wallet Analysis Updated")
    elif text == "OPEN TRADE":
        if not start_trading_background():
            MSG.send_message("Trade is already running")
    elif text == "CLOSE TRADE":
        if not stop_trading_background():
            MSG.send_message("Trade is not running")
    else:
        MSG.send_message(f"Unknown command: {text}. Try '/info'")
