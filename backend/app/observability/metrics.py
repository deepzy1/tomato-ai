"""SQL analytics queries over PostgreSQL `traces` and `teams` (p50/p95, spend, cache rate)."""

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Team, Trace


def _base_trace_filters(
    *,
    include_demo: bool = True,
    team_id: str | None = None,
    window_hours: int | None = None,
) -> list[Any]:
    filters: list[Any] = []
    if not include_demo:
        filters.append(Trace.is_demo_seed.is_(False))
    if team_id is not None:
        filters.append(Trace.team_id == team_id)
    if window_hours is not None and window_hours > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
        filters.append(Trace.created_at >= cutoff)
    return filters


async def get_overview_metrics(
    session: AsyncSession,
    *,
    include_demo: bool = True,
    team_id: str | None = None,
    window_hours: int | None = None,
) -> dict[str, Any]:
    """Compute aggregate gateway KPIs including p50/p95 latency and p95 overhead."""
    filters = _base_trace_filters(
        include_demo=include_demo,
        team_id=team_id,
        window_hours=window_hours,
    )

    stmt = select(
        func.count(Trace.id).label("total_requests"),
        func.coalesce(
            func.sum(case((Trace.status_code >= 400, 1), else_=0)), 0
        ).label("error_count"),
        func.coalesce(
            func.sum(case((Trace.cache_hit.is_(True), 1), else_=0)), 0
        ).label("cache_hits"),
        func.coalesce(
            func.sum(case((Trace.fallback_used.is_(True), 1), else_=0)), 0
        ).label("fallback_count"),
        func.coalesce(
            func.sum(case((Trace.pii_redacted.is_(True), 1), else_=0)), 0
        ).label("pii_redacted_count"),
        func.coalesce(func.sum(Trace.cost_inr), 0).label("total_cost_inr"),
        func.coalesce(func.sum(Trace.input_tokens), 0).label("total_input_tokens"),
        func.coalesce(func.sum(Trace.output_tokens), 0).label("total_output_tokens"),
        func.coalesce(func.avg(Trace.latency_ms), 0).label("avg_latency_ms"),
        func.percentile_cont(0.5)
        .within_group(Trace.latency_ms)
        .label("p50_latency_ms"),
        func.percentile_cont(0.95)
        .within_group(Trace.latency_ms)
        .label("p95_latency_ms"),
        func.percentile_cont(0.95)
        .within_group(Trace.gateway_overhead_ms)
        .label("p95_gateway_overhead_ms"),
    )
    if filters:
        stmt = stmt.where(*filters)

    row = (await session.execute(stmt)).one()
    total_requests = int(row.total_requests or 0)
    error_count = int(row.error_count or 0)
    cache_hits = int(row.cache_hits or 0)

    return {
        "total_requests": total_requests,
        "error_count": error_count,
        "error_rate": round(error_count / total_requests, 4) if total_requests > 0 else 0.0,
        "cache_hits": cache_hits,
        "cache_hit_rate": round(cache_hits / total_requests, 4) if total_requests > 0 else 0.0,
        "fallback_count": int(row.fallback_count or 0),
        "pii_redacted_count": int(row.pii_redacted_count or 0),
        "total_cost_inr": round(float(row.total_cost_inr or 0.0), 6),
        "total_input_tokens": int(row.total_input_tokens or 0),
        "total_output_tokens": int(row.total_output_tokens or 0),
        "avg_latency_ms": int(round(float(row.avg_latency_ms or 0.0))),
        "p50_latency_ms": int(round(float(row.p50_latency_ms or 0.0))),
        "p95_latency_ms": int(round(float(row.p95_latency_ms or 0.0))),
        "p95_gateway_overhead_ms": int(round(float(row.p95_gateway_overhead_ms or 0.0))),
    }


async def get_spend_by_team(
    session: AsyncSession,
    *,
    include_demo: bool = True,
) -> list[dict[str, Any]]:
    """Aggregate trace requests, tokens, errors, and INR spend grouped by team."""
    trace_filters = []
    if not include_demo:
        trace_filters.append(Trace.is_demo_seed.is_(False))

    stmt = (
        select(
            Team.id.label("team_id"),
            Team.name.label("team_name"),
            Team.routing_policy,
            Team.monthly_budget_inr,
            Team.current_spend_inr,
            Team.tokens_used,
            func.count(Trace.id).label("request_count"),
            func.coalesce(
                func.sum(case((Trace.status_code >= 400, 1), else_=0)), 0
            ).label("error_count"),
            func.coalesce(func.sum(Trace.cost_inr), 0).label("trace_cost_inr"),
            func.coalesce(
                func.sum(Trace.input_tokens + Trace.output_tokens), 0
            ).label("trace_tokens"),
        )
        .select_from(Team)
        .outerjoin(
            Trace,
            (Trace.team_id == Team.id)
            if not trace_filters
            else and_(Trace.team_id == Team.id, *trace_filters),
        )
        .group_by(
            Team.id,
            Team.name,
            Team.routing_policy,
            Team.monthly_budget_inr,
            Team.current_spend_inr,
            Team.tokens_used,
        )
        .order_by(desc("trace_cost_inr"), Team.name.asc())
    )
    if not include_demo:
        stmt = stmt.where(Team.is_demo_seed.is_(False))

    rows = (await session.execute(stmt)).all()
    return [
        {
            "team_id": r.team_id,
            "team_name": r.team_name,
            "routing_policy": r.routing_policy,
            "monthly_budget_inr": float(r.monthly_budget_inr or 0.0),
            "current_spend_inr": float(r.current_spend_inr or 0.0),
            "tokens_used": int(r.tokens_used or 0),
            "request_count": int(r.request_count or 0),
            "error_count": int(r.error_count or 0),
            "trace_cost_inr": round(float(r.trace_cost_inr or 0.0), 6),
            "trace_tokens": int(r.trace_tokens or 0),
        }
        for r in rows
    ]


