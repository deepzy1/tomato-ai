"""Health and readiness endpoints."""

import logging

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.api_route("/", methods=["GET", "HEAD"])
async def root(request: Request) -> JSONResponse:
    """Return service metadata for root probes and browser visits."""
    settings = request.app.state.settings
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "service": "Tomato AI LLM Gateway Platform",
            "status": "ok",
            "version": settings.APP_VERSION,
            "docs": "/docs",
            "health": "/health",
        },
    )


@router.get("/health")
async def health_check(request: Request) -> JSONResponse:
    """Verify PostgreSQL and Redis connectivity and return service readiness."""
    settings = request.app.state.settings
    postgres_status = "error"
    redis_status = "error"

    try:
        session_factory = request.app.state.db_session_factory
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))
        postgres_status = "connected"
    except Exception as exc:
        logger.warning(
            "PostgreSQL health check failed (%s): %s",
            type(exc).__name__,
            exc,
        )
        postgres_status = "error"

    try:
        redis_client = request.app.state.redis
        if await redis_client.ping():
            redis_status = "connected"
    except Exception as exc:
        logger.warning(
            "Redis health check failed (%s): %s",
            type(exc).__name__,
            exc,
        )
        redis_status = "error"

    is_healthy = postgres_status == "connected" and redis_status == "connected"
    payload = {
        "status": "ok" if is_healthy else "degraded",
        "postgres": postgres_status,
        "redis": redis_status,
        "version": settings.APP_VERSION,
    }
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )
