# Session 4 — AI Operations & Observability

> **References:** [Database Design](../technical/DATABASE-DESIGN.md) · [Security Design](../technical/SECURITY-DESIGN.md) · [Architecture](../technical/ARCHITECTURE.md)

---

## 1. Session Objective
Implement all AI Operations and Observability capabilities: Guardrails (Indian PII redaction, per-team blocked topics, JSON schema validation with 1 repair retry), team-isolated `pgvector` semantic cache, Prompt Registry (versioning, `{{variables}}`, zero-deploy live promotion), 2-prompt × 2-model Evaluation Runner, and the async Redis Streams Trace Worker + p50/p95 analytics service.

## 2. Why This Stage Is Necessary
This session completes **M4 (Semantic Cache), M5 (Guardrails), M6 (Prompt Registry & Evals), and M7 (Async Observability)** — transforming the raw gateway into an enterprise-safe, measurable AI platform where PII never leaks, repeated queries hit cache safely, prompts evolve without code deploys, and traces never block the hot path.

## 3. Exact Features to Implement
1. **Guardrails (`app/gateway/guardrails.py`):**
   - **PII Redactor:** Regex + boundary redaction for Indian mobile (`+91`/10-digit), email, Aadhaar (`12` digits), and PAN (`ABCDE1234F`) while sparing `ORD-XXXX` IDs. Runs **before** cache lookup, **before** provider calls, and on response snippets before trace emission.
   - **Blocked Topics Policy:** Checks normalized prompt text against `team.blocked_topics`; returns HTTP `400` (`code: "blocked_topic"`) on match.
   - **JSON Schema Validation + 1 Repair Retry:** When `response_format` specifies `json_schema` (or `json_object`) on non-streaming requests, validate via `jsonschema`; if invalid, issue **1** automatic repair prompt with validation error before failing or returning.
2. **Semantic Cache (`app/gateway/cache.py`):**
   - Pluggable embedder (`EmbeddingService`: OpenAI/Gemini embeddings when configured, or deterministic fast local `384`-dim embedding for offline tests/benchmarks).
   - Strict `team_id` + `prompt_context_hash` + `expires_at > NOW()` filtering in `pgvector`.
   - Configurable similarity threshold (`0.92` default) and TTL (`30 min` default).
   - Mandatory safety bypasses (`tools`, `role == "tool"`, `temperature > 0.7`, `response_format`, `X-Tomato-Cache: bypass`, or `stream=True` if cache hit can still be emitted as single SSE chunk or bypassed cleanly — **Decision:** serve cache hit as simulated SSE stream when `stream=True` too, or JSON when `stream=False`!).
   - Track cache hit/miss counts for hit-rate metric.
3. **Prompt Registry (`app/prompts/service.py`):**
   - Versioned prompt CRUD (`prompts` + `prompt_versions`), `{{variable}}` rendering helper, version diff comparison, and zero-deploy `promote(name, version)` updating `prompts.production_version` (cached in Redis `prompt:prod:{name}` with immediate invalidation on promote).
4. **Evaluation Runner (`app/prompts/eval_runner.py`):**
   - Dataset storage (`eval_datasets`) and async background execution comparing 2 prompt versions (`v1` vs `v2`) × 2 models (`gpt-4o-mini`, `gemini-2.0-flash`) on accuracy, average latency, and INR cost.
5. **Async Trace Worker & Analytics (`app/worker/main.py`, `app/observability/metrics.py`):**
   - Standalone Redis Streams consumer (`XREADGROUP` on `tomato:traces`) batch-persisting traces into PostgreSQL `traces` and reconciling `teams.current_spend_inr`, `teams.tokens_used`, and `api_keys.request_count`.
   - Evaluation job consumer (`tomato:eval_jobs`) running queued evals asynchronously.
   - SQL analytics queries computing total requests, total INR spend, error rate, cache hit rate, **p50 & p95 latency**, **p95 gateway overhead**, and **spend by team**.

## 4. Backend Modules and Files Expected
- `app/gateway/guardrails.py`
- `app/gateway/cache.py`
- `app/prompts/__init__.py`, `app/prompts/service.py`, `app/prompts/eval_runner.py`
- `app/observability/metrics.py`
- `app/worker/__init__.py`, `app/worker/main.py`
- Update `app/gateway/service.py` (hook PII redaction, blocked topics, semantic cache lookup/store, JSON schema repair).
- Update `docker-compose.yml` to run the `worker` service alongside `postgres`, `redis`, and `backend`.
- Tests: `tests/unit/test_guardrails.py`, `tests/integration/test_semantic_cache.py`, `tests/integration/test_prompts_evals.py`, `tests/integration/test_trace_worker_metrics.py`.

## 5. Database Models and Schema Changes
- Uses `semantic_cache`, `prompts`, `prompt_versions`, `eval_datasets`, `eval_runs`, `eval_results`, `traces`, `platform_settings` defined in Session 1.
- Add HNSW/IVFFlat `pgvector` index migration (`0002_semantic_cache_index.py`) if needed after initial table creation.

