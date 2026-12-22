# Tomato AI Platform — Technical Design

> **Purpose:** Implementation-level technical decisions, technology stack justifications, backend module layout, provider adapter contract, routing/resilience mechanics, and Redis/PostgreSQL boundaries.

---

## 1. Technology Stack & Justification

| Layer | Choice | Justification |
|---|---|---|
| **API & Gateway** | **Python 3.12 + FastAPI + Uvicorn + Pydantic v2** | Native `async`/`await` for concurrent SSE streaming (`StreamingResponse`), clean OpenAI schema validation, fast single-developer iteration, automatic OpenAPI docs. |
| **HTTP Client** | **`httpx.AsyncClient` (shared connection pool)** | Async HTTP/2 & connection pooling for OpenAI/Gemini streaming without blocking the event loop; easy mocking via `httpx.MockTransport` in tests. |
| **Primary DB + Vectors** | **PostgreSQL 16 + `pgvector` + SQLAlchemy 2.0 (async `asyncpg`) + Alembic** | Eliminates separate vector DB (Qdrant) and separate trace DB (ClickHouse) operational overhead while keeping relational ACID integrity for INR budgets, prompt versions, traces, and team-isolated vector embeddings. |
| **Cache, Limits & Queue** | **Redis 7 (`redis.asyncio`) + Redis Streams** | Sub-millisecond sliding/fixed-window RPM rate limits, shared circuit-breaker state, API key/team policy read-through cache, and non-blocking `XADD` trace queue without needing Kafka/RabbitMQ. |
| **Embeddings (Semantic Cache)** | **Pluggable `EmbeddingProvider`: Local deterministic / lightweight TF-IDF+hash fallback OR OpenAI `text-embedding-3-small` / Gemini `text-embedding-004`** | Using a pluggable interface lets unit/load tests run with zero external latency (`fastembed`/local or deterministic test embedder) while production can use real embeddings (`text-embedding-3-small` / `text-embedding-004` or local `sentence-transformers` ONNX). **Decision:** Default to OpenAI/Gemini embedding with an in-memory/Redis L1 hash check + `50ms`–`300ms` timeout guard, plus a `LocalMockEmbedder` for offline tests and G2 load testing. |
| **Frontend** | **React 18 + Vite + Tailwind CSS + Lucide + Recharts** | Matches the exact dependencies used in `Tomato AI Platform Mockup (1).jsx` so the approved JSX compiles and runs with zero visual redesign. |
| **Testing** | **`pytest` + `pytest-asyncio` + `httpx` + `respx`** | Fast deterministic testing of async streaming, chaos headers, and failure paths. |

---

## 2. Backend Project Structure

