"""Unit tests for configuration, API key security, and error formatting."""

import hashlib
import json
import logging
import re
from types import SimpleNamespace

from httpx import ASGITransport, AsyncClient
import pytest

from app.api.health import health_check
from app.core.config import (
    Settings,
    is_production_env,
    normalize_database_url,
    redact_url_credentials,
)
from app.core.errors import GatewayError, openai_error_payload, openai_error_response
from app.core.security import API_KEY_PREFIX, generate_api_key, hash_api_key, mask_api_key
from app.db.session import create_engine_and_sessionmaker
from app.main import STATIC_DIR, create_app


def test_generate_api_key_format_and_uniqueness() -> None:
    key1 = generate_api_key()
    key2 = generate_api_key()

    assert key1.startswith(API_KEY_PREFIX)
    assert key2.startswith(API_KEY_PREFIX)
    assert key1 != key2
    assert len(key1) == len(API_KEY_PREFIX) + 24


def test_mask_api_key_preserves_prefix_and_last4() -> None:
    raw = "tomato_live_AbCdEfGhIjKlMnOpQrSt1234"
    masked = mask_api_key(raw)

    assert masked.startswith(API_KEY_PREFIX)
    assert masked.endswith("1234")
    assert "AbCdEf" not in masked
    assert mask_api_key("") == ""
    assert mask_api_key("custom_secret_9876") == "••••••••••9876"


def test_hash_api_key_is_deterministic_sha256() -> None:
    raw = generate_api_key()
    expected = hashlib.sha256(raw.encode("utf-8")).hexdigest()

    assert hash_api_key(raw) == expected
    assert hash_api_key(raw) == hash_api_key(raw)
    assert len(hash_api_key(raw)) == 64


def test_settings_defaults_without_provider_keys(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ENABLE_EVAL_TEST_HOOKS", raising=False)
    monkeypatch.delenv("USD_TO_INR_RATE", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    cfg = Settings(_env_file=None)

    assert cfg.APP_ENV == "development"
    assert cfg.APP_VERSION == "0.1.0"
    assert cfg.USD_TO_INR_RATE == 85.0
    assert cfg.ENABLE_EVAL_TEST_HOOKS is False
    assert cfg.OPENAI_API_KEY is None
    assert cfg.GEMINI_API_KEY is None
    assert cfg.OPENROUTER_API_KEY is None


def test_openai_error_formatting() -> None:
    payload = openai_error_payload(
        message="Invalid API key",
        error_type="authentication_error",
        code="invalid_api_key",
        param="authorization",
    )
    assert payload == {
        "error": {
            "message": "Invalid API key",
            "type": "authentication_error",
            "param": "authorization",
            "code": "invalid_api_key",
        }
    }

    resp = openai_error_response(
        status_code=429,
        message="Rate limit exceeded",
        error_type="rate_limit_error",
        code="rate_limit_exceeded",
        headers={"Retry-After": "12"},
    )
    assert resp.status_code == 429
    assert resp.headers["Retry-After"] == "12"
    assert json.loads(resp.body)["error"]["code"] == "rate_limit_exceeded"

    err = GatewayError(
        message="Blocked",
        status_code=400,
        error_type="policy_violation",
        code="blocked_topic",
    )
    assert err.status_code == 400
    assert err.code == "blocked_topic"


@pytest.mark.parametrize(
    ("raw_url", "expected_url"),
    [
        (
            "postgresql+asyncpg://tomato:tomato_dev_password@postgres:5432/tomato_ai",
            "postgresql+asyncpg://tomato:tomato_dev_password@postgres:5432/tomato_ai",
        ),
        (
            "postgresql://user:pass@dpg-abc-a.oregon-postgres.render.com/tomato_ai",
            "postgresql+asyncpg://user:pass@dpg-abc-a.oregon-postgres.render.com/tomato_ai",
        ),
        (
            "  postgres://user:p%40ss@dpg-abc-a:5432/tomato_ai  ",
            "postgresql+asyncpg://user:p%40ss@dpg-abc-a:5432/tomato_ai",
        ),
        (
            "postgresql+psycopg://user:pass@host:5432/tomato_ai",
            "postgresql+asyncpg://user:pass@host:5432/tomato_ai",
        ),
        (
            "postgresql+psycopg2://user:pass@host:5432/tomato_ai",
            "postgresql+asyncpg://user:pass@host:5432/tomato_ai",
        ),
        (
            "postgresql://user:pass@host:5432/tomato_ai?sslmode=require&channel_binding=require&application_name=tomato",
            "postgresql+asyncpg://user:pass@host:5432/tomato_ai?application_name=tomato&ssl=require",
        ),
        (
            "postgresql+asyncpg://user:pass@host:6543/postgres?sslmode=require&pgbouncer=true",
            "postgresql+asyncpg://user:pass@host:6543/postgres?ssl=require",
        ),
        (
            "postgresql://postgres.projref:pass@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?ssl=true",
            "postgresql+asyncpg://postgres.projref:pass@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?ssl=require",
        ),
        (
            "\"postgresql://user:pass@host:5432/postgres?ssl=false\"",
            "postgresql+asyncpg://user:pass@host:5432/postgres?ssl=disable",
        ),
        (
            "sqlite+aiosqlite:///./test.db",
            "sqlite+aiosqlite:///./test.db",
        ),
    ],
)
def test_normalize_database_url_formats(raw_url: str, expected_url: str) -> None:
    assert normalize_database_url(raw_url) == expected_url


async def test_settings_and_engine_use_asyncpg_for_render_database_url(monkeypatch) -> None:
    render_url = (
        "postgres://render_user:s3cr3t@dpg-12345-a.oregon-postgres.render.com/tomato_ai?sslmode=require"
    )
    monkeypatch.setenv("DATABASE_URL", render_url)

    cfg = Settings(_env_file=None)
    assert cfg.DATABASE_URL == (
        "postgresql+asyncpg://render_user:s3cr3t@dpg-12345-a.oregon-postgres.render.com/tomato_ai?ssl=require"
    )

    engine, _ = create_engine_and_sessionmaker(cfg)
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "asyncpg"
    finally:
        await engine.dispose()


async def test_health_check_logs_postgres_exception_on_failure(caplog) -> None:
    class FailingSessionFactory:
        def __call__(self):
            raise ConnectionRefusedError("postgres unreachable on 5432")

    class HealthyRedis:
        async def ping(self) -> bool:
            return True

    fake_request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=Settings(_env_file=None),
                db_session_factory=FailingSessionFactory(),
                redis=HealthyRedis(),
            )
        )
    )

    with caplog.at_level(logging.WARNING, logger="app.api.health"):
        resp = await health_check(fake_request)

    assert resp.status_code == 503
    assert json.loads(resp.body) == {
        "status": "degraded",
        "postgres": "error",
        "redis": "connected",
        "version": "0.1.0",
    }
    assert "PostgreSQL health check failed (ConnectionRefusedError)" in caplog.text


