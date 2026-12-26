"""FastAPI application factory and lifespan management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx
import redis.asyncio as aioredis

from app.api.admin import router as admin_router
from app.api.agent import router as agent_router
from app.api.eval_hooks import router as eval_hooks_router
from app.api.gateway import router as gateway_router
from app.api.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.db.session import create_engine_and_sessionmaker
from app.gateway.cache import EmbeddingService, SemanticCacheService
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize and cleanly tear down Postgres, Redis, and HTTP client pools."""
    settings: Settings = app.state.settings
    engine, session_factory = create_engine_and_sessionmaker(settings)
    redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            settings.PROVIDER_READ_TIMEOUT_SEC,
            connect=settings.PROVIDER_CONNECT_TIMEOUT_SEC,
        )
    )
    provider_registry = ProviderRegistry(
        {
            "openai": OpenAIAdapter(
                http_client=http_client,
                api_key=settings.OPENAI_API_KEY,
                connect_timeout_sec=settings.PROVIDER_CONNECT_TIMEOUT_SEC,
            ),
            "gemini": GeminiAdapter(
                http_client=http_client,
                api_key=settings.GEMINI_API_KEY,
                connect_timeout_sec=settings.PROVIDER_CONNECT_TIMEOUT_SEC,
            ),
            "openrouter": OpenAIAdapter(
                http_client=http_client,
                api_key=settings.OPENROUTER_API_KEY,
                base_url="https://openrouter.ai/api/v1",
                connect_timeout_sec=settings.PROVIDER_CONNECT_TIMEOUT_SEC,
                name="openrouter",
            ),
        }
    )

    embedding_service = EmbeddingService(
        provider=settings.EMBEDDING_PROVIDER,
        http_client=http_client,
        openai_api_key=settings.OPENAI_API_KEY,
        gemini_api_key=settings.GEMINI_API_KEY,
        timeout_sec=settings.EMBEDDING_TIMEOUT_SEC,
    )
    semantic_cache = SemanticCacheService(
        session_factory=session_factory,
        redis_client=redis_client,
        embedder=embedding_service,
    )

    app.state.db_engine = engine
    app.state.db_session_factory = session_factory
    app.state.redis = redis_client
    app.state.http_client = http_client
    app.state.provider_registry = provider_registry
    app.state.embedding_service = embedding_service
    app.state.semantic_cache = semantic_cache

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
    raw_origins = [
        origin.strip()
        for origin in resolved_settings.CORS_ORIGINS.split(",")
        if origin.strip()
    ]
    allow_all = "*" in raw_origins or not raw_origins
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if allow_all else raw_origins,
        allow_credentials=not allow_all,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Tomato-Trace-Id",
            "X-Tomato-Provider",
            "X-Tomato-Model",
            "X-Tomato-Cache",
            "X-Tomato-Fallback",
            "X-Tomato-Gateway-Overhead-Ms",
            "Retry-After",
        ],
    )
    register_error_handlers(application)
    application.include_router(health_router)
    application.include_router(gateway_router)
    application.include_router(eval_hooks_router)
    application.include_router(admin_router)
    application.include_router(agent_router)
    return application


app = create_app()
