# Session 3 — Gateway Intelligence & Reliability

> **References:** [Architecture](../technical/ARCHITECTURE.md) · [Technical Design](../technical/TECHNICAL-DESIGN.md) · [API Spec](../technical/API-SPECIFICATION.md)

---

## 1. Session Objective
Upgrade the gateway to full production resilience and OpenAI feature parity: SSE streaming (`stream: true`), tool/function calling (`tools`, `tool_choice`), policy-based routing for `"model": "auto"` (`CHEAPEST`, `FASTEST`, `BEST_QUALITY`), bounded retries + backoff, Redis-backed circuit breakers, `X-Tomato-Chaos: fail-provider=<name>` fallback, and per-key RPM + per-team INR/token budget enforcement with clear `429`s.

## 2. Why This Stage Is Necessary
This session delivers the core high-value competition scoring pillars (**M1 streaming/tools, M2 routing/fallback/chaos/circuit-breaker, M3 budgets/rate-limits = 40/100 points**). Streaming fallback and atomic rate/budget limiting must be designed together on the hot path before Session 4 layers caching and guardrails on top.

## 3. Exact Features to Implement
1. **SSE Streaming (`stream: true`):** Both `OpenAIAdapter` and `GeminiAdapter` implement `chat_completion_stream()` yielding OpenAI `chat.completion.chunk` frames, including `stream_options: {"include_usage": true}` (OpenAI) and Gemini SSE `usageMetadata` capture, terminating with `data: [DONE]`.
2. **Tool / Function Calling (`tools`, `tool_choice`):** Pass through OpenAI `tools` and translate to/from Gemini `functionDeclarations` / `functionCall` in both non-streaming and streaming modes.
3. **Intelligent Routing (`app/gateway/router.py`):**
   - For `"model": "auto"` or any unrecognized model name, select primary & fallback candidates based on team `routing_policy` (`CHEAPEST`, `FASTEST` using Redis EWMA latency, `BEST_QUALITY`).
   - For explicit known models, resolve equivalent fallback model on the alternate provider.
4. **Circuit Breaker (`app/gateway/circuit_breaker.py`):** Redis-backed state machine (`CLOSED` → `OPEN` at 5 failures → `HALF-OPEN` after 30s cooldown → `CLOSED` on probe success).
5. **Retry, Backoff & Chaos Header (`X-Tomato-Chaos`):**
   - Parse `X-Tomato-Chaos: fail-provider=<name>` (e.g., `fail-provider=openai`). Simulate immediate failure on `<name>` and automatically route to fallback provider (`X-Tomato-Fallback: true`).
   - On real `429`/`5xx`/timeout: 1 jittered retry (`150ms`) then fallback to secondary provider. For streaming, perform pre-first-byte error interception so fallback happens seamlessly before streaming starts to the client.
6. **Rate Limits & Budgets (`app/gateway/rate_limit.py`):**
   - Per-key RPM check using Redis atomic `INCR` + `EXPIRE 60` (`rl:key:{key_id}:{epoch_min}`), returning HTTP `429` (`code: "rate_limit_exceeded"`, `Retry-After`).
   - Per-team monthly INR (`₹`) and token budget check (`budget:team:{team_id}` in Redis + Postgres truth), returning HTTP `429` (`code: "budget_exceeded"`).
   - Synchronous fast-increment of Redis spend/token counters upon response completion (and Postgres reconciliation via Worker in Session 4 / direct fallback update until Worker is live).

## 4. Backend Modules and Files Expected
- `app/gateway/circuit_breaker.py`
- `app/gateway/router.py`
- `app/gateway/rate_limit.py`
- Update `app/providers/base.py`, `openai_adapter.py`, `gemini_adapter.py` (add streaming + tools).
- Update `app/gateway/schemas.py`, `app/gateway/service.py`, `app/api/gateway.py` (integrate RPM, budgets, routing, chaos, CB, SSE `StreamingResponse`).
- Tests: `tests/unit/test_router_cb.py`, `tests/integration/test_streaming_tools.py`, `tests/integration/test_chaos_fallback.py`, `tests/integration/test_rate_limit_budgets.py`.

## 5. Database Models and Schema Changes
- No breaking schema changes needed; ensure `teams.current_spend_inr` and `teams.tokens_used` are updated accurately after each request (and synced with Redis budget keys).

## 6. API Endpoints and Expected Behaviour
- `POST /v1/chat/completions`:
  - `stream: true` returns `Content-Type: text/event-stream` SSE chunks ending in `data: [DONE]`.
  - `tools` returns `choices[0].message.tool_calls` (or streamed `delta.tool_calls`).
  - `X-Tomato-Chaos: fail-provider=openai` with `model: "auto"` (even if policy prefers OpenAI) fails over to `gemini`, returns `200 OK`, and sets `X-Tomato-Fallback: true`, `X-Tomato-Provider: gemini`.
  - Exceeding RPM or `budget_inr` returns HTTP `429` with clear OpenAI-style error JSON.

