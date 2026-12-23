# Tomato AI Platform — Architecture & Design Trade-offs

> Authoritative architectural reference covering service boundaries, data flows, database schema, engineering trade-offs, and the 4 competition walkthrough questions.

---

## 1. High-Level System Architecture

Tomato AI separates the **synchronous Data Plane hot path** from **Control Plane administration** and **asynchronous observability / evaluation workers**, backed by **PostgreSQL 16 (`pgvector`)** and **Redis 7**.

```mermaid
flowchart LR
    Client["Client Apps & Eval Harness"] -->|"POST /v1/chat/completions"| GW["1. Gateway Data Plane (FastAPI)"]
    Agent["4. Refund Resolution Agent (/api/agent/refund/*)"] -->|"POST /v1/chat/completions"| GW
    AdminUI["5. React Admin Console (Nginx / Vite)"] -->|"/api/admin/* & /v1/*"| CP["2. Control Plane API (FastAPI)"]

    GW <-->|"Auth Cache, RPM, Budgets, CB, EWMA"| Redis[("Redis + Redis Streams")]
    GW -->|"Semantic Cache (pgvector cosine)"| PG[("PostgreSQL 16 + pgvector")]
    CP <-->|"Teams, Keys, Prompts, Evals, Traces, Mock Orders"| PG

    GW -->|"XADD tomato:traces (Non-blocking)"| Redis
    Redis -->|"XREADGROUP"| Worker["3. Async Worker (app.worker.main)"]
    Worker -->|"Persist Traces, Reconcile Usage & Run Evals"| PG
    Worker -->|"Eval Calls"| Adapters["OpenAI & Gemini Adapters"]

    GW -->|"HTTPS / SSE"| OpenAI["OpenAI API"]
    GW -->|"HTTPS / SSE"| Gemini["Google Gemini API"]
```

### Component Boundaries

| Component | Module(s) | Responsibility |
|---|---|---|
| **Gateway Data Plane** | `app/api/gateway.py`, `app/gateway/*` | Hot-path execution: SHA-256 Bearer auth, RPM limit, INR/token budget check, PII redaction, blocked-topic check, `pgvector` semantic cache lookup, policy routing (`CHEAPEST`/`FASTEST`/`BEST_QUALITY`), Redis circuit breaker, retry/fallback, `X-Tomato-Chaos`, SSE & tool pass-through, JSON schema repair, non-blocking `XADD`. |
| **Control Plane & Eval Hooks** | `app/api/admin.py`, `app/api/eval_hooks.py`, `app/prompts/*` | CRUD for teams, API keys, budgets, guardrails, semantic cache config/invalidation, prompt registry & live promotion, evaluation job creation, trace/analytics queries, and competition `/api/eval/*` hooks. |
| **Async Background Worker** | `app/worker/main.py` | Consumes `tomato:traces` (`trace_workers` group) to persist PII-redacted traces and reconcile team spend/tokens, and consumes `tomato:eval_jobs` (`eval_workers` group) to run 2-prompt × 2-model evaluations. |
| **Reference Refund Agent** | `app/agent/*`, `app/api/agent.py` | Loads active `refund_resolution` production prompt, invokes `POST /v1/chat/completions` exclusively with Customer Support Bearer auth and OpenAI tool schemas, executes `mock_orders` tools (`ORD-1001..1003`) locally, and completes the multi-turn loop. |
| **Frontend Admin Console** | `frontend/src/` | Preserves the approved enterprise white/Tomato-Red (`#D93636`) React + Tailwind UI wired via `src/api/client.js` to live REST & SSE endpoints. |

---

## 2. Data Model Overview

