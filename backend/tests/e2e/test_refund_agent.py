"""End-to-end tests for the Reference Refund Resolution Agent (M8)."""

import json
import os

import httpx
import pytest
import respx
from sqlalchemy import select

from app.core.config import Settings
from app.db.models import MockOrder, Trace
from app.db.seed import seed_database
from app.main import create_app
from app.providers.gemini_adapter import GeminiAdapter
from app.providers.openai_adapter import OpenAIAdapter
from app.providers.registry import ProviderRegistry
from app.worker.main import process_trace_batch


@respx.mock
async def test_refund_agent_mocked_ord_1001_and_ord_1002(settings: Settings) -> None:
    """Verify Refund Agent calls POST /v1/chat/completions, executes mock_orders tools, and emits traces."""
    app = create_app(settings)

    # Round 1 (ORD-1001): LLM requests get_order_details -> Round 2: LLM responds with status
    # Round 3 (ORD-1002): LLM requests initiate_refund_request -> Round 4: LLM confirms simulated refund
    gemini_url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
    respx.post(gemini_url).mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "index": 0,
                            "content": {
                                "role": "model",
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "get_order_details",
                                            "args": {"order_id": "ORD-1001"},
                                        }
                                    }
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 12, "totalTokenCount": 52},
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
                                "parts": [
                                    {
                                        "text": "Your refund for ORD-1001 is currently Processing and will arrive in 3–5 business days."
                                    }
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 80, "candidatesTokenCount": 20, "totalTokenCount": 100},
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
                                "parts": [
                                    {
                                        "functionCall": {
                                            "name": "initiate_refund_request",
                                            "args": {
                                                "order_id": "ORD-1002",
                                                "reason": "Customer requested refund",
                                            },
                                        }
                                    }
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 14, "totalTokenCount": 56},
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
                                "parts": [
                                    {
                                        "text": "Simulated refund request initiated for ORD-1002 (₹6,499). Expected timeline: 5 business days."
                                    }
                                ],
                            },
                            "finishReason": "STOP",
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 90, "candidatesTokenCount": 22, "totalTokenCount": 112},
                },
            ),
        ]
    )

    created_trace_ids: list[str] = []
    async with app.router.lifespan_context(app):
        async with app.state.db_session_factory() as session:
            await seed_database(session)
            # Ensure ORD-1002 starts clean
            ord2 = await session.get(MockOrder, "ORD-1002")
            assert ord2 is not None
            ord2.refund_status = "Not Initiated"
            ord2.eligible_for_new_refund = True
            await session.commit()

        app.state.provider_registry = ProviderRegistry(
            {
                "openai": OpenAIAdapter(http_client=app.state.http_client, api_key="mock-openai"),
                "gemini": GeminiAdapter(http_client=app.state.http_client, api_key="mock-gemini"),
            }
        )
        await app.state.redis.delete(
            "cb:openai:state",
            "cb:openai:failures",
            "cb:gemini:state",
            "cb:gemini:failures",
            "gw:latency:openai",
            "gw:latency:gemini",
        )

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                r_orders = await ac.get("/api/agent/refund/orders")
                assert r_orders.status_code == 200
                assert [o["order_id"] for o in r_orders.json()["items"]] == [
                    "ORD-1001",
                    "ORD-1002",
                    "ORD-1003",
                ]

                r1 = await ac.post(
                    "/api/agent/refund/chat",
                    json={"message": "Check refund for ORD-1001"},
                )
                assert r1.status_code == 200, r1.text
                d1 = r1.json()
                assert "ORD-1001" in d1["reply"]
                assert d1["tool_calls"][0]["tool_name"] == "get_order_details"
                assert d1["tool_calls"][0]["result"]["refund_status"] == "Processing"
                assert d1["trace_id"]
                created_trace_ids.extend(d1["trace_ids"])

                r2 = await ac.post(
                    "/api/agent/refund/chat",
                    json={"message": "Initiate refund for ORD-1002"},
                )
                assert r2.status_code == 200, r2.text
                d2 = r2.json()
                assert d2["tool_calls"][0]["tool_name"] == "initiate_refund_request"
                assert d2["tool_calls"][0]["result"]["initiated"] is True
                created_trace_ids.extend(d2["trace_ids"])

                # Drain traces and verify via /api/admin/traces
                while (
                    await process_trace_batch(
                        app.state.redis,
                        app.state.db_session_factory,
                        consumer_name="e2e-worker",
                        count=200,
                        block_ms=0,
                    )
                    > 0
                ):
                    pass
                r_tr = await ac.get(f"/api/admin/traces/{d2['trace_id']}")
                assert r_tr.status_code == 200
                assert len(r_tr.json()["timeline_stages"]) == 10
        finally:
            async with app.state.db_session_factory() as session:
                ord2 = await session.get(MockOrder, "ORD-1002")
                if ord2:
                    ord2.refund_status = "Not Initiated"
                    ord2.eligible_for_new_refund = True
                for tid in created_trace_ids:
                    tr = await session.get(Trace, tid)
                    if tr:
                        await session.delete(tr)
                await session.commit()


@pytest.mark.live
async def test_refund_agent_live_gemini_ord_1001_and_ord_1003(settings: Settings) -> None:
    """Live E2E test of Refund Resolution Agent against real GEMINI_API_KEY."""
    gemini_key = os.getenv("GEMINI_API_KEY") or settings.GEMINI_API_KEY
    if not gemini_key:
        pytest.skip("GEMINI_API_KEY is not configured")

    live_settings = settings.model_copy(
        update={
            "GEMINI_API_KEY": gemini_key,
            "PROVIDER_CONNECT_TIMEOUT_SEC": 10.0,
            "PROVIDER_READ_TIMEOUT_SEC": 30.0,
        }
    )
    app = create_app(live_settings)
    created_trace_ids: list[str] = []

    async with app.router.lifespan_context(app):
        async with app.state.db_session_factory() as session:
            await seed_database(session)
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                r = await ac.post(
                    "/api/agent/refund/chat",
                    json={"message": "Check refund status for order ORD-1003"},
                )
                assert r.status_code == 200, r.text
                data = r.json()
                assert data["provider"] == "gemini"
                assert data["tool_calls"]
                assert any(
                    tc["arguments"].get("order_id", "").upper() == "ORD-1003"
                    for tc in data["tool_calls"]
                )
                assert "ORD-1003" in data["reply"] or "ineligible" in data["reply"].lower()
                assert data["trace_id"]
                created_trace_ids.extend(data["trace_ids"])

                r_trace = await ac.get(f"/api/admin/traces/{data['trace_id']}")
                assert r_trace.status_code == 200
                assert r_trace.json()["provider"] == "gemini"
        finally:
            async with app.state.db_session_factory() as session:
                for tid in created_trace_ids:
                    tr = await session.get(Trace, tid)
                    if tr:
                        await session.delete(tr)
                await session.commit()