async def test_frontend_dashboard_assets_and_docs_served() -> None:
    assert (STATIC_DIR / "index.html").is_file()
    app = create_app(Settings(_env_file=None))
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        root_resp = await ac.get("/")
        assert root_resp.status_code == 200
        assert '<div id="root"></div>' in root_resp.text
        assert "Tomato AI" in root_resp.text

        head_resp = await ac.head("/")
        assert head_resp.status_code == 200

        favicon_resp = await ac.get("/favicon.svg")
        assert favicon_resp.status_code == 200
        assert "image/svg+xml" in favicon_resp.headers.get("content-type", "")

        asset_paths = re.findall(r'(?:src|href)="(/assets/[^"]+)"', root_resp.text)
        assert len(asset_paths) >= 2
        for asset_path in asset_paths:
            asset_resp = await ac.get(asset_path)
            assert asset_resp.status_code == 200
            if asset_path.endswith(".js"):
                assert "/api/admin/health" in asset_resp.text
                assert "/v1/chat/completions" in asset_resp.text
                assert "localhost" not in asset_resp.text
                assert "127.0.0.1" not in asset_resp.text

        docs_resp = await ac.get("/docs")
        assert docs_resp.status_code == 200
        assert "Swagger UI" in docs_resp.text

        openapi_resp = await ac.get("/openapi.json")
        assert openapi_resp.status_code == 200
        paths = openapi_resp.json().get("paths", {})
        assert "/health" in paths
        assert "/v1/chat/completions" in paths
        assert "/api/admin/health" in paths


def test_is_production_env_and_redact_url_credentials(monkeypatch) -> None:
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    assert is_production_env(Settings(_env_file=None, APP_ENV="development")) is False
    assert is_production_env(Settings(_env_file=None, APP_ENV="production")) is True
    assert is_production_env(Settings(_env_file=None, APP_ENV="Staging")) is True

    monkeypatch.setenv("RENDER", "true")
    assert is_production_env(Settings(_env_file=None, APP_ENV="development")) is True

    scrubbed = redact_url_credentials(
        "connect failed for postgresql+asyncpg://user:s3cr3t_pw@db.example.com:5432/postgres"
    )
    assert "s3cr3t_pw" not in scrubbed
    assert "://<redacted>@db.example.com:5432/postgres" in scrubbed
