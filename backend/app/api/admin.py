"""Control Plane Admin REST APIs (/api/admin/*)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func, select
from sqlalchemy.exc import IntegrityError

from app.core.pricing import MODEL_PRICING_CATALOG
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import (
    ApiKey,
    AuditLog,
    EvalDataset,
    EvalRun,
    PlatformSetting,
    SemanticCache,
    Team,
    Trace,
)
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.gateway.cache import PLATFORM_SETTINGS_REDIS_KEY
from app.gateway.circuit_breaker import (
    CB_STATE_CLOSED,
    CB_STATE_HALF_OPEN,
    CB_STATE_OPEN,
    CircuitBreaker,
)
from app.gateway.router import get_provider_latencies
from app.observability.metrics import (
    get_overview_metrics,
    get_spend_by_team,
    get_timeseries_metrics,
    get_trace_by_id,
    list_traces,
)
from app.observability.stream_publisher import TRACE_STREAM_KEY
from app.prompts.eval_runner import (
    EVAL_JOBS_STREAM_KEY,
    create_dataset,
    create_eval_run,
    enqueue_eval_run,
    execute_eval_run,
    get_eval_run_detail,
    list_datasets,
)
from app.prompts.service import (
    create_prompt,
    create_version,
    diff_versions,
    list_prompts,
    promote_version,
)
from app.worker.main import WORKER_HEARTBEAT_KEY, process_trace_batch

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

_VALID_ROUTING_POLICIES = {"CHEAPEST", "FASTEST", "BEST_QUALITY"}
_VALID_TEAM_STATUSES = {"Active", "Near Limit", "Suspended"}


async def _maybe_drain_traces_if_no_worker(request: Request) -> None:
    """Drain queued Redis Stream traces inline only when no standalone worker is active."""
    redis_client = request.app.state.redis
    try:
        if await redis_client.get(WORKER_HEARTBEAT_KEY):
            return
        for _ in range(10):
            if int(await redis_client.xlen(TRACE_STREAM_KEY)) <= 0:
                break
            processed = await process_trace_batch(
                redis_client,
                request.app.state.db_session_factory,
                consumer_name="admin-inline-drain",
                count=200,
                block_ms=0,
            )
            if processed == 0:
                break
    except Exception as exc:
        logger.debug("Inline trace drain skipped: %s", exc)


def _mask_secret_preview(raw_secret: str | None) -> str:
    if not raw_secret or not raw_secret.strip():
        return "Not configured"
    cleaned = raw_secret.strip()
    if len(cleaned) <= 8:
        return "••••••••"
    return f"{cleaned[:6]}••••••••••{cleaned[-4:]}"


def _serialize_team(
    team: Team,
    *,
    api_keys_count: int = 0,
    request_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": team.id,
        "name": team.name,
        "description": team.description,
        "owner": team.owner,
        "routing_policy": team.routing_policy,
        "rpm_limit": team.rpm_limit,
        "monthly_budget_inr": float(team.monthly_budget_inr),
        "current_spend_inr": float(team.current_spend_inr),
        "token_budget": int(team.token_budget),
        "tokens_used": int(team.tokens_used),
        "blocked_topics": list(team.blocked_topics or []),
        "status": team.status,
        "is_demo_seed": bool(team.is_demo_seed),
        "api_keys_count": api_keys_count,
        "request_count": request_count,
        "created_at": team.created_at.isoformat() if team.created_at else None,
        "updated_at": team.updated_at.isoformat() if team.updated_at else None,
    }


def _serialize_api_key(key: ApiKey, *, team_name: str | None = None) -> dict[str, Any]:
    return {
        "id": key.id,
        "team_id": key.team_id,
        "team_name": team_name or "",
        "name": key.name,
        "key_prefix": key.key_prefix,
        "rpm_limit_override": key.rpm_limit_override,
        "status": key.status,
        "expires_at": key.expires_at.isoformat() if key.expires_at else None,
        "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
        "request_count": int(key.request_count or 0),
        "created_at": key.created_at.isoformat() if key.created_at else None,
    }


async def _get_or_create_platform_settings(session) -> PlatformSetting:
    row = await session.get(PlatformSetting, 1)
    if row is None:
        row = PlatformSetting(
            id=1,
            cache_enabled=True,
            cache_threshold=0.92,
            cache_ttl_minutes=60,
            pii_rules_json={"phone": True, "email": True, "pan": True, "aadhaar": True},
            json_repair_retries=1,
        )
        session.add(row)
        await session.flush()
    return row


async def _invalidate_team_auth_cache(session, redis_client, team_id: str) -> None:
    key_hashes = (
        await session.scalars(select(ApiKey.key_hash).where(ApiKey.team_id == team_id))
    ).all()
    if key_hashes and redis_client is not None:
        try:
            await redis_client.delete(*(f"{AUTH_CACHE_KEY_PREFIX}{kh}" for kh in key_hashes))
        except Exception as exc:
            logger.warning("Failed invalidating Redis auth cache for %s: %s", team_id, exc)


async def _invalidate_platform_settings_cache(redis_client) -> None:
    if redis_client is not None:
        try:
            await redis_client.delete(PLATFORM_SETTINGS_REDIS_KEY)
        except Exception as exc:
            logger.warning("Failed invalidating platform settings cache: %s", exc)


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class TeamCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    owner: str = "Platform Admin"
    routing_policy: str = "CHEAPEST"
    rpm_limit: int = Field(default=60, ge=1, le=100000)
    monthly_budget_inr: float = Field(default=5000.0, ge=0.0)
    token_budget: int = Field(default=10_000_000, ge=0)
    blocked_topics: list[str] = Field(default_factory=list)


class TeamPatchBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    owner: str | None = None
    routing_policy: str | None = None
    rpm_limit: int | None = Field(default=None, ge=1, le=100000)
    monthly_budget_inr: float | None = Field(default=None, ge=0.0)
    token_budget: int | None = Field(default=None, ge=0)
    blocked_topics: list[str] | None = None
    status: str | None = None


class ApiKeyCreateBody(BaseModel):
    team_id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=120)
    rpm_limit_override: int | None = Field(default=None, ge=1, le=100000)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class CircuitBreakerActionBody(BaseModel):
    action: str | None = None  # "open" | "close" | "half_open" | "reset" | "cycle"
    state: str | None = None   # "OPEN" | "CLOSED" | "HALF-OPEN"


class CacheConfigUpdateBody(BaseModel):
    cache_enabled: bool | None = None
    cache_threshold: float | None = Field(default=None, ge=0.5, le=0.999)
    cache_ttl_minutes: int | None = Field(default=None, ge=1, le=43200)


class GuardrailsUpdateBody(BaseModel):
    pii_rules: dict[str, bool] | None = None
    json_repair_retries: int | None = Field(default=None, ge=0, le=3)


class PromptCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = ""
    owner: str = "Platform Admin"
    model: str = "auto"
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    summary: str = "Initial version"
    system_template: str = Field(min_length=1)
    user_template: str = ""
    variables: list[str] | None = None
    status: str = "Draft"


class PromptVersionCreateBody(BaseModel):
    system_template: str = Field(min_length=1)
    user_template: str = ""
    summary: str = ""
    model: str = "auto"
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    version: str | None = None


class PromptPromoteBody(BaseModel):
    version: str = Field(min_length=1)
    actor: str = "Platform Admin"


class EvalDatasetCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    items: list[dict[str, Any]] = Field(min_length=1)


class EvalRunCreateBody(BaseModel):
    prompt_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    versions: list[str] = Field(min_length=1)
    models: list[str] = Field(min_length=1)
    execute_sync: bool = False


# ---------------------------------------------------------------------------
# 1. System Health
# ---------------------------------------------------------------------------


@router.get("/health")
async def admin_system_health(request: Request) -> dict[str, Any]:
    """Return detailed operational status across Gateway, PG, Redis, Workers, and Providers."""
    settings = request.app.state.settings
    session_factory = request.app.state.db_session_factory
    redis_client = request.app.state.redis
    registry = request.app.state.provider_registry

    services: list[dict[str, Any]] = [
        {
            "name": "Gateway API (FastAPI)",
            "status": "Operational",
            "uptime": "99.99%",
            "latency_ms": 1,
            "meta": f"v{settings.APP_VERSION} · Env: {settings.APP_ENV}",
        }
    ]

    # PostgreSQL
    pg_t0 = time.perf_counter()
    pg_status = "Operational"
    pg_meta = "pgvector enabled"
    try:
        async with session_factory() as session:
            await session.execute(select(1))
        pool = getattr(request.app.state.db_engine, "pool", None)
        if pool is not None and hasattr(pool, "checkedout"):
            pg_meta = f"Pool: {pool.checkedout()}/{pool.size()} active · pgvector ready"
    except Exception as exc:
        pg_status = "Degraded"
        pg_meta = str(exc)[:120]
    pg_ms = max(1, int((time.perf_counter() - pg_t0) * 1000))
    services.append(
        {
            "name": "PostgreSQL (Control Plane & pgvector)",
            "status": pg_status,
            "uptime": "99.98%" if pg_status == "Operational" else "Degraded",
            "latency_ms": pg_ms,
            "meta": pg_meta,
        }
    )

    # Redis & Streams
    r_t0 = time.perf_counter()
    r_status = "Operational"
    trace_depth = 0
    eval_depth = 0
    worker_hb: str | None = None
    try:
        await redis_client.ping()
        trace_depth = int(await redis_client.xlen(TRACE_STREAM_KEY))
        eval_depth = int(await redis_client.xlen(EVAL_JOBS_STREAM_KEY))
        worker_hb = await redis_client.get(WORKER_HEARTBEAT_KEY)
        r_meta = f"Trace stream: {trace_depth} · Eval stream: {eval_depth}"
    except Exception as exc:
        r_status = "Degraded"
        r_meta = str(exc)[:120]
    r_ms = max(1, int((time.perf_counter() - r_t0) * 1000))
    services.append(
        {
            "name": "Redis (Limits, CB & Streams)",
            "status": r_status,
            "uptime": "99.99%" if r_status == "Operational" else "Degraded",
            "latency_ms": r_ms,
            "meta": r_meta,
        }
    )

    # Trace & Eval Worker
    worker_status = "Operational" if worker_hb else "Standby"
    worker_meta = (
        f"Heartbeat: {worker_hb[:19]}Z · Stream depth: {trace_depth}"
        if worker_hb
        else f"In-process fallback mode · Stream depth: {trace_depth}"
    )
    services.append(
        {
            "name": "Trace Worker (Async)",
            "status": worker_status,
            "uptime": "99.95%" if worker_hb else "Standby",
            "latency_ms": 0,
            "meta": worker_meta,
        }
    )

    async with session_factory() as session:
        active_evals = int(
            await session.scalar(
                select(func.count(EvalRun.id)).where(EvalRun.status.in_(["queued", "running"]))
            )
            or 0
        )
    services.append(
        {
            "name": "Evaluation Worker",
            "status": "Operational" if worker_hb else "Standby",
            "uptime": "99.90%",
            "latency_ms": 0,
            "meta": f"Active eval runs: {active_evals} · Queued: {eval_depth}",
        }
    )

    # Upstream Providers
    cb = CircuitBreaker(
        redis_client=redis_client,
        failure_threshold=settings.CB_FAILURE_THRESHOLD,
        cooldown_seconds=settings.CB_COOLDOWN_SECONDS,
        failure_window_seconds=settings.CB_FAILURE_WINDOW_SECONDS,
    )
    latencies = await get_provider_latencies(redis_client, registry.provider_names)
    provider_keys = {
        "openai": settings.OPENAI_API_KEY,
        "gemini": settings.GEMINI_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
    }
    for pname, display in (
        ("openai", "OpenAI Upstream Adapter"),
        ("gemini", "Google Gemini Adapter"),
        ("openrouter", "OpenRouter Upstream Adapter"),
    ):
        cb_info = await cb.get_status(pname)
        configured = bool(provider_keys.get(pname))
        p_status = "Operational" if (configured and cb_info["state"] == CB_STATE_CLOSED) else (
            "Degraded" if cb_info["state"] != CB_STATE_CLOSED else "Unconfigured"
        )
        services.append(
            {
                "name": display,
                "status": p_status,
                "uptime": "99.92%" if configured else "—",
                "latency_ms": int(round(latencies.get(pname, 0))),
                "meta": f"CB: {cb_info['state']} · Key: {'Configured' if configured else 'Missing'}",
            }
        )

    overall = "Operational" if pg_status == "Operational" and r_status == "Operational" else "Degraded"
    return {
        "overall_status": overall,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": services,
    }


# ---------------------------------------------------------------------------
# 2. Dashboard Analytics Overview
# ---------------------------------------------------------------------------


@router.get("/analytics/overview")
async def admin_analytics_overview(
    request: Request,
    include_demo: bool = Query(default=True),
    days: int = Query(default=7, ge=1, le=90),
    window_hours: int | None = Query(default=None, ge=1),
    team_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return Dashboard KPIs, 7d time series, provider spend breakdown, and top teams."""
    await _maybe_drain_traces_if_no_worker(request)
    session_factory = request.app.state.db_session_factory
    redis_client = request.app.state.redis
    settings = request.app.state.settings

    async with session_factory() as session:
        overview = await get_overview_metrics(
            session,
            include_demo=include_demo,
            team_id=team_id,
            window_hours=window_hours,
        )
        timeseries = await get_timeseries_metrics(
            session,
            days=days,
            include_demo=include_demo,
            team_id=team_id,
        )
        top_teams = await get_spend_by_team(session, include_demo=include_demo)

        # Provider-wise daily cost breakdown
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        day_bucket = func.date_trunc("day", Trace.created_at).label("day")
        prov_stmt = (
            select(
                day_bucket,
                func.coalesce(
                    func.sum(case((Trace.provider == "openai", Trace.cost_inr), else_=0)), 0
                ).label("openai_cost"),
                func.coalesce(
                    func.sum(case((Trace.provider == "gemini", Trace.cost_inr), else_=0)), 0
                ).label("gemini_cost"),
                func.coalesce(
                    func.sum(case((Trace.provider == "openrouter", Trace.cost_inr), else_=0)), 0
                ).label("openrouter_cost"),
            )
            .where(Trace.created_at >= cutoff)
            .group_by(day_bucket)
            .order_by(day_bucket.asc())
        )
        if not include_demo:
            prov_stmt = prov_stmt.where(Trace.is_demo_seed.is_(False))
        if team_id:
            prov_stmt = prov_stmt.where(Trace.team_id == team_id)

        prov_rows = (await session.execute(prov_stmt)).all()
        prov_by_day = {
            r.day.date().isoformat(): {
                "openai_cost_inr": round(float(r.openai_cost or 0.0), 6),
                "gemini_cost_inr": round(float(r.gemini_cost or 0.0), 6),
                "openrouter_cost_inr": round(float(r.openrouter_cost or 0.0), 6),
            }
            for r in prov_rows
            if r.day is not None
        }
        for point in timeseries:
            extra = prov_by_day.get(
                point["date"],
                {"openai_cost_inr": 0.0, "gemini_cost_inr": 0.0, "openrouter_cost_inr": 0.0},
            )
            point.update(extra)

        live_trace_count = int(
            await session.scalar(
                select(func.count(Trace.id)).where(Trace.is_demo_seed.is_(False))
            )
            or 0
        )
        demo_trace_count = int(
            await session.scalar(
                select(func.count(Trace.id)).where(Trace.is_demo_seed.is_(True))
            )
            or 0
        )

        # Provider summary stats from traces
        prov_summary_stmt = select(
            Trace.provider,
            func.count(Trace.id).label("requests"),
            func.coalesce(
                func.sum(case((Trace.status_code >= 400, 1), else_=0)), 0
            ).label("errors"),
            func.coalesce(func.avg(Trace.latency_ms), 0).label("avg_latency"),
            func.coalesce(func.sum(Trace.cost_inr), 0).label("cost_inr"),
        ).group_by(Trace.provider)
        if not include_demo:
            prov_summary_stmt = prov_summary_stmt.where(Trace.is_demo_seed.is_(False))
        prov_summary_rows = {
            r.provider: r for r in (await session.execute(prov_summary_stmt)).all()
        }

        # Recent activity from AuditLog
        audit_rows = (
            await session.scalars(
                select(AuditLog).order_by(AuditLog.created_at.desc()).limit(6)
            )
        ).all()

    cb = CircuitBreaker(
        redis_client=redis_client,
        failure_threshold=settings.CB_FAILURE_THRESHOLD,
        cooldown_seconds=settings.CB_COOLDOWN_SECONDS,
        failure_window_seconds=settings.CB_FAILURE_WINDOW_SECONDS,
    )
    ewma = await get_provider_latencies(redis_client, ["openai", "gemini", "openrouter"])
    provider_cards: list[dict[str, Any]] = []
    provider_keys = {
        "openai": settings.OPENAI_API_KEY,
        "gemini": settings.GEMINI_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
    }
    for pname, display in (
        ("openai", "OpenAI"),
        ("gemini", "Google Gemini"),
        ("openrouter", "OpenRouter"),
    ):
        cb_info = await cb.get_status(pname)
        prow = prov_summary_rows.get(pname)
        reqs = int(prow.requests) if prow else 0
        errs = int(prow.errors) if prow else 0
        avail = round(((reqs - errs) / reqs) * 100.0, 2) if reqs > 0 else 100.0
        avg_lat = int(round(float(prow.avg_latency))) if prow and reqs > 0 else int(round(ewma.get(pname, 0)))
        provider_cards.append(
            {
                "name": pname,
                "display_name": display,
                "configured": bool(provider_keys.get(pname)),
                "circuit_breaker": cb_info["state"],
                "availability_pct": avail,
                "avg_latency_ms": avg_lat,
                "requests": reqs,
                "cost_inr": round(float(prow.cost_inr), 4) if prow else 0.0,
            }
        )

    overview["live_trace_count"] = live_trace_count
    overview["demo_trace_count"] = demo_trace_count

    return {
        "overview": overview,
        "timeseries": timeseries,
        "top_teams": top_teams,
        "providers": provider_cards,
        "recent_activity": [
            {
                "id": str(a.id),
                "actor": a.actor,
                "action": a.action,
                "target": a.target,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in audit_rows
        ],
    }


# ---------------------------------------------------------------------------
# 3. Teams CRUD
# ---------------------------------------------------------------------------


@router.get("/teams")
async def admin_list_teams(
    request: Request,
    include_demo: bool = Query(default=True),
) -> dict[str, Any]:
    """List teams with API key counts, trace counts, budgets, and summary counts."""
    session_factory = request.app.state.db_session_factory
    async with session_factory() as session:
        stmt = select(Team).order_by(Team.is_demo_seed.asc(), Team.created_at.desc())
        if not include_demo:
            stmt = stmt.where(Team.is_demo_seed.is_(False))
        teams = list((await session.scalars(stmt)).all())

        key_counts = {
            r.team_id: int(r.cnt)
            for r in (
                await session.execute(
                    select(ApiKey.team_id, func.count(ApiKey.id).label("cnt")).group_by(
                        ApiKey.team_id
                    )
                )
            ).all()
        }
        trace_counts = {
            r.team_id: int(r.cnt)
            for r in (
                await session.execute(
                    select(Trace.team_id, func.count(Trace.id).label("cnt")).group_by(
                        Trace.team_id
                    )
                )
            ).all()
        }

    items = [
        _serialize_team(
            t,
            api_keys_count=key_counts.get(t.id, 0),
            request_count=trace_counts.get(t.id, 0),
        )
        for t in teams
    ]
    total_teams = len(items)
    active_teams = sum(1 for t in items if t["status"] == "Active")
    suspended_teams = sum(1 for t in items if t["status"] == "Suspended")
    near_limit_teams = sum(
        1
        for t in items
        if t["monthly_budget_inr"] > 0
        and (t["current_spend_inr"] / t["monthly_budget_inr"]) >= 0.8
    )

    return {
        "summary": {
            "total_teams": total_teams,
            "active_teams": active_teams,
            "suspended_teams": suspended_teams,
            "near_limit_teams": near_limit_teams,
        },
        "items": items,
    }


@router.post("/teams", status_code=status.HTTP_201_CREATED)
async def admin_create_team(request: Request, body: TeamCreateBody) -> dict[str, Any]:
    """Create a new tenant team."""
    policy = body.routing_policy.strip().upper()
    if policy not in _VALID_ROUTING_POLICIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid routing_policy '{body.routing_policy}'. Must be one of {sorted(_VALID_ROUTING_POLICIES)}.",
        )

    team = Team(
        id=f"tm_{uuid4().hex[:10]}",
        name=body.name.strip(),
        description=body.description.strip(),
        owner=body.owner.strip() or "Platform Admin",
        routing_policy=policy,
        rpm_limit=body.rpm_limit,
        monthly_budget_inr=Decimal(str(body.monthly_budget_inr)),
        token_budget=body.token_budget,
        blocked_topics=[t.strip() for t in body.blocked_topics if t.strip()],
        status="Active",
        is_demo_seed=False,
    )

    session_factory = request.app.state.db_session_factory
    async with session_factory() as session:
        session.add(team)
        session.add(
            AuditLog(
                team_id=team.id,
                actor="Platform Admin",
                action="team.create",
                target=team.name,
                source_ip=request.client.host if request.client else None,
            )
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Team '{body.name}' already exists.",
            ) from exc
        await session.refresh(team)

    return _serialize_team(team)


