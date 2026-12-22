# Tomato AI Platform — Testing Strategy

> **Objective:** Ensure every mandatory requirement (M1–M8) and API contract is verified automatically without burning paid LLM credits on every commit, while validating real provider integrations before submission.

---

## 1. Testing Pyramid & Environments

| Layer | Scope | Provider Strategy | Speed | When Run |
|---|---|---|---|---|
| **Unit Tests** (`tests/unit/`) | Routing policy selection, circuit breaker state machine, PII regex redactor, blocked-topic matcher, JSON schema validator/repair prompt builder, INR cost calculator, API key hashing, template rendering | **100% Mocked / Pure Python** | `< 2s` | Every edit / pre-commit |
| **Integration Tests** (`tests/integration/`) | FastAPI `TestClient` / `httpx.AsyncClient` against real/test Postgres + Redis (or fakeredis/testcontainers): auth, RPM 429, INR/token budget 429, `X-Tomato-Chaos` fallback, SSE streaming, tool-calling pass-through, semantic cache isolation, JSON repair 1-retry, async trace worker, `/api/eval/*` hooks | **Mocked Provider Adapters** (`MockOpenAIAdapter`, `MockGeminiAdapter` with programmable errors, latency, 429s, malformed JSON, tool calls) | `< 15s` | End of every session & CI |
| **Live Provider Smoke Tests** (`tests/live/`) | Real calls to OpenAI (`gpt-4o-mini`) and Google Gemini (`gemini-2.0-flash`) for non-streaming, streaming SSE, tool calling, and real embeddings | **Real API Keys** (marked `@pytest.mark.live`) | `~10s` | Session 2, Session 3, Session 5 (when keys configured) |
| **End-to-End & Agent Tests** (`tests/e2e/`) | Refund Resolution Agent solving `ORD-1001`, `ORD-1002`, `ORD-1003` through `POST /v1/chat/completions`, verifying tool execution + trace persistence + UI data visibility | Mocked for CI; Live key run before submission | `~15s` | Session 5 |
| **Load & Overhead Benchmark** (`scripts/load_test.py`) | 50 concurrent SSE streams against mocked-upstream fast responder (to isolate gateway overhead from provider network jitter) | **Deterministic local mock provider** | `~20s` | Session 5 (G2) |

---

## 2. Failure-Path & Chaos Testing Matrix

Tests must cover failure paths as rigorously as happy paths:
1. **Authentication Failures:** Missing header → `401`; malformed prefix → `401`; revoked key → `401`; suspended team → `403`/`429`.
2. **Rate Limit & Budget Exhaustion:**
   - Exceed team/key RPM → HTTP `429` with `code: "rate_limit_exceeded"` and `Retry-After` header.
   - Exceed monthly INR budget or token budget → HTTP `429` with `code: "budget_exceeded"`.
   - Concurrent near-budget requests → atomic Redis/DB checks prevent unbounded overrun.
3. **Chaos & Upstream Outages:**
   - `X-Tomato-Chaos: fail-provider=openai` with `model: "auto"` → fails OpenAI path, triggers fallback to Gemini, returns `200 OK` with `X-Tomato-Fallback: true`.
   - `X-Tomato-Chaos: fail-provider=gemini` → falls back to OpenAI.
   - Upstream `429`, `500`, `503`, and `asyncio.TimeoutError` → bounded retries + fallback.
   - 5 consecutive failures → Circuit Breaker transitions `CLOSED → OPEN`; subsequent request skips broken provider immediately without waiting for timeout; after cooldown (`30s`), transitions `OPEN → HALF-OPEN`; 1 success → `CLOSED`.
   - Both providers failing → clean `503` OpenAI-formatted error JSON, trace still emitted asynchronously.
4. **Guardrails Failure Modes:**
   - Input contains Indian mobile (`+91-9876543210` / `9876543210`), email, Aadhaar (`1234 5678 9012`), PAN (`ABCDE1234F`) → verify mocked provider adapter **received redacted placeholders** AND saved Postgres trace **contains zero raw PII**.
   - Input matches team's `blocked_topics` → rejected before provider call with clear policy error (`400`, `code: "blocked_topic"`).
   - Provider returns malformed JSON when `response_format.type == "json_schema"` → gateway executes **exactly 1 repair call**; if repaired JSON validates → `200 OK`; if second attempt still fails → `502` / `422` validation error (never infinite loop).
5. **Semantic Cache Safety:**
   - Team A caches query Q → Team B sends identical query Q → **MUST be Cache MISS** (team isolation).
   - Request includes `tools` or `temperature > 0.7` → **MUST bypass cache** (never serve stale tool answer).
   - Similarity `0.85 < 0.92` threshold → **MUST be Cache MISS**.

---

## 3. Automated Competition Evaluation Compatibility

Before finishing Session 5, run an automated verification script simulating the competition grading harness:
1. Verify `ENABLE_EVAL_TEST_HOOKS=true` enables `POST /api/eval/team` and `GET /api/eval/providers`, and `ENABLE_EVAL_TEST_HOOKS=false` returns `404`.
2. Call `GET /api/eval/providers` → assert `{"providers": ["openai", "gemini"]}`.
3. Call `POST /api/eval/team` with `{"rpm": 60, "budget_inr": 500, "blocked_topics": ["gambling"]}` → extract `api_key`.
4. Send `POST /v1/chat/completions` with `model: "auto"`, `stream: true`, and `X-Tomato-Chaos: fail-provider=openai` → assert SSE chunks arrive ending with `data: [DONE]` and request succeeds.
5. Send `POST /v1/chat/completions` with `tools` → assert valid OpenAI `tool_calls` structure.
6. Send a gambling prompt → assert policy block; send PII → assert trace shows `[PHONE_REDACTED]`.
