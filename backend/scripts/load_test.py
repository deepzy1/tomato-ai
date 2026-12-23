"""G2 Load Test Benchmark: 50 concurrent SSE streams measuring gateway overhead p50/p95 (< 50 ms).

Usage:
  python scripts/load_test.py                    # In-process ASGI with deterministic local mock provider (isolates GW overhead)
  python scripts/load_test.py --base-url http://localhost:8000 --concurrency 50
"""

import argparse
import asyncio
from collections.abc import AsyncIterator
import json
import math
import statistics
import time
from typing import Any

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_api_key
from app.db.models import ApiKey, Team
from app.main import create_app
from app.providers.base import (
    BaseLLMProvider,
    NormalizedChatRequest,
    NormalizedChatResponse,
    NormalizedChoice,
    NormalizedChoiceMessage,
    NormalizedStreamChoice,
    NormalizedStreamChunk,
    NormalizedStreamDelta,
    NormalizedUsage,
)
from app.providers.registry import ProviderRegistry


class FastMockStreamProvider(BaseLLMProvider):
    """Deterministic zero-jitter mock provider to isolate Tomato Gateway overhead."""

    def __init__(self, name: str, model_name: str) -> None:
        self.name = name
        self._model_name = model_name

    async def chat_completion(
        self, request: NormalizedChatRequest, timeout_sec: float = 20.0
    ) -> NormalizedChatResponse:
        return NormalizedChatResponse(
            id="chatcmpl_loadtest",
            created=int(time.time()),
            model=request.model or self._model_name,
            choices=[
                NormalizedChoice(
                    index=0,
                    message=NormalizedChoiceMessage(role="assistant", content="Load test ok"),
                    finish_reason="stop",
                )
            ],
            usage=NormalizedUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    async def chat_completion_stream(
        self, request: NormalizedChatRequest, timeout_sec: float = 30.0
    ) -> AsyncIterator[NormalizedStreamChunk]:
        created = int(time.time())
        yield NormalizedStreamChunk(
            id="chatcmpl_loadtest",
            created=created,
            model=request.model or self._model_name,
            choices=[
                NormalizedStreamChoice(
                    index=0,
                    delta=NormalizedStreamDelta(role="assistant", content="Load "),
                    finish_reason=None,
                )
            ],
        )
        yield NormalizedStreamChunk(
            id="chatcmpl_loadtest",
            created=created,
            model=request.model or self._model_name,
            choices=[
                NormalizedStreamChoice(
                    index=0,
                    delta=NormalizedStreamDelta(content="test ok"),
                    finish_reason="stop",
                )
            ],
            usage=NormalizedUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


async def _fire_stream_request(
    client: httpx.AsyncClient,
    url: str,
    api_key: str,
    idx: int,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    ttft_ms = 0.0
    saw_done = False
    async with client.stream(
        "POST",
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "X-Tomato-Cache": "bypass",
        },
        json={
            "model": "auto",
            "stream": True,
            "messages": [{"role": "user", "content": f"Load test stream request #{idx}"}],
            "max_tokens": 32,
        },
    ) as resp:
        gw_overhead_hdr = resp.headers.get("x-tomato-gateway-overhead-ms")
        async for line in resp.aiter_lines():
            if not ttft_ms and line.startswith("data:"):
                ttft_ms = (time.perf_counter() - t0) * 1000.0
            if line.strip() == "data: [DONE]":
                saw_done = True
        total_ms = (time.perf_counter() - t0) * 1000.0
        return {
            "status_code": resp.status_code,
            "saw_done": saw_done,
            "gateway_overhead_ms": float(gw_overhead_hdr) if gw_overhead_hdr else ttft_ms,
            "ttft_ms": ttft_ms or total_ms,
            "total_ms": total_ms,
        }


async def run_load_test(base_url: str | None, concurrency: int) -> dict[str, Any]:
    settings = get_settings().model_copy(
        update={
            "ENABLE_EVAL_TEST_HOOKS": True,
            "ASYNC_USAGE_WORKER_ENABLED": True,
            "SEMANTIC_CACHE_ENABLED": False,
        }
    )

    if base_url:
        target_base = base_url.rstrip("/")
        async with httpx.AsyncClient(timeout=30.0) as client:
            team_resp = await client.post(
                f"{target_base}/api/eval/team",
                json={"rpm": max(500, concurrency * 10), "budget_inr": 5000},
            )
            team_resp.raise_for_status()
            api_key = team_resp.json()["api_key"]

            # Warm auth cache with 1 request
            await _fire_stream_request(client, f"{target_base}/v1/chat/completions", api_key, 0)

            wall_t0 = time.perf_counter()
            results = await asyncio.gather(
                *[
                    _fire_stream_request(client, f"{target_base}/v1/chat/completions", api_key, i)
                    for i in range(1, concurrency + 1)
                ]
            )
            wall_ms = (time.perf_counter() - wall_t0) * 1000.0
    else:
        app = create_app(settings)
        team_id: str | None = None
        async with app.router.lifespan_context(app):
            app.state.provider_registry = ProviderRegistry(
                {
                    "gemini": FastMockStreamProvider("gemini", "gemini-2.0-flash"),
                    "openai": FastMockStreamProvider("openai", "gpt-4o-mini"),
                }
            )
            await app.state.redis.delete(
                "cb:openai:state",
                "cb:openai:failures",
                "cb:gemini:state",
                "cb:gemini:failures",
            )
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                team_resp = await client.post(
                    "/api/eval/team",
                    json={"rpm": max(500, concurrency * 10), "budget_inr": 5000},
                )
                team_resp.raise_for_status()
                api_key = team_resp.json()["api_key"]

                async with app.state.db_session_factory() as session:
                    key_row = await session.scalar(
                        select(ApiKey).where(ApiKey.key_hash == hash_api_key(api_key))
                    )
                    if key_row:
                        team_id = key_row.team_id

                # Warm auth cache & connection pool with 1 request
                await _fire_stream_request(client, "/v1/chat/completions", api_key, 0)

                wall_t0 = time.perf_counter()
                results = await asyncio.gather(
                    *[
                        _fire_stream_request(client, "/v1/chat/completions", api_key, i)
                        for i in range(1, concurrency + 1)
                    ]
                )
                wall_ms = (time.perf_counter() - wall_t0) * 1000.0

                if team_id:
                    async with app.state.db_session_factory() as session:
                        t = await session.get(Team, team_id)
                        if t:
                            await session.delete(t)
                            await session.commit()

    successes = [r for r in results if r["status_code"] == 200 and r["saw_done"]]
    gw_overheads = sorted(r["gateway_overhead_ms"] for r in successes)
    ttfts = sorted(r["ttft_ms"] for r in successes)
    totals = sorted(r["total_ms"] for r in successes)

    summary = {
        "concurrency": concurrency,
        "total_requests": len(results),
        "succeeded": len(successes),
        "failed": len(results) - len(successes),
        "wall_time_ms": round(wall_ms, 2),
        "gateway_overhead_p50_ms": round(statistics.median(gw_overheads), 2) if gw_overheads else 0.0,
        "gateway_overhead_p95_ms": round(_percentile(gw_overheads, 0.95), 2),
        "gateway_overhead_max_ms": round(max(gw_overheads), 2) if gw_overheads else 0.0,
        "ttft_p50_ms": round(statistics.median(ttfts), 2) if ttfts else 0.0,
        "ttft_p95_ms": round(_percentile(ttfts, 0.95), 2),
        "e2e_stream_p95_ms": round(_percentile(totals, 0.95), 2),
        "g2_threshold_passed": (
            len(successes) == concurrency and _percentile(gw_overheads, 0.95) < 50.0
        ),
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Tomato AI G2 50-stream load test")
    parser.add_argument("--base-url", default=None, help="Target gateway URL (omit for in-process ASGI mock benchmark)")
    parser.add_argument("--concurrency", type=int, default=50, help="Number of concurrent SSE streams")
    args = parser.parse_args()

    report = asyncio.run(run_load_test(args.base_url, args.concurrency))
    print(json.dumps(report, indent=2))
    if not report["g2_threshold_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
