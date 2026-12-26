"""Integration tests for /health readiness and idempotent database seeding."""

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.refund_agent import _SEED_CS_KEY_TOKEN, _resolve_agent_api_key
from app.core.config import Settings
from app.core.security import hash_api_key
from app.db.models import (
    ApiKey,
    EvalDataset,
    MockOrder,
    PlatformSetting,
    Prompt,
    PromptVersion,
    Team,
)
from app.db.seed import (
    SEED_API_KEYS,
    SEED_TEAMS,
    _INSECURE_DEMO_KEY_HASHES,
    seed_database,
)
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


async def test_dashboard_and_docs_served_with_api_routes(client: AsyncClient) -> None:
    root_get = await client.get("/")
    assert root_get.status_code == 200
    assert '<div id="root"></div>' in root_get.text

    root_head = await client.head("/")
    assert root_head.status_code == 200

    favicon = await client.get("/favicon.svg")
    assert favicon.status_code == 200

    docs = await client.get("/docs")
    assert docs.status_code == 200
    assert "Swagger UI" in docs.text

    openapi = await client.get("/openapi.json")
    assert openapi.status_code == 200
    assert "/" not in openapi.json().get("paths", {})

    admin_health = await client.get("/api/admin/health")
    assert admin_health.status_code == 200

    gateway_unauth = await client.post(
        "/v1/chat/completions",
        json={"model": "auto", "messages": [{"role": "user", "content": "ping"}]},
    )
    assert gateway_unauth.status_code == 401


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

            assert teams_count == len(SEED_TEAMS) == 44
            assert keys_count == 5
            assert prompts_count == 5
            assert versions_count == 9
            assert datasets_count == 1
            assert orders_count == 3
            assert settings_count == 1
    finally:
        await engine.dispose()


async def test_seed_preserves_manual_software_team_and_creates_45_total(
    settings: Settings,
) -> None:
    engine, _ = create_engine_and_sessionmaker(settings)
    try:
        async with engine.connect() as conn:
            outer_tx = await conn.begin()
            try:
                session = AsyncSession(
                    bind=conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                # Simulate existing manually created Software team before seeding.
                software_team = Team(
                    id="tm_manual_software",
                    name="Software",
                    routing_policy="CHEAPEST",
                    rpm_limit=60,
                    is_demo_seed=False,
                )
                session.add(software_team)
                await session.commit()

                first_counts = await seed_database(session, production=True)
                second_counts = await seed_database(session, production=True)

                total_teams = await session.scalar(select(func.count()).select_from(Team))
                demo_teams = await session.scalar(
                    select(func.count()).select_from(Team).where(Team.is_demo_seed.is_(True))
                )
                manual_team = await session.get(Team, "tm_manual_software")

                assert demo_teams == 44
                assert total_teams == 45
                assert manual_team is not None
                assert manual_team.name == "Software"
                assert manual_team.is_demo_seed is False
                assert first_counts["teams"] <= 44
                assert all(v == 0 for v in second_counts.values())
            finally:
                await outer_tx.rollback()
    finally:
        await engine.dispose()


async def test_production_seed_disables_hardcoded_tokens_and_preserves_user_data(
    settings: Settings,
) -> None:
    engine, _ = create_engine_and_sessionmaker(settings)
    try:
        async with engine.connect() as conn:
            outer_tx = await conn.begin()
            try:
                session = AsyncSession(
                    bind=conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )
                # Seed once in production mode and repeat to verify idempotency.
                await seed_database(session, production=True)
                second_counts = await seed_database(session, production=True)
                assert all(v == 0 for v in second_counts.values())

                # Known hardcoded repository tokens must never be active in production.
                for item in SEED_API_KEYS:
                    row = await session.get(ApiKey, item["id"])
                    assert row is not None
                    assert row.key_hash not in _INSECURE_DEMO_KEY_HASHES
                    assert row.key_hash != hash_api_key(_SEED_CS_KEY_TOKEN)

                # User-created teams and keys must remain completely untouched.
                user_team = Team(
                    id="tm_user_prod_check",
                    name="User Prod Team",
                    is_demo_seed=False,
                )
                user_key_hash = hash_api_key("tomato_live_user_secret_token_value")
                user_key = ApiKey(
                    id="key_user_prod_check",
                    team_id=user_team.id,
                    name="User Prod Key",
                    key_hash=user_key_hash,
                    key_prefix="tomato_live_••••••••••alue",
                    status="Active",
                )
                session.add(user_team)
                await session.flush()
                session.add(user_key)
                await session.commit()

                await seed_database(session, production=True)
                reloaded_key = await session.get(ApiKey, "key_user_prod_check")
                assert reloaded_key is not None
                assert reloaded_key.key_hash == user_key_hash
            finally:
                await outer_tx.rollback()
    finally:
        await engine.dispose()


async def test_refund_agent_does_not_use_hardcoded_seed_token_in_production(
    settings: Settings,
) -> None:
    prod_settings = settings.model_copy(
        update={"APP_ENV": "production", "AGENT_API_KEY": None}
    )
    app = create_app(prod_settings)
    async with app.router.lifespan_context(app):
        resolved_key = await _resolve_agent_api_key(app)
        assert resolved_key != _SEED_CS_KEY_TOKEN
        assert resolved_key.startswith("tomato_live_")

        # Clean up the ephemeral runtime key created for this test.
        async with app.state.db_session_factory() as session:
            row = await session.scalar(
                select(ApiKey).where(ApiKey.key_hash == hash_api_key(resolved_key))
            )
            if row is not None:
                await session.delete(row)
                await session.commit()
