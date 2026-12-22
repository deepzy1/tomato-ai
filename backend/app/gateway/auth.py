"""Bearer API-key authentication with SHA-256 hashing and Redis read-through caching."""

from datetime import datetime, timezone
import json
import logging

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import GatewayError
from app.core.security import hash_api_key
from app.db.models import ApiKey, Team

logger = logging.getLogger(__name__)

AUTH_CACHE_KEY_PREFIX = "auth:key:"
AUTH_CACHE_TTL_SECONDS = 60


class AuthenticatedTeam(BaseModel):
    """Authenticated team and API key context attached to a gateway request."""

    api_key_id: str
    team_id: str
    team_name: str
    routing_policy: str
    rpm_limit: int
    monthly_budget_inr: float
    token_budget: int
    blocked_topics: list[str]
    team_status: str
    key_status: str
    key_hash: str
    expires_at: str | None = None
    from_cache: bool = False


def extract_bearer_token(authorization: str | None) -> str:
    """Extract raw Bearer token from an Authorization header or raise 401."""
    if not authorization or not authorization.strip():
        raise GatewayError(
            status_code=401,
            message="Missing Authorization header",
            error_type="authentication_error",
            code="invalid_api_key",
            param="authorization",
        )

    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise GatewayError(
            status_code=401,
            message="Invalid Authorization header format; expected Bearer <api_key>",
            error_type="authentication_error",
            code="invalid_api_key",
            param="authorization",
        )

    return parts[1].strip()


def _validate_expiry(expires_at_iso: str | None) -> None:
    if not expires_at_iso:
        return
    expires_dt = datetime.fromisoformat(expires_at_iso)
    if expires_dt.tzinfo is None:
        expires_dt = expires_dt.replace(tzinfo=timezone.utc)
    if expires_dt <= datetime.now(timezone.utc):
        raise GatewayError(
            status_code=401,
            message="API key has expired",
            error_type="authentication_error",
            code="invalid_api_key",
        )


def _validate_active_context(ctx: AuthenticatedTeam) -> None:
    if ctx.key_status != "Active":
        raise GatewayError(
            status_code=401,
            message="API key is revoked or inactive",
            error_type="authentication_error",
            code="invalid_api_key",
        )
    _validate_expiry(ctx.expires_at)
    if ctx.team_status == "Suspended":
        raise GatewayError(
            status_code=403,
            message="Team is suspended",
            error_type="authentication_error",
            code="team_suspended",
        )


async def authenticate_api_key(
    authorization: str | None,
    redis_client,
    session_factory: async_sessionmaker[AsyncSession],
) -> AuthenticatedTeam:
    """Validate Bearer API key via SHA-256 + Redis cache, falling back to PostgreSQL."""
    raw_token = extract_bearer_token(authorization)
    key_hash = hash_api_key(raw_token)
    cache_key = f"{AUTH_CACHE_KEY_PREFIX}{key_hash}"

    try:
        cached_raw = await redis_client.get(cache_key)
    except Exception as exc:
        logger.warning("Redis auth cache read failed: %s", exc)
        cached_raw = None

    if cached_raw:
        try:
            cached_ctx = AuthenticatedTeam.model_validate_json(cached_raw)
            cached_ctx.from_cache = True
            _validate_active_context(cached_ctx)
            return cached_ctx
        except GatewayError:
            raise
        except Exception as exc:
            logger.warning("Corrupt Redis auth cache entry deleted: %s", exc)

    async with session_factory() as session:
        row = (
            await session.execute(
                select(ApiKey, Team)
                .join(Team, ApiKey.team_id == Team.id)
                .where(ApiKey.key_hash == key_hash)
            )
        ).first()

    if row is None:
        raise GatewayError(
            status_code=401,
            message="Invalid API key",
            error_type="authentication_error",
            code="invalid_api_key",
        )

    api_key, team = row
    ctx = AuthenticatedTeam(
        api_key_id=api_key.id,
        team_id=team.id,
        team_name=team.name,
        routing_policy=team.routing_policy,
        rpm_limit=api_key.rpm_limit_override or team.rpm_limit,
        monthly_budget_inr=float(team.monthly_budget_inr),
        token_budget=int(team.token_budget),
        blocked_topics=list(team.blocked_topics or []),
        team_status=team.status,
        key_status=api_key.status,
        key_hash=key_hash,
        expires_at=api_key.expires_at.isoformat() if api_key.expires_at else None,
        from_cache=False,
    )

    _validate_active_context(ctx)

    try:
        cache_payload = json.dumps(ctx.model_dump(exclude={"from_cache"}))
        await redis_client.set(cache_key, cache_payload, ex=AUTH_CACHE_TTL_SECONDS)
    except Exception as exc:
        logger.warning("Redis auth cache write failed: %s", exc)

    return ctx
