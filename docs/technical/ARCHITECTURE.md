# Tomato AI Platform — System Architecture

> **Purpose:** Authoritative architectural reference for Tomato AI, covering service boundaries, the synchronous hot path vs. asynchronous pipelines, provider resilience, and the competition walkthrough architecture questions.

---

## 1. High-Level Architecture

To satisfy the multi-service competition architecture cleanly for a solo developer across 5 sessions without unnecessary operational sprawl, Tomato AI runs **four logical components** backed by **PostgreSQL (+ pgvector)** and **Redis**:

```mermaid
flowchart LR
    Client["Client Apps & Eval Harness"] -->|"POST /v1/chat/completions"| GW["1. Gateway API (FastAPI Data Plane)"]
    Agent["4. Refund Resolution Agent"] -->|"POST /v1/chat/completions"| GW
    AdminUI["Approved React Admin UI"] -->|"/api/admin/* & /api/agent/*"| CP["2. Control Plane API (FastAPI)"]

    GW <-->|"RPM, CB State, Auth Cache"| Redis[("Redis + Redis Streams")]
    GW -->|"Semantic Cache (pgvector)"| PG[("PostgreSQL + pgvector")]
    CP <-->|"Teams, Keys, Prompts, Evals, Traces"| PG

    GW -->|"XADD trace_stream (Non-blocking)"| Redis
    Redis -->|"XREADGROUP"| Worker["3. Async Worker (Traces + Evals)"]
    Worker -->|"Batch Insert Traces & Run Evals"| PG
    Worker -->|"Eval LLM Calls"| GW

    GW -->|"HTTPS / SSE"| OpenAI["OpenAI API"]
    GW -->|"HTTPS / SSE"| Gemini["Google Gemini API"]
```

### Component Responsibilities

| Component | Deployment Unit | Responsibilities |
|---|---|---|
| **1. Gateway Data Plane** | FastAPI (`app/api/gateway.py`) | Hot path: Bearer auth, RPM limit, INR/token budget check, PII redaction, blocked-topic check, semantic cache lookup, policy routing, circuit breaker, retry/fallback, OpenAI/Gemini streaming & tools, JSON schema repair, `XADD` trace publish. |
| **2. Control Plane & Eval Hooks** | FastAPI (`app/api/admin.py`, `app/api/eval_hooks.py`) | Teams, API keys, budgets, routing policies, prompt registry & zero-deploy promotion, evaluation run creation, observability queries, and `/api/eval/*` competition hooks. *(Co-hosted in the same FastAPI ASGI app for deployment simplicity, cleanly isolated by router/module boundaries.)* |
| **3. Async Background Worker** | Standalone Python worker (`app/worker/main.py`) | Consumes `tomato:traces` Redis Stream via Consumer Groups to batch-write request traces and atomic team spend/token updates into PostgreSQL; executes background 2-prompt × 2-model evaluation jobs. |
| **4. Reference Refund Agent** | Python service + `/api/agent/refund/*` (`app/agent/`) | Customer refund-resolution agent with mock orders DB (`ORD-1001`, `ORD-1002`, `ORD-1003`) and 3 tools; talks **exclusively** via `POST /v1/chat/completions` using a dedicated Customer Support API key. |
| **5. Frontend Console** | React + Vite + Tailwind (`frontend/`) | Approved JSX mockup connected to live backend APIs. |

---

## 2. Synchronous Gateway Request Flow (Hot Path)

```mermaid
sequenceDiagram
    participant C as Client / Agent
    participant G as FastAPI Gateway
    participant R as Redis
    participant P as Postgres + pgvector
    participant U as Upstream (OpenAI / Gemini)

    C->>G: POST /v1/chat/completions (Bearer key, optional X-Tomato-Chaos)
    G->>R: 1. Auth lookup (SHA-256 key cache, fallback PG)
    G->>R: 2. Atomic INCR sliding/minute RPM check (429 if exceeded)
    G->>R: 3. Check cached team INR/token budget (429 if exceeded)
    G->>G: 4. Guardrails: PII Redact + Blocked Topics check (400 if blocked)
    G->>P: 5. Semantic Cache lookup (if cacheable, team_id scoped)
    alt Cache HIT (cosine >= threshold & within TTL)
        G-->>C: Return cached OpenAI response (~20-35ms)
    else Cache MISS
        G->>R: 6. Resolve route (CHEAPEST/FASTEST/BEST_QUALITY) + CB state
        G->>U: 7. Call primary provider (or skip if Chaos / CB OPEN)
        alt Primary fails (429/5xx/Timeout/Chaos)
            G->>R: Record failure in CB
            G->>U: Retry w/ backoff → Fallback to secondary provider
        end
        G->>G: 8. Optional JSON Schema validate (+1 repair retry if invalid)
        G-->>C: 9. Stream SSE chunks / Return JSON response
    end
    G->>R: 10. XADD tomato:traces (redacted prompt, tokens, INR, latency)
```

