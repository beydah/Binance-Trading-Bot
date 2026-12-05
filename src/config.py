"""Centralized Pydantic settings for the Binance Trading Bot."""

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    binance_key: str = Field(default="")
    binance_secret: str = Field(default="")
    binance_testnet: bool = Field(default=False)

    exchange_provider: str = Field(default="binance")
    exchange_api_key: str = Field(default="")
    exchange_api_secret: str = Field(default="")
    exchange_passphrase: str = Field(default="")
    exchange_sandbox: bool = Field(default=False)

    telegram_token: str = Field(default="")
    telegram_user_id: str = Field(default="")

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.8-flash")

    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000)
    api_secret_key: str = Field(default="")

    enable_telegram_bot: bool = Field(default=False)
    enable_scheduler: bool = Field(default=True)

    database_url: str = Field(default="")
    enable_websocket: bool = Field(default=False)
    ws_stale_timeout_seconds: int = Field(default=90)
    max_daily_drawdown_pct: float = Field(default=3.0)
    max_single_position_pct: float = Field(default=25.0)
    max_open_positions: int = Field(default=5)
    default_trailing_delta_bips: int = Field(default=200)
    default_take_profit_pct: float = Field(default=4.0)

    data_dir: str = Field(default=".data")
    log_level: str = Field(default="INFO")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application Settings instance."""
    return Settings()


settings: Settings = get_settings()
