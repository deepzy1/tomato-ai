"""FastAPI application factory and lifespan management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
import httpx
import redis.asyncio as aioredis

from app.api.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.db.session import create_engine_and_sessionmaker


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize and cleanly tear down Postgres, Redis, and HTTP client pools."""
    settings: Settings = app.state.settings
    engine, session_factory = create_engine_and_sessionmaker(settings)
    redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    http_client = httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0))

    app.state.db_engine = engine
    app.state.db_session_factory = session_factory
    app.state.redis = redis_client
    app.state.http_client = http_client

    try:
        yield
    finally:
        await http_client.aclose()
        await redis_client.aclose()
        await engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Tomato AI FastAPI application."""
    resolved_settings = settings or get_settings()
    application = FastAPI(
        title="Tomato AI LLM Gateway Platform",
        version=resolved_settings.APP_VERSION,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    register_error_handlers(application)
    application.include_router(health_router)
    return application


app = create_app()
