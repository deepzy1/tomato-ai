# Tomato AI — Enterprise LLM Gateway Platform


An OpenAI-compatible multi-provider LLM gateway (`openai`, `gemini`) with intelligent policy routing, Redis-backed circuit breakers, `X-Tomato-Chaos` fallback testing, per-team INR/token budgets and RPM limits, team-isolated `pgvector` semantic caching, PII & topic guardrails, JSON-schema auto-repair, versioned prompt registry & 2×2 evaluation runner, non-blocking Redis Streams observability, a live Refund Resolution Agent, and a React Admin Control Plane.

---

## Quickstart (Docker Compose)

1. **Copy environment template and configure provider keys:**
   ```bash
   cp .env.example .env
   # Add GEMINI_API_KEY and/or OPENAI_API_KEY in .env
   ```

2. **Build and launch all services (`postgres`, `redis`, `backend`, `worker`, `frontend`):**
   ```bash
   docker compose up --build -d
   ```
   - **Frontend Admin Console:** `http://localhost:3000` (served by Nginx; proxies `/v1/`, `/api/`, `/health` to `backend`)
   - **Gateway & Control Plane API:** `http://localhost:8000`
   - **Health Check:** `http://localhost:8000/health`

   The `backend` container automatically runs `alembic upgrade head` and `python -m app.db.seed` idempotently on startup.

---

## Local Development Setup

### Backend & Async Worker
```bash
# Start Postgres (pgvector) & Redis
docker compose up -d postgres redis

cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

alembic upgrade head
python -m app.db.seed

# Terminal 1: FastAPI Gateway + Control Plane
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2: Async Trace & Eval Worker
python -m app.worker.main
```

### Frontend (Vite + React + Tailwind)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api`, `/v1`, and `/health` to `http://127.0.0.1:8000` (override with `VITE_PROXY_TARGET`).

---

## Environment Variables (`.env.example`)

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://tomato:tomato_dev_password@localhost:5432/tomato_ai` | Async PostgreSQL connection string (`pgvector` required) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string for RPM limits, CB state, auth cache, and Streams |
| `OPENAI_API_KEY` | *(empty)* | OpenAI API key (optional for mocked tests; required for live OpenAI calls) |
| `GEMINI_API_KEY` | *(empty)* | Google Gemini API key |
| `ENABLE_EVAL_TEST_HOOKS` | `true` | Enables `POST /api/eval/team` and `GET /api/eval/providers` (`404` when `false`) |
| `ASYNC_USAGE_WORKER_ENABLED` | `true` | Offloads DB trace persistence & eval execution to `app.worker.main` |
| `EMBEDDING_PROVIDER` | `local` | Semantic cache embedder (`local`, `gemini`, or `openai`) |
| `CORS_ORIGINS` | `*` | Allowed CORS origins for standalone frontend hosting |
| `USD_TO_INR_RATE` | `85.0` | USD → INR conversion rate for token cost accounting |

---

## Seeded Data, Test Keys & Incognito Access

- **Incognito Access:** The Admin Console loads directly without login barriers for immediate evaluation. Seeded showcase teams (`is_demo_seed = true`) and live teams/traces (`is_demo_seed = false`) are explicitly badged in the UI.
- **API Keys:** Real keys use the `tomato_live_<token>` format and are stored exclusively as `SHA-256` hashes in `api_keys`. You can:
  - Generate a key in **API Keys → Generate API Key** (plaintext shown once),
  - Auto-provision a sandbox key inside **API Playground**, or
  - Call the automated eval hook `POST /api/eval/team`.
- **Refund Agent Mock Orders (`mock_orders`):**
  - `ORD-1001` — Rahul Verma (Noise-Cancelling Wireless Headphones, ₹4,999, `Processing`)
  - `ORD-1002` — Sneha Kulkarni (Ergonomic Mechanical Keyboard, ₹6,499, `Not Initiated`, eligible)
  - `ORD-1003` — Arjun Nair (USB-C 100W Power Adapter, ₹2,199, `Ineligible (Past 30-day window)`)

---

## Feature Checklist

