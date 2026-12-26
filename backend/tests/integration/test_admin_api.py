"""Integration tests for Control Plane Admin APIs (/api/admin/*)."""

from uuid import uuid4

import httpx
import respx
from sqlalchemy import delete, select

from app.core.config import Settings
from app.core.security import API_KEY_PREFIX
from app.db.models import ApiKey, AuditLog, EvalDataset, EvalRun, Prompt, Team


async def test_admin_teams_keys_and_budgets_crud(client: httpx.AsyncClient) -> None:
    app = client._transport.app  # type: ignore[attr-defined]
    suffix = uuid4().hex[:8]
    team_name = f"AdminTest Team {suffix}"
    created_team_id: str | None = None

    try:
        # 1. Create Team
        r_create = await client.post(
            "/api/admin/teams",
            json={
                "name": team_name,
                "description": "Integration test team",
                "owner": "QA Bot",
                "routing_policy": "FASTEST",
                "rpm_limit": 90,
                "monthly_budget_inr": 7500,
                "token_budget": 5000000,
                "blocked_topics": ["gambling"],
            },
        )
        assert r_create.status_code == 201, r_create.text
        team = r_create.json()
        created_team_id = team["id"]
        assert team["name"] == team_name
        assert team["routing_policy"] == "FASTEST"
        assert team["is_demo_seed"] is False

        # 2. List Teams
        r_list = await client.get("/api/admin/teams")
        assert r_list.status_code == 200
        assert any(t["id"] == created_team_id for t in r_list.json()["items"])

        # 3. Update Team
        r_patch = await client.patch(
            f"/api/admin/teams/{created_team_id}",
            json={
                "monthly_budget_inr": 12000,
                "routing_policy": "CHEAPEST",
                "blocked_topics": ["gambling", "violence"],
            },
        )
        assert r_patch.status_code == 200
        patched = r_patch.json()
        assert patched["monthly_budget_inr"] == 12000.0
        assert patched["routing_policy"] == "CHEAPEST"
        assert patched["blocked_topics"] == ["gambling", "violence"]

        # 4. Generate API Key & Revoke
        r_key = await client.post(
            "/api/admin/keys",
            json={"team_id": created_team_id, "name": "Test Key", "expires_in_days": 30},
        )
        assert r_key.status_code == 201
        key_data = r_key.json()
        assert key_data["api_key"].startswith(API_KEY_PREFIX)
        key_id = key_data["id"]

        r_keys = await client.get("/api/admin/keys", params={"team_id": created_team_id})
        assert r_keys.status_code == 200
        listed_keys = r_keys.json()["items"]
        assert len(listed_keys) == 1
        assert "api_key" not in listed_keys[0]

        r_revoke = await client.post(f"/api/admin/keys/{key_id}/revoke")
        assert r_revoke.status_code == 200
        assert r_revoke.json()["status"] == "Revoked"
    finally:
        if created_team_id:
            async with app.state.db_session_factory() as session:
                await session.execute(delete(AuditLog).where(AuditLog.team_id == created_team_id))
                t = await session.get(Team, created_team_id)
                if t:
                    await session.delete(t)
                await session.commit()


