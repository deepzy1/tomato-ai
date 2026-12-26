"""Standalone async Redis Streams consumer for traces (`tomato:traces`) and evals (`tomato:eval_jobs`)."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
import signal
from typing import Any

import httpx
import redis.asyncio as aioredis
from redis.exceptions import ResponseError
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.sql import func

from app.core.config import Settings, get_settings
from app.db.models import ApiKey, Team, Trace
from app.db.session import create_engine_and_sessionmaker
from app.gateway.guardrails import redact_text
from app.observability.stream_publisher import TRACE_STREAM_KEY
from app.prompts.eval_runner import (
    EVAL_JOBS_GROUP,
    EVAL_JOBS_STREAM_KEY,
    execute_eval_run,
)
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry

logger = logging.getLogger(__name__)

TRACE_GROUP = "trace_workers"
WORKER_HEARTBEAT_KEY = "worker:heartbeat"
WORKER_HEARTBEAT_TTL = 30


async def ensure_consumer_groups(redis_client: Any) -> None:
    """Create Redis Stream consumer groups idempotently (`MKSTREAM`)."""
    for stream_key, group_name in (
        (TRACE_STREAM_KEY, TRACE_GROUP),
        (EVAL_JOBS_STREAM_KEY, EVAL_JOBS_GROUP),
    ):
        try:
            await redis_client.xgroup_create(
                name=stream_key,
                groupname=group_name,
                id="0",
                mkstream=True,
            )
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise


def _parse_created_at(raw_ts: Any) -> datetime:
    if isinstance(raw_ts, datetime):
        return raw_ts if raw_ts.tzinfo else raw_ts.replace(tzinfo=timezone.utc)
    if isinstance(raw_ts, str) and raw_ts.strip():
        try:
            dt = datetime.fromisoformat(raw_ts)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _prepare_trace_row(payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Scrub trace text fields for defense-in-depth and return (row_dict, usage_reconciled)."""
    safe_prompt = redact_text(str(payload.get("prompt_redacted") or ""))
    safe_resp = redact_text(str(payload.get("response_redacted") or ""))

    merged_types = list(payload.get("redacted_types") or [])
    for label in (*safe_prompt.redacted_types, *safe_resp.redacted_types):
        if label not in merged_types:
            merged_types.append(label)

    pii_redacted = bool(
        payload.get("pii_redacted")
        or safe_prompt.pii_redacted
        or safe_resp.pii_redacted
    )
    usage_reconciled = bool(payload.get("usage_reconciled", True))

    row = {
        "id": str(payload["id"]),
        "team_id": str(payload["team_id"]),
        "api_key_id": payload.get("api_key_id"),
        "request_route": str(payload.get("request_route") or "/v1/chat/completions"),
        "requested_model": str(payload.get("requested_model") or "auto"),
        "resolved_model": str(payload.get("resolved_model") or "auto"),
        "provider": str(payload.get("provider") or "none"),
        "routing_policy": str(payload.get("routing_policy") or "CHEAPEST"),
        "input_tokens": int(payload.get("input_tokens") or 0),
        "output_tokens": int(payload.get("output_tokens") or 0),
        "cost_inr": Decimal(str(payload.get("cost_inr") or "0.0")),
        "latency_ms": int(payload.get("latency_ms") or 0),
        "gateway_overhead_ms": int(payload.get("gateway_overhead_ms") or 0),
        "cache_hit": bool(payload.get("cache_hit", False)),
        "fallback_used": bool(payload.get("fallback_used", False)),
        "fallback_reason": payload.get("fallback_reason"),
        "status_code": int(payload.get("status_code") or 200),
        "error_code": payload.get("error_code"),
        "pii_redacted": pii_redacted,
        "redacted_types": merged_types,
        "prompt_redacted": safe_prompt.text[:500],
        "response_redacted": safe_resp.text[:500],
        "timeline_json": list(payload.get("timeline_json") or []),
        "is_demo_seed": bool(payload.get("is_demo_seed", False)),
        "created_at": _parse_created_at(payload.get("created_at")),
    }
    return row, usage_reconciled


async def _persist_single_trace(
    session: AsyncSession,
    row: dict[str, Any],
    *,
    usage_reconciled: bool,
) -> None:
    stmt = (
        pg_insert(Trace)
        .values(**row)
        .on_conflict_do_nothing(index_elements=[Trace.id])
    )
    res = await session.execute(stmt)
    inserted = int(res.rowcount or 0) > 0

    if inserted and not usage_reconciled:
        total_tokens = int(row["input_tokens"]) + int(row["output_tokens"])
        await session.execute(
            update(Team)
            .where(Team.id == row["team_id"])
            .values(
                current_spend_inr=Team.current_spend_inr + row["cost_inr"],
                tokens_used=Team.tokens_used + total_tokens,
            )
        )
        if row["api_key_id"]:
            await session.execute(
                update(ApiKey)
                .where(ApiKey.id == row["api_key_id"])
                .values(
                    request_count=ApiKey.request_count + 1,
                    last_used_at=func.now(),
                )
            )