PostgreSQL (`pgvector`) stores 12 core tables managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`):
- **Tenancy & Auth:** `teams` (with `routing_policy`, `rpm_limit`, `monthly_budget_inr`, `token_budget`, `blocked_topics`, `is_demo_seed`) and `api_keys` (`key_hash` SHA-256, `key_prefix`, `status`).
- **Semantic Cache:** `semantic_cache` (`team_id`, `query_text_redacted`, `prompt_context_hash`, `embedding VECTOR(384)` with HNSW cosine index, `response_json`, `expires_at`).
- **Prompt Ops & Evals:** `prompts`, `prompt_versions` (`v1`, `v2`, ...), `eval_datasets`, `eval_runs`, `eval_results`.
- **Observability & Auditing:** `traces` (with `gateway_overhead_ms`, `pii_redacted`, `redacted_types`, `timeline_json`, `is_demo_seed`), `audit_logs`, `platform_settings` (singleton runtime config).
- **Reference App:** `mock_orders` (`ORD-1001`, `ORD-1002`, `ORD-1003`).

---

## 3. Architectural Trade-offs

1. **PostgreSQL (`pgvector`) + Redis vs. Qdrant + ClickHouse + Kafka:**
   - Using Postgres (`pgvector`) for OLTP + semantic cache + traces and Redis for limits/CB/Streams keeps deployment lean (4 containers + DB/Redis) while maintaining strict separation between hot-path execution and async trace persistence.
2. **Co-hosted ASGI FastAPI App with Clean Module Boundaries:**
   - Gateway (`/v1/*`) and Control Plane (`/api/admin/*`) share one FastAPI deployment unit with independent routers/services, while the heavy worker (`app.worker.main`) runs as a separate process/container.
3. **Pluggable 384-dim Embedder (`local` default, `gemini` / `openai` optional):**
   - `LocalHashEmbedder` executes in `< 1 ms` with zero external network hops (keeping gateway p95 overhead under `50 ms`), while `EmbeddingService` supports switching to `gemini` or `openai` embeddings with automatic fail-open fallback.

---

## 4. Competition Walkthrough Answers (Grounded in Code)

### Q1: Where does the hot path end?
In `app/gateway/service.py`:
- **Non-streaming:** Immediately after receiving/validating the provider response (or semantic cache hit), `GatewayService` computes `gateway_overhead_ms`, fires `publish_trace_event(self._redis, trace_event)` (`XADD tomato:traces` — `< 1 ms`), and returns the HTTP `200` JSON response.
- **Streaming (`stream: true`):** The hot path ends as the final `data: [DONE]\n\n` SSE frame is yielded from `_stream_with_fallback`, followed by the `finally:` block emitting the redacted trace event to `tomato:traces` via `XADD`.
- PostgreSQL trace persistence and 2×2 evaluation execution happen asynchronously in `app/worker/main.py` (`XREADGROUP`) and never block the caller.

### Q2: How does the circuit breaker open and close?
Implemented in `app/gateway/circuit_breaker.py` (`CircuitBreaker`):
- Each provider (`openai`, `gemini`) stores Redis keys `cb:{provider}:state`, `cb:{provider}:failures`, `cb:{provider}:opened_at`, and `cb:{provider}:probe_lock`.
- **Opening (`CLOSED → OPEN`):** Real upstream failures (`429`, `5xx`, timeout) increment `cb:{provider}:failures` (expiring in `CB_FAILURE_WINDOW_SECONDS = 60s`). Reaching `CB_FAILURE_THRESHOLD = 5` atomically sets state to `OPEN` and records `opened_at`. While `OPEN` and within `CB_COOLDOWN_SECONDS = 30s`, `allow_request()` returns `(False, "OPEN")` in `< 1 ms`, skipping the provider immediately.
- **Half-Open Probe & Closing (`OPEN → HALF-OPEN → CLOSED`):** Once `now - opened_at >= 30s`, `allow_request()` attempts an atomic Redis `SET NX` on `cb:{provider}:probe_lock` (`15s` TTL) so only **one** probe request passes in `HALF-OPEN`. A successful probe calls `record_success()` (resets to `CLOSED`, deletes counters); a failed probe calls `record_failure()` (re-opens for another `30s`).
- *Chaos isolation:* `X-Tomato-Chaos: fail-provider=<name>` skips that candidate per-request in `GatewayService` without incrementing the global Redis failure counter, so parallel non-chaos requests are unaffected.

### Q3: How do you stop the semantic cache from serving a wrong answer?
Implemented in `app/gateway/cache.py` (`should_bypass_cache` and `SemanticCacheService.lookup`) and `app/gateway/service.py`:
1. **Strict `team_id` isolation:** Every `pgvector` query filters `SemanticCache.team_id == team_id` and `SemanticCache.expires_at > func.now()`.
2. **Pre-lookup PII redaction:** `redact_messages()` runs **before** `SemanticCacheService.lookup()`, preventing raw phones/emails/PAN/Aadhaar from entering embeddings or cache payloads.
3. **Context hashing (`prompt_context_hash`):** Hashes system/developer prompts, prior conversation turns, `requested_model`, and `routing_policy` so prompt updates or different system instructions never collide.
4. **High similarity threshold (`0.92` default) & TTL (`60` min default):** Only near-identical queries above threshold within TTL match.
5. **Mandatory safety bypasses (`should_bypass_cache`):** Requests containing `tools`, `role == "tool"` / `tool_calls` history, `temperature > 0.7`, `response_format` JSON schemas, `X-Tomato-Cache: bypass` / `Cache-Control: no-cache`, or active `X-Tomato-Chaos` bypass the semantic cache completely.

### Q4: What breaks first at 10x traffic, and how do we scale it?
1. **First bottleneck — PostgreSQL writes & `pgvector` HNSW lookups under concurrent load:**
   - Single-instance Postgres connection pool (`DB_POOL_SIZE=10, max_overflow=20`) and row-by-row trace inserts in `_persist_single_trace` will saturate before Redis or FastAPI.
   - *Scale-out:* Batch `INSERT ... ON CONFLICT DO NOTHING` / `COPY` in `process_trace_batch`, add PgBouncer connection pooling, and offload analytical `traces` to ClickHouse/Timescale while keeping Postgres for OLTP control-plane tables.
2. **Second bottleneck — Synchronous cache embedding & `pgvector` lookup on the hot path:**
   - Switching `EMBEDDING_PROVIDER` from `local` to external API calls (`gemini`/`openai`) adds external RTT (`~80–200 ms`) on every miss.
   - *Scale-out:* Run a local ONNX MiniLM embedder in-process or sidecar with a strict `20 ms` fail-open timeout, or add an L1 Redis exact-hash cache in front of `pgvector`.
3. **Third bottleneck — Single FastAPI & Worker replicas:**
   - *Scale-out:* Run multiple stateless Gateway API replicas behind an L7 load balancer (with SSE buffering disabled) and scale `app.worker.main` replicas horizontally sharing the same `trace_workers` Redis consumer group.