async def get_timeseries_metrics(
    session: AsyncSession,
    *,
    days: int = 7,
    include_demo: bool = True,
    team_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return daily time-series metrics (requests, errors, cache hits, cost, avg latency)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    filters = _base_trace_filters(include_demo=include_demo, team_id=team_id)
    filters.append(Trace.created_at >= cutoff)

    day_bucket = func.date_trunc("day", Trace.created_at).label("day")
    stmt = (
        select(
            day_bucket,
            func.count(Trace.id).label("requests"),
            func.coalesce(
                func.sum(case((Trace.status_code >= 400, 1), else_=0)), 0
            ).label("errors"),
            func.coalesce(
                func.sum(case((Trace.cache_hit.is_(True), 1), else_=0)), 0
            ).label("cache_hits"),
            func.coalesce(func.sum(Trace.cost_inr), 0).label("cost_inr"),
            func.coalesce(func.avg(Trace.latency_ms), 0).label("avg_latency_ms"),
        )
        .where(*filters)
        .group_by(day_bucket)
        .order_by(day_bucket.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [
        {
            "date": r.day.date().isoformat() if r.day else "",
            "requests": int(r.requests or 0),
            "errors": int(r.errors or 0),
            "cache_hits": int(r.cache_hits or 0),
            "cost_inr": round(float(r.cost_inr or 0.0), 6),
            "avg_latency_ms": int(round(float(r.avg_latency_ms or 0.0))),
        }
        for r in rows
    ]


def _serialize_trace(trace: Trace) -> dict[str, Any]:
    return {
        "id": trace.id,
        "team_id": trace.team_id,
        "api_key_id": trace.api_key_id,
        "request_route": trace.request_route,
        "requested_model": trace.requested_model,
        "resolved_model": trace.resolved_model,
        "provider": trace.provider,
        "routing_policy": trace.routing_policy,
        "input_tokens": trace.input_tokens,
        "output_tokens": trace.output_tokens,
        "cost_inr": float(trace.cost_inr),
        "latency_ms": trace.latency_ms,
        "gateway_overhead_ms": trace.gateway_overhead_ms,
        "cache_hit": trace.cache_hit,
        "fallback_used": trace.fallback_used,
        "fallback_reason": trace.fallback_reason,
        "status_code": trace.status_code,
        "error_code": trace.error_code,
        "pii_redacted": trace.pii_redacted,
        "redacted_types": list(trace.redacted_types or []),
        "prompt_redacted": trace.prompt_redacted,
        "response_redacted": trace.response_redacted,
        "timeline_json": list(trace.timeline_json or []),
        "is_demo_seed": trace.is_demo_seed,
        "created_at": trace.created_at.isoformat() if trace.created_at else None,
    }


async def list_traces(
    session: AsyncSession,
    *,
    team_id: str | None = None,
    provider: str | None = None,
    status_code: int | None = None,
    cache_hit: bool | None = None,
    include_demo: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return paginated trace records ordered newest first."""
    filters = _base_trace_filters(include_demo=include_demo, team_id=team_id)
    if provider:
        filters.append(Trace.provider == provider)
    if status_code is not None:
        filters.append(Trace.status_code == status_code)
    if cache_hit is not None:
        filters.append(Trace.cache_hit.is_(cache_hit))

    count_stmt = select(func.count(Trace.id))
    data_stmt = select(Trace).order_by(Trace.created_at.desc()).limit(limit).offset(offset)
    if filters:
        count_stmt = count_stmt.where(*filters)
        data_stmt = data_stmt.where(*filters)

    total = int(await session.scalar(count_stmt) or 0)
    rows = (await session.scalars(data_stmt)).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize_trace(t) for t in rows],
    }


async def get_trace_by_id(
    session: AsyncSession, trace_id: str
) -> dict[str, Any] | None:
    """Fetch a single trace record including its timeline."""
    trace = await session.get(Trace, trace_id)
    if trace is None:
        return None
    return _serialize_trace(trace)