```text
tomato-ai/
├── backend/
│   ├── alembic/                      # DB migrations
│   ├── app/
│   │   ├── main.py                   # FastAPI lifespan (PG pool, Redis pool, httpx pool)
│   │   ├── core/
│   │   │   ├── config.py             # Pydantic BaseSettings (.env)
│   │   │   ├── security.py           # SHA-256 API key hashing, key generation
│   │   │   ├── pricing.py            # INR (₹) per-1K token pricing table per model
│   │   │   └── errors.py             # OpenAI-compatible error formatter
│   │   ├── db/
│   │   │   ├── session.py            # AsyncEngine & AsyncSessionLocal
│   │   │   ├── models.py             # SQLAlchemy ORM models
│   │   │   └── seed.py               # Idempotent demo seed (teams, prompts, mock orders, datasets)
│   │   ├── providers/
│   │   │   ├── base.py               # BaseLLMProvider ABC + normalized DTOs
│   │   │   ├── openai_adapter.py     # OpenAI /chat/completions + streaming + tools
│   │   │   ├── gemini_adapter.py     # Gemini REST/OpenAI-compat + streaming + tools
│   │   │   └── registry.py           # Provider lookup & pricing/latency catalog
│   │   ├── gateway/
│   │   │   ├── auth.py               # Bearer validation (Redis cache -> PG)
│   │   │   ├── rate_limit.py         # Redis RPM sliding/fixed-window + budget guard
│   │   │   ├── guardrails.py         # PII redactor (IN phone/email/Aadhaar/PAN), blocked topics, JSON schema repair
│   │   │   ├── cache.py              # Team-isolated semantic cache (pgvector)
│   │   │   ├── router.py             # CHEAPEST / FASTEST / BEST_QUALITY + fallback + Chaos
│   │   │   ├── circuit_breaker.py    # Redis-backed CLOSED / OPEN / HALF-OPEN
│   │   │   └── service.py            # Orchestrates hot-path pipeline
│   │   ├── observability/
│   │   │   ├── stream_publisher.py   # Non-blocking XADD to Redis Stream
│   │   │   └── metrics.py            # p50/p95, error rate, spend aggregation queries
│   │   ├── prompts/
│   │   │   ├── service.py            # Versioned prompt CRUD, {{var}} render, promote
│   │   │   └── eval_runner.py        # 2-prompt × 2-model evaluation execution
│   │   ├── agent/
│   │   │   ├── mock_orders.py        # Mock orders DB (ORD-1001..ORD-1003 + persistence)
│   │   │   ├── tools.py              # get_order_details, check_refund_status, initiate_refund_request
│   │   │   └── refund_agent.py       # Tool-calling loop calling POST /v1/chat/completions
│   │   ├── api/
│   │   │   ├── gateway.py            # POST /v1/chat/completions
│   │   │   ├── eval_hooks.py         # POST /api/eval/team, GET /api/eval/providers
│   │   │   ├── admin.py              # /api/admin/* endpoints for Control Plane & UI
│   │   │   ├── agent.py              # /api/agent/refund/*
│   │   │   └── health.py             # GET /health, GET /api/admin/health
│   │   └── worker/
│   │       └── main.py               # Redis Stream trace consumer + eval job runner
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   ├── live/
│   │   └── e2e/
│   ├── scripts/
│   │   └── load_test.py              # 50-concurrent-stream G2 benchmark
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/                         # Vite + React app hosting approved JSX UI
├── docs/
├── docker-compose.yml                # Postgres (pgvector) + Redis + Backend + Worker + Frontend
├── .env.example
├── README.md
└── ARCHITECTURE.md                   # Root summary + link to docs/technical/ARCHITECTURE.md
```

---

## 3. Provider Adapter Interface (`BaseLLMProvider`)

Every provider adapter implements one clean async contract:

```python
class BaseLLMProvider(Protocol):
    name: str  # "openai" | "gemini"

    async def chat_completion(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 15.0,
    ) -> NormalizedChatResponse: ...

    async def chat_completion_stream(
        self,
        request: NormalizedChatRequest,
        timeout_sec: float = 15.0,
    ) -> AsyncIterator[NormalizedStreamChunk]: ...
```