@router.patch("/teams/{team_id}")
async def admin_update_team(
    request: Request, team_id: str, body: TeamPatchBody
) -> dict[str, Any]:
    """Update team budgets, rate limits, routing policy, blocked topics, or status."""
    session_factory = request.app.state.db_session_factory
    redis_client = request.app.state.redis

    async with session_factory() as session:
        team = await session.get(Team, team_id)
        if team is None:
            raise HTTPException(status_code=404, detail=f"Team '{team_id}' not found")

        if body.name is not None:
            team.name = body.name.strip()
        if body.description is not None:
            team.description = body.description.strip()
        if body.owner is not None:
            team.owner = body.owner.strip()
        if body.routing_policy is not None:
            pol = body.routing_policy.strip().upper()
            if pol not in _VALID_ROUTING_POLICIES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid routing_policy '{body.routing_policy}'.",
                )
            team.routing_policy = pol
        if body.rpm_limit is not None:
            team.rpm_limit = body.rpm_limit
        if body.monthly_budget_inr is not None:
            team.monthly_budget_inr = Decimal(str(body.monthly_budget_inr))
        if body.token_budget is not None:
            team.token_budget = body.token_budget
        if body.blocked_topics is not None:
            team.blocked_topics = [t.strip() for t in body.blocked_topics if t.strip()]
        if body.status is not None:
            if body.status not in _VALID_TEAM_STATUSES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid status '{body.status}'. Must be one of {sorted(_VALID_TEAM_STATUSES)}.",
                )
            team.status = body.status

        session.add(
            AuditLog(
                team_id=team.id,
                actor="Platform Admin",
                action="team.update",
                target=team.name,
                source_ip=request.client.host if request.client else None,
            )
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(status_code=409, detail="Duplicate team name") from exc
        await session.refresh(team)

        await _invalidate_team_auth_cache(session, redis_client, team.id)

        key_cnt = int(
            await session.scalar(
                select(func.count(ApiKey.id)).where(ApiKey.team_id == team.id)
            )
            or 0
        )
        tr_cnt = int(
            await session.scalar(
                select(func.count(Trace.id)).where(Trace.team_id == team.id)
            )
            or 0
        )

    return _serialize_team(team, api_keys_count=key_cnt, request_count=tr_cnt)


# ---------------------------------------------------------------------------
# 4. API Keys Management
# ---------------------------------------------------------------------------


@router.get("/keys")
async def admin_list_keys(
    request: Request, team_id: str | None = Query(default=None)
) -> dict[str, Any]:
    """List masked API keys joined with their owning team."""
    session_factory = request.app.state.db_session_factory
    async with session_factory() as session:
        stmt = (
            select(ApiKey, Team.name.label("team_name"))
            .join(Team, ApiKey.team_id == Team.id)
            .order_by(ApiKey.created_at.desc())
        )
        if team_id:
            stmt = stmt.where(ApiKey.team_id == team_id)
        rows = (await session.execute(stmt)).all()

    return {
        "items": [_serialize_api_key(k, team_name=tname) for k, tname in rows]
    }


@router.post("/keys", status_code=status.HTTP_201_CREATED)
async def admin_create_key(request: Request, body: ApiKeyCreateBody) -> dict[str, Any]:
    """Generate a new Bearer API key (returns plaintext key once)."""
    session_factory = request.app.state.db_session_factory
    raw_key = generate_api_key()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)
        if body.expires_in_days
        else None
    )

    async with session_factory() as session:
        team = await session.get(Team, body.team_id)
        if team is None:
            raise HTTPException(status_code=404, detail=f"Team '{body.team_id}' not found")

        key_row = ApiKey(
            id=f"key_{uuid4().hex[:10]}",
            team_id=team.id,
            name=body.name.strip(),
            key_hash=hash_api_key(raw_key),
            key_prefix=mask_api_key(raw_key),
            rpm_limit_override=body.rpm_limit_override,
            status="Active",
            expires_at=expires_at,
        )
        session.add(key_row)
        session.add(
            AuditLog(
                team_id=team.id,
                actor="Platform Admin",
                action="api_key.create",
                target=f"{team.name} · {key_row.name}",
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()
        await session.refresh(key_row)
        team_name = team.name

    payload = _serialize_api_key(key_row, team_name=team_name)
    payload["api_key"] = raw_key
    return payload


@router.post("/keys/{key_id}/revoke")
async def admin_revoke_key(request: Request, key_id: str) -> dict[str, Any]:
    """Revoke an API key and evict it from the Redis auth cache immediately."""
    session_factory = request.app.state.db_session_factory
    redis_client = request.app.state.redis

    async with session_factory() as session:
        row = (
            await session.execute(
                select(ApiKey, Team.name.label("team_name"))
                .join(Team, ApiKey.team_id == Team.id)
                .where(ApiKey.id == key_id)
            )
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail=f"API key '{key_id}' not found")
        key_row, team_name = row
        key_row.status = "Revoked"
        session.add(
            AuditLog(
                team_id=key_row.team_id,
                actor="Platform Admin",
                action="api_key.revoke",
                target=f"{team_name} · {key_row.name}",
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()
        await session.refresh(key_row)
        key_hash = key_row.key_hash

    if redis_client is not None:
        try:
            await redis_client.delete(f"{AUTH_CACHE_KEY_PREFIX}{key_hash}")
        except Exception as exc:
            logger.warning("Failed evicting revoked key from Redis: %s", exc)

    return _serialize_api_key(key_row, team_name=team_name)


# ---------------------------------------------------------------------------
# 5. Providers & Circuit Breakers
# ---------------------------------------------------------------------------


@router.get("/providers")
async def admin_list_providers(request: Request) -> dict[str, Any]:
    """Return provider health, EWMA latency, circuit breaker state, and usage stats."""
    settings = request.app.state.settings
    redis_client = request.app.state.redis
    session_factory = request.app.state.db_session_factory
    registry = request.app.state.provider_registry

    cb = CircuitBreaker(
        redis_client=redis_client,
        failure_threshold=settings.CB_FAILURE_THRESHOLD,
        cooldown_seconds=settings.CB_COOLDOWN_SECONDS,
        failure_window_seconds=settings.CB_FAILURE_WINDOW_SECONDS,
    )
    latencies = await get_provider_latencies(redis_client, registry.provider_names)

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(
                    Trace.provider,
                    func.count(Trace.id).label("requests"),
                    func.coalesce(
                        func.sum(case((Trace.status_code >= 400, 1), else_=0)), 0
                    ).label("errors"),
                    func.coalesce(func.sum(Trace.cost_inr), 0).label("cost_inr"),
                    func.coalesce(func.avg(Trace.latency_ms), 0).label("avg_latency"),
                ).group_by(Trace.provider)
            )
        ).all()
        stats_map = {r.provider: r for r in rows}

    providers_out: list[dict[str, Any]] = []
    provider_keys = {
        "openai": settings.OPENAI_API_KEY,
        "gemini": settings.GEMINI_API_KEY,
        "openrouter": settings.OPENROUTER_API_KEY,
    }
    for pname, display in (
        ("openai", "OpenAI"),
        ("gemini", "Google Gemini"),
        ("openrouter", "OpenRouter"),
    ):
        cb_status = await cb.get_status(pname)
        configured = bool(provider_keys.get(pname))
        models = [
            m.model
            for m in MODEL_PRICING_CATALOG.values()
            if m.provider == pname
        ]
        srow = stats_map.get(pname)
        providers_out.append(
            {
                "name": pname,
                "display_name": display,
                "env_var": f"{pname.upper()}_API_KEY",
                "configured": configured,
                "models": models,
                "ewma_latency_ms": int(round(latencies.get(pname, 0.0))),
                "circuit_breaker": {
                    "state": cb_status["state"],
                    "failures": cb_status["failures"],
                    "threshold": settings.CB_FAILURE_THRESHOLD,
                    "cooldown_seconds": settings.CB_COOLDOWN_SECONDS,
                    "opened_at": cb_status["opened_at"],
                },
                "stats": {
                    "requests": int(srow.requests) if srow else 0,
                    "errors": int(srow.errors) if srow else 0,
                    "cost_inr": round(float(srow.cost_inr), 4) if srow else 0.0,
                    "avg_latency_ms": int(round(float(srow.avg_latency))) if srow else 0,
                },
            }
        )

    return {
        "items": providers_out,
        "diagnostics": {
            "configured_providers": [p["name"] for p in providers_out if p["configured"]],
            "unconfigured_providers": [p["name"] for p in providers_out if not p["configured"]],
        },
    }


@router.post("/providers/{name}/circuit-breaker")
async def admin_toggle_circuit_breaker(
    request: Request, name: str, body: CircuitBreakerActionBody
) -> dict[str, Any]:
    """Manually transition or reset a provider circuit breaker in Redis."""
    pname = name.strip().lower()
    if pname not in request.app.state.provider_registry.provider_names:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{name}'")

    settings = request.app.state.settings
    redis_client = request.app.state.redis
    cb = CircuitBreaker(
        redis_client=redis_client,
        failure_threshold=settings.CB_FAILURE_THRESHOLD,
        cooldown_seconds=settings.CB_COOLDOWN_SECONDS,
        failure_window_seconds=settings.CB_FAILURE_WINDOW_SECONDS,
    )

    current = await cb.get_state(pname)
    target = (body.state or body.action or "cycle").strip().lower()
    if target == "cycle":
        order = [CB_STATE_CLOSED, CB_STATE_OPEN, CB_STATE_HALF_OPEN]
        next_state = order[(order.index(current) + 1) % len(order)] if current in order else CB_STATE_OPEN
    elif target in ("close", "closed", "reset"):
        next_state = CB_STATE_CLOSED
    elif target == "open":
        next_state = CB_STATE_OPEN
    elif target in ("half_open", "half-open"):
        next_state = CB_STATE_HALF_OPEN
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported CB action '{target}'")

    if next_state == CB_STATE_CLOSED:
        await cb.reset(pname)
    elif next_state == CB_STATE_OPEN:
        pipe = redis_client.pipeline()
        pipe.set(f"cb:{pname}:state", CB_STATE_OPEN)
        pipe.set(f"cb:{pname}:failures", str(settings.CB_FAILURE_THRESHOLD))
        pipe.set(f"cb:{pname}:opened_at", str(time.time()))
        pipe.delete(f"cb:{pname}:probe_lock")
        await pipe.execute()
    elif next_state == CB_STATE_HALF_OPEN:
        pipe = redis_client.pipeline()
        pipe.set(f"cb:{pname}:state", CB_STATE_HALF_OPEN)
        pipe.set(f"cb:{pname}:failures", "2")
        pipe.delete(f"cb:{pname}:probe_lock")
        await pipe.execute()

    async with request.app.state.db_session_factory() as session:
        session.add(
            AuditLog(
                actor="Platform Admin",
                action=f"provider.circuit_breaker.{next_state.lower()}",
                target=pname,
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()

    return await cb.get_status(pname)


# ---------------------------------------------------------------------------
# 6. Semantic Cache
# ---------------------------------------------------------------------------


@router.get("/cache")
async def admin_get_cache(
    request: Request,
    team_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    """Return semantic cache stats, configuration, and active entries."""
    semantic_cache = request.app.state.semantic_cache
    session_factory = request.app.state.db_session_factory

    stats = await semantic_cache.get_stats(team_id=team_id)
    stats["estimated_savings_inr"] = round(stats["hits"] * 0.04, 2)

    async with session_factory() as session:
        cfg = await _get_or_create_platform_settings(session)
        stmt = (
            select(SemanticCache, Team.name.label("team_name"))
            .join(Team, SemanticCache.team_id == Team.id)
            .where(SemanticCache.expires_at > func.now())
            .order_by(SemanticCache.created_at.desc())
            .limit(limit)
        )
        if team_id:
            stmt = stmt.where(SemanticCache.team_id == team_id)
        rows = (await session.execute(stmt)).all()
        await session.commit()

    return {
        "stats": stats,
        "config": {
            "cache_enabled": bool(cfg.cache_enabled),
            "cache_threshold": float(cfg.cache_threshold),
            "cache_ttl_minutes": int(cfg.cache_ttl_minutes),
        },
        "entries": [
            {
                "id": str(entry.id),
                "team_id": entry.team_id,
                "team_name": team_name,
                "query_text_redacted": entry.query_text_redacted,
                "model": entry.model,
                "provider": entry.provider,
                "hit_count": entry.hit_count,
                "created_at": entry.created_at.isoformat() if entry.created_at else None,
                "expires_at": entry.expires_at.isoformat() if entry.expires_at else None,
            }
            for entry, team_name in rows
        ],
    }


@router.put("/cache/config")
async def admin_update_cache_config(
    request: Request, body: CacheConfigUpdateBody
) -> dict[str, Any]:
    """Update global semantic cache enabled/threshold/TTL settings."""
    session_factory = request.app.state.db_session_factory
    redis_client = request.app.state.redis

    async with session_factory() as session:
        cfg = await _get_or_create_platform_settings(session)
        if body.cache_enabled is not None:
            cfg.cache_enabled = body.cache_enabled
        if body.cache_threshold is not None:
            cfg.cache_threshold = body.cache_threshold
        if body.cache_ttl_minutes is not None:
            cfg.cache_ttl_minutes = body.cache_ttl_minutes

        session.add(
            AuditLog(
                actor="Platform Admin",
                action="cache.config.update",
                target=f"enabled={cfg.cache_enabled}, threshold={cfg.cache_threshold}, ttl={cfg.cache_ttl_minutes}m",
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()
        await session.refresh(cfg)

    await _invalidate_platform_settings_cache(redis_client)
    return {
        "cache_enabled": bool(cfg.cache_enabled),
        "cache_threshold": float(cfg.cache_threshold),
        "cache_ttl_minutes": int(cfg.cache_ttl_minutes),
    }


@router.delete("/cache")
async def admin_clear_cache(
    request: Request, team_id: str | None = Query(default=None)
) -> dict[str, Any]:
    """Flush semantic cache entries (all or scoped to team_id)."""
    deleted = await request.app.state.semantic_cache.invalidate(team_id=team_id)
    async with request.app.state.db_session_factory() as session:
        session.add(
            AuditLog(
                team_id=team_id,
                actor="Platform Admin",
                action="cache.flush",
                target=team_id or "all_teams",
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()
    return {"deleted": deleted}


@router.delete("/cache/{entry_id}")
async def admin_delete_cache_entry(request: Request, entry_id: str) -> dict[str, Any]:
    """Delete a single semantic cache entry by UUID."""
    try:
        deleted = await request.app.state.semantic_cache.invalidate(entry_id=entry_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid cache entry ID") from exc
    if deleted == 0:
        raise HTTPException(status_code=404, detail="Cache entry not found")
    return {"deleted": deleted, "id": entry_id}


# ---------------------------------------------------------------------------
# 7. Guardrails
# ---------------------------------------------------------------------------


@router.get("/guardrails")
async def admin_get_guardrails(request: Request) -> dict[str, Any]:
    """Return global PII redaction toggles, JSON repair retry count, and detection stats."""
    async with request.app.state.db_session_factory() as session:
        cfg = await _get_or_create_platform_settings(session)
        pii_count = int(
            await session.scalar(
                select(func.count(Trace.id)).where(Trace.pii_redacted.is_(True))
            )
            or 0
        )
        await session.commit()

    return {
        "pii_rules": {k: bool(v) for k, v in (cfg.pii_rules_json or {}).items()},
        "json_repair_retries": int(cfg.json_repair_retries),
        "pii_redacted_count": pii_count,
    }


@router.put("/guardrails")
async def admin_update_guardrails(
    request: Request, body: GuardrailsUpdateBody
) -> dict[str, Any]:
    """Update global PII redaction rules and JSON repair retry policy."""
    async with request.app.state.db_session_factory() as session:
        cfg = await _get_or_create_platform_settings(session)
        if body.pii_rules is not None:
            merged = dict(cfg.pii_rules_json or {})
            for k, v in body.pii_rules.items():
                merged[k] = bool(v)
            cfg.pii_rules_json = merged
        if body.json_repair_retries is not None:
            cfg.json_repair_retries = body.json_repair_retries

        session.add(
            AuditLog(
                actor="Platform Admin",
                action="guardrails.update",
                target=f"pii={cfg.pii_rules_json}, retries={cfg.json_repair_retries}",
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()
        await session.refresh(cfg)

    await _invalidate_platform_settings_cache(request.app.state.redis)
    return {
        "pii_rules": {k: bool(v) for k, v in (cfg.pii_rules_json or {}).items()},
        "json_repair_retries": int(cfg.json_repair_retries),
    }


# ---------------------------------------------------------------------------
# 8. Prompt Registry
# ---------------------------------------------------------------------------


@router.get("/prompts")
async def admin_list_prompts(request: Request) -> dict[str, Any]:
    """List all registered prompts and their version history."""
    async with request.app.state.db_session_factory() as session:
        items = await list_prompts(session)
    return {"items": items}


@router.post("/prompts", status_code=status.HTTP_201_CREATED)
async def admin_create_prompt(request: Request, body: PromptCreateBody) -> dict[str, Any]:
    """Create a new prompt with initial v1 version."""
    async with request.app.state.db_session_factory() as session:
        try:
            created = await create_prompt(
                session,
                name=body.name,
                system_template=body.system_template,
                user_template=body.user_template,
                description=body.description,
                owner=body.owner,
                model=body.model,
                temperature=body.temperature,
                summary=body.summary,
                variables=body.variables,
                status=body.status,
            )
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(
                status_code=409, detail=f"Prompt '{body.name}' already exists."
            ) from exc
    return created


@router.post("/prompts/{name}/versions", status_code=status.HTTP_201_CREATED)
async def admin_create_prompt_version(
    request: Request, name: str, body: PromptVersionCreateBody
) -> dict[str, Any]:
    """Add a new immutable version (vN) to an existing prompt."""
    async with request.app.state.db_session_factory() as session:
        try:
            ver = await create_version(
                session,
                name=name,
                system_template=body.system_template,
                user_template=body.user_template,
                summary=body.summary,
                model=body.model,
                temperature=body.temperature,
                version=body.version,
            )
        except ValueError as exc:
            msg = str(exc)
            code = 404 if "not found" in msg.lower() else 409
            raise HTTPException(status_code=code, detail=msg) from exc
    return ver


@router.post("/prompts/{name}/promote")
async def admin_promote_prompt_version(
    request: Request, name: str, body: PromptPromoteBody
) -> dict[str, Any]:
    """Promote a prompt version to live Production without redeploying."""
    async with request.app.state.db_session_factory() as session:
        try:
            res = await promote_version(
                session,
                request.app.state.redis,
                name=name,
                version=body.version,
                actor=body.actor,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    return res


@router.get("/prompts/{name}/diff")
async def admin_diff_prompt_versions(
    request: Request,
    name: str,
    version_a: str = Query(...),
    version_b: str = Query(...),
) -> dict[str, Any]:
    """Compare two versions of a prompt."""
    async with request.app.state.db_session_factory() as session:
        try:
            return await diff_versions(
                session, name=name, version_a=version_a, version_b=version_b
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# 9. Evaluation Datasets & Runs
# ---------------------------------------------------------------------------


@router.get("/evals/datasets")
async def admin_list_eval_datasets(request: Request) -> dict[str, Any]:
    """List golden evaluation datasets."""
    async with request.app.state.db_session_factory() as session:
        datasets = await list_datasets(session)
    return {
        "items": [
            {
                "id": ds.id,
                "name": ds.name,
                "description": ds.description,
                "case_count": len(ds.items or []),
                "items": list(ds.items or []),
                "created_at": ds.created_at.isoformat() if ds.created_at else None,
            }
            for ds in datasets
        ]
    }


@router.post("/evals/datasets", status_code=status.HTTP_201_CREATED)
async def admin_create_eval_dataset(
    request: Request, body: EvalDatasetCreateBody
) -> dict[str, Any]:
    """Create a golden evaluation dataset."""
    async with request.app.state.db_session_factory() as session:
        try:
            ds = await create_dataset(
                session,
                name=body.name,
                items=body.items,
                description=body.description,
            )
        except IntegrityError as exc:
            await session.rollback()
            raise HTTPException(status_code=409, detail="Dataset already exists") from exc
    return {
        "id": ds.id,
        "name": ds.name,
        "description": ds.description,
        "case_count": len(ds.items or []),
        "created_at": ds.created_at.isoformat() if ds.created_at else None,
    }


@router.get("/evals/runs")
async def admin_list_eval_runs(request: Request) -> dict[str, Any]:
    """List evaluation runs ordered newest first."""
    async with request.app.state.db_session_factory() as session:
        rows = (
            await session.execute(
                select(EvalRun, EvalDataset.name.label("dataset_name"))
                .join(EvalDataset, EvalRun.dataset_id == EvalDataset.id)
                .order_by(EvalRun.created_at.desc())
                .limit(50)
            )
        ).all()
    return {
        "items": [
            {
                "id": run.id,
                "prompt_id": run.prompt_id,
                "dataset_id": run.dataset_id,
                "dataset_name": ds_name,
                "versions": list(run.versions or []),
                "models": list(run.models or []),
                "status": run.status,
                "summary_matrix": run.summary_matrix,
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            }
            for run, ds_name in rows
        ]
    }


@router.get("/evals/runs/{run_id}")
async def admin_get_eval_run(request: Request, run_id: str) -> dict[str, Any]:
    """Return full details and per-case results for an EvalRun."""
    async with request.app.state.db_session_factory() as session:
        detail = await get_eval_run_detail(session, run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"EvalRun '{run_id}' not found")
    return detail


@router.post("/evals/runs", status_code=status.HTTP_201_CREATED)
async def admin_create_eval_run(
    request: Request, body: EvalRunCreateBody, background_tasks: BackgroundTasks
) -> dict[str, Any]:
    """Enqueue or execute a 2-prompt x 2-model evaluation run."""
    session_factory = request.app.state.db_session_factory
    redis_client = request.app.state.redis
    registry = request.app.state.provider_registry
    settings = request.app.state.settings

    worker_alive = False
    try:
        worker_alive = bool(await redis_client.get(WORKER_HEARTBEAT_KEY))
    except Exception:
        worker_alive = False

    async with session_factory() as session:
        try:
            if not body.execute_sync and worker_alive:
                run = await enqueue_eval_run(
                    session,
                    redis_client,
                    prompt_name_or_id=body.prompt_id,
                    dataset_id_or_name=body.dataset_id,
                    versions=body.versions,
                    models=body.models,
                )
            else:
                run = await create_eval_run(
                    session,
                    prompt_name_or_id=body.prompt_id,
                    dataset_id_or_name=body.dataset_id,
                    versions=body.versions,
                    models=body.models,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if body.execute_sync:
        return await execute_eval_run(
            session_factory,
            run.id,
            provider_registry=registry,
            settings=settings,
        )

    if not worker_alive:
        background_tasks.add_task(
            execute_eval_run,
            session_factory,
            run.id,
            provider_registry=registry,
            settings=settings,
        )

    return {
        "id": run.id,
        "prompt_id": run.prompt_id,
        "dataset_id": run.dataset_id,
        "versions": list(run.versions or []),
        "models": list(run.models or []),
        "status": run.status,
        "summary_matrix": run.summary_matrix,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


# ---------------------------------------------------------------------------
# 10. Traces & 10-Stage Timeline
# ---------------------------------------------------------------------------


def _build_10_stage_timeline(trace: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize stored timeline_json into a complete 10-stage inspector list."""
    raw = {str(item.get("stage")): item for item in (trace.get("timeline_json") or []) if isinstance(item, dict)}

    auth_stage = raw.get("auth", {})
    rl_stage = raw.get("rate_limit", {})
    budget_stage = raw.get("budget_check", {})
    guard_stage = raw.get("guardrails", {})
    cache_stage = raw.get("semantic_cache", {})
    route_stage = raw.get("route_resolve", {})
    provider_stage = raw.get("provider_call", {})

    total_ms = int(trace.get("latency_ms") or 0)
    gw_ms = int(trace.get("gateway_overhead_ms") or 0)
    team_label = trace.get("team_name") or trace.get("team_id") or "Unknown"

    return [
        {
            "step": "1. Request received",
            "detail": f"POST {trace.get('request_route', '/v1/chat/completions')}",
            "ms": "+1 ms",
        },
        {
            "step": "2. API key authenticated",
            "detail": f"Team: {team_label} ({'Redis cache' if auth_stage.get('cache_hit') else 'Postgres'})",
            "ms": f"+{auth_stage.get('duration_ms', 2)} ms",
        },
        {
            "step": "3. Team policy & budget checked",
            "detail": f"Model: {trace.get('requested_model')} · Policy: {trace.get('routing_policy')}",
            "ms": f"+{rl_stage.get('duration_ms', 1) + budget_stage.get('duration_ms', 1)} ms",
        },
        {
            "step": "4. Guardrails executed",
            "detail": (
                f"Redacted: {', '.join(trace.get('redacted_types') or [])}"
                if trace.get("pii_redacted")
                else ("Blocked by topic policy" if trace.get("error_code") == "blocked_topic" else "Clean (no PII / blocked topics)")
            ),
            "ms": f"+{guard_stage.get('duration_ms', 2)} ms",
        },
        {
            "step": "5. Semantic cache checked",
            "detail": (
                "Result: HIT (served from pgvector)"
                if trace.get("cache_hit")
                else f"Result: {'BYPASS' if cache_stage.get('bypassed') else 'MISS'}"
            ),
            "ms": f"+{cache_stage.get('duration_ms', 3)} ms",
        },
        {
            "step": "6. Routing policy evaluated",
            "detail": f"Selected provider: {trace.get('provider')}",
            "ms": f"+{route_stage.get('duration_ms', 1)} ms",
        },
        {
            "step": "7. Provider called",
            "detail": f"Model: {trace.get('resolved_model')}",
            "ms": f"+{provider_stage.get('duration_ms', max(0, total_ms - gw_ms))} ms",
        },
        {
            "step": "8. Fallback status",
            "detail": (
                trace.get("fallback_reason") or "Fallback provider used"
                if trace.get("fallback_used")
                else "Primary succeeded (no fallback)"
            ),
            "ms": "—",
        },
        {
            "step": "9. Response returned to client",
            "detail": f"Status: {trace.get('status_code')}",
            "ms": f"{total_ms} ms",
        },
        {
            "step": "10. Trace queued asynchronously",
            "detail": "Published to Redis Streams → Trace Worker (non-blocking)",
            "ms": "Async",
        },
    ]


@router.get("/traces")
async def admin_list_traces(
    request: Request,
    team_id: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    status_code: int | None = Query(default=None),
    cache_hit: bool | None = Query(default=None),
    include_demo: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List paginated traces with summary metrics and owning team names."""
    await _maybe_drain_traces_if_no_worker(request)
    async with request.app.state.db_session_factory() as session:
        result = await list_traces(
            session,
            team_id=team_id,
            provider=provider if provider and provider.upper() != "ALL" else None,
            status_code=status_code,
            cache_hit=cache_hit,
            include_demo=include_demo,
            limit=limit,
            offset=offset,
        )
        summary = await get_overview_metrics(
            session,
            include_demo=include_demo,
            team_id=team_id,
        )
        team_names = {
            r.id: r.name
            for r in (await session.execute(select(Team.id, Team.name))).all()
        }

    for item in result["items"]:
        item["team_name"] = team_names.get(item["team_id"], item["team_id"])
        item["timeline_stages"] = _build_10_stage_timeline(item)

    result["summary"] = summary
    return result


@router.get("/traces/{trace_id}")
async def admin_get_trace_detail(request: Request, trace_id: str) -> dict[str, Any]:
    """Return a single trace with its 10-stage execution timeline."""
    await _maybe_drain_traces_if_no_worker(request)
    async with request.app.state.db_session_factory() as session:
        trace = await get_trace_by_id(session, trace_id)
        if trace is None:
            raise HTTPException(status_code=404, detail=f"Trace '{trace_id}' not found")
        team = await session.get(Team, trace["team_id"])
        trace["team_name"] = team.name if team else trace["team_id"]
    trace["timeline_stages"] = _build_10_stage_timeline(trace)
    return trace


# ---------------------------------------------------------------------------
# 11. Audit Logs & Settings
# ---------------------------------------------------------------------------


@router.get("/audit-logs")
async def admin_list_audit_logs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List control-plane and automated audit log entries newest first."""
    async with request.app.state.db_session_factory() as session:
        total = int(await session.scalar(select(func.count(AuditLog.id))) or 0)
        rows = (
            await session.scalars(
                select(AuditLog)
                .order_by(AuditLog.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()

    return {
        "total": total,
        "items": [
            {
                "id": str(r.id),
                "team_id": r.team_id,
                "actor": r.actor,
                "action": r.action,
                "target": r.target,
                "source_ip": r.source_ip or "internal",
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/settings")
async def admin_get_settings(request: Request) -> dict[str, Any]:
    """Return masked provider credential status and active runtime feature flags."""
    settings = request.app.state.settings
    provider_flags = {
        "openai": bool(settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip()),
        "gemini": bool(settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip()),
        "openrouter": bool(settings.OPENROUTER_API_KEY and settings.OPENROUTER_API_KEY.strip()),
    }
    return {
        "app_env": settings.APP_ENV,
        "app_version": settings.APP_VERSION,
        "providers": {
            "openai": {
                "configured": provider_flags["openai"],
                "env_var": "OPENAI_API_KEY",
                "masked_preview": _mask_secret_preview(settings.OPENAI_API_KEY),
            },
            "gemini": {
                "configured": provider_flags["gemini"],
                "env_var": "GEMINI_API_KEY",
                "masked_preview": _mask_secret_preview(settings.GEMINI_API_KEY),
            },
            "openrouter": {
                "configured": provider_flags["openrouter"],
                "env_var": "OPENROUTER_API_KEY",
                "masked_preview": _mask_secret_preview(settings.OPENROUTER_API_KEY),
            },
        },
        "diagnostics": {
            "configured_providers": [k for k, v in provider_flags.items() if v],
            "unconfigured_providers": [k for k, v in provider_flags.items() if not v],
        },
        "flags": {
            "ENABLE_EVAL_TEST_HOOKS": bool(settings.ENABLE_EVAL_TEST_HOOKS),
            "SEMANTIC_CACHE_ENABLED": bool(settings.SEMANTIC_CACHE_ENABLED),
            "ASYNC_USAGE_WORKER_ENABLED": bool(settings.ASYNC_USAGE_WORKER_ENABLED),
            "EMBEDDING_PROVIDER": settings.EMBEDDING_PROVIDER,
            "USD_TO_INR_RATE": float(settings.USD_TO_INR_RATE),
            "CB_FAILURE_THRESHOLD": int(settings.CB_FAILURE_THRESHOLD),
            "CB_COOLDOWN_SECONDS": float(settings.CB_COOLDOWN_SECONDS),
        },
    }


class SettingsUpdateBody(BaseModel):
    ENABLE_EVAL_TEST_HOOKS: bool | None = None
    SEMANTIC_CACHE_ENABLED: bool | None = None
    USD_TO_INR_RATE: float | None = Field(default=None, gt=0.0)


@router.put("/settings")
async def admin_update_settings(
    request: Request, body: SettingsUpdateBody
) -> dict[str, Any]:
    """Update runtime feature flags (eval hooks, semantic cache, FX rate)."""
    settings = request.app.state.settings
    updates: dict[str, Any] = {}
    if body.ENABLE_EVAL_TEST_HOOKS is not None:
        updates["ENABLE_EVAL_TEST_HOOKS"] = body.ENABLE_EVAL_TEST_HOOKS
    if body.SEMANTIC_CACHE_ENABLED is not None:
        updates["SEMANTIC_CACHE_ENABLED"] = body.SEMANTIC_CACHE_ENABLED
    if body.USD_TO_INR_RATE is not None:
        updates["USD_TO_INR_RATE"] = body.USD_TO_INR_RATE

    if updates:
        request.app.state.settings = settings.model_copy(update=updates)

    async with request.app.state.db_session_factory() as session:
        if body.SEMANTIC_CACHE_ENABLED is not None:
            cfg = await _get_or_create_platform_settings(session)
            cfg.cache_enabled = body.SEMANTIC_CACHE_ENABLED
        session.add(
            AuditLog(
                actor="Platform Admin",
                action="settings.update",
                target=", ".join(f"{k}={v}" for k, v in updates.items()) or "no_changes",
                source_ip=request.client.host if request.client else None,
            )
        )
        await session.commit()

    await _invalidate_platform_settings_cache(request.app.state.redis)
    return await admin_get_settings(request)
