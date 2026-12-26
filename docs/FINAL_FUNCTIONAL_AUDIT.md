# Tomato AI — Phase 1: Comprehensive Final Functional Audit

**Audit Date:** 2026-12-26  
**Project Root:** `/home/deepak/Music/ai_job_india/tomato-ai`  
**Source-of-Truth Reference:** [Your problem statement · AI Engineer .md](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/Your%20problem%20statement%20%C2%B7%20AI%20Engineer%20.md), [PRD.md](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/product/PRD.md), [ACCEPTANCE-CRITERIA.md](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/quality/ACCEPTANCE-CRITERIA.md), [FEATURE-MATRIX.md](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/product/FEATURE-MATRIX.md)  
**Git State at Audit Start:** Branch `main` @ `acc83bd` (`nothing to commit, working tree clean`)  
**Scope & Rules Compliance:** Read-only code/DB audit with non-destructive tests (`REDIS_URL` isolated to DB `1` for pytest runs; zero source edits, zero DB resets, zero secrets exposed).

---

## 1. Executive Summary

The Tomato AI platform implements an OpenAI-compatible LLM gateway (`FastAPI`), control-plane admin APIs, a React/Nginx admin console, a Redis Streams asynchronous worker (`app.worker.main`), and a reference Refund Resolution Agent backed by PostgreSQL 16 (`pgvector`) and Redis 7.

Across the audited codebase and live Docker stack (`tomato-ai-backend`, `tomato-ai-worker`, `tomato-ai-frontend`, `tomato-ai-postgres`, `tomato-ai-redis`):

- **Automated Test Execution Results:**
  - `tests/unit/`: **26/26 PASSED** (0.34s).
  - `tests/integration/` + `tests/e2e/` (isolated on Redis DB `1`): **27/29 PASSED, 2 FAILED**:
    1. `test_seed_is_idempotent` failed (`assert 38 == 7`) because 31 orphaned non-demo test teams remain in `tomato_ai.teams`.
    2. `test_refund_agent_live_gemini_ord_1001_and_ord_1003` failed (`assert 'openrouter' == 'gemini'`) because `FASTEST` routing selected `openrouter` over `gemini` based on Redis EWMA latency after unconfigured `openai` failed `503`.
  - `tests/live/`: **4/6 PASSED, 2 SKIPPED** (`OPENAI_API_KEY` is not configured in `.env`, so live OpenAI tests were skipped).

