"""Application settings loaded from environment variables and .env files."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Typed runtime configuration for the Tomato AI backend."""

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV), str(_BACKEND_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_ENV: str = "development"
    APP_VERSION: str = "0.1.0"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = (
        "postgresql+asyncpg://tomato:tomato_dev_password@localhost:5432/tomato_ai"
    )
    REDIS_URL: str = "redis://localhost:6379/0"

    OPENAI_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None

    ENABLE_EVAL_TEST_HOOKS: bool = False
    USD_TO_INR_RATE: float = 85.0

    # Gateway resilience & reliability settings (Session 3)
    PROVIDER_CONNECT_TIMEOUT_SEC: float = 3.0
    PROVIDER_READ_TIMEOUT_SEC: float = 20.0
    PROVIDER_STREAM_TIMEOUT_SEC: float = 30.0
    RETRY_BACKOFF_MS: int = 150
    CB_FAILURE_THRESHOLD: int = 5
    CB_COOLDOWN_SECONDS: float = 30.0
    CB_FAILURE_WINDOW_SECONDS: int = 60
    ASYNC_USAGE_WORKER_ENABLED: bool = False

    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_ECHO: bool = False


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
