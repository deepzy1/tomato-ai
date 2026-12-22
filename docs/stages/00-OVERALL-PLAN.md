# Tomato AI — Round 2 Overall Execution Plan (5 Sessions)

> **Timeline:** 5 intensive coding sessions (22 Dec – 27 Dec, 11:59 PM IST) for a solo developer.  
> **Reference Docs:** [PRD](../product/PRD.md) · [Feature Matrix](../product/FEATURE-MATRIX.md) · [Architecture](../technical/ARCHITECTURE.md) · [Technical Design](../technical/TECHNICAL-DESIGN.md) · [Database Design](../technical/DATABASE-DESIGN.md) · [API Spec](../technical/API-SPECIFICATION.md) · [Security Design](../technical/SECURITY-DESIGN.md) · [Testing Strategy](../quality/TESTING-STRATEGY.md) · [Acceptance Criteria](../quality/ACCEPTANCE-CRITERIA.md).

---

## 1. Project Objective & Competition Scope

Build and deploy the **Tomato AI LLM Gateway Platform**: an OpenAI-compatible gateway with multi-provider routing (`openai`, `gemini`), circuit-breaker fallback (`X-Tomato-Chaos`), per-team INR/token budgets and RPM limits, team-isolated semantic cache (`pgvector`), PII/topic/JSON-schema guardrails, versioned prompt registry & 2×2 evaluation runner, non-blocking async trace pipeline (`Redis Streams → Worker → PostgreSQL`), a live **Refund Resolution Agent**, and the approved React Admin UI (`Tomato AI Platform Mockup (1).jsx`).

### Mandatory vs. Good-to-Have Priorities
- **Priority 1 (Mandatory 100 pts):** M1 Gateway & Auth, M2 Routing/Resilience/Chaos, M3 Budgets & Rate Limits, M4 Semantic Cache, M5 Guardrails, M6 Prompt Registry & Evals, M7 Async Observability, M8 Refund Agent, plus exact `/api/eval/*` hooks, public repo with 5-day commit history, live deployment, `README.md`, and `ARCHITECTURE.md`.
- **Priority 2 (Good-to-Have):** G1 Admin UI integration (using the approved JSX), G2 50-stream load test (`p95 < 50 ms` gateway overhead).
- **Deferred Stretch (Only After P1+P2 Pass):** G3 Shadow Traffic, Bonus MCP Server / A/B Routing / Hindi PII.

---

## 2. Proposed Architecture & Technology Justification

See [ARCHITECTURE.md](../technical/ARCHITECTURE.md) and [TECHNICAL-DESIGN.md](../technical/TECHNICAL-DESIGN.md).
- **Backend Stack:** Python 3.12, FastAPI, Uvicorn, Pydantic v2, `httpx.AsyncClient`, SQLAlchemy 2.0 (`asyncpg`), Alembic.
- **Data & Queue Stack:** PostgreSQL 16 (`pgvector` enabled for semantic cache + control plane + traces) and Redis 7 (RPM counters, auth cache, circuit breaker state, EWMA latency, Redis Streams queue).
- **Frontend Stack:** React 18 + Vite + Tailwind CSS + Lucide + Recharts hosting the approved JSX layout in `frontend/`.
- **Why this fits 5 sessions:** Avoids Qdrant/ClickHouse/Kafka/Celery operational complexity while preserving true multi-service boundaries (Gateway Data Plane + Control Plane API, standalone Async Worker, Reference Agent, and React UI) with clean deployment via Docker Compose / PaaS.

---

## 3. Target Repository Folder Structure

```text
tomato-ai/
├── backend/
│   ├── alembic/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/            # config, security, pricing, errors
│   │   ├── db/              # session, models, seed
│   │   ├── providers/       # base, openai_adapter, gemini_adapter, registry
│   │   ├── gateway/         # auth, rate_limit, guardrails, cache, router, circuit_breaker, service
│   │   ├── observability/   # stream_publisher, metrics
│   │   ├── prompts/         # service, eval_runner
│   │   ├── agent/           # mock_orders, tools, refund_agent
│   │   ├── api/             # gateway, eval_hooks, admin, agent, health
│   │   └── worker/          # main.py (Redis Stream trace consumer + eval executor)
│   ├── tests/               # unit/, integration/, live/, e2e/
│   ├── scripts/             # load_test.py, verify_eval_hooks.py
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/                # Vite + React hosting approved JSX UI
├── docs/                    # product/, technical/, quality/, stages/
├── docker-compose.yml
├── .env.example
├── README.md
└── ARCHITECTURE.md
```

---

## 4. Five-Session Execution Roadmap

