# Session 2 — Core LLM Gateway & Provider Adapters

> **References:** [API Spec](../technical/API-SPECIFICATION.md) · [Technical Design](../technical/TECHNICAL-DESIGN.md) · [Security Design](../technical/SECURITY-DESIGN.md)

---

## 1. Session Objective
Build the core `POST /v1/chat/completions` OpenAI-compatible gateway (non-streaming), Bearer API key authentication (with Redis read-through cache), real `OpenAIAdapter` and `GeminiAdapter` integrations, INR pricing calculation, basic trace emission, and the mandatory `/api/eval/*` test hooks.

## 2. Why This Stage Is Necessary
Before adding streaming, circuit breakers, rate limits, or guardrails, we must prove that one unified `POST /v1/chat/completions` contract authenticates a team key, normalizes requests across two real LLM providers (`openai` and `gemini`), returns exact OpenAI-shaped responses with real token counts, and exposes the automated evaluation hooks.

## 3. Exact Features to Implement
1. **Bearer API Key Auth (`app/gateway/auth.py`):** Extract `Authorization: Bearer tomato_live_...`, compute SHA-256, check Redis cache (`auth:key:{hash}`), fallback to Postgres `api_keys` + `teams`, reject invalid/revoked keys or suspended teams with OpenAI-formatted `401`/`403`.
2. **Common Provider Interface (`app/providers/base.py`):** Normalized request/response DTOs and `ProviderCallError`.
3. **OpenAI Adapter (`app/providers/openai_adapter.py`):** Async `httpx` client calling `https://api.openai.com/v1/chat/completions` for `gpt-4o-mini` and `gpt-4o`.
4. **Gemini Adapter (`app/providers/gemini_adapter.py`):** Async `httpx` client calling Google Gemini (`gemini-2.0-flash`, `gemini-1.5-pro`) and normalizing choices + `usageMetadata` into exact OpenAI `chat.completion` JSON.
5. **INR Pricing Calculator (`app/core/pricing.py`):** Exact INR cost computation from provider `prompt_tokens` and `completion_tokens`.
6. **Gateway Endpoint (`POST /v1/chat/completions`):** Handles explicit model names (`gpt-4o-mini`, `gpt-4o`, `gemini-2.0-flash`, `gemini-1.5-pro`) and basic `"model": "auto"` default mapping (expanded with full policies in Session 3).
7. **Evaluation Hooks (`app/api/eval_hooks.py`):**
   - Gated by `ENABLE_EVAL_TEST_HOOKS=true`.
   - `POST /api/eval/team` (accepts optional `rpm`, `budget_inr`, `blocked_topics`, creates team + active key, returns `{"api_key": "..."}`).
   - `GET /api/eval/providers` (returns `{"providers": ["openai", "gemini"]}`).
8. **Basic Non-Blocking Trace Publish (`app/observability/stream_publisher.py`):** `XADD tomato:traces` with gateway metadata (consumed by worker in Session 4).

## 4. Backend Modules and Files Expected
- `app/core/pricing.py`
- `app/providers/__init__.py`, `app/providers/base.py`, `app/providers/openai_adapter.py`, `app/providers/gemini_adapter.py`, `app/providers/registry.py`
- `app/gateway/__init__.py`, `app/gateway/auth.py`, `app/gateway/schemas.py`, `app/gateway/service.py`
- `app/observability/__init__.py`, `app/observability/stream_publisher.py`
- `app/api/gateway.py`, `app/api/eval_hooks.py`
- Modify `app/main.py` to register `gateway` and conditional `eval_hooks` routers.
- Tests: `tests/unit/test_pricing_adapters.py`, `tests/integration/test_gateway_auth.py`, `tests/integration/test_eval_hooks.py`, `tests/live/test_live_providers.py`.

## 5. Database Models and Schema Changes
- No schema changes required (uses `teams`, `api_keys` created in Session 1).
- Update `api_keys.last_used_at` / `request_count` asynchronously or via trace event.

## 6. API Endpoints and Expected Behaviour
- `POST /v1/chat/completions` (non-streaming): Returns `200 OK` OpenAI `chat.completion` JSON with `X-Tomato-Trace-Id`, `X-Tomato-Provider`, `X-Tomato-Model` headers.
- `POST /api/eval/team`: Returns `{"api_key": "tomato_live_..."}` when `ENABLE_EVAL_TEST_HOOKS=true`; `404` when `false`.
- `GET /api/eval/providers`: Returns `{"providers": ["openai", "gemini"]}` when `ENABLE_EVAL_TEST_HOOKS=true`; `404` when `false`.