## 7. Redis Responsibilities
- `rl:key:{key_id}:{minute}`: Atomic RPM counter (`TTL 120s`).
- `budget:team:{team_id}:inr` & `budget:team:{team_id}:tokens`: Fast atomic spend/token tracking (`INCRBYFLOAT` / `INCRBY`).
- `cb:{provider}:state`, `cb:{provider}:failures`, `cb:{provider}:opened_at`, `cb:{provider}:probe_lock`: Shared circuit breaker state.
- `gw:latency:{provider}`: Rolling EWMA latency in ms for `FASTEST` routing.

## 8. Provider Integrations
- Full SSE + `tools` support in `OpenAIAdapter` and `GeminiAdapter`.
- Provider timeouts (`connect=3s`, `read=20s` non-stream / `30s` stream chunk timeout).

## 9. Frontend Screens Connecting Later
- Prepares live streaming, Chaos Hook testing, and CB inspection for `PlaygroundScreen`, `ProvidersScreen`, and `BudgetsScreen` (wired in Session 5).

## 10. Step-by-Step Implementation Order
1. Implement `circuit_breaker.py` + unit tests for `CLOSED → OPEN → HALF-OPEN → CLOSED`.
2. Implement `router.py` (`CHEAPEST`, `FASTEST`, `BEST_QUALITY` + chaos header parsing + fallback candidate list).
3. Implement `rate_limit.py` (RPM + INR/token budget checks and atomic post-call usage accounting).
4. Add `tools` / `tool_choice` support to `OpenAIAdapter` and `GeminiAdapter` (non-streaming).
5. Add `chat_completion_stream()` (SSE + tool delta + final usage chunk) to both adapters.
6. Wire full orchestration in `app/gateway/service.py` including pre-first-byte streaming fallback.
7. Write comprehensive integration & failure-path tests.

## 11. Technical Decisions & Recommended Libraries
- **Pre-first-byte SSE buffering:** Await the first valid chunk from the upstream generator before returning FastAPI's `StreamingResponse`. This guarantees that HTTP 429/5xx/timeouts or `X-Tomato-Chaos` on the primary provider fall back to the secondary provider *before* HTTP 200 headers are sent to the client.
- **Chaos Isolation:** `X-Tomato-Chaos` triggers an immediate simulated failure for *that request* without permanently tripping the global circuit breaker on a single test header (unless real failures occur), preventing one chaos test from poisoning unrelated parallel requests — while still testing real CB opening via consecutive upstream failures in unit/integration tests. *(Document this cleanly in `ARCHITECTURE.md`.)*

## 12. Unit Tests and Integration Tests
- `tests/unit/test_router_cb.py`: Policy ranking (`CHEAPEST` picks Gemini Flash, `BEST_QUALITY` picks GPT-4o, `FASTEST` follows EWMA); CB state transitions.
- `tests/integration/test_streaming_tools.py`: Verify `stream: true` yields valid SSE `data: {...}` + `data: [DONE]`; verify `tools` returns `tool_calls`.
- `tests/integration/test_chaos_fallback.py`: Test `X-Tomato-Chaos: fail-provider=openai` and `fail-provider=gemini` for both streaming and non-streaming; verify upstream 429/503/timeout fallback; verify 503 when both fail.
- `tests/integration/test_rate_limit_budgets.py`: Create team via `/api/eval/team` with `rpm=3, budget_inr=0.05` → 4th request in 1 min returns `429 rate_limit_exceeded`; exhausting INR budget returns `429 budget_exceeded`.

## 13. Exact Manual Testing Scenarios
1. Create a test team (`rpm: 5, budget_inr: 10`) via `/api/eval/team`.
2. Send SSE request with `model: "auto"`, `stream: true`, and `X-Tomato-Chaos: fail-provider=openai` via `curl -N` → observe real-time token chunks from Gemini and `X-Tomato-Fallback: true`.
3. Send tool-calling request (`get_order_details`) → observe valid `tool_calls` JSON.
4. Burst 6 requests in 10 seconds → observe HTTP `429` on request #6.

## 14. Expected Successful Output & Acceptance Criteria
- Streaming SSE and tool calling work across both OpenAI and Gemini.
- `model: "auto"` routes per policy; `X-Tomato-Chaos` succeeds via fallback for both providers in streaming and non-streaming modes.
- Circuit breaker opens, short-circuits, half-opens, and recovers cleanly in tests.
- RPM and INR/token budgets enforce hard `429` boundaries and usage matches provider token counts.

## 15. Dependencies and Possible Blockers
- **Depends on:** Session 2 auth & base adapters.
- **Possible blocker:** Gemini's streaming SSE chunk format (`alt=sse`) handles `functionCall` differently from OpenAI's chunked `delta.tool_calls` → verify both non-stream and stream tool chunks carefully in `test_streaming_tools.py` and live smoke test.

## 16. GitHub Commit Deliverables
- Commit streaming, tool calling, routing policies, circuit breaker, chaos fallback, rate limiting, budgets, and all Session 3 tests.
- Push commit #3 to GitHub `main`.
