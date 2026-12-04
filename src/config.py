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

    telegram_token: str = Field(default="")
    telegram_user_id: str = Field(default="")

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.8-flash")

    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000)
    api_secret_key: str = Field(default="")

    enable_telegram_bot: bool = Field(default=False)
    enable_scheduler: bool = Field(default=True)

    data_dir: str = Field(default=".data")
    log_level: str = Field(default="INFO")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application Settings instance."""
    return Settings()


settings: Settings = get_settings()
