"""Integration tests for /health readiness and idempotent database seeding."""

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.models import (
    ApiKey,
    EvalDataset,
    MockOrder,
    PlatformSetting,
    Prompt,
    PromptVersion,
    Team,
)
from app.db.seed import seed_database
from app.db.session import create_engine_and_sessionmaker
from app.main import create_app


async def test_health_endpoint_ok(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "postgres": "connected",
        "redis": "connected",
        "version": "0.1.0",
    }


async def test_health_endpoint_degraded_when_redis_fails(settings: Settings) -> None:
    class BrokenRedis:
        async def ping(self) -> bool:
            raise ConnectionError("redis unreachable")

        async def aclose(self) -> None:
            return None

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        original_redis = app.state.redis
        app.state.redis = BrokenRedis()
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
                response = await ac.get("/health")
        finally:
            app.state.redis = original_redis

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "postgres": "connected",
        "redis": "error",
        "version": "0.1.0",
    }


async def test_health_endpoint_degraded_when_postgres_fails(settings: Settings) -> None:
    class BrokenSessionFactory:
        def __call__(self):
            raise RuntimeError("postgres unreachable")

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        original_factory = app.state.db_session_factory
        app.state.db_session_factory = BrokenSessionFactory()
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
                response = await ac.get("/health")
        finally:
            app.state.db_session_factory = original_factory

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "postgres": "error",
        "redis": "connected",
        "version": "0.1.0",
    }


async def test_seed_is_idempotent(settings: Settings) -> None:
    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            await seed_database(session)
            await seed_database(session)

            teams_count = await session.scalar(select(func.count()).select_from(Team))
            keys_count = await session.scalar(select(func.count()).select_from(ApiKey))
            prompts_count = await session.scalar(select(func.count()).select_from(Prompt))
            versions_count = await session.scalar(
                select(func.count()).select_from(PromptVersion)
            )
            datasets_count = await session.scalar(
                select(func.count()).select_from(EvalDataset)
            )
            orders_count = await session.scalar(select(func.count()).select_from(MockOrder))
            settings_count = await session.scalar(
                select(func.count()).select_from(PlatformSetting)
            )

            assert teams_count == 7
            assert keys_count == 5
            assert prompts_count == 5
            assert versions_count == 9
            assert datasets_count == 1
            assert orders_count == 3
            assert settings_count == 1
    finally:
        await engine.dispose()
