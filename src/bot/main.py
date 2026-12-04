"""Telegram bot polling and scheduled market-data jobs."""

import threading
import time

try:
    import schedule
except ImportError:
    schedule = None

try:
    import telebot
except ImportError:
    telebot = None

from src.bot import handlers as H
from src.bot import messenger as MSG
from src.config import settings
from src.constants import TELEGRAM_TOKEN, TELEGRAM_USER_ID
from src.services import market_data_service as DATA
from src.utils.logger import LOGGER


def job_new_day() -> None:
    """Run daily wallet valuation and change tracking."""
    try:
        LOGGER.info("Executing New Day Protocol")
        MSG.send_message("New Day Protocol Start")
        DATA.calculate_wallet_changes()
    except Exception as e:
        LOGGER.error(f"New Day Job Error: {e}")


def job_new_hour() -> None:
    """Run hourly coinlist performance analysis and favorites refresh."""
    try:
        LOGGER.info("Executing New Hour Protocol")
        MSG.send_message("New Hour Protocol Start")
        DATA.calculate_coinlist_changes()
        DATA.update_favorites()
    except Exception as e:
        LOGGER.error(f"New Hour Job Error: {e}")


def run_scheduler() -> None:
    """Start the blocking scheduler loop for hourly and daily jobs."""
    if schedule is None:
        LOGGER.error("schedule package is not installed; scheduler disabled.")
        return

    LOGGER.info("Starting Scheduler Processor...")
    schedule.every().hour.at(":00").do(job_new_hour)
    schedule.every().day.at("00:00").do(job_new_day)

    while True:
        try:
            schedule.run_pending()
            time.sleep(1)
        except Exception as e:
            LOGGER.error(f"Scheduler Error: {e}")
            time.sleep(5)


def run() -> None:
    """Start background scheduler (if enabled) and Telegram bot polling."""
    if settings.enable_scheduler:
        scheduler_thread = threading.Thread(target=run_scheduler, daemon=True)
        scheduler_thread.start()

    if telebot is None:
        LOGGER.critical("pyTelegramBotAPI (telebot) is not installed; cannot start Telegram polling.")
        return

    if not TELEGRAM_TOKEN:
        LOGGER.critical("Telegram Token not found!")
        return

    bot = telebot.TeleBot(TELEGRAM_TOKEN)

    @bot.message_handler(func=lambda m: True)
    def on_message(message):
        try:
            if str(message.from_user.id) != TELEGRAM_USER_ID:
                LOGGER.warning(f"Unauthorized access attempt from {message.from_user.id}")
                return
            H.handle_message(message.from_user.first_name, message.text)
        except Exception as e:
            LOGGER.error(f"Message Handler Error: {e}")

    LOGGER.info("Starting Telegram Bot Polling...")
    bot.infinity_polling()