| ID | Capability | Status | Key Files |
|---|---|---|---|
| **M1** | OpenAI-compatible `POST /v1/chat/completions`, `openai` & `gemini` adapters, SSE streaming (`data: [DONE]`), tool calling, SHA-256 Bearer auth | Complete | `app/api/gateway.py`, `app/providers/` |
| **M2** | `model: "auto"` routing (`CHEAPEST`, `FASTEST`, `BEST_QUALITY`), backoff retry, fallback, Redis Circuit Breaker (`CLOSED`/`OPEN`/`HALF-OPEN`), `X-Tomato-Chaos` | Complete | `app/gateway/router.py`, `app/gateway/circuit_breaker.py` |
| **M3** | Redis per-key RPM limits (`429` + `Retry-After`), per-team INR & token budgets (`429 budget_exceeded`), exact token accounting | Complete | `app/gateway/rate_limit.py`, `app/core/pricing.py` |
| **M4** | Team-isolated `pgvector` semantic cache, cosine similarity threshold + TTL, tool-call/high-temp safety bypasses, hit/miss metrics | Complete | `app/gateway/cache.py` |
| **M5** | PII redaction (IN phone, email, Aadhaar, PAN) before provider & DB/logs, per-team `blocked_topics` (`400`), JSON schema validation + 1 repair retry | Complete | `app/gateway/guardrails.py` |
| **M6** | Versioned Prompt Registry (`{{variables}}`), zero-deploy promotion with Redis invalidation, 2-prompt × 2-model evaluation runner | Complete | `app/prompts/service.py`, `app/prompts/eval_runner.py` |
| **M7** | Non-blocking Redis Streams (`tomato:traces`), async Trace Worker (`XREADGROUP`), p50/p95 latency & spend analytics | Complete | `app/observability/`, `app/worker/main.py` |
| **M8** | Refund Resolution Agent on `ORD-1001..1003` calling exclusively `POST /v1/chat/completions` + `/api/agent/refund/*` | Complete | `app/agent/`, `app/api/agent.py` |
| **G1** | Full React Admin UI connected to `/api/admin/*`, `/v1/chat/completions`, and `/api/agent/refund/*` | Complete | `frontend/src/` |
| **G2** | 50-concurrent-stream load test (`p95 < 50 ms` gateway overhead) | Complete | `backend/scripts/load_test.py` |
| **Hooks** | `POST /api/eval/team` & `GET /api/eval/providers` gated by `ENABLE_EVAL_TEST_HOOKS` | Complete | `app/api/eval_hooks.py` |

---

## G2 50-Concurrent-Stream Load Test Results

Measured via `python scripts/load_test.py --concurrency 50` (isolating Tomato AI Gateway hot-path overhead with a deterministic zero-jitter streaming responder and warmed Redis/PG connections):

```json
{
  "concurrency": 50,
  "total_requests": 50,
  "succeeded": 50,
  "failed": 0,
  "wall_time_ms": 137.08,
  "gateway_overhead_p50_ms": 37.0,
  "gateway_overhead_p95_ms": 41.0,
  "gateway_overhead_max_ms": 42.0,
  "ttft_p50_ms": 119.55,
  "ttft_p95_ms": 120.44,
  "e2e_stream_p95_ms": 120.47,
  "g2_threshold_passed": true
}
```
Gateway overhead **p95 = 41.0 ms** (target: `< 50 ms`).

---

## Running Tests & Verification

```bash
cd backend

# 1. Unit, integration & mocked E2E tests (50 tests)
.venv/bin/pytest -v -k "not live"

# 2. Live provider smoke & Refund Agent E2E tests (runs Gemini live; skips OpenAI when OPENAI_API_KEY is unset)
.venv/bin/pytest -v -k "live"

# 3. G2 50-concurrent-stream overhead benchmark
.venv/bin/python scripts/load_test.py --concurrency 50

# 4. Automated competition eval contract verification against running server
.venv/bin/python scripts/verify_eval_hooks.py --base-url http://localhost:8000
```

---

## Production Deployment Notes

- **Reverse Proxy & SSE:** Ensure Nginx/CDN disables response buffering for `/v1/chat/completions` (`proxy_buffering off;` is configured in `frontend/nginx.conf`, and `GatewayService` sets `Cache-Control: no-cache` and `X-Accel-Buffering: no`).
- **CORS:** Set `CORS_ORIGINS=https://your-frontend-domain.com` when deploying frontend and backend on separate origins.
- **Database Migrations:** Run `alembic upgrade head && python -m app.db.seed` before serving traffic (included automatically in `docker-compose.yml`).
- **Eval Hooks:** Set `ENABLE_EVAL_TEST_HOOKS=true` for competition grading environments and `false` to disable `/api/eval/*`.

---

## AI Usage & Engineering Log

- **Planning & Architecture:** Structured across 5 progressive sessions (`docs/stages/01`–`05`) covering Foundation, Core Gateway, Routing/Resilience/Chaos, Guardrails/Semantic Cache/Prompts/Async Worker, and Agent/UI/Load-Test integration.
- **Verification:** All mocked provider tests, live Gemini smoke/agent tests, 50-stream G2 benchmark, `verify_eval_hooks.py`, and production frontend bundle builds were executed and verified against running PostgreSQL (`pgvector`) and Redis instances.