@respx.mock
async def test_admin_prompts_evals_cache_providers_traces_health(
    client: httpx.AsyncClient,
) -> None:
    app = client._transport.app  # type: ignore[attr-defined]
    suffix = uuid4().hex[:8]
    prompt_name = f"admin_prompt_{suffix}"
    dataset_name = f"admin_ds_{suffix}"
    created_run_id: str | None = None

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "chatcmpl_adm1",
                "object": "chat.completion",
                "created": 1734880000,
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ORD-1001 Processing 3-5 business days"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 15, "completion_tokens": 8, "total_tokens": 23},
            },
        )
    )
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
                            "parts": [{"text": "ORD-1001 Processing 3-5 business days"}],
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 14, "candidatesTokenCount": 8, "totalTokenCount": 22},
            },
        )
    )

    try:
        # Prompts CRUD + Promote
        r_p = await client.post(
            "/api/admin/prompts",
            json={
                "name": prompt_name,
                "system_template": "Check order {{order_id}}",
                "user_template": "Order {{order_id}}",
            },
        )
        assert r_p.status_code == 201
        prompt_id = r_p.json()["id"]

        r_v2 = await client.post(
            f"/api/admin/prompts/{prompt_name}/versions",
            json={
                "system_template": "Check order {{order_id}} strictly",
                "user_template": "Order {{order_id}}",
                "summary": "Strict v2",
            },
        )
        assert r_v2.status_code == 201
        assert r_v2.json()["version"] == "v2"

        r_promote = await client.post(
            f"/api/admin/prompts/{prompt_name}/promote",
            json={"version": "v2"},
        )
        assert r_promote.status_code == 200
        assert r_promote.json()["production_version"] == "v2"

        # Dataset & Sync Eval Run (inject fake keys on adapters for respx mock)
        app.state.provider_registry.get("openai")._api_key = "test-openai"
        app.state.provider_registry.get("gemini")._api_key = "test-gemini"
        r_ds = await client.post(
            "/api/admin/evals/datasets",
            json={
                "name": dataset_name,
                "items": [
                    {
                        "input_vars": {"order_id": "ORD-1001"},
                        "expected_keywords_or_json": ["ORD-1001", "Processing"],
                    }
                ],
            },
        )
        assert r_ds.status_code == 201
        ds_id = r_ds.json()["id"]

        r_run = await client.post(
            "/api/admin/evals/runs",
            json={
                "prompt_id": prompt_id,
                "dataset_id": ds_id,
                "versions": ["v1", "v2"],
                "models": ["gpt-4o-mini", "gemini-2.0-flash"],
                "execute_sync": True,
            },
        )
        assert r_run.status_code == 201, r_run.text
        run_data = r_run.json()
        created_run_id = run_data["id"]
        assert run_data["status"] == "completed"
        assert len(run_data["summary_matrix"]) == 4

        # Providers & Circuit Breaker toggle
        r_prov = await client.get("/api/admin/providers")
        assert r_prov.status_code == 200
        provider_items = r_prov.json()["items"]
        assert len(provider_items) == 3
        assert [p["name"] for p in provider_items] == ["openai", "gemini", "openrouter"]

        r_cb_open = await client.post(
            "/api/admin/providers/openai/circuit-breaker",
            json={"state": "OPEN"},
        )
        assert r_cb_open.status_code == 200
        assert r_cb_open.json()["state"] == "OPEN"

        r_cb_reset = await client.post(
            "/api/admin/providers/openai/circuit-breaker",
            json={"action": "reset"},
        )
        assert r_cb_reset.status_code == 200
        assert r_cb_reset.json()["state"] == "CLOSED"

        r_or_cb_open = await client.post(
            "/api/admin/providers/openrouter/circuit-breaker",
            json={"state": "OPEN"},
        )
        assert r_or_cb_open.status_code == 200
        assert r_or_cb_open.json()["state"] == "OPEN"
        r_or_cb_reset = await client.post(
            "/api/admin/providers/openrouter/circuit-breaker",
            json={"action": "reset"},
        )
        assert r_or_cb_reset.status_code == 200
        assert r_or_cb_reset.json()["state"] == "CLOSED"

        # Cache, Guardrails, Traces, Analytics, Health, Audit Logs, Settings
        assert (await client.get("/api/admin/cache")).status_code == 200
        assert (
            await client.put("/api/admin/cache/config", json={"cache_threshold": 0.92})
        ).status_code == 200
        assert (await client.get("/api/admin/guardrails")).status_code == 200
        assert (await client.get("/api/admin/traces")).status_code == 200
        assert (await client.get("/api/admin/analytics/overview")).status_code == 200
        assert (await client.get("/api/admin/health")).status_code == 200
        assert (await client.get("/api/admin/audit-logs")).status_code == 200
        r_settings = await client.get("/api/admin/settings")
        assert r_settings.status_code == 200
        assert "openrouter" in r_settings.json()["providers"]
    finally:
        async with app.state.db_session_factory() as session:
            if created_run_id:
                er = await session.get(EvalRun, created_run_id)
                if er:
                    await session.delete(er)
            ds_row = await session.scalar(
                select(EvalDataset).where(EvalDataset.name == dataset_name)
            )
            if ds_row:
                await session.delete(ds_row)
            pr_row = await session.scalar(select(Prompt).where(Prompt.name == prompt_name))
            if pr_row:
                await session.delete(pr_row)
            await session.commit()
        await app.state.redis.delete(f"prompt:prod:{prompt_name}")
