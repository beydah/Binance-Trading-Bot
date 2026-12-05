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
        populate_by_name=True,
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

    api_host: str = Field(default="0.0.0.0")  # nosec B104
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

    metrics_enabled: bool = Field(default=True, alias="METRICS_ENABLED")
    otel_service_name: str = Field(default="binance-trading-bot", alias="OTEL_SERVICE_NAME")
    otel_exporter_otlp_endpoint: str = Field(default="", alias="OTEL_EXPORTER_OTLP_ENDPOINT")
    cors_allowed_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        alias="CORS_ALLOWED_ORIGINS",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Return non-empty stripped CORS origins parsed from `cors_allowed_origins`."""
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application Settings instance."""
    return Settings()


settings: Settings = get_settings()
