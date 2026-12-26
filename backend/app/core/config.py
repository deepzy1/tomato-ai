"""Application settings loaded from environment variables and .env files."""

from functools import lru_cache
import os
from pathlib import Path
import re

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"
_POSTGRES_PREFIXES = ("postgres+", "postgresql+")
_UNSUPPORTED_ASYNCPG_PARAMS = ("channel_binding", "pgbouncer")
_SSL_TRUTHY_VALUES = {"1", "true", "yes"}
_SSL_FALSY_VALUES = {"0", "false", "no"}
_PRODUCTION_ENV_VALUES = frozenset({"production", "prod", "staging"})
_URL_CREDENTIALS_RE = re.compile(r"://[^:@\s]+:[^@\s]+@")


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs to use the asyncpg driver and compatible query params."""
    cleaned = url.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    if not cleaned:
        return cleaned

    try:
        parsed = make_url(cleaned)
    except ArgumentError:
        return cleaned

    drivername = parsed.drivername
    is_postgres = drivername in ("postgres", "postgresql") or drivername.startswith(
        _POSTGRES_PREFIXES
    )
    if not is_postgres:
        return cleaned

    query = dict(parsed.query)
    if "sslmode" in query:
        sslmode = query.pop("sslmode")
        query.setdefault("ssl", sslmode)
    if "ssl" in query:
        ssl_val = query["ssl"].strip().lower()
        if ssl_val in _SSL_TRUTHY_VALUES:
            query["ssl"] = "require"
        elif ssl_val in _SSL_FALSY_VALUES:
            query["ssl"] = "disable"
    for param in _UNSUPPORTED_ASYNCPG_PARAMS:
        query.pop(param, None)

    normalized = parsed.set(drivername="postgresql+asyncpg", query=query)
    return normalized.render_as_string(hide_password=False)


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
    OPENROUTER_API_KEY: str | None = None

    ENABLE_EVAL_TEST_HOOKS: bool = False
    USD_TO_INR_RATE: float = 85.0
    CORS_ORIGINS: str = "*"
    AGENT_GATEWAY_URL: str | None = None
    AGENT_API_KEY: str | None = None

    # Gateway resilience & reliability settings (Session 3)
    PROVIDER_CONNECT_TIMEOUT_SEC: float = 3.0
    PROVIDER_READ_TIMEOUT_SEC: float = 20.0
    PROVIDER_STREAM_TIMEOUT_SEC: float = 30.0
    RETRY_BACKOFF_MS: int = 150
    CB_FAILURE_THRESHOLD: int = 5
    CB_COOLDOWN_SECONDS: float = 30.0
    CB_FAILURE_WINDOW_SECONDS: int = 60
    ASYNC_USAGE_WORKER_ENABLED: bool = False

    # AI Operations: Semantic Cache & Guardrails settings (Session 4)
    SEMANTIC_CACHE_ENABLED: bool = True
    SEMANTIC_CACHE_THRESHOLD: float = 0.92
    SEMANTIC_CACHE_TTL_MINUTES: int = 30
    EMBEDDING_PROVIDER: str = "local"  # "local" | "gemini" | "openai"
    EMBEDDING_TIMEOUT_SEC: float = 0.25
    JSON_REPAIR_MAX_RETRIES: int = 1

    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_ECHO: bool = False

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_database_url(value)
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


def is_production_env(settings: Settings | None = None) -> bool:
    """Return True when running in production/staging or on Render."""
    cfg = settings or get_settings()
    env_name = (cfg.APP_ENV or "").strip().lower()
    if env_name in _PRODUCTION_ENV_VALUES:
        return True
    render_flag = os.getenv("RENDER", "").strip().lower()
    return render_flag in _SSL_TRUTHY_VALUES


def redact_url_credentials(text: str) -> str:
    """Scrub user:password segments from connection URLs before logging."""
    return _URL_CREDENTIALS_RE.sub("://<redacted>@", text)