---

## 3. Provider Integration & Fallback Architecture

- **Common Interface (`BaseLLMProvider`):** Both `OpenAIAdapter` and `GeminiAdapter` normalize OpenAI-format `messages`, `tools`, `tool_choice`, `temperature`, `max_tokens`, `stream`, and `response_format` into provider-native HTTP requests (`httpx.AsyncClient`) and emit standardized OpenAI responses/SSE chunks.
- **Gemini Compatibility:** Uses `httpx` directly against the Gemini OpenAI-compatible or `generateContent`/`streamGenerateContent` REST API (normalized cleanly to OpenAI `chat.completion` and `chat.completion.chunk` payloads including `tool_calls` and `usage`).
- **Circuit Breaker State Machine (per provider, shared in Redis):**
  - `CLOSED`: Normal traffic; failure counter increments on real upstream 429/5xx/timeout errors. Intentional `X-Tomato-Chaos: fail-provider=<name>` simulates an isolated per-request failure and immediate fallback without tripping the global Redis circuit breaker (preventing a chaos test from poisoning unrelated parallel requests).
  - `OPEN`: After `5` consecutive failures within `60s`, circuit opens for `30s`. Requests skip this provider immediately in `< 1ms` and route to fallback.
  - `HALF-OPEN`: After `30s` cooldown, 1 probe request is allowed. Success resets state to `CLOSED`; failure re-opens for another `30s`.

---

## 4. Competition Walkthrough Questions (Answered by Design)

### Q1: Where does the hot path end?
The hot path ends immediately after the Gateway flushes the final response (or `data: [DONE]` SSE frame) to the client and executes a single non-blocking `XADD tomato:traces` to Redis (`< 1 ms`). Database trace insertion, aggregation rollups, and evaluation jobs all run asynchronously in the background worker and **never** add latency to the caller.

### Q2: How does the circuit breaker open and close?
Each provider (`openai`, `gemini`) has a Redis-backed state key (`cb:{provider}:state`, `cb:{provider}:failures`, `cb:{provider}:opened_at`).
- On `5` consecutive upstream failures (`5xx`, `429`, timeout), state atomically flips `CLOSED → OPEN` with a `30s` cooldown timestamp.
- While `OPEN` and `now < opened_at + 30s`, the router skips that provider immediately without making an HTTP call.
- Once `now >= opened_at + 30s`, a single probe request acquires a `HALF-OPEN` lock (`SET NX`). If it succeeds, failures reset to `0` and state returns to `CLOSED`; if it fails, `opened_at` is refreshed and state returns to `OPEN`.

### Q3: How do you stop the semantic cache from serving a wrong answer?
Five deterministic safeguards prevent false-positive or cross-tenant leaks:
1. **Strict `team_id` isolation:** Every vector query filters `WHERE team_id = :team_id AND expires_at > NOW()`. Team A can never hit Team B's cache.
2. **Pre-lookup PII redaction:** Queries are redacted before embedding/hashing so customer-specific phone/Aadhaar/PAN values never poison shared cache entries, and queries containing `[PHONE_REDACTED]`-style personalized tokens or order IDs (`ORD-\d+`) can be flagged/bypassed for transactional safety.
3. **High cosine threshold (`0.92` default) + TTL (`30 min` default):** Only near-paraphrase matches within TTL qualify.
4. **Mandatory bypass rules:** Requests with `tools`, `role: "tool"` history, `temperature > 0.7`, `response_format` schema, or `X-Tomato-Cache: bypass` skip cache completely.
5. **Model/Policy scoping:** Cache key includes `resolved_model` or `routing_policy` + system prompt hash so changing a prompt version never serves stale responses from an older prompt.

### Q4: What breaks first at 10x traffic (and how we scale it)?
1. **First bottleneck — Embedding computation & `pgvector` similarity scan on the hot path:** Generating an embedding via an external API on every cacheable request adds `80–200ms` and external rate limits; at 10x traffic, we switch to a fast local ONNX/MiniLM embedding model (or Redis Vector Search / HNSW index tuning) and cap cache lookup timeout (`20ms` fail-open).
2. **Second bottleneck — PostgreSQL write/connection pressure:** At 10x volume, individual trace inserts saturate Postgres connections. Solution: batch `XREADGROUP` inserts (e.g., 100 traces per `COPY`/bulk `INSERT`) and move raw trace storage to ClickHouse/Timescale while keeping Postgres strictly for Control Plane OLTP.
3. **Third bottleneck — Single FastAPI worker / Redis single-threaded saturation:** Scale Gateway horizontally behind a load balancer (`uvicorn --workers N` / multiple replicas) and move rate-limit/CB Lua scripts to Redis Cluster.
