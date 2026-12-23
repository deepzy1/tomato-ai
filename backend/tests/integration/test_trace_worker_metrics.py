"""Integration tests for Async Redis Streams Trace Worker and PostgreSQL p50/p95 analytics."""

import time
from uuid import uuid4

import httpx
import respx
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, Team, Trace
from app.db.session import create_engine_and_sessionmaker
from app.gateway.auth import AUTH_CACHE_KEY_PREFIX
from app.main import create_app
from app.observability.metrics import (
    get_overview_metrics,
    get_spend_by_team,
    get_timeseries_metrics,
    get_trace_by_id,
    list_traces,
)
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry
from app.worker.main import TRACE_GROUP, process_trace_batch


@respx.mock
async def test_async_trace_worker_persistence_reconciliation_and_metrics(
    settings: Settings,
) -> None:
    team_id = f"tm_wk_{uuid4().hex[:8]}"
    key_id = f"key_wk_{uuid4().hex[:8]}"
    raw_key = generate_api_key()

    # Gemini succeeds on non-chaos calls; OpenAI succeeds on chaos fallback
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "index": 0,
                        "content": {
                            "role": "model",
                            "parts": [{"text": "Order ORD-1001 confirmed for 9876543210."}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 50,
                    "totalTokenCount": 150,
                },
            },
        )
    )
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "chatcmpl_wk_fb",
                "object": "chat.completion",
                "created": 1734880000,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Fallback OpenAI reply."},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 80,
                    "completion_tokens": 40,
                    "total_tokens": 120,
                },
            },
        )
    )

    worker_settings = settings.model_copy(
        update={
            "ASYNC_USAGE_WORKER_ENABLED": True,
            "EMBEDDING_PROVIDER": "local",
            "RETRY_BACKOFF_MS": 0,
        }
    )

    engine, session_factory = create_engine_and_sessionmaker(worker_settings)
    async with session_factory() as session:
        session.add(
            Team(
                id=team_id,
                name=f"Worker Team {uuid4().hex[:8]}",
                routing_policy="CHEAPEST",
                rpm_limit=7,  # Allow 7 requests, 8th+ will trigger 429 rate_limit_exceeded
                blocked_topics=["gambling"],
                is_demo_seed=False,
            )
        )
        await session.flush()
        session.add(
            ApiKey(
                id=key_id,
                team_id=team_id,
                name="Worker Test Key",
                key_hash=hash_api_key(raw_key),
                key_prefix=mask_api_key(raw_key),
                status="Active",
            )
        )
        await session.commit()

    app = create_app(worker_settings)
    try:
        async with app.router.lifespan_context(app):
            app.state.provider_registry = ProviderRegistry(
                {
                    "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
                    "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
                }
            )
            redis_client = app.state.redis

            # Drain any pre-existing trace messages before test run so batch count is deterministic
            while await process_trace_batch(
                redis_client,
                session_factory,
                consumer_name="pre-drain",
                count=200,
                block_ms=0,
            ) > 0:
                pass

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                trace_ids: list[str] = []

                # 1. PII request (Phone + PAN) -> 200 MISS
                r1 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [
                            {
                                "role": "user",
                                "content": "Check ORD-1001 phone 9876543210 PAN ABCDE1234F",
                            }
                        ],
                    },
                )
                assert r1.status_code == 200
                trace_ids.append(r1.headers["x-tomato-trace-id"])

                # 2. Repeat same query -> 200 Cache HIT
                r2 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={
                        "model": "auto",
                        "messages": [
                            {
                                "role": "user",
                                "content": "Check ORD-1001 phone 9876543210 PAN ABCDE1234F",
                            }
                        ],
                    },
                )
                assert r2.status_code == 200
                assert r2.headers["x-tomato-cache"] == "HIT"
                trace_ids.append(r2.headers["x-tomato-trace-id"])

                # 3. Chaos fallback (fail-provider=gemini -> OpenAI) -> 200
                r3 = await ac.post(
                    "/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {raw_key}",
                        "X-Tomato-Chaos": "fail-provider=gemini",
                    },
                    json={"model": "auto", "messages": [{"role": "user", "content": "chaos test"}]},
                )
                assert r3.status_code == 200
                assert r3.headers["x-tomato-fallback"] == "true"
                trace_ids.append(r3.headers["x-tomato-trace-id"])

                # 4. Blocked topic -> 400
                r4 = await ac.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {raw_key}"},
                    json={"model": "auto", "messages": [{"role": "user", "content": "online casino"}]},
                )
                assert r4.status_code == 400

                # 5..7: 3 more normal requests (reaches RPM limit 7)
                for idx in range(3):
                    ok_r = await ac.post(
                        "/v1/chat/completions",
                        headers={"Authorization": f"Bearer {raw_key}"},
                        json={
                            "model": "auto",
                            "messages": [{"role": "user", "content": f"unique query {idx}"}],
                        },
                    )
                    assert ok_r.status_code == 200

                # 8..10: 3 rate-limited requests -> 429
                for idx in range(3):
                    rl_r = await ac.post(
                        "/v1/chat/completions",
                        headers={"Authorization": f"Bearer {raw_key}"},
                        json={
                            "model": "auto",
                            "messages": [{"role": "user", "content": f"throttled {idx}"}],
                        },
                    )
                    assert rl_r.status_code == 429

            # Confirm Postgres traces haven't been written synchronously by the hot path
            async with session_factory() as session:
                pre_count = len(
                    (await session.scalars(select(Trace).where(Trace.team_id == team_id))).all()
                )
                assert pre_count == 0

            # Run worker batch to persist all 10 traces and reconcile spend/tokens/request_count
            persisted = await process_trace_batch(
                redis_client,
                session_factory,
                consumer_name="test-trace-worker",
                count=50,
                block_ms=0,
            )
            assert persisted == 10

            # Verify Postgres trace contents, PII scrubbing, and reconciliation
            async with session_factory() as session:
                traces = (
                    await session.scalars(select(Trace).where(Trace.team_id == team_id))
                ).all()
                assert len(traces) == 10

                for t in traces:
                    assert "9876543210" not in t.prompt_redacted
                    assert "9876543210" not in t.response_redacted
                    assert "ABCDE1234F" not in t.prompt_redacted

                pii_trace = await get_trace_by_id(session, trace_ids[0])
                assert pii_trace is not None
                assert pii_trace["pii_redacted"] is True
                assert "[PHONE_REDACTED]" in pii_trace["prompt_redacted"]
                assert "[PAN_REDACTED]" in pii_trace["prompt_redacted"]
                assert "[PHONE_REDACTED]" in pii_trace["response_redacted"]
                assert len(pii_trace["timeline_json"]) >= 4

                # Verify team spend, tokens, and api_key request_count reconciled by worker
                team_row = await session.get(Team, team_id)
                key_row = await session.get(ApiKey, key_id)
                assert team_row is not None and key_row is not None
                # 4 Gemini MISS calls (150 each = 600) + 1 OpenAI fallback (120) = 720 tokens
                assert team_row.tokens_used == 720
                assert float(team_row.current_spend_inr) > 0.0
                # 5 upstream 200s + 1 cache hit 200 = 6 successful requests reconciled
                assert key_row.request_count == 6

                # Verify SQL analytics queries (overview p50/p95, spend by team, timeseries, list)
                overview = await get_overview_metrics(
                    session, include_demo=False, team_id=team_id
                )
                assert overview["total_requests"] == 10
                assert overview["error_count"] == 4  # 1x 400 + 3x 429
                assert overview["error_rate"] == 0.4
                assert overview["cache_hits"] == 1
                assert overview["cache_hit_rate"] == 0.1
                assert overview["fallback_count"] == 1
                assert overview["pii_redacted_count"] >= 2  # MISS + HIT
                assert overview["p50_latency_ms"] >= 0
                assert overview["p95_latency_ms"] >= overview["p50_latency_ms"]
                assert overview["p95_gateway_overhead_ms"] >= 0

                team_spend = await get_spend_by_team(session, include_demo=False)
                matching_team = next(row for row in team_spend if row["team_id"] == team_id)
                assert matching_team["request_count"] == 10
                assert matching_team["error_count"] == 4
                assert matching_team["trace_tokens"] == 720

                series = await get_timeseries_metrics(
                    session, days=7, include_demo=False, team_id=team_id
                )
                assert len(series) >= 1
                assert series[-1]["requests"] == 10

                listed = await list_traces(session, team_id=team_id, include_demo=False)
                assert listed["total"] == 10
    finally:
        async with app.router.lifespan_context(app):
            epoch_min = int(time.time() // 60)
            await app.state.redis.delete(
                f"{AUTH_CACHE_KEY_PREFIX}{hash_api_key(raw_key)}",
                f"rl:key:{key_id}:{epoch_min}",
                f"rl:key:{key_id}:{epoch_min - 1}",
                f"budget:team:{team_id}:inr",
                f"budget:team:{team_id}:tokens",
                f"cache:metrics:team:{team_id}:hits",
                f"cache:metrics:team:{team_id}:misses",
            )
            try:
                await app.state.redis.xgroup_destroy("tomato:traces", TRACE_GROUP)
            except Exception:
                pass
        async with session_factory() as session:
            traces = (
                await session.scalars(select(Trace).where(Trace.team_id == team_id))
            ).all()
            for t in traces:
                await session.delete(t)
            await session.flush()
            team = await session.get(Team, team_id)
            if team:
                await session.delete(team)
            await session.commit()
        await engine.dispose()