- **Critical & High Findings Summary:**
  1. **[CRITICAL] Paid OpenRouter Models Priced at ₹0.00:** [pricing.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/core/pricing.py#L87-L119) maps every `openrouter/*` model prefix to `openrouter/free` (`₹0.0000`) and returns `₹0.000000` for any uncatalogued `<org>/<model>` ID.
  2. **[HIGH] OpenRouter Streaming (`openrouter/free`) Emits Empty `content` on Reasoning Models:** Live SSE probing showed `openrouter/free` routes to reasoning models (`liquid/lfm-3-1.7b:free`, `nvidia/nemotron-3.5-lightning:free`) that stream tokens in `delta.reasoning` with `delta.content: ""`. Under `max_tokens <= 128`, the gateway delivers 50–130 empty chunks + `data: [DONE]` with `0` characters of assistant text.
  3. **[HIGH] Gateway Overhead P95 Violates `< 50 ms` Target in Real Traffic (`94 ms` Observed):** While the mocked `load_test.py` (`SEMANTIC_CACHE_ENABLED=False`, warmed auth) reports `41.0 ms` p95, the 127 live traces in PostgreSQL show `p95_gateway_overhead_ms = 94 ms` (`93.8 ms` exact, `max = 178 ms`) due to cold Postgres auth/budget/settings lookups and synchronous `pgvector` cache lookup/store on the hot path.
  4. **[HIGH] Unconfigured Provider (`openai`) Remains Active in Auto-Routing & Trips Circuit Breaker:** With `OPENAI_API_KEY` unset, `BEST_QUALITY` and `FASTEST` still select `openai` first, hit `503 OPENAI_API_KEY is not configured`, increment `cb:openai` failure counters, and log unnecessary fallbacks (`14` of `46` fallback traces).
  5. **[HIGH] Async Trace Worker & Test Cleanup Conflicts:** `traces.team_id` lacks `ON DELETE CASCADE`, causing test teardown (`session.delete(team)`) to fail with `ForeignKeyViolation` whenever `tomato-ai-worker` persists traces first—leaving `31` orphaned test teams in Postgres. Meanwhile `test_trace_worker_metrics.py` destroys the shared `trace_workers` consumer group when run against the live Redis DB `0`.

---

## 2. Requirement-by-Requirement Status

| ID | Requirement / Sub-Item | Status | Summary Verdict |
|---|---|---|---|
| **M1** | **Gateway** | **PARTIAL** | |
| M1.1 | OpenAI-compatible non-streaming API | **PASS** | `POST /v1/chat/completions` returns OpenAI schema across mocked & live Gemini/OpenRouter. |
| M1.2 | Streaming response content & termination | **PARTIAL** | Gemini & mocked OpenAI pass; OpenRouter `openrouter/free` delivers empty `content` on reasoning models at low `max_tokens` despite emitting `data: [DONE]`. |
| M1.3 | Tool-call generation | **PASS** | Verified on mocked OpenAI/Gemini/OpenRouter and live Gemini & OpenRouter (`liquid/lfm-3-1.7b:free`). |
| M1.4 | Actual tool execution & complete tool-response cycle | **PASS** | Verified end-to-end via Refund Agent (mocked) and live multi-turn `tool_calls` -> `role: "tool"` -> final answer probes on Gemini & OpenRouter. |
| M1.5 | Gemini and OpenRouter live requests | **PASS** | Both live Gemini and live OpenRouter succeeded. (Live OpenAI is **NOT TESTED** — `OPENAI_API_KEY` unset.) |
| M1.6 | Team API-key authentication | **PASS** | SHA-256 hashing, Redis read-through cache, 401 (missing/malformed/unknown/revoked/expired) & 403 (suspended team) all pass. |
| **M2** | **Routing and Reliability** | **PARTIAL** | |
| M2.1 | `CHEAPEST`, `FASTEST`, `BEST_QUALITY` | **PARTIAL** | Policy ordering passes unit tests, but in live config `CHEAPEST` targets retired `gemini-2.0-flash` (extra 404 hop), `BEST_QUALITY`/`FASTEST` route to unconfigured `openai` (`503`), and `FASTEST` can prefer `openrouter` over `gemini` via EWMA latency. |
| M2.2 | Provider fallback | **PASS** | Non-streaming, pre-first-byte streaming (`429`), and chaos fallbacks verified across all 3 providers. |
| M2.3 | Retry behavior | **PASS** | Single bounded jittered retry on retryable `429`/`5xx`/timeouts verified (`test_upstream_retry_circuit_breaker_open_and_all_fail_503`). |
| M2.4 | Circuit breaker open, half-open, and close | **PARTIAL** | Full `CLOSED -> OPEN -> HALF-OPEN -> CLOSED` lifecycle verified in unit tests (`FakeRedis`); `CLOSED -> OPEN` verified against real Redis; automatic `OPEN -> HALF-OPEN` cooldown transition not tested against real Redis. |
| M2.5 | Safe chaos testing (`X-Tomato-Chaos`) | **PASS** | `fail-provider=openai/gemini/openrouter` all succeed via fallback without mutating global Redis CB state. |
| **M3** | **Usage and Budgets** | **PARTIAL** | |
| M3.1 | Team budgets (INR & token) | **PASS** | Enforced via Redis/Postgres counters returning `429 budget_exceeded`. |
| M3.2 | Token accounting | **PASS** | Non-streaming matches provider `usage`; streaming captures final chunk `usage` (falls back to `chars//4` estimate if omitted). |
| M3.3 | INR pricing | **FAIL** | Paid OpenRouter models (`openrouter/<paid>` or `<org>/<model>`) are incorrectly priced at `₹0.000000`. |
| M3.4 | Rate limiting (per-key RPM) | **PASS** | Atomic Redis Lua `INCR`/`EXPIRE` returns `429 rate_limit_exceeded` + `Retry-After`. |
| M3.5 | Budget enforcement | **PASS** | Pre-request check blocks at `current_spend_inr >= monthly_budget_inr` or `tokens_used >= token_budget` (post-call reconciliation allows minor single-request overshoot when concurrent). |
| **M4** | **Semantic Cache** | **PASS** | |
| M4.1 | Cache hit and miss | **PASS** | Verified with both `local` 384-dim embedder and live Gemini `gemini-embedding-001`. |
| M4.2 | Correct cache invalidation | **PASS** | TTL expiry, `DELETE /api/admin/cache`, and `DELETE /api/admin/cache/{entry_id}` verified. |
| M4.3 | Team isolation | **PASS** | Strict `WHERE team_id == :team_id` in `pgvector` query; Team B always misses Team A entries. |
| M4.4 | Protection against incorrect cross-team / unsafe responses | **PASS** | `prompt_context_hash` (system + prior turns + model + policy), `0.92` threshold, pre-lookup PII redaction, and bypasses for `tools`, `tool_calls`, `temperature > 0.7`, `response_format`, `X-Tomato-Cache: bypass`, `X-Tomato-Chaos`. (Minor caveat: upstream response PII is not scrubbed before `semantic_cache.store`.) |
| **M5** | **Guardrails** | **PASS** | |
| M5.1 | PII redaction (phone, email, Aadhaar, PAN) | **PASS** | Redacts before upstream provider call and in trace summaries/DB (`ORD-XXXX` spared). |
| M5.2 | Blocked-topic handling | **PASS** | Per-team `blocked_topics` + keyword expansions return `400 blocked_topic` before cache/provider. |
| M5.3 | JSON schema validation | **PASS** | `jsonschema` validation against `response_format` (`json_object` / `json_schema`) verified in non-streaming path. |
| M5.4 | Invalid structured response repair | **PASS** | Strictly 1 automatic repair retry verified (`200` on repair, `502 json_schema_validation_failed` on 2nd failure). |
| **M6** | **Prompt Management** | **PASS** | |
| M6.1 | Prompt version creation | **PASS** | Immutable `v1`, `v2`, ... with `{{variable}}` extraction & rendering verified. |
| M6.2 | Version comparison | **PASS** | Unified `system_diff`/`user_diff` + model/temp diff via `/api/admin/prompts/{name}/diff`. |
| M6.3 | Evaluation execution | **PASS** | 2-prompt x 2-model runner verified both via async worker (`process_eval_batch`) and `execute_sync=True` (and live Gemini 2x1). |
| M6.4 | Evaluation result persistence | **PASS** | Persists `eval_runs.summary_matrix` and per-case `eval_results` rows in Postgres (currently `0` rows in live DB as test runs self-cleaned; `10` stale entries remain in `tomato:eval_jobs` stream). |
| M6.5 | Zero-deploy live promotion | **PASS** | `POST /api/admin/prompts/{name}/promote` updates `production_version`, writes `AuditLog`, and deletes `prompt:prod:{name}` in Redis. |
| **M7** | **Observability** | **PARTIAL** | |
| M7.1 | Asynchronous trace processing | **PARTIAL** | Gateway emits non-blocking `XADD tomato:traces` and `tomato-ai-worker` consumes via `XREADGROUP`, but worker/test cleanup conflicts leave orphaned teams and tests interfere with shared `trace_workers` consumer group. |
| M7.2 | Trace persistence | **PASS** | 127 traces persisted in `traces` with PII-scrubbed summaries and 10-stage `timeline_json`. |
| M7.3 | Request analytics | **PASS** | SQL `percentile_cont(0.5/0.95)`, error rate, cache hit rate, spend by team, and timeseries verified. |
| M7.4 | Token and cost accuracy | **PARTIAL** | Token counts match upstream `usage`; INR cost is accurate for catalogued OpenAI/Gemini models and `openrouter/free`, but **inaccurate (`₹0`) for paid OpenRouter models**. |
| **M8** | **Refund Reference Agent** | **PARTIAL** | |
| M8.1 | Complete agent workflow | **PARTIAL** | Mocked E2E passes cleanly; live Gemini E2E test **FAILED** (`assert 'openrouter' == 'gemini'`) because `FASTEST` routed to `openrouter` instead of `gemini`. |
| M8.2 | Tool selection | **PASS** | Loads `refund_resolution` production prompt (`v3`) and supplies `get_order_details`, `check_refund_status`, `initiate_refund_request` exclusively via `POST /v1/chat/completions`. |
| M8.3 | Actual tool execution | **PASS** | Executes against Postgres `mock_orders` (`ORD-1001`, `ORD-1002`, `ORD-1003`). |
| M8.4 | Tool results returned to the model | **PASS** | Appends `role: "tool"` with `tool_call_id` and completes multi-turn loop (max 4 rounds). |
| M8.5 | Final response correctness | **PASS** | Verified in mocked E2E (`ORD-1001` Processing, `ORD-1002` Simulated Refund) and live Gemini/OpenRouter probes (`ORD-1003` Ineligible). |
| **G1** | **Admin UI** | **PARTIAL** | Live on `:3000` (incognito accessible), wired to `/api/admin/*` and `/v1/*`; however `DashboardScreen`, `PlaygroundScreen`, and `SettingsScreen` omit OpenRouter in spend charts, model/chaos dropdowns, and key status cards. |
| **G2** | **Load Test (`p95 < 50 ms`)** | **FAIL** | Mocked `load_test.py` (`SEMANTIC_CACHE_ENABLED=False`) reports `41.0 ms`; live Postgres traces show **`p95_gateway_overhead_ms = 94 ms`**. |
| **G3 / Bonus** | **Shadow Traffic, MCP, A/B, Hindi PII** | **NOT IMPLEMENTED (UI Preview Only)** | `BonusLabsScreen` uses hardcoded static preview objects (`BlueprintScreens.jsx`); no backend MCP server, shadow mirroring, A/B experiment engine, or Hindi PII regexes exist. |
| **Hooks** | **Competition Eval Hooks (`/api/eval/*`)** | **PASS** | `POST /api/eval/team` and `GET /api/eval/providers` (`["openai", "gemini", "openrouter"]`) verified; gated by `ENABLE_EVAL_TEST_HOOKS`. |

---

## 3. Evidence by Requirement & Additional Investigations

### M1 — Gateway & Additional Investigation #1 (OpenRouter Streaming) & #2 (Tool-Calling Cycle)
- **Code Inspected:** [gateway.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/api/gateway.py), [schemas.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/schemas.py), [openai_adapter.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/providers/openai_adapter.py), [gemini_adapter.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/providers/gemini_adapter.py), [registry.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/providers/registry.py).
- **Investigation #1 — OpenRouter Streaming Content Verification:**
  - Live probe calling `OpenAIAdapter.chat_completion_stream` against `https://openrouter.ai/api/v1/chat/completions` with `model="openrouter/free"`, `max_tokens=128` returned **130 chunks**, `models=['liquid/lfm-3-1.7b:free']`, `finish_reasons=['length', 'length']`, `usage={'prompt_tokens': 22, 'completion_tokens': 128, 'total_tokens': 150}`, and **`streamed_text_len=0, streamed_text=''`**.
  - Raw SSE inspection against OpenRouter (`nvidia/nemotron-3.5-lightning:free`, 51 SSE lines) confirmed why: OpenRouter reasoning models emit thinking tokens in `choices[0].delta.reasoning` / `delta.reasoning_details` while keeping `choices[0].delta.content: ""`. [parse_stream_chunk](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/providers/openai_adapter.py#L298-L340) only extracts `delta.get("content")` and discards `reasoning`. With small `max_tokens` (e.g. `32`–`128`, as used in [verify_eval_hooks.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/scripts/verify_eval_hooks.py#L64)), the model hits `finish_reason="length"` before producing any `content`, so the gateway streams empty strings and terminates with `data: [DONE]`.
  - Follow-up probe with `max_tokens=1024` produced `chunks=51`, `finish=['stop', 'stop']`, `usage={'prompt_tokens': 18, 'completion_tokens': 51, 'total_tokens': 69}`, and `text='pong'` once reasoning finished.
- **Investigation #2 — Complete Tool-Calling Cycle:**
  - Mocked gateway + agent cycle verified in `test_tool_calling_non_streaming_and_streaming` and `test_refund_agent_mocked_ord_1001_and_ord_1002`.
  - Live multi-turn tool-calling probes verified both **OpenRouter** (`openrouter/free`: Round 1 `liquid/lfm-3-1.7b:free` -> `tool_calls: get_order_details(ORD-1001)` -> Round 2 with `role="tool"` -> `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` returned `"The order details for **ORD-1001** are as follows: - **Refund Status**: Processing - **Expected Payout ETA**: 3-5 business days"`) and **Gemini** (`gemini-3.5-flash-lite`: Round 1 -> `check_refund_status(ORD-1003)` -> Round 2 with `functionResponse` -> `"The refund status for order **ORD-1003** is **Ineligible**..."`).
- **Live OpenAI:** `OPENAI_API_KEY` is unconfigured in `.env`; live OpenAI tests were skipped (`NOT TESTED`).

### M2 — Routing, Fallback, Retries & Circuit Breaker
- **Code Inspected:** [router.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/router.py), [circuit_breaker.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/circuit_breaker.py), [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/service.py#L465-L960).
- **Evidence:**
  - `test_router_cb.py` and `test_chaos_fallback.py` verify policy ordering, retry backoff on `429`, `CLOSED -> OPEN` after 5 failures, `OPEN` short-circuiting, `HALF-OPEN` single-probe `SET NX` lock, and `X-Tomato-Chaos` isolation.
  - **Confirmed Routing/Resilience Gaps:**
    1. `_PROVIDER_STANDARD_MODEL["gemini"]` is hardcoded to `"gemini-2.0-flash"` ([router.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/router.py#L24)) and `_PROVIDER_FLAGSHIP_MODEL["gemini"]` to `"gemini-1.5-pro"` ([router.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/router.py#L30)), both retired by Google's API. Every `model: "auto"` call to Gemini hits an upstream `404` first before [GeminiAdapter](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/providers/gemini_adapter.py#L37-L42) transparently retries with `gemini-3.5-flash-lite` or `gemini-3-flash-preview`.
    2. Unconfigured providers (`OPENAI_API_KEY` missing) are still included in `resolve_route_candidates`. On `BEST_QUALITY` or `FASTEST` (when `gw:latency:openai` is unset `780ms` baseline or stale `6.45ms` in Redis DB `0`), requests hit `OpenAIAdapter` -> `503` -> [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/service.py#L934-L942) calls `self._cb.record_failure("openai")` -> falls back. Live Postgres `traces` confirm `14` fallbacks with `upstream_error:openai:503` and `2` with `circuit_open:openai`.
    3. `OPEN -> HALF-OPEN` automatic cooldown recovery was tested with `FakeRedis` (`test_router_cb.py`), not against live Redis.

### M3 — Usage, Budgets & Additional Investigation #4 (Free vs. Paid OpenRouter Pricing)
- **Code Inspected:** [rate_limit.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/rate_limit.py), [pricing.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/core/pricing.py).
- **Evidence:**
  - `test_rate_limit_budgets.py` verifies RPM `429 rate_limit_exceeded` + `Retry-After`, INR cap `429 budget_exceeded`, token cap `429 budget_exceeded`, and exact token reconciliation (`3000` tokens = `₹0.051`).
  - **Investigation #4 — OpenRouter Pricing Defect Confirmed:**
    In [get_model_pricing](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/core/pricing.py#L87-L100):
    ```python
    if normalized.startswith("openrouter/") or normalized.endswith(":free"):
        return MODEL_PRICING_CATALOG["openrouter/free"]
    ```
    Any paid OpenRouter model prefixed with `openrouter/` (e.g., `openrouter/anthropic/claude-3.5-sonnet`, `openrouter/openai/gpt-4o`) matches `startswith("openrouter/")` and is assigned `Decimal("0.0000")`. Furthermore, any paid model routed via `"/" in lowered` without the `openrouter/` prefix (e.g., `anthropic/claude-3.5-sonnet`) returns `None` from `get_model_pricing`, causing `calculate_cost_inr` to return `Decimal("0.000000")`. Only `openrouter/free` and `:free`-suffixed models should be zero-cost.

### M4 — Semantic Cache
- **Code Inspected:** [cache.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/cache.py).
- **Evidence:**
  - `test_semantic_cache.py` and `test_live_providers.py::test_live_gemini_session4_ai_operations` verify `pgvector` HNSW cosine lookup (`>= 0.92`), strict `team_id` isolation, `prompt_context_hash`, TTL expiry, and bypasses for `tools`, `temperature > 0.7`, `X-Tomato-Cache: bypass`, `response_format`, and `X-Tomato-Chaos`.
  - Live DB inspection shows `28` active entries in `semantic_cache` and Redis DB `0` counters `cache:metrics:hits = 4`, `cache:metrics:misses = 40`.

### M5 — Guardrails
- **Code Inspected:** [guardrails.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/guardrails.py).
- **Evidence:**
  - `test_guardrails.py`, `test_guardrails_gateway.py`, and `test_live_providers.py` verify redaction of `+91`/10-digit Indian phone numbers, emails, Aadhaar, and PAN while sparing `ORD-XXXX`, `400 blocked_topic`, and `json_schema` validation with strictly `1` repair retry (`200` on repair, `502` on persistent failure).
  - Note: JSON schema validation/repair is implemented for non-streaming non-tool requests only; `stream: true` requests with `response_format` are not schema-validated/repaired.

### M6 — Prompt Management & Evaluations
- **Code Inspected:** [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/prompts/service.py), [eval_runner.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/prompts/eval_runner.py).
- **Evidence:**
  - `test_prompts_evals.py`, `test_admin_api.py`, and `test_live_providers.py` verify prompt versioning, `{{var}}` rendering, unified diff, 2x2 eval execution (`process_eval_batch` & `execute_sync=True`), `eval_results` persistence, and zero-deploy promotion with Redis invalidation (`prompt:prod:{name}`).
  - Live DB has `5` seeded prompts (`refund_resolution` at `v3` Production) and `1` seeded dataset (`refund_golden_set_v2`, 3 cases).

### M7 — Observability & Additional Investigation #5 (Trace Worker / DB Cleanup Conflicts)
- **Code Inspected:** [worker/main.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/worker/main.py), [stream_publisher.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/observability/stream_publisher.py), [metrics.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/observability/metrics.py), [0001_initial_schema.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/alembic/versions/0001_initial_schema.py).
- **Investigation #5 — Root Causes of Trace-Worker / DB Cleanup Conflicts:**
  1. **Missing `ON DELETE CASCADE` on `traces.team_id` and `traces.api_key_id`:** In [models.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/db/models.py#L121-L124) and [0001_initial_schema.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/alembic/versions/0001_initial_schema.py#L223-L226), `api_keys` and `semantic_cache` cascade on `teams.id` delete, whereas `traces` does **not**.
  2. **Tests Delete `Team` Without Deleting `Trace` Rows:** 7 test files (`test_gateway_auth.py`, `test_chaos_fallback.py`, `test_guardrails_gateway.py`, `test_semantic_cache.py`, `test_streaming_tools.py`, `test_rate_limit_budgets.py`, `test_live_providers.py`) run `await session.delete(team)` in `finally:` without deleting `Trace` rows first. When the running `tomato-ai-worker` container asynchronously inserts traces into Postgres before test teardown, `session.delete(team)` fails with `ForeignKeyViolation`, leaving **31 orphaned test teams** (`Eval Team *`, `Chaos Team *`, `Test Team *`, `Guardrail Team *`, `Cache Team *`, `S3 Stream Team *`) and their traces in `tomato_ai`.
  3. **Shared Redis Stream & Consumer Group Race:** When pytest uses the same Redis DB (`6380/0`) as the live `tomato-ai-worker` container, `test_trace_worker_metrics.py` drains `tomato:traces` and calls `xgroup_destroy("tomato:traces", "trace_workers")` in `finally:` ([test_trace_worker_metrics.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/tests/integration/test_trace_worker_metrics.py#L308)), racing with the running worker container.
  4. **Hardcoded Team Count Assertion:** [test_health.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/tests/integration/test_health.py#L107) asserts `assert teams_count == 7`, which fails against any DB containing non-seed teams (`38 != 7`).

### M8 — Refund Reference Agent
- **Code Inspected:** [refund_agent.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/agent/refund_agent.py), [tools.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/agent/tools.py), [mock_orders.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/agent/mock_orders.py), [agent.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/api/agent.py).
- **Evidence:**
  - `test_refund_agent_mocked_ord_1001_and_ord_1002` passes end-to-end (calling `POST /v1/chat/completions`, executing `get_order_details` and `initiate_refund_request` against `mock_orders`, emitting 10-stage traces).
  - Live `test_refund_agent_live_gemini_ord_1001_and_ord_1003` **failed** (`AssertionError: assert 'openrouter' == 'gemini'`) because `tm_cs_01` uses `FASTEST`, `openai` failed `503` (unconfigured key), and `gw:latency:openrouter` (`2372.37 ms`) beat `gw:latency:gemini` (`2392.52 ms`), routing the agent to `openrouter` instead of `gemini`.

### Additional Investigation #6 — Test Coverage & Requirements Without Evidence
- **Unit (`26` tests), Integration (`27` tests), E2E (`2` tests), Live (`6` tests) = `61` total tests.**
- **Requirements / Scenarios Lacking Passing Automated or Live Evidence:**
  1. Live OpenAI provider calls (`OPENAI_API_KEY` not configured — 2 live tests skipped).
  2. Real-Redis automatic Circuit Breaker `OPEN -> HALF-OPEN -> CLOSED` cooldown recovery (tested only with `FakeRedis` in unit tests).
  3. Paid OpenRouter model pricing (completely untested in `test_pricing_adapters.py`; only `openrouter/free` was tested).
  4. `load_test.py` against live Docker stack with `SEMANTIC_CACHE_ENABLED=True` (the `41.0 ms` README benchmark disables semantic cache and uses `FastMockStreamProvider` in-process).
  5. Frontend React components (no automated frontend unit/E2E browser tests exist).
  6. G3 (Shadow Traffic) & Bonus features (MCP server, A/B routing, Hindi PII): only static UI preview cards in `BonusLabsScreen`; no backend implementation or tests exist.

---

## 4. Test Commands Executed & Actual Results

| Command | Environment | Result | Details |
|---|---|---|---|
| `docker ps -a` & `curl http://localhost:8088/health` | Docker Compose stack | **PASS** | All 5 containers (`backend`, `worker`, `frontend`, `postgres`, `redis`) Up; `/health` returned `200 {"status":"ok","postgres":"connected","redis":"connected","version":"0.1.0"}`; `:3000` returned `200 OK`. |
| `.venv/bin/pytest tests/unit -v` | Pure Python + `respx` + `FakeRedis` | **26 passed** (0.34s) | All config, security, guardrails, pricing, adapter, router, and CB unit tests passed. |
| `REDIS_URL=redis://localhost:6380/1 .venv/bin/pytest tests/integration tests/e2e -v` | Postgres `:5434/tomato_ai` + isolated Redis DB `1` | **27 passed, 2 failed** (10.90s) | Failures: `test_seed_is_idempotent` (`assert 38 == 7`) and `test_refund_agent_live_gemini_ord_1001_and_ord_1003` (`assert 'openrouter' == 'gemini'`). |
| `REDIS_URL=redis://localhost:6380/1 .venv/bin/pytest tests/live -v -s` | Live Gemini + OpenRouter + Postgres + Redis DB `1` | **4 passed, 2 skipped** (58.90s) | `test_live_gemini_non_stream_stream_and_tools`, `test_live_gateway_gemini_streaming_tools_and_chaos`, `test_live_gemini_session4_ai_operations`, `test_live_openrouter_free` PASSED; 2 OpenAI tests SKIPPED. |
| `REDIS_URL=redis://localhost:6380/1 .venv/bin/pytest tests/e2e/test_refund_agent.py -k live -v -s --log-cli-level=INFO` | Live Refund Agent probe | **1 failed** (6.76s) | Logs confirmed `POST https://openrouter.ai/api/v1/chat/completions "HTTP/1.1 200 OK"` without calling Gemini due to `FASTEST` EWMA (`2372.37 ms` vs `2392.52 ms` after unconfigured `openai`). |
| Read-only Python probes (`task-132` & raw OpenRouter SSE) | Direct in-memory adapters (no DB/Redis writes) | **Completed** | Confirmed OpenRouter `max_tokens=128` stream returned `130` chunks with `streamed_text=''` (`delta.reasoning` only), `max_tokens=1024` returned `'pong'`, and live multi-turn tool calls succeeded on both OpenRouter and Gemini. |
| Read-only SQL + Redis + Admin API queries | Live Postgres (`:5434`) & Redis DB `0` + `:8088` | **Completed** | `38` teams (`7` demo, `31` orphaned test), `127` traces (`p95_gateway_overhead_ms = 94 ms`), `28` semantic cache rows, `gw:latency:openai = 6.45 ms`. |

---

## 5. Confirmed Defects (Ranked by Severity)

| ID | Severity | Component / File | Defect Description & Evidence |
|---|---|---|---|
| **DEF-1** | **CRITICAL** | [pricing.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/core/pricing.py#L87-L119) | **Paid OpenRouter models priced at ₹0.00:** `normalized.startswith("openrouter/")` maps every `openrouter/*` model (including paid models) to `openrouter/free` (`₹0.0000`), and uncatalogued `<org>/<model>` IDs return `None` -> `Decimal("0.000000")`. Breaks M3 budget enforcement and M7 spend accuracy for paid OpenRouter usage. |
| **DEF-2** | **HIGH** | [openai_adapter.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/providers/openai_adapter.py#L298-L340) & [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/service.py#L1285-L1430) | **OpenRouter streaming returns empty `content` on reasoning models:** `openrouter/free` selects reasoning models (`liquid/lfm-3-1.7b:free`, `nvidia/nemotron-3.5-lightning:free`) emitting `delta.reasoning` and `delta.content: ""`. Under `max_tokens <= 128`, the gateway streams 50–130 empty chunks + `data: [DONE]` with 0 output characters. |
| **DEF-3** | **HIGH** | [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/service.py#L247-L450) & [cache.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/cache.py#L367-L420) | **Gateway overhead P95 is `94 ms` vs `< 50 ms` G2 target:** Observed across 127 live DB traces (`p95 = 93.8 ms`, `max = 178 ms`) due to cold Postgres reads (`auth`, `budget_check`, `platform_settings`), synchronous `pgvector` cosine `lookup()` (`24–90 ms`), and synchronous `semantic_cache.store()` included in non-streaming `gateway_overhead_ms`. |
| **DEF-4** | **HIGH** | [router.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/router.py#L118-L245) & [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/service.py#L635-L942) | **Unconfigured providers stay in `auto` routing and trip CB:** When `OPENAI_API_KEY` is missing, `BEST_QUALITY` and `FASTEST` still attempt `openai` first, hit `503`, record CB failures (`record_failure("openai")`), and mark `14` traces as `fallback_used=True` (`upstream_error:openai:503`). |
| **DEF-5** | **HIGH** | [models.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/db/models.py#L121-L124), [0001_initial_schema.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/alembic/versions/0001_initial_schema.py#L223-L226), & tests | **Async trace-worker / DB cleanup conflict:** `traces.team_id` lacks `ON DELETE CASCADE`, and 7 test files delete `Team` without deleting `Trace` rows, leaving `31` orphaned test teams in Postgres. `test_trace_worker_metrics.py` also destroys the shared `trace_workers` Redis consumer group, and `test_health.py` hardcodes `teams_count == 7`. |
| **DEF-6** | **MEDIUM** | [router.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/router.py#L23-L32) | **Retired Gemini model defaults:** `CHEAPEST`/`FASTEST` default to `gemini-2.0-flash` and `BEST_QUALITY` to `gemini-1.5-pro`, both retired by Google API, causing an extra 404 round-trip on every cold Gemini `auto` call before `GeminiAdapter` falls back to `gemini-3.5-flash-lite` / `gemini-3-flash-preview`. |
| **DEF-7** | **MEDIUM** | [test_refund_agent.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/tests/e2e/test_refund_agent.py#L204-L258) | **`test_refund_agent_live_gemini_ord_1001_and_ord_1003` fails when OpenRouter EWMA < Gemini EWMA:** `FASTEST` routing switches from `gemini` to `openrouter` based on Redis latency (`2372ms < 2392ms`), failing the strict `assert data["provider"] == "gemini"` expectation. |
| **DEF-8** | **MEDIUM** | [AdminScreens.jsx](file:///home/deepak/Music/ai_job_india/tomato-ai/frontend/src/screens/AdminScreens.jsx#L172-L195) & [OperationsScreens.jsx](file:///home/deepak/Music/ai_job_india/tomato-ai/frontend/src/screens/OperationsScreens.jsx#L276-L337) | **Frontend UI omits OpenRouter in key screens:** Dashboard spend chart omits `openrouter_cost_inr`; Playground lacks `openrouter/free` in model dropdown and `fail-provider=openrouter` in chaos dropdown; Settings hides `OPENROUTER_API_KEY` status. |
| **DEF-9** | **LOW** | [service.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/gateway/service.py#L858-L877) | **Upstream response PII not redacted before `semantic_cache.store`:** Input messages are redacted before provider & cache, and trace summaries are redacted before Redis `XADD`, but raw provider response text is stored as-is in `semantic_cache.response_json`. |
| **DEF-10** | **LOW** | [admin.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/api/admin.py#L315-L360) | **Health screen reports `XLEN` as "Queued":** `admin_system_health` displays `XLEN(tomato:eval_jobs) = 10` as `Queued: 10` even when `0` runs are queued/running (all 10 were already `XACK`ed). |

---

## 6. Performance Findings (Additional Investigation #3)

- **Benchmark vs. Observed Reality:**
  - `README.md` reports **G2 PASS (`41.0 ms` p95)** using [load_test.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/scripts/load_test.py#L140-L147), which overrides `SEMANTIC_CACHE_ENABLED=False`, pre-warms Redis auth cache, and uses `FastMockStreamProvider` in-process.
  - Real traffic recorded in `tomato_ai.traces` (**127 rows**) shows:
    - `gateway_overhead_ms` **p50 = `13 ms`**, **p95 = `93.8 ms` (`94 ms` in API)**, **max = `178 ms`**.
    - End-to-end `latency_ms` **p50 = `41 ms`**, **p95 = `3424 ms`**.
- **Breakdown from `timeline_json` of High-Overhead Traces:**
  - `tr_ea80dd58efac4372` (`178 ms` overhead): `auth (cache_hit=false): 38 ms` + `budget_check: 28 ms` + `semantic_cache (miss): 90 ms` + retries.
  - `tr_5a03a66c585d4753` (`151 ms` overhead): `auth: 12 ms` + `guardrails (cold settings DB read): 27 ms` + `semantic_cache: 70 ms`.
  - `tr_2a8485c7533f425d` (`130 ms` overhead): `auth: 92 ms` + `budget_check: 3 ms` + `semantic_cache: 24 ms`.
  - `tr_4cdbe5e247f142ca` (`101 ms` overhead): `auth: 16 ms` + `budget_check: 6 ms` + `semantic_cache: 51 ms`.
- **Root Causes:**
  1. **Hot-path Postgres queries on every cache-enabled request:** Even with `local` embedder (`< 1 ms`), `SemanticCacheService.lookup` runs a synchronous SQLAlchemy/Postgres `pgvector` HNSW query (`24–90 ms` observed) on every miss, and `store()` runs a synchronous `INSERT` + `COMMIT` inside non-streaming `gateway_overhead_ms` timing (`total_ms - upstream_ms`).
  2. **Cold cache misses on Auth, Budget, and Platform Settings:** First-minute requests incur up to 3 sequential Postgres queries (`auth`, `budget`, `platform_settings`) totaling `38–120 ms`.
  3. **Asymmetric Overhead Accounting:** Non-streaming calculates `total_ms - upstream_ms` (capturing `store()`, `record_usage_and_spend()`, and `XADD`), whereas streaming calculates `(now - req_start) - first_chunk_ms`.

---

## 7. Security & Data-Integrity Concerns

1. **Secrets & Key Handling (PASS):** No API keys or `.env` secrets are committed to Git; `api_keys` stores SHA-256 hashes only (`tomato_live_...` masked to prefix + last 4 chars); admin settings mask provider keys.
2. **PII Leakage Defense (PARTIAL PASS):** Request PII (phone, email, Aadhaar, PAN) is redacted before upstream calls, before `semantic_cache` embeddings/keys, and before Redis/Postgres `traces` persistence. However, if an LLM outputs raw PII in its completion, it is cached unredacted inside `semantic_cache.response_json` (DEF-9).
3. **Budget & Spend Integrity (FAIL for Paid OpenRouter):** Paid OpenRouter models record `₹0.000000` spend, allowing unlimited free spend against INR budgets (`M3` bypass risk if a team calls `openrouter/anthropic/...` or `anthropic/...`).
4. **Orphaned Test Data & Redis Contamination:** `31` leftover test teams (`Eval Team *`, `Chaos Team *`, etc.) and `gw:latency:openai = 6.45 ms` (mocked artifact) pollute live dashboard metrics and `FASTEST` routing decisions.

---

## 8. Minimum Recommended Fixes (Not Implemented)

1. **Fix OpenRouter Pricing (`DEF-1`):** Restrict zero-cost mapping in `get_model_pricing()` strictly to `normalized == "openrouter/free"` or `normalized.endswith(":free")`; add explicit INR pricing entries (or dynamic OpenRouter cost/catalog fallback + non-zero conservative fallback / warning) for paid OpenRouter models.
2. **Fix OpenRouter Reasoning Stream Handling (`DEF-2`):** In `OpenAIAdapter.parse_stream_chunk()` (or Gateway stream normalizer), handle `delta.reasoning` / `delta.reasoning_content` (either suppress/buffer or expose opt-in, and ensure `openrouter/free` does not starve `content` on low `max_tokens` when `reasoning.effort` can be disabled/minimized or documented).
3. **Exclude Unconfigured Providers & Retired Model IDs (`DEF-4`, `DEF-6`):** Skip providers whose `_api_key` is empty in `resolve_route_candidates()` (or avoid tripping CB on `503 *_API_KEY is not configured`), and update `_PROVIDER_STANDARD_MODEL["gemini"]` to `gemini-3.5-flash-lite` and `_PROVIDER_FLAGSHIP_MODEL["gemini"]` to `gemini-3-flash-preview`.
4. **Bring Live Gateway Overhead P95 `< 50 ms` (`DEF-3`):** Move `semantic_cache.store()` off the synchronous response critical path (e.g. `asyncio.create_task` / async worker), add an L1 Redis exact-hash cache in front of `pgvector`, and share/parallelize initial Redis reads (`auth`, `budget`, `platform_settings`).
5. **Fix Worker/Test Cleanup Isolation (`DEF-5`, `DEF-7`):** Add `ondelete="CASCADE"` on `traces.team_id` (new Alembic migration) or delete `Trace` rows in all test `_cleanup` helpers; have tests use an isolated Redis stream/DB rather than destroying `trace_workers` on DB `0`; filter `test_seed_is_idempotent` by `is_demo_seed.is_(True)`; and reset `gw:latency:*` in `test_refund_agent_live_gemini_ord_1001_and_ord_1003`.
6. **Align Frontend & Health Metrics (`DEF-8`, `DEF-10`):** Add OpenRouter series/options to `DashboardScreen`, `PlaygroundScreen`, and `SettingsScreen`; use `XPENDING` instead of `XLEN` for queued counts in `admin_system_health`.

---

## 9. Remaining Release Blockers

| Blocker | Reason |
|---|---|
| **1. Paid OpenRouter Pricing = ₹0 (`DEF-1`)** | Financial/budget enforcement defect: teams calling paid OpenRouter models incur ₹0.00 against INR budgets and traces. |
| **2. Empty Streaming Content on `openrouter/free` at Low `max_tokens` (`DEF-2`)** | Automated graders or Playground calls using `openrouter/free` with `stream: true` and `max_tokens <= 128` receive empty assistant content before `data: [DONE]`. |
| **3. Gateway Overhead P95 = `94 ms` (`DEF-3`)** | Exceeds the `< 50 ms` G2 performance target on live Postgres-backed traffic when semantic caching is enabled. |
| **4. Live `test_refund_agent_live_gemini_ord_1001_and_ord_1003` Failure (`DEF-4`, `DEF-7`)** | Live E2E test fails intermittently/deterministically depending on Redis EWMA latency state and unconfigured OpenAI key handling. |
| **5. Dirty Live DB State (`31` Orphaned Test Teams) & Unconfigured OpenAI Key** | Pollutes Admin UI metrics (`38` teams instead of clean seeded state) and causes `test_seed_is_idempotent` to fail; OpenAI live path remains unverified until `OPENAI_API_KEY` is supplied. |

---

## 10. Overall Release Readiness Assessment

**Verdict: NOT READY FOR RELEASE (CONDITIONAL HOLD)**

The core platform architecture—OpenAI-compatible gateway, auth/RPM/budget controls, team-isolated `pgvector` semantic cache, PII/topic/JSON guardrails, prompt versioning & 2x2 eval runner, Redis Streams trace worker, and Refund Resolution Agent—is **structurally sound and passes 53/55 non-live unit/integration/E2E tests** when Redis is isolated. However, **5 release blockers** (`DEF-1` through `DEF-5`)—most notably ₹0 pricing on paid OpenRouter models, empty content on low-token OpenRouter reasoning streams, `94 ms` live P95 gateway overhead vs. `< 50 ms` target, unconfigured-provider CB/routing pollution, and orphaned test-team DB pollution—must be resolved before final submission.

---

## 40-Team Requirement — Compliance Assessment

### 1. Problem Statement Analysis (Preconfigured Count vs. Multi-Tenant Workload)
In [Your problem statement · AI Engineer .md](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/Your%20problem%20statement%20%C2%B7%20AI%20Engineer%20.md):
- Title: *"Tomato AI Platform: the LLM gateway 40 teams ship on"*
- Overview: *"Tomato has 40 product teams calling 5 LLM providers directly."*

Nowhere in M1–M8, the Required Contract, or [ACCEPTANCE-CRITERIA.md](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/quality/ACCEPTANCE-CRITERIA.md) is there a requirement that 40 preconfigured teams exist at startup. Instead, the brief mandates per-team isolation (API keys, budgets, rate limits, semantic cache, blocked topics, spend analytics) and `POST /api/eval/team` for dynamic team provisioning.  
**Classification:** **Multi-tenant scalability & isolation requirement** (domain framing), **not** a strict functional requirement for 40 pre-seeded rows—though having 40 realistic product teams in the demo UI improves presentation alignment with the brief.

### 2. Current Database & Team Management Inventory
Observed directly in `tomato-ai-postgres` (`tomato_ai.teams` and `tomato_ai.api_keys`) during this audit:
- **Reported baseline in audit prompt:** `27` teams (gap: `13` vs `40`).
- **Actual current count in live DB:** **`38` total teams** (gap: **`2`** vs `40` total; **`33`** vs `40` if counting only clean demo-seed teams):
  - **Active:** `36` teams (`5` demo seed + `31` non-demo)
  - **Near Limit:** `1` team (`tm_op_05` Operations, demo seed)
  - **Suspended:** `1` team (`tm_hr_07` HR Automation, demo seed)
  - **Demo Seed (`is_demo_seed = true`):** `7` teams (`Customer Support`, `Sales Automation`, `Marketing`, `Engineering`, `Operations`, `Finance`, `HR Automation`)
  - **Non-Demo / Orphaned Automated Test Teams (`is_demo_seed = false`):** `31` teams (`Eval Team *`, `Chaos Team *`, `Test Team *`, `Guardrail Team *`, `Cache Team *`, `S3 Stream Team *`—all left behind by failed test cleanups).
- **API Keys:** `43` total (`42` Active, `1` Revoked).
- **Team Creation & Management Functionality:** Fully implemented via `GET /api/admin/teams`, `POST /api/admin/teams`, `PATCH /api/admin/teams/{team_id}`, `POST /api/eval/team`, and the `TeamsScreen` UI (with auth cache invalidation on `PATCH`).

### 3. Multi-Tenant Readiness for >= 40 Independent Teams
Verified against implementation and integration tests:
- **Separate API keys:** **PASS** — `api_keys` supports unlimited teams with unique SHA-256 `key_hash` (`idx_api_keys_hash`), per-key `rpm_limit_override`, expiry, and instant Redis cache eviction on revocation.
- **Team-level budgets:** **PASS** — Per-team `monthly_budget_inr` and `token_budget` tracked independently in Redis (`budget:team:{team_id}:inr` / `:tokens`) and Postgres `teams`. (Subject to `DEF-1` pricing fix for paid OpenRouter models.)
- **Rate limits:** **PASS** — Atomic Redis sliding/epoch-minute key `rl:key:{api_key_id}:{epoch_minute}` enforces RPM independently per key/team.
- **Usage tracking:** **PASS** — `traces` partitions by `team_id` (`idx_traces_team_created`), reconciled asynchronously by `app.worker.main` into `teams` and `api_keys` and aggregated via `get_spend_by_team()`.
- **Semantic cache isolation:** **PASS** — `semantic_cache` has `team_id` FK (`ON DELETE CASCADE`), composite index `idx_semcache_team_expires`, and `SemanticCacheService.lookup()` strictly filters `SemanticCache.team_id == team_id`.
- **Provider routing policies:** **PASS** — `routing_policy` (`CHEAPEST`, `FASTEST`, `BEST_QUALITY`) is stored per team on `teams`, cached in `AuthenticatedTeam`, invalidated on `PATCH /api/admin/teams/{id}`, and included in `build_prompt_context_hash()` so different policies never share cache hits.

### 4. Gap Summary & Minimum Safe Action (Not Executed)
- **Baseline vs. Expected:** Prompt baseline `27` vs `40` (gap `13`); current live DB `38` total (`7` demo seed + `31` orphaned test teams) vs `40` (gap `2` total, or `33` clean synthetic product teams).
- **Minimum Safe Action If 40 Preconfigured Demo Teams Are Desired:**
  1. Safely purge the `31` orphaned automated test teams (`is_demo_seed = false` matching test prefixes) along with their dependent `traces` / `audit_logs` rows (leaving the `7` core demo teams intact).
  2. Extend `SEED_TEAMS` in [seed.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/app/db/seed.py#L22-L120) idempotently (keyed by deterministic `id` like `tm_prod_08`..`tm_prod_40`) with `33` realistic synthetic Tomato product teams (`is_demo_seed = true`) spanning `CHEAPEST`/`FASTEST`/`BEST_QUALITY`, varied INR/token budgets, RPM limits, and `blocked_topics` (or `13` additional teams if keeping `27` as an alternate baseline).
  3. Update `test_seed_is_idempotent` in [test_health.py](file:///home/deepak/Music/ai_job_india/tomato-ai/backend/tests/integration/test_health.py#L107) to assert `teams_count >= 40` (or exact seeded count where `is_demo_seed = true`).
- **Recommended Action Before Submission:** Clean up the `31` orphaned test teams so the dashboard reflects only clean product teams, decide whether to seed `33` additional synthetic Tomato teams so the UI visibly displays `40` teams matching the narrative, and resolve `DEF-1`–`DEF-5`.