## 7. Redis Responsibilities
- Cache authenticated key-to-team context (`auth:key:{sha256}`, TTL `60s`) to keep auth lookup `< 2 ms`.
- Publish trace JSON payload via `XADD tomato:traces * data <json>`.

## 8. Provider Integrations
- **OpenAI:** `gpt-4o-mini`, `gpt-4o` via `OPENAI_API_KEY`.
- **Google Gemini:** `gemini-2.0-flash`, `gemini-1.5-pro` via `GEMINI_API_KEY`.
- **Testability:** Inject `httpx.AsyncClient` or adapter instances via FastAPI dependency overrides so tests swap in deterministic mock adapters cleanly.

## 9. Frontend Screens Connecting Later
- Prepares backend contracts for `PlaygroundScreen` and `ApiContractsScreen` (wired in Session 5).

## 10. Step-by-Step Implementation Order
1. Define OpenAI-compatible Pydantic request/response schemas in `app/gateway/schemas.py` (`extra="allow"` where needed for OpenAI SDK compatibility).
2. Implement `app/core/pricing.py` and `app/providers/base.py`.
3. Implement `OpenAIAdapter` and `GeminiAdapter` (non-streaming first) + unit tests using `httpx.MockTransport` / `respx`.
4. Implement `app/gateway/auth.py` (Bearer extraction, SHA-256 lookup, Redis cache).
5. Implement `app/observability/stream_publisher.py` (`XADD`).
6. Implement `app/gateway/service.py` and `POST /v1/chat/completions` in `app/api/gateway.py`.
7. Implement `app/api/eval_hooks.py` (`POST /api/eval/team`, `GET /api/eval/providers`) gated on `settings.ENABLE_EVAL_TEST_HOOKS`.
8. Run mocked integration tests + optional live provider smoke tests if `.env` keys are present.

## 11. Technical Decisions & Recommended Libraries
- Use raw `httpx.AsyncClient` rather than heavy vendor SDKs (`openai` / `google-generativeai`) inside the gateway data plane for predictable connection pooling, strict timeouts, uniform SSE parsing, and trivial `MockTransport` testing.
- Note: Keep `eval_hooks.py` router conditional (`if settings.ENABLE_EVAL_TEST_HOOKS:`) or check flag inside dependency so toggling env var in tests works cleanly.

## 12. Unit Tests and Integration Tests
- `tests/unit/test_pricing_adapters.py`: INR cost math; OpenAI & Gemini payload/response normalization with `respx` HTTP mocks.
- `tests/integration/test_gateway_auth.py`: Missing key (`401`), invalid key (`401`), revoked key (`401`), valid key with mocked OpenAI & Gemini (`200`).
- `tests/integration/test_eval_hooks.py`: Create team via `POST /api/eval/team` → use returned `api_key` on `POST /v1/chat/completions` → verify `200 OK`; verify `GET /api/eval/providers` returns `["openai", "gemini"]`; verify `404` when hook flag disabled.
- `tests/live/test_live_providers.py` (`@pytest.mark.live`): Real request to `gpt-4o-mini` and `gemini-2.0-flash` verifying real response + non-zero token usage.

## 13. Exact Manual Testing Scenarios
1. Set `ENABLE_EVAL_TEST_HOOKS=true` and start server.
2. `curl http://localhost:8000/api/eval/providers` → `{"providers":["openai","gemini"]}`.
3. `curl -X POST http://localhost:8000/api/eval/team -H "Content-Type: application/json" -d '{"rpm":60,"budget_inr":500,"blocked_topics":["gambling"]}'` → copy `api_key`.
4. Send `POST /v1/chat/completions` with `"model": "gpt-4o-mini"` and `"model": "gemini-2.0-flash"` using the Bearer key → verify real completions and usage counts.

## 14. Expected Successful Output & Acceptance Criteria
- Bearer auth works end-to-end with Redis caching.
- Both OpenAI and Gemini return valid OpenAI-compatible JSON responses with accurate INR cost calculation.
- `/api/eval/team` and `/api/eval/providers` satisfy exact competition schemas and flag gating.
- All mocked unit + integration tests pass; live smoke test passes when API keys are supplied.

## 15. Dependencies and Possible Blockers
- **Depends on:** Session 1 Postgres, Redis, and models.
- **Possible blocker:** Real `OPENAI_API_KEY` or `GEMINI_API_KEY` quota/billing unavailable locally during coding → mitigated by 100% deterministic `respx`/mock-adapter tests while keeping live tests separate.

## 16. GitHub Commit Deliverables
- Commit provider adapters, gateway auth, non-streaming `/v1/chat/completions`, pricing, trace publisher, `/api/eval/*` hooks, and Session 2 tests.
- Push commit #2 to GitHub `main` (verify zero secrets).