## 6. API Endpoints and Expected Behaviour
- `POST /v1/chat/completions`: Now enforces PII redaction, blocked topics (`400`), team-isolated semantic cache (`X-Tomato-Cache: HIT/MISS/BYPASS`), JSON schema 1-retry repair, and full trace emission.
- Internal/admin service methods ready for Session 5 REST routes (`/api/admin/prompts`, `/api/admin/evals`, `/api/admin/cache`, `/api/admin/guardrails`, `/api/admin/traces`, `/api/admin/analytics/overview`).

## 7. Redis Responsibilities
- `tomato:traces` consumer group (`trace_workers`) for guaranteed non-blocking trace persistence.
- `tomato:eval_jobs` stream/list for background evaluation jobs.
- `prompt:prod:{name}` short-TTL cache invalidated immediately on version promotion.

## 8. Provider Integrations
- Embedding helper uses `OpenAI`/`Gemini` embedding endpoint when enabled, or deterministic local `384`-dim vector generator (`LocalHashEmbedder` / `fastembed`) for zero-cost CI and fast lookup.
- Eval runner executes real or mocked provider calls through the gateway/adapter interface.

## 9. Frontend Screens Connecting Later
- Prepares backend engines for `CacheScreen`, `GuardrailsScreen`, `PromptRegistryScreen`, `EvaluationScreen`, `TracesScreen`, and `DashboardScreen` (wired in Session 5).

## 10. Step-by-Step Implementation Order
1. Implement `guardrails.py` (PII regexes, blocked topics, JSON schema validation + repair helper) and run `test_guardrails.py`.
2. Implement `cache.py` (`EmbeddingService` + `pgvector` team-isolated lookup/store + TTL + bypass logic) and run `test_semantic_cache.py`.
3. Wire Guardrails + Semantic Cache into `app/gateway/service.py`.
4. Implement `app/prompts/service.py` and `app/prompts/eval_runner.py`.
5. Implement `app/observability/metrics.py` (`percentile_cont(0.5)` & `percentile_cont(0.95)` Postgres queries).
6. Implement `app/worker/main.py` (Trace consumer + Eval consumer) and add `worker` service to `docker-compose.yml`.
7. Run all integration tests verifying end-to-end trace worker persistence, eval matrix output, and zero PII leaks.

## 11. Technical Decisions & Recommended Libraries
- **`jsonschema` library:** Industry-standard JSON Schema validator for Python (`Draft7Validator` / `Draft202012Validator`).
- **Postgres `percentile_cont(0.5)` / `percentile_cont(0.95)`:** Accurate p50 and p95 latency directly in SQL without extra time-series DBs.
- **Embedding dimensions (`384`):** Compact enough for fast `pgvector` cosine similarity even under load; if using OpenAI `text-embedding-3-small`, pass `dimensions: 384` so schema stays uniform!

## 12. Unit Tests and Integration Tests
- `tests/unit/test_guardrails.py`: Phone (`9876543210`, `+91 9876543210`), email, Aadhaar (`2345 6789 0123`), PAN (`ABCDE1234F`) redacted; `ORD-1001` untouched; blocked topic variations caught; JSON repair stops strictly after 1 retry.
- `tests/integration/test_semantic_cache.py`: Team A cache HIT on paraphrase (`>= 0.92`); Team B identical query → MISS; tool-call request → BYPASS; expired TTL → MISS.
- `tests/integration/test_prompts_evals.py`: Create `v2`, run 2×2 eval job, verify 4 result rows (accuracy/latency/INR), promote `v2`, verify active production prompt updates immediately.
- `tests/integration/test_trace_worker_metrics.py`: Emit 10 gateway requests (including PII, fallback, cache hit, 429) → run worker batch → verify `traces` rows contain `[PHONE_REDACTED]` (zero raw PII), `spend` updated, and `p50`/`p95` metrics accurate.

## 13. Exact Manual Testing Scenarios
1. Send `POST /v1/chat/completions` with `"My phone is 9876543210 and PAN ABCDE1234F"` → inspect worker logs & Postgres `traces` row to confirm raw phone/PAN never reached provider or DB.
2. Send `"Let's play online casino gambling"` with a team blocking `"gambling"` → confirm HTTP `400 blocked_topic`.
3. Repeat an identical non-tool query twice for the same team → confirm 1st is `X-Tomato-Cache: MISS`, 2nd is `X-Tomato-Cache: HIT` (`< 40 ms`); repeat with a second team's key → confirm `MISS`.

## 14. Expected Successful Output & Acceptance Criteria
- Guardrails redact all 4 Indian PII types before provider & logs; blocked topics enforce per-team policy; JSON schema repairs in max 1 retry.
- Semantic cache isolates per team, respects threshold/TTL, bypasses tools, and tracks hit rate.
- Prompt Registry versions, promotes live without deploy, and Eval Runner produces 2×2 comparison matrices.
- Async Trace Worker persists traces via Redis Streams without blocking `/v1/chat/completions`, and analytics return accurate p50/p95 and team spend.

## 15. Dependencies and Possible Blockers
- **Depends on:** Session 3 gateway service + Redis Streams publisher.
- **Possible blocker:** Running embedding calls synchronously on every cacheable request adds external API latency → mitigate with `LocalHashEmbedder` / `fastembed` toggle or `250ms` embed timeout fail-open.

## 16. GitHub Commit Deliverables
- Commit guardrails, semantic cache, prompt registry, eval runner, async trace/eval worker, `docker-compose.yml` worker entry, and Session 4 tests.
- Push commit #4 to GitHub `main`.
