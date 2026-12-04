import logging
import sys
from pathlib import Path

from src.config import settings


def _resolve_log_level(level: int | str | None) -> int:
    """Resolve an integer or string log level, defaulting to configured settings."""
    if level is None:
        level = settings.log_level
    if isinstance(level, int):
        return level
    if isinstance(level, str):
        return getattr(logging, level.strip().upper(), logging.INFO)
    return logging.INFO


# region Logger Setup
def F_Setup_Logger(p_name: str = "BinanceBot", p_log_level: int | str | None = None) -> logging.Logger:
    """Configure and return a logger instance respecting `settings.log_level`."""
    resolved_level = _resolve_log_level(p_log_level)
    logger: logging.Logger = logging.getLogger(p_name)
    logger.setLevel(resolved_level)

    if logger.hasHandlers():
        for handler in logger.handlers:
            handler.setLevel(resolved_level)
        return logger

    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    # Console Handler
    c_handler = logging.StreamHandler(sys.stdout)
    c_handler.setLevel(resolved_level)
    c_handler.setFormatter(formatter)
    logger.addHandler(c_handler)

    # File Handler
    logs_dir = Path("logs")
    logs_dir.mkdir(parents=True, exist_ok=True)
    f_handler = logging.FileHandler(logs_dir / "bot.log", encoding="utf-8")
    f_handler.setLevel(resolved_level)
    f_handler.setFormatter(formatter)
    logger.addHandler(f_handler)

    return logger
# endregion


LOGGER: logging.Logger = F_Setup_Logger()