- **Error Normalization:** Upstream `httpx.HTTPStatusError` (429, 500, 502, 503, 504), `httpx.TimeoutException`, or `ChaosSimulatedError` are mapped to a common `ProviderCallError(status_code, retryable=True/False, provider, detail)`.
- **Token Reconciliation (M3):** Both non-streaming and streaming (`stream_options: {"include_usage": true}` on OpenAI; `usageMetadata` on Gemini) extract actual provider token counts. If a provider omits usage on an aborted stream, fallback estimation (`len(text) // 4`) is flagged.
- **Tool Calling Normalization (M1):** OpenAI `tools` and `tool_choice` map natively to OpenAI and convert cleanly to Gemini `functionDeclarations` / `functionCall` (or Gemini's OpenAI-compatible endpoint) and back into standard OpenAI `choices[0].message.tool_calls` and streaming `delta.tool_calls`.

---

## 4. Routing Policies & Resilience Design

### Model Catalog & INR Pricing Table (Configurable)

| Model | Provider | Input ₹ / 1K tokens | Output ₹ / 1K tokens | Quality Tier | Baseline Latency |
|---|---|---|---|---|---|
| `gemini-2.0-flash` | `gemini` | ₹0.0085 | ₹0.0340 | Standard | ~650 ms |
| `gpt-4o-mini` | `openai` | ₹0.0128 | ₹0.0510 | Standard | ~780 ms |
| `gemini-1.5-pro` | `gemini` | ₹0.1060 | ₹0.4250 | Flagship | ~1100 ms |
| `gpt-4o` | `openai` | ₹0.2125 | ₹0.8500 | Flagship | ~1250 ms |

*(USD-to-INR conversion fixed transparently in `pricing.py`, e.g. `1 USD = ₹85.0`, overridable via config.)*

### Policy Resolution (`model == "auto"` or unknown model)
- **`CHEAPEST`**: Orders healthy candidates by lowest `(input_inr + output_inr)` → `gemini-2.0-flash` → fallback `gpt-4o-mini`.
- **`FASTEST`**: Orders healthy candidates by lowest rolling EWMA latency stored in Redis (`gw:latency:{provider}`, seeded with baseline) → fallback next fastest healthy provider.
- **`BEST_QUALITY`**: Orders flagship tier → `gpt-4o` → fallback `gemini-1.5-pro` (or `gemini-2.0-flash` if pro unavailable).
- **Explicit Model Override:** If caller specifies `"gpt-4o-mini"`, primary is `openai/gpt-4o-mini`; if `openai` fails (or `X-Tomato-Chaos: fail-provider=openai`), fallback maps to the equivalent tier on `gemini` (`gemini-2.0-flash`), preserving resilience even on explicit model calls!

### Retry, Backoff & Chaos Semantics
- On `X-Tomato-Chaos: fail-provider=<name>`: Immediately raises `ChaosSimulatedError(provider=<name>, retryable=True)` before any network call to `<name>`, skips retries on the chaos-failed provider (to avoid wasting time), and routes directly to the healthy fallback provider while recording `fallback=True` and `fallback_reason`.
- On real upstream `429`/`5xx`/timeout: Up to `1` quick retry with jittered exponential backoff (`150ms`) on primary (if not streaming after first byte sent), then immediate fallback to secondary provider.
- **SSE Streaming Safety:** Before yielding the first SSE byte to the client, the gateway opens the upstream stream and awaits the first valid chunk/headers. Therefore, if primary fails on connect/429/5xx/chaos before first chunk, **seamless fallback to the secondary provider happens transparently before any SSE chunk reaches the client!**

---

## 5. Redis vs. PostgreSQL Responsibilities

| Store | Data Owned | Why Here |
|---|---|---|
| **Redis** | 1. Sliding/minute RPM counters (`rl:key:{key_id}:{minute}` with `EXPIRE 120`)<br>2. API key auth cache (`auth:key:{sha256}`, TTL `60s`)<br>3. Team remaining INR & token budget fast-check cache (`budget:team:{team_id}`, synced/decremented atomically)<br>4. Circuit breaker state (`cb:{provider}:*`)<br>5. Rolling provider EWMA latency (`gw:latency:{provider}`)<br>6. Redis Stream (`tomato:traces`) & Eval job queue (`tomato:eval_jobs`) | Sub-2ms hot-path reads/atomic increments; decoupled async handoff. |
| **PostgreSQL (+ pgvector)** | 1. `teams`, `api_keys` (hashed), `audit_logs`<br>2. `traces` (full redacted observability records)<br>3. `semantic_cache` (`VECTOR(384)` or `VECTOR(1536)` + `team_id` + `expires_at`)<br>4. `prompts`, `prompt_versions`<br>5. `eval_datasets`, `eval_runs`, `eval_results`<br>6. `mock_orders` (for Refund Agent) | Durable ACID billing/budget ledger, relational foreign keys, vector similarity search, historical analytics. |

---

## 6. Background Processing Approach

Rather than introducing Celery + RabbitMQ or Kafka, `app/worker/main.py` runs a clean `asyncio` worker loop:
1. **Trace Consumer (`XREADGROUP`):** Reads batches of up to `50` messages (or `200ms` block timeout) from `tomato:traces`, bulk-inserts rows into `traces`, updates `teams.current_spend_inr` & `teams.tokens_used` inside a transaction, and `XACK`s messages.
2. **Eval Job Consumer:** Listens on `tomato:eval_jobs` (or polls `eval_runs WHERE status='queued'`), executes each dataset item across `(prompt_v1, prompt_v2) × (model_a, model_b)` **through the Gateway** (or provider adapter with concurrency limit `5`), computes exact-match/LLM-judge/schema accuracy, average latency, and INR cost, and updates `eval_runs.status = 'completed'`.
