"""Unified CLI entrypoint for Binance Trading Bot."""

import argparse
import threading

import uvicorn

from src.api.app import app
from src.bot import main as BOT
from src.config import get_settings
from src.mcp.server import mcp
from src.services.websocket_service import STREAM_MANAGER
from src.utils.logger import LOGGER


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for runtime mode and server bind settings."""
    active_settings = get_settings()
    parser = argparse.ArgumentParser(description="Binance Trading Bot unified CLI")
    parser.add_argument(
        "--mode",
        choices=["all", "api", "bot", "mcp"],
        default="all",
        help="Execution mode: all, api, bot, or mcp (default: all).",
    )
    parser.add_argument(
        "--host",
        default=active_settings.api_host,
        help="Host address for the FastAPI server.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=active_settings.api_port,
        help="Port number for the FastAPI server.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Dispatch execution according to the selected CLI mode."""
    args = parse_args(argv)
    active_settings = get_settings()

    if args.mode == "mcp":
        mcp.run(transport="stdio")
        return

    if args.mode == "bot":
        LOGGER.info("Starting Binance Trading Bot (bot mode)")
        BOT.run()
        return

    if args.mode == "all":
        if active_settings.enable_telegram_bot and (active_settings.telegram_token or "").strip():
            LOGGER.info("Starting Telegram bot and scheduler daemon thread")
            bot_thread = threading.Thread(target=BOT.run, name="telegram-bot", daemon=True)
            bot_thread.start()
        else:
            LOGGER.info("Telegram bot daemon skipped (enable_telegram_bot=False or token missing)")

        ws_started = False
        if active_settings.enable_websocket:
            LOGGER.info("Starting Binance WebSocket stream manager")
            try:
                STREAM_MANAGER.start()
                ws_started = True
            except Exception as exc:
                LOGGER.warning(f"WebSocket stream startup skipped: {exc}")

        try:
            LOGGER.info(f"Starting FastAPI + MCP server on {args.host}:{args.port}")
            uvicorn.run(app, host=args.host, port=args.port)
        finally:
            if ws_started:
                STREAM_MANAGER.stop()
        return

    if args.mode == "api":
        LOGGER.info(f"Starting FastAPI server on {args.host}:{args.port}")
        uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        LOGGER.critical(f"App Crashed: {e}")
        raise
