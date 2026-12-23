"""Integration tests for Prompt Registry (versioning, {{vars}}, promotion) and 2x2 Eval Runner."""

from uuid import uuid4

import httpx
import respx
from sqlalchemy import select

from app.core.config import Settings
from app.db.models import AuditLog, EvalDataset, EvalRun, Prompt
from app.db.session import create_engine_and_sessionmaker
from app.prompts.eval_runner import (
    EVAL_JOBS_STREAM_KEY,
    create_dataset,
    enqueue_eval_run,
    get_eval_run_detail,
)
from app.prompts.service import (
    PROMPT_PROD_KEY_PREFIX,
    create_prompt,
    create_version,
    diff_versions,
    get_production_prompt,
    promote_version,
    render_prompt_pair,
)
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry
from app.worker.main import process_eval_batch


@respx.mock
async def test_prompt_registry_2x2_eval_and_zero_deploy_promotion(
    settings: Settings,
    client: httpx.AsyncClient,
) -> None:
    app = client._transport.app  # type: ignore[attr-defined]
    redis_client = app.state.redis
    suffix = uuid4().hex[:8]
    prompt_name = f"s4_refund_prompt_{suffix}"
    dataset_name = f"s4_refund_ds_{suffix}"
    created_run_id: str | None = None

    # Mock 2 models x 2 prompt versions x 2 dataset cases = 8 calls
    # OpenAI (4 calls) and Gemini (4 calls)
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        side_effect=[
            # v1 x gpt-4o-mini (case 0: misses keyword, case 1: passes)
            httpx.Response(
                200,
                json={
                    "id": "chatcmpl_e1",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "Order ORD-1001 is being checked."},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
                },
            ),
            httpx.Response(
                200,
                json={
                    "id": "chatcmpl_e2",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "Order ORD-1002 is eligible within 5 business days.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 12, "total_tokens": 32},
                },
            ),
            # v2 x gpt-4o-mini (both pass)
            httpx.Response(
                200,
                json={
                    "id": "chatcmpl_e3",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "ORD-1001 is Processing and takes 3-5 business days.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 24, "completion_tokens": 12, "total_tokens": 36},
                },
            ),
            httpx.Response(
                200,
                json={
                    "id": "chatcmpl_e4",
                    "object": "chat.completion",
                    "created": 1734880000,
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "ORD-1002 is eligible and completes in 5 business days.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 24, "completion_tokens": 12, "total_tokens": 36},
                },
            ),
        ]
    )

    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    ).mock(
        side_effect=[
            # v1 x gemini-2.0-flash
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": "ORD-1001 is Processing in 3–5 business days."}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 18, "candidatesTokenCount": 10, "totalTokenCount": 28},
                },
            ),
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {"role": "model", "parts": [{"text": "Order ORD-1002 is pending."}]},
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 18, "candidatesTokenCount": 8, "totalTokenCount": 26},
                },
            ),
            # v2 x gemini-2.0-flash (both pass)
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": "ORD-1001 status is Processing (3-5 business days)."}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 22, "candidatesTokenCount": 11, "totalTokenCount": 33},
                },
            ),
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [{"text": "ORD-1002 is eligible for refund within 5 business days."}],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 22, "candidatesTokenCount": 12, "totalTokenCount": 34},
                },
            ),
        ]
    )

    provider_registry = ProviderRegistry(
        {
            "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="sk-test"),
            "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="AIza-test"),
        }
    )

    engine, session_factory = create_engine_and_sessionmaker(settings)
    try:
        async with session_factory() as session:
            # 1. Create prompt v1 and v2
            created = await create_prompt(
                session,
                name=prompt_name,
                description="Refund test prompt",
                system_template="You help {{customer_name}} with refunds.",
                user_template="Order {{order_id}} status {{refund_status}}.",
                model="auto",
                temperature=0.2,
                summary="Initial v1",
                status="Production",
            )
            assert created["production_version"] == "v1"
            assert created["variables"] == ["{{customer_name}}", "{{order_id}}", "{{refund_status}}"]

            v2 = await create_version(
                session,
                name=prompt_name,
                system_template=(
                    "You are a precise refund assistant for {{customer_name}}. "
                    "Always state order_id, status, and exact ETA."
                ),
                user_template="Order {{order_id}} has refund status {{refund_status}}.",
                summary="Added ETA precision",
                model="auto",
                temperature=0.1,
            )
            assert v2["version"] == "v2"

            # Verify {{variable}} rendering & diff
            sys_txt, usr_txt = render_prompt_pair(
                v2["system_template"],
                v2["user_template"],
                {"customer_name": "Rahul", "order_id": "ORD-1001", "refund_status": "Processing"},
                strict=True,
            )
            assert "Rahul" in sys_txt
            assert "ORD-1001" in usr_txt
            assert "Processing" in usr_txt

            diff = await diff_versions(session, name=prompt_name, version_a="v1", version_b="v2")
            assert diff["temperature_changed"] is True
            assert "+You are a precise refund assistant" in diff["system_diff"]

            # 2. Verify production prompt resolves v1 and caches in Redis
            prod_v1 = await get_production_prompt(session, redis_client, name=prompt_name)
            assert prod_v1 is not None
            assert prod_v1["production_version"] == "v1"
            assert prod_v1["from_cache"] is False

            prod_v1_cached = await get_production_prompt(session, redis_client, name=prompt_name)
            assert prod_v1_cached is not None
            assert prod_v1_cached["from_cache"] is True

            # 3. Create dataset & enqueue 2x2 eval job
            ds = await create_dataset(
                session,
                name=dataset_name,
                description="2-case refund eval dataset",
                items=[
                    {
                        "input_vars": {
                            "customer_name": "Rahul",
                            "order_id": "ORD-1001",
                            "refund_status": "Processing",
                        },
                        "expected_keywords_or_json": ["ORD-1001", "Processing", "3-5 business days"],
                    },
                    {
                        "input_vars": {
                            "customer_name": "Sneha",
                            "order_id": "ORD-1002",
                            "refund_status": "Not Initiated",
                        },
                        "expected_keywords_or_json": ["ORD-1002", "eligible", "5 business days"],
                    },
                ],
            )

            # Drain any unrelated eval jobs first, then enqueue ours
            run = await enqueue_eval_run(
                session,
                redis_client,
                prompt_name_or_id=prompt_name,
                dataset_id_or_name=ds.id,
                versions=["v1", "v2"],
                models=["gpt-4o-mini", "gemini-2.0-flash"],
            )
            created_run_id = run.id
            assert run.status == "queued"
            assert await redis_client.xlen(EVAL_JOBS_STREAM_KEY) >= 1

        # 4. Run worker eval consumer
        processed = await process_eval_batch(
            redis_client,
            session_factory,
            provider_registry=provider_registry,
            settings=settings,
            consumer_name="test-eval-worker",
            count=10,
            block_ms=0,
        )
        assert processed >= 1

        async with session_factory() as session:
            detail = await get_eval_run_detail(session, created_run_id)
            assert detail is not None
            assert detail["status"] == "completed"
            matrix = detail["summary_matrix"]
            assert matrix is not None
            assert len(matrix) == 4  # 2 versions x 2 models
            assert len(detail["results"]) == 8  # 4 cells x 2 cases

            v2_cells = [row for row in matrix if row["version"] == "v2"]
            assert all(row["accuracy"] == 1.0 and row["pass_rate"] == 1.0 for row in v2_cells)
            assert all(row["total_cost_inr"] > 0 for row in matrix)

            # 5. Zero-deploy promotion of v2 -> Redis invalidated immediately
            promoted = await promote_version(
                session,
                redis_client,
                name=prompt_name,
                version="v2",
                actor="Test Admin",
            )
            assert promoted["previous_version"] == "v1"
            assert promoted["production_version"] == "v2"

            prod_v2 = await get_production_prompt(session, redis_client, name=prompt_name)
            assert prod_v2 is not None
            assert prod_v2["production_version"] == "v2"
            assert prod_v2["from_cache"] is False
            assert "precise refund assistant" in prod_v2["system_template"]

            audit = await session.scalar(
                select(AuditLog).where(AuditLog.target == f"{prompt_name}:v1->v2")
            )
            assert audit is not None
            assert audit.action == "prompt.promote"
    finally:
        await redis_client.delete(f"{PROMPT_PROD_KEY_PREFIX}{prompt_name}")
        async with session_factory() as session:
            if created_run_id:
                run_row = await session.get(EvalRun, created_run_id)
                if run_row:
                    await session.delete(run_row)
            ds_row = await session.scalar(select(EvalDataset).where(EvalDataset.name == dataset_name))
            if ds_row:
                await session.delete(ds_row)
            pr_row = await session.scalar(select(Prompt).where(Prompt.name == prompt_name))
            if pr_row:
                await session.delete(pr_row)
            audit_rows = (
                await session.scalars(
                    select(AuditLog).where(AuditLog.target == f"{prompt_name}:v1->v2")
                )
            ).all()
            for a in audit_rows:
                await session.delete(a)
            await session.commit()
        await engine.dispose()
