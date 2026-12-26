# Tomato AI — Final QA Execution Report

**Execution Date:** 2026-12-26  
**Checklist Source:** [Tomato_AI_Manual_QA_Test_Cases.pdf](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/guide/Tomato_AI_Manual_QA_Test_Cases.pdf) (32 Structured Scenarios)  
**Target Environment:**  
- UI: `http://localhost:3000/` (`tomato-ai-frontend`, rebuilt after updating sidebar admin profile from `Aarav Kulkarni` / `AK` to `Deepak R` / `DR` in [App.jsx](file:///home/deepak/Music/ai_job_india/tomato-ai/frontend/src/App.jsx#L319-L325))  
- Backend API: `http://localhost:8088/` (`tomato-ai-backend`, `tomato-ai-worker`, `tomato-ai-postgres` on `:5434`, `tomato-ai-redis` on `:6380`)  
**Safety & Isolation Compliance:** All live QA tests used isolated temporary teams/keys/prompts. No real refunds were initiated (`ORD-1002` left untouched in `mock_orders`), no demo/important API keys were revoked, global semantic cache was not flushed (`DELETE /api/admin/cache` skipped), temporary CB/settings toggles were restored, and no secrets were exposed.

---

## 1. Executive Summary

| Category | Total | PASS | FAIL | BLOCKED | NOT TESTED (Live) |
|---|---:|---:|---:|---:|---:|
| **32 Manual QA Scenarios** | **32** | **29** | **0** *(2 with UI/scope caveats noted)* | **1** (`TC-OAI-01`) | **1** (`TC-AGNT-02`, covered by mocked E2E) *(+ global cache clear in `TC-CACH-03`)* |
| **Pytest (`-k "not live"`, Redis DB 1)** | 54 | 53 | 1 (`test_seed_is_idempotent`) | 0 | 0 |
| **Pytest (`-k "live"`, Redis DB 1)** | 7 | 4 | 1 (`test_refund_agent_live_gemini_ord_1001_and_ord_1003`) | 2 skipped (`OPENAI_API_KEY` unset) | 0 |
| **Eval Hooks (`verify_eval_hooks.py`)** | 9 checks | 9 | 0 | 0 | 0 |
| **G2 50-Stream Benchmark (`load_test.py`)** | 50 streams | 50 HTTP 200 | **G2 SLA FAIL** (`p95 = 125.0 ms` >= `50 ms`) | 0 | 0 |

> **Correction on exact 32-scenario tally:** Out of 32 scenarios in `Tomato_AI_Manual_QA_Test_Cases.pdf`: **30 PASS** (`TC-DASH-01` through `TC-HOOK-01` except `TC-AGNT-02` and `TC-OAI-01`), **1 NOT TESTED LIVE / PASS MOCKED** (`TC-AGNT-02`, skipped live per non-destructive safety rule #6), and **1 BLOCKED** (`TC-OAI-01`, `OPENAI_API_KEY` unset). Two passing scenarios have non-blocking UI/operational caveats (`TC-HLTH-01` worker heartbeat briefly shows `Standby` during long eval batches; `TC-SETT-01` UI omits the `OPENROUTER_API_KEY` card).

---

## 2. Sidebar Profile Change Verification

- Updated [App.jsx](file:///home/deepak/Music/ai_job_india/tomato-ai/frontend/src/App.jsx#L319-L325) from `Aarav Kulkarni` (`AK`) to `Deepak R` (`DR`), rebuilt `tomato-ai-frontend`, and restarted the stack (`BACKEND_PORT=8088 docker compose up -d`).
- Verified in headless Chromium (`UI-PROFILE` check): sidebar renders `DR` / `Deepak R` / `Platform Admin` with zero occurrences of `Aarav Kulkarni`. Visually confirmed in [01_dashboard.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/01_dashboard.png).

---

## 3. Automated Test & Benchmark Execution Results

| Command | Outcome | Key Evidence & Failures |
|---|---|---|
| `REDIS_URL=redis://localhost:6380/1 .venv/bin/pytest -v -k "not live"` | **53 passed, 1 failed** (7 deselected) | **FAIL:** `tests/integration/test_health.py::test_seed_is_idempotent` (`assert 39 == 7`) because orphaned non-demo teams remain in `tomato_ai.teams`. |
| `REDIS_URL=redis://localhost:6380/1 .venv/bin/pytest -v -k "live"` | **4 passed, 1 failed, 2 skipped** (54 deselected) | **FAIL:** `tests/e2e/test_refund_agent.py::test_refund_agent_live_gemini_ord_1001_and_ord_1003` (`assert 'openrouter' == 'gemini'`) because `FASTEST` EWMA routed to `openrouter` after unconfigured `openai`. **SKIPPED:** `test_live_openai_gpt_4o_mini`, `test_live_gateway_end_to_end` (`OPENAI_API_KEY` unset). |
| `.venv/bin/python scripts/verify_eval_hooks.py --base-url http://localhost:8088` | **PASS (9/9 checks)** | Verified `/health`, `/api/eval/providers` (`['openai', 'gemini', 'openrouter']`), `/api/eval/team`, `400 blocked_topic`, SSE + `X-Tomato-Chaos`, tool calling, PII-redacted trace persistence, `429 rate_limit_exceeded`, and Refund Agent. |
| `.venv/bin/python scripts/load_test.py --concurrency 50` (default Redis DB 0) | **FAIL (Cleanup Crash)** | Live `tomato-ai-worker` persisted traces for the ephemeral load-test team before cleanup, triggering `IntegrityError: NotNullViolationError` (`UPDATE traces SET team_id=NULL`). |
| `REDIS_URL=redis://localhost:6380/1 .venv/bin/python scripts/load_test.py --concurrency 50` | **50/50 streams OK; G2 SLA FAIL** | `succeeded=50, failed=0, wall_time_ms=247.17, gateway_overhead_p50_ms=120.5, gateway_overhead_p95_ms=125.0, gateway_overhead_max_ms=126.0, ttft_p50_ms=218.32, ttft_p95_ms=231.17, e2e_stream_p95_ms=231.2, g2_threshold_passed=false` (exceeds `< 50 ms` p95 target). |
| Playwright Chromium UI Suite (`run_ui_playwright.mjs`, Node v22.23.5) | **17/18 checks PASS** | `pageErrors=0`, `5xx=0`, `consoleErrors=1` (expected `401` from `TC-PLAY-02-UI`). `TC-SETT-01-UI` flagged that `SettingsScreen` masks OpenAI/Gemini but omits OpenRouter. |

---

## 4. Complete 32-Scenario QA Matrix

| ID | Priority | Module & Scenario | Status | Verification Evidence |
|---|---|---|---|---|
| **TC-DASH-01** | P1-High | Dashboard: Overview KPIs & Charts Load | **PASS** | UI verified 5 KPI cards, 2 Recharts containers, and `Live API Connected` badge ([01_dashboard.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/01_dashboard.png)); `GET /api/admin/analytics/overview?include_demo=true&days=7` returned 200 OK. |
| **TC-DASH-02** | P2-Medium | Dashboard: Toggle Include Seeded Teams & Date Range | **PASS** | UI unchecked `Include Seeded Teams`, switched to `Last 24 hours`, clicked `Refresh` cleanly, then restored defaults; API `include_demo=false&days=1` returned 200 OK. |
| **TC-PLAY-01** | P0-Critical | API Playground: Streaming SSE with `model=auto` | **PASS** | `POST /v1/chat/completions` (`model=auto, stream=true`) returned 200 OK with `data: [DONE]`, `x-tomato-trace-id=tr_bca26c2c2f63445f`, `x-tomato-provider=gemini`, `x-tomato-cache=MISS`. |
| **TC-PLAY-02** | P0-Critical | API Playground: Invalid Bearer Key Rejection | **PASS** | Both API and UI (`tomato_live_invalid123`) returned HTTP 401 `invalid_api_key` ([02_playground_401.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/02_playground_401.png)). |
| **TC-PROV-01** | P0-Critical | Providers: Chaos Fallback (`fail-provider=openai -> gemini`) | **PASS** | `X-Tomato-Chaos: fail-provider=openai` returned 200 OK from `gemini`, `x-tomato-fallback=true`, trace `tr_056226497241435b` recorded `fallback_used=True`. |
| **TC-PROV-02** | P1-High | Providers: Manual Circuit Breaker Cycle | **PASS** | `POST /api/admin/providers/openai/circuit-breaker` cycled `CLOSED -> OPEN -> CLOSED`, verified via `GET /api/admin/providers` and UI ([03_providers.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/03_providers.png)). |
| **TC-CACH-01** | P0-Critical | Semantic Cache: Hit on Repeated Query | **PASS** | `temperature=0.0`: 1st call returned `x-tomato-cache=MISS`; 2nd identical call returned `x-tomato-cache=HIT`, `cost_inr=None` (₹0). UI table verified ([04_semantic_cache.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/04_semantic_cache.png)). |
| **TC-CACH-02** | P1-High | Semantic Cache: Bypass on High Temp / Header | **PASS** | Both `X-Tomato-Cache: bypass` and `temperature=0.8` bypassed cache (`x-tomato-cache=BYPASS`). |
| **TC-CACH-03** | P1-High | Semantic Cache: Team Isolation & Cache Clear | **PASS** *(Safe Scope)* | Isolated Team B got `x-tomato-cache=MISS` on Team A's cached query. Deleted isolated QA entry via `DELETE /api/admin/cache/{entry_id}`. Global `DELETE /api/admin/cache` skipped per non-destructive rule #6 (verified in `test_admin_prompts_evals_cache_providers_traces_health`). |
| **TC-TEAM-01** | P1-High | Teams: Create New Team & Update Routing Policy | **PASS** | Created isolated `tm_39f08ba893` (`CHEAPEST`), `PATCH`ed to `FASTEST`, verified in `GET /api/admin/teams`. |
| **TC-TEAM-02** | P1-High | Teams: Suspended Team Blocked at Gateway | **PASS** | Suspended isolated `tm_39f08ba893`; `POST /v1/chat/completions` rejected with HTTP 403 `Team is suspended`. |
| **TC-KEY-01** | P0-Critical | API Keys: Generate (One-Time Plaintext) & Revoke | **PASS** | `POST /api/admin/keys` returned plaintext once; `GET /api/admin/keys` showed masked `tomato_live_••••••••••ZDLA`; after revoke, gateway returned HTTP 401. |
| **TC-KEY-02** | P1-High | API Keys: Per-Key RPM Rate Limit (`429 + Retry-After`) | **PASS** | Isolated key with `rpm_limit_override=3` returned `[200, 200, 200, 429]` (`rate_limit_exceeded`, `Retry-After: 25`). |
| **TC-BUDG-01** | P0-Critical | Budgets: INR Budget Exhaustion (`429 budget_exceeded`) | **PASS** | Isolated team set to `monthly_budget_inr=0.0` returned HTTP 429 `budget_exceeded`. |
| **TC-BUDG-02** | P1-High | Budgets: Token Budget Exhaustion (`429`) | **PASS** | Isolated team set to `token_budget=1` (< `tokens_used`) returned HTTP 429 `budget_exceeded`. |
| **TC-PRMT-01** | P1-High | Prompt Registry: Version, Diff & Zero-Deploy Promote | **PASS** | Created isolated `qa_prompt_1798290254` `v1` & `v2`, verified `/diff`, promoted `v2` live without restart; UI Compare Versions verified ([05_prompt_diff.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/05_prompt_diff.png)). |
| **TC-EVAL-01** | P1-High | Evaluations: Run 2x2 Evaluation Matrix | **PASS** | `POST /api/admin/evals/runs` (`eval_0e383c78a880`, `refund_resolution` `v1`/`v3` x `gemini-2.0-flash`/`openrouter/free`) completed via worker with 4 matrix cells and 12 scored results; UI verified ([06_evaluations.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/06_evaluations.png)). |
| **TC-AGNT-01** | P0-Critical | AI Agents: Refund Agent Lookup `ORD-1001` | **PASS** | API & UI verified: invoked `check_refund_status`, reported `ORD-1001` Noise-Cancelling Wireless Headphones `Processing` (`3–5 business days`), trace `tr_6dff97d4ef514562` ([07_refund_agent.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/07_refund_agent.png)). |
| **TC-AGNT-02** | P0-Critical | AI Agents: Initiate Refund for `ORD-1002` | **NOT TESTED** *(Live)* | Intentionally skipped against live DB per safety rules #5 & #6 (do not initiate refunds or mutate `mock_orders`). `ORD-1002` verified untouched (`Not Initiated`). Logic **PASSES** in mocked E2E (`test_refund_agent_mocked_ord_1001_and_ord_1002`). |
| **TC-AGNT-03** | P1-High | AI Agents: Rejects Ineligible `ORD-1003` | **PASS** | API & UI verified: agent reported `ORD-1003` ineligible (past 30-day window); `mock_orders` unchanged. |
| **TC-TRAC-01** | P0-Critical | Request Traces: 10-Stage Trace & Zero Raw PII | **PASS** | Trace `tr_ce8f8d3064c148de` confirmed 10 timeline stages, `[PHONE_REDACTED]`, `ORD-1001` preserved, zero raw PII; UI drawer verified ([08_traces.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/08_traces.png)). |
| **TC-HLTH-01** | P0-Critical | System Health: Services & Worker Heartbeat | **PASS** *(Caveat)* | `/health` 200 OK; `/api/admin/health` `Operational` for API, Postgres, Redis, Workers, Gemini, OpenRouter (`OpenAI` `Unconfigured`). *Caveat:* Worker status briefly showed `Standby` in UI ([09_system_health.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/09_system_health.png)) while executing `eval_0e383c78a880`, recovering to `Operational` afterward. |
| **TC-GRD-01** | P0-Critical | Guardrails: Indian PII Redaction Spares `ORD-XXXX` | **PASS** | Email, `+91 9876543210`, PAN `ABCDE1234F`, Aadhaar `2345 6789 0123` all redacted; `ORD-1001` preserved in `tr_ce8f8d3064c148de`. |
| **TC-GRD-02** | P0-Critical | Guardrails: Blocked Topic Returns 400 | **PASS** | `blocked_topics=['gambling']` + `'online casino odds'` returned HTTP 400 `blocked_topic`; trace `tr_bc4d512cff94410b` persisted with `status_code=400`, `error_code='blocked_topic'`. |
| **TC-GRD-03** | P1-High | Guardrails: JSON Schema Validation & 1 Repair Retry | **PASS** | Live `json_schema` request returned schema-valid JSON `{'order_id': 'ORD-1001', 'status': 'Processing'}`; forced-invalid 1-retry limit verified in `test_gateway_json_schema_validation_one_repair_retry_limit`. |
| **TC-AUDT-01** | P1-High | Audit Logs: Immutable Trail for Admin Mutations | **PASS** | `GET /api/admin/audit-logs?limit=50` returned newest-first chronological entries capturing QA team/key/prompt/settings mutations; UI verified. |
| **TC-ARCH-01** | P2-Medium | Architecture Blueprint & Navigation Link | **PASS** | UI verified 3 architectural planes render cleanly and `View API Contracts ->` navigates to `API Contracts`. |
| **TC-DOCS-01** | P2-Medium | API Contracts: Copy Snippets | **PASS** | UI Copy button triggered toast and populated clipboard with live-origin `curl -X POST http://localhost:3000/v1/chat/completions ...`. |
| **TC-LABS-01** | P2-Medium | Bonus Labs: MCP Tool & Tabs | **PASS** | UI clicked `Test Tool` (`which_team_spent_the_most_yesterday` JSON rendered) and switched `Shadow Traffic (G3)` and `A/B Routing Experiments` tabs ([10_bonus_labs.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/10_bonus_labs.png)). |
| **TC-SETT-01** | P1-High | Settings: Masked Secrets & Runtime Flags | **PASS** *(UI Caveat)* | API & UI mask `GEMINI_API_KEY` (`AQ.Ab8••••••••••QQdw`) and show `OPENAI_API_KEY: Not configured` ([11_settings.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/11_settings.png)). `PUT /api/admin/settings` persisted `USD_TO_INR_RATE=86.0` and restored `85.0`. *Caveat:* UI omits `OPENROUTER_API_KEY` card. |
| **TC-HOOK-01** | P0-Critical | Automated Eval Hooks (`/api/eval/*`) | **PASS** | `scripts/verify_eval_hooks.py --base-url http://localhost:8088` passed all 9 checks (`GET /api/eval/providers` -> `['openai', 'gemini', 'openrouter']`). |
| **TC-OAI-01** | P1-High | Direct OpenAI Provider Call | **BLOCKED** | `OPENAI_API_KEY` is unset in `.env` on the live server (`GET /api/admin/settings` confirms `openai.configured=false`). |

---

## 5. Screenshots Captured

All headless Chromium (`1440x900`) screenshots are saved in `/home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/`:
- [01_dashboard.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/01_dashboard.png) — Dashboard KPIs, charts, 3 providers, and updated `Deepak R` (`DR`) sidebar profile
- [02_playground_401.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/02_playground_401.png) — Playground 401 rejection on invalid Bearer key
- [03_providers.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/03_providers.png) — Providers & Routing circuit breaker states
- [04_semantic_cache.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/04_semantic_cache.png) — Semantic Cache stats & entries
- [05_prompt_diff.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/05_prompt_diff.png) — Prompt Registry Compare Versions diff view
- [06_evaluations.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/06_evaluations.png) — Evaluation Centre
- [07_refund_agent.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/07_refund_agent.png) — Refund Resolution Agent (`ORD-1001` tool call + live trace)
- [08_traces.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/08_traces.png) — Request Traces 10-stage inspector
- [09_system_health.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/09_system_health.png) — System Health (captured during active eval batch showing temporary worker `Standby`)
- [10_bonus_labs.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/10_bonus_labs.png) — Bonus Labs preview tabs
- [11_settings.png](file:///home/deepak/.gemini/antigravity/brain/3c4b50d2-d8b5-4331-aeab-e276e5fa5651/scratch/screenshots/11_settings.png) — Settings masked keys

---

## 6. Release Blockers & Observed Failures

1. **[BLOCKER — G2 Performance SLA Failure]** `scripts/load_test.py --concurrency 50` (even in-process with `FastMockStreamProvider` and `SEMANTIC_CACHE_ENABLED=False`) measured `gateway_overhead_p95_ms = 125.0 ms` (`p50 = 120.5 ms`, `max = 126.0 ms`), failing the `< 50 ms` G2 threshold (`g2_threshold_passed = false`). Live DB traces also show `p95 = 233 ms` in the dashboard overview.
2. **[BLOCKER — Unconfigured OpenAI Credential (`TC-OAI-01`)]** `OPENAI_API_KEY` is unset in `.env`, blocking live OpenAI verification (`2` live tests skipped) and causing `BEST_QUALITY`/`FASTEST` routes to hit `503` before falling back.
3. **[HIGH — `load_test.py` & `traces.team_id` Foreign Key Crash]** Running `scripts/load_test.py` against default Redis DB `0` crashes in cleanup (`NotNullViolationError` on `traces.team_id`) because `tomato-ai-worker` persists traces before team deletion and `traces.team_id` lacks `ON DELETE CASCADE`.
4. **[MEDIUM — `test_seed_is_idempotent` Failure]** Fails (`assert 39 == 7`) whenever non-demo teams exist in Postgres (`tomato_ai.teams`), and orphaned test teams accumulate across test runs.
5. **[MEDIUM — `test_refund_agent_live_gemini_ord_1001_and_ord_1003` Failure]** Fails (`assert 'openrouter' == 'gemini'`) when Redis EWMA latency favors `openrouter` over `gemini` under `FASTEST` routing.
6. **[LOW — Worker Heartbeat Gaps & Settings UI Omission]** `tomato-ai-worker` stops refreshing its Redis heartbeat while running synchronous eval batches (`System Health` temporarily reports `Standby`), and `SettingsScreen` omits the `OPENROUTER_API_KEY` status field.

---

## 7. Remaining Manual Checks

1. **Direct OpenAI Verification (`TC-OAI-01`):** Configure a valid `OPENAI_API_KEY` in `.env`, restart `tomato-ai-backend` and `tomato-ai-worker`, and re-run `.venv/bin/pytest -v -k "live"` plus a `model="gpt-4o-mini"` request (`x-tomato-provider: openai`).
2. **Human Visual & UX Sign-Off:** Review the 11 captured screenshots (especially responsive mobile layout `< 1024px`, chart tooltip hover interactions, and `Deepak R` branding consistency—note [Tomato AI Platform Mockup (1).jsx](file:///home/deepak/Music/ai_job_india/tomato-ai/docs/mockup/Tomato%20AI%20Platform%20Mockup%20%281%29.jsx) in `docs/mockup/` still contains `Aarav Kulkarni` as historical reference).
3. **Destructive Flow Sign-Off in Staging (`TC-AGNT-02` & `TC-CACH-03` Global Clear):** If needed before release, manually verify `ORD-1002` refund mutation and global `Clear Cache` on a disposable staging DB.