async def process_trace_batch(
    redis_client: Any,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    consumer_name: str = "worker-1",
    count: int = 50,
    block_ms: int = 500,
    stream_id: str = ">",
) -> int:
    """Read a batch of traces from `tomato:traces` via XREADGROUP and persist to Postgres."""
    await ensure_consumer_groups(redis_client)

    entries = await redis_client.xreadgroup(
        groupname=TRACE_GROUP,
        consumername=consumer_name,
        streams={TRACE_STREAM_KEY: stream_id},
        count=count,
        block=block_ms if block_ms > 0 else None,
    )
    if not entries:
        return 0

    acked_ids: list[str] = []
    parsed_items: list[tuple[str, dict[str, Any], bool]] = []

    for _stream_name, messages in entries:
        for msg_id, fields in messages:
            raw_json = fields.get("data")
            if not raw_json:
                acked_ids.append(msg_id)
                continue
            try:
                payload = json.loads(raw_json)
                row, usage_reconciled = _prepare_trace_row(payload)
                parsed_items.append((msg_id, row, usage_reconciled))
            except Exception as exc:
                logger.warning("Dropping malformed trace message %s: %s", msg_id, exc)
                acked_ids.append(msg_id)

    if parsed_items:
        try:
            async with session_factory() as session:
                for _msg_id, row, usage_reconciled in parsed_items:
                    await _persist_single_trace(
                        session, row, usage_reconciled=usage_reconciled
                    )
                await session.commit()
            acked_ids.extend(msg_id for msg_id, _, _ in parsed_items)
        except Exception as batch_exc:
            logger.warning(
                "Batch trace persist failed (%s); falling back to per-message isolation",
                batch_exc,
            )
            for msg_id, row, usage_reconciled in parsed_items:
                try:
                    async with session_factory() as session:
                        await _persist_single_trace(
                            session, row, usage_reconciled=usage_reconciled
                        )
                        await session.commit()
                    acked_ids.append(msg_id)
                except Exception as item_exc:
                    logger.warning(
                        "Failed persisting trace %s (msg %s): %s",
                        row.get("id"),
                        msg_id,
                        item_exc,
                    )
                    # Ack unrecoverable FK violations (e.g. deleted test team) so stream doesn't wedge
                    if "ForeignKeyViolation" in str(item_exc) or "foreign key" in str(item_exc).lower():
                        acked_ids.append(msg_id)

    if acked_ids:
        await redis_client.xack(TRACE_STREAM_KEY, TRACE_GROUP, *acked_ids)

    return len(parsed_items)


async def process_eval_batch(
    redis_client: Any,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    provider_registry: ProviderRegistry,
    settings: Settings,
    consumer_name: str = "worker-1",
    count: int = 5,
    block_ms: int = 100,
) -> int:
    """Read queued evaluation runs from `tomato:eval_jobs` and execute them."""
    await ensure_consumer_groups(redis_client)

    entries = await redis_client.xreadgroup(
        groupname=EVAL_JOBS_GROUP,
        consumername=consumer_name,
        streams={EVAL_JOBS_STREAM_KEY: ">"},
        count=count,
        block=block_ms if block_ms > 0 else None,
    )
    if not entries:
        return 0

    processed = 0
    for _stream_name, messages in entries:
        for msg_id, fields in messages:
            raw_json = fields.get("data")
            try:
                payload = json.loads(raw_json) if raw_json else {}
                eval_run_id = payload.get("eval_run_id")
                if eval_run_id:
                    await execute_eval_run(
                        session_factory,
                        str(eval_run_id),
                        provider_registry=provider_registry,
                        settings=settings,
                    )
                    processed += 1
            except Exception as exc:
                logger.exception("Eval job failed for message %s: %s", msg_id, exc)
            finally:
                await redis_client.xack(EVAL_JOBS_STREAM_KEY, EVAL_JOBS_GROUP, msg_id)

    return processed


async def run_worker_loop(settings: Settings | None = None) -> None:
    """Run the continuous async trace & eval consumer loop until terminated."""
    cfg = settings or get_settings()
    engine, session_factory = create_engine_and_sessionmaker(cfg)
    redis_client = aioredis.from_url(cfg.REDIS_URL, decode_responses=True)
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            cfg.PROVIDER_READ_TIMEOUT_SEC,
            connect=cfg.PROVIDER_CONNECT_TIMEOUT_SEC,
        )
    )
    provider_registry = ProviderRegistry(
        {
            "openai": OpenAIAdapter(
                http_client=http_client,
                api_key=cfg.OPENAI_API_KEY,
                connect_timeout_sec=cfg.PROVIDER_CONNECT_TIMEOUT_SEC,
            ),
            "gemini": GeminiAdapter(
                http_client=http_client,
                api_key=cfg.GEMINI_API_KEY,
                connect_timeout_sec=cfg.PROVIDER_CONNECT_TIMEOUT_SEC,
            ),
            "openrouter": OpenAIAdapter(
                http_client=http_client,
                api_key=cfg.OPENROUTER_API_KEY,
                base_url="https://openrouter.ai/api/v1",
                connect_timeout_sec=cfg.PROVIDER_CONNECT_TIMEOUT_SEC,
                name="openrouter",
            ),
        }
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    await ensure_consumer_groups(redis_client)
    logger.info("Tomato AI async worker started (traces + eval_jobs).")

    try:
        while not stop_event.is_set():
            try:
                await redis_client.set(
                    WORKER_HEARTBEAT_KEY,
                    datetime.now(timezone.utc).isoformat(),
                    ex=WORKER_HEARTBEAT_TTL,
                )
            except Exception:
                pass

            try:
                await process_trace_batch(
                    redis_client,
                    session_factory,
                    consumer_name="worker-main",
                    count=50,
                    block_ms=500,
                )
                await process_eval_batch(
                    redis_client,
                    session_factory,
                    provider_registry=provider_registry,
                    settings=cfg,
                    consumer_name="worker-main",
                    count=2,
                    block_ms=100,
                )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Worker iteration error: %s", exc)
                await asyncio.sleep(1.0)
    finally:
        await http_client.aclose()
        await redis_client.aclose()
        await engine.dispose()
        logger.info("Tomato AI async worker stopped cleanly.")


def main() -> None:
    """Entry point for `python -m app.worker.main`."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    asyncio.run(run_worker_loop())


if __name__ == "__main__":
    main()
