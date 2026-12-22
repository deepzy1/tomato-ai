# Tomato AI Platform — Final Acceptance Criteria

> **Definition of Done:** Tomato AI is complete only when every mandatory competition requirement (M1–M8), evaluation contract, and submission checklist item is verified against the running system.

---

## 1. Mandatory Requirement Verification

| ID | Measurable Acceptance Criterion | Verification Evidence |
|---|---|---|
| **M1** | `POST /v1/chat/completions` works with standard OpenAI payload for both `openai` and `gemini` models, returns valid OpenAI response schema, supports `stream: true` (`text/event-stream` ending in `data: [DONE]`), supports `tools` / `tool_calls`, and enforces `Authorization: Bearer tomato_live_...`. | Passing integration tests + live smoke test + Playground UI run |
| **M2** | `"model": "auto"` selects provider/model per team policy (`CHEAPEST`, `FASTEST`, `BEST_QUALITY`). Upstream `429`/`5xx`/timeout triggers backoff retry + fallback. Circuit breaker opens after threshold failures, short-circuits while `OPEN`, probes in `HALF-OPEN`, and closes on recovery. `X-Tomato-Chaos: fail-provider=openai` and `fail-provider=gemini` both succeed via fallback. | Passing chaos & CB unit/integration tests + live chaos curl output |
| **M3** | Per-key RPM enforced via Redis sliding/fixed window returning HTTP `429`. Per-team INR (`₹`) and token budgets enforced, returning HTTP `429` on exhaustion. Usage ledger token counts equal upstream provider `usage` (`prompt_tokens`, `completion_tokens`). | Passing rate-limit & budget integration tests + `/api/admin/budgets` check |
| **M4** | Semantic cache stores team-scoped embeddings in Postgres (`pgvector`), retrieves matches `>= similarity_threshold` within TTL, isolates strictly by `team_id`, bypasses tool calls/non-deterministic requests, and exposes cache hit-rate metric. | Passing cache isolation & hit/miss tests + Cache UI screen |
| **M5** | Phone, email, Aadhaar, and PAN patterns are redacted **before** upstream adapter invocation and **before** trace/log persistence. Per-team `blocked_topics` blocks violating prompts. `response_format` JSON schema validation triggers up to **1** automatic repair retry. | Passing guardrail tests + inspected DB trace payload |
| **M6** | Prompts support versions (`v1`, `v2`, ...) and `{{variable}}` substitution. Evaluation runner executes 2 prompt versions × 2 models against a dataset, computing accuracy, latency, and ₹ cost. Promoting a version updates live production resolution immediately without service restart. | Passing eval runner test + Prompt Registry / Eval UI flow |
| **M7** | Every gateway request (200, 429, fallback, cache hit, error) publishes a trace event to Redis Streams without blocking response completion. Trace Worker persists records to Postgres. Dashboard & Traces API accurately report p50 latency, p95 latency, error rate, and spend by team. | Non-blocking latency test + Dashboard/Traces UI screenshots/API response |
| **M8** | Refund Resolution Agent accepts natural-language queries about `ORD-1001`, `ORD-1002`, `ORD-1003`, invokes `get_order_details` / `check_refund_status` / `initiate_refund_request` via `POST /v1/chat/completions`, and its traces appear in Request Traces UI. | Passing agent E2E test + UI conversation test |

---

## 2. Exact Competition Contract Checklist

- [ ] `POST /v1/chat/completions` accepts `Authorization: Bearer <key>`, `"model": "auto"`, `"stream": true`, `"tools": [...]`.
- [ ] `X-Tomato-Chaos: fail-provider=openai` and `X-Tomato-Chaos: fail-provider=gemini` simulate provider failure and succeed via fallback.
- [ ] `ENABLE_EVAL_TEST_HOOKS=true` enables `POST /api/eval/team` (accepting optional `rpm`, `budget_inr`, `blocked_topics` and returning `{"api_key": "..."}`) and `GET /api/eval/providers` (returning `{"providers": ["openai", "gemini"]}`).
- [ ] Setting `ENABLE_EVAL_TEST_HOOKS=false` disables both eval hook endpoints (`404`).

---

## 3. Good-to-Have & Engineering Checklist

- [ ] **G1 Admin UI:** All core screens in the approved JSX layout render real PostgreSQL/Redis data via REST APIs (with clear separation of seeded demo records vs live requests).
- [ ] **G2 Load Test:** 50 concurrent streams executed; gateway overhead p95 `< 50 ms` verified and recorded in `README.md`.
- [ ] **Public GitHub Repo:** Created after 21 Dec 12 AM, commits spread across all 5 development sessions, zero secrets (`.env`, API keys) in repo or `git log`.
- [ ] **Live Deployment:** Deployed URL loads cleanly in an **incognito browser window** without login barriers, backend + DB + Redis + worker all healthy, stays active through 31 Jan.
- [ ] **Documentation Complete:** Root `README.md` (setup, `.env.example`, test keys/logins, feature status, load test numbers, AI usage log) and root `ARCHITECTURE.md` (diagram, data model, trade-offs, 4 walkthrough answers).

---

## 4. Walkthrough Readiness Checklist (50% of Score)

Before final submission, verify you can clearly explain from the actual codebase:
1. **Where the hot path ends:** Immediately after streaming/returning the final chunk to the client and executing `XADD` to Redis Streams (`< 1 ms`), before Trace Worker persistence.
2. **How the circuit breaker opens and closes:** Redis-backed failure counter + state (`CLOSED` → `OPEN` after N consecutive upstream failures; `OPEN` fails fast for `cooldown_seconds`; first probe after cooldown transitions to `HALF-OPEN`; success resets to `CLOSED`, failure returns to `OPEN`).
3. **How cache is prevented from serving a wrong answer:** Strict `team_id` partitioning, pre-lookup PII redaction, high cosine similarity threshold (`0.92` default), TTL expiry, and mandatory bypass for `tools`, multi-turn tool responses, `stream`/`no-cache` overrides, and high-temperature requests.
4. **What breaks first at 10x traffic:** Single-instance Postgres connection pool / synchronous `pgvector` embedding generation on the hot path, and single-node Redis / single Trace Worker throughput — with exact scaling mitigations documented in `ARCHITECTURE.md`.
