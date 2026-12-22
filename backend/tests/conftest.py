"""Shared pytest fixtures for Tomato AI backend tests."""

from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient
import pytest

from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture
def settings() -> Settings:
    """Return runtime settings loaded from environment / .env."""
    return get_settings()


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[AsyncClient]:
    """Yield an AsyncClient wired to a FastAPI app with active lifespan."""
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac
