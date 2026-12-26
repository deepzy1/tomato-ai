"""Async SQLAlchemy engine and session factory helpers."""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings, normalize_database_url


def create_engine_and_sessionmaker(
    settings: Settings | None = None,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create a configured AsyncEngine and async_sessionmaker."""
    cfg = settings or get_settings()
    engine = create_async_engine(
        normalize_database_url(cfg.DATABASE_URL),
        echo=cfg.DB_ECHO,
        pool_size=cfg.DB_POOL_SIZE,
        max_overflow=cfg.DB_MAX_OVERFLOW,
        pool_pre_ping=True,
    )
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return engine, session_factory


async def get_db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession from the provided session factory."""
    async with session_factory() as session:
        yield session