| Session | Title | Core Deliverables | Key Requirements Covered |
|---|---|---|---|
| **Session 1** | Engineering Foundation | Repo layout, Docker Compose (PG+pgvector, Redis), FastAPI skeleton, SQLAlchemy models, Alembic migration, idempotent demo seed, `/health`, unit test harness | ENG (Foundation), M7 schema |
| **Session 2** | Core LLM Gateway | SHA-256 Bearer auth + Redis cache, `BaseLLMProvider`, `OpenAIAdapter` & `GeminiAdapter` (non-streaming), `POST /v1/chat/completions`, `POST /api/eval/team`, `GET /api/eval/providers`, basic trace emission | M1 (core), Eval Contracts |
| **Session 3** | Gateway Intelligence & Reliability | SSE streaming (`stream: true`), tool/function calling, `CHEAPEST`/`FASTEST`/`BEST_QUALITY` routing (`model: "auto"`), retry + backoff + Redis Circuit Breaker (`CLOSED`/`OPEN`/`HALF-OPEN`), `X-Tomato-Chaos`, Redis RPM limits & INR/token budgets (429s) | M1 (full), M2, M3 |
| **Session 4** | AI Operations & Observability | PII redaction (IN phone, email, Aadhaar, PAN), blocked-topics policy, JSON schema validation + 1 repair retry, team-isolated `pgvector` semantic cache, Prompt Registry (versioning + zero-deploy promotion), 2×2 Eval Runner, Async Redis Streams Trace Worker + p50/p95 analytics | M4, M5, M6, M7 (full) |
| **Session 5** | Integration, Agent & Final Verification | Refund Resolution Agent (`ORD-1001..1003` via gateway), Admin Control Plane APIs (`/api/admin/*`), Vite frontend wrapping approved JSX connected to real backend, 50-stream G2 load test, automated eval harness test, public deployment + `README.md`/`ARCHITECTURE.md` | M8, G1, G2, ENG (Final) |

---

## 5. Feature-to-Session Coverage Matrix

| Competition Requirement | Session | Primary Tests | Expected Result |
|---|---|---|---|
| **M1** Gateway (`openai`, `gemini`, SSE, tools, Bearer keys) | S2 + S3 | `test_auth.py`, `test_gateway_basic.py`, `test_streaming_tools.py`, `test_live_providers.py` | OpenAI-compatible 200 JSON, `data: [DONE]` SSE, `tool_calls` pass-through |
| **M2** Routing (`auto`), fallback, CB, `X-Tomato-Chaos` | S3 | `test_router.py`, `test_circuit_breaker.py`, `test_chaos_fallback.py` | Chaos on either provider succeeds via fallback; CB opens after 5 failures |
| **M3** RPM rate limit, INR & token budgets, clear 429s | S3 | `test_rate_limit.py`, `test_budgets.py` | HTTP 429 (`rate_limit_exceeded` / `budget_exceeded`); exact provider token accounting |
| **M4** Team-isolated semantic cache + hit rate + safety | S4 | `test_semantic_cache.py` | Team A cached query misses for Team B; tool calls bypass; hit rate metric accurate |
| **M5** PII redaction, blocked topics, JSON schema repair | S4 | `test_guardrails.py` | Zero raw PII reaches provider/DB; blocked topic returns 400; malformed JSON repaired in 1 retry |
| **M6** Prompt versions, 2×2 evals, zero-deploy promote | S4 | `test_prompts_evals.py` | Eval matrix compares v1 vs v2 across 2 models; promote switches live version immediately |
| **M7** Async Redis Streams traces + p50/p95 dashboard | S1 + S4 | `test_trace_worker.py`, `test_analytics.py` | Hot path never waits for DB write; p50/p95/spend match traces |
| **M8** Refund agent on mock orders via gateway | S5 | `test_refund_agent.py` | Resolves `ORD-1001..1003` using tools through `/v1/chat/completions`; trace visible |
| **Eval Hooks** `/api/eval/team` & `/api/eval/providers` | S2 (+S3/S4 fields) | `test_eval_hooks.py` | Exact JSON contracts gated by `ENABLE_EVAL_TEST_HOOKS` |
| **G1 & G2** Admin UI + 50-stream load test + deployment | S5 | `scripts/load_test.py`, `scripts/verify_eval_hooks.py`, incognito check | GW overhead p95 `< 50 ms`; all UI screens backed by API; live URL healthy |

---

## 6. Dependencies & Critical Path Risks

- **Sequential critical path:** Session 1 (DB/Redis/App) → Session 2 (Auth/Adapters) → Session 3 (Streaming/Tools/Routing/CB/Budgets) → Session 4 (Guardrails/Cache/Prompts/Evals/Worker) → Session 5 (Agent + JSX wiring + Load test + Deploy).
- **Highest technical risks:**
  1. Gemini tool-calling & SSE usage metadata translation differences vs. OpenAI → mitigated in Session 2/3 by isolated adapter tests + live smoke checks.
  2. Semantic cache embedding latency impacting `< 50 ms` gateway overhead → mitigated by local/lightweight embedder option for deterministic fast tests + Redis L1 exact-hash fast path + short timeout fail-open.
  3. Last-minute deployment issues on Day 5 → mitigated by keeping `docker-compose.yml` & `Dockerfile` working from Session 1 and deploying staging early in Session 5.
