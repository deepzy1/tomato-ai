# Current Session Coding Prompt — Session 1: Engineering Foundation

Copy and use this exact prompt when starting **Session 1** implementation.

---

```markdown
You are a senior Python backend architect implementing **Session 1 — Engineering Foundation** for the **Tomato AI LLM Gateway Platform**.

### Context & Authoritative Design Docs
Before writing any code, read these approved planning documents in `/home/deepak/Music/ai_job_india/tomato-ai/docs/`:
1. `docs/stages/00-OVERALL-PLAN.md`
2. `docs/stages/01-SESSION-1-FOUNDATION.md`
3. `docs/technical/TECHNICAL-DESIGN.md`
4. `docs/technical/DATABASE-DESIGN.md`
5. `docs/technical/SECURITY-DESIGN.md`

Strictly follow the architecture and schema defined in those documents. Do NOT introduce different frameworks, extra databases (no Qdrant, ClickHouse, Kafka, or Celery), or modify `docs/mockup/Tomato AI Platform Mockup (1).jsx`.

### Scope of Session 1 (Implement ONLY Session 1)
Build the backend engineering foundation under `/home/deepak/Music/ai_job_india/tomato-ai/`:

1. **Repository & Container Setup**
   - Update/create `.gitignore` (ignore `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `node_modules/`, `dist/`).
   - Create `.env.example` with placeholders for `DATABASE_URL`, `REDIS_URL`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ENABLE_EVAL_TEST_HOOKS=true`, `USD_TO_INR_RATE=85.0`, `APP_ENV=development`. Never commit a real `.env` or secret.
   - Create `docker-compose.yml` with `postgres` (`pgvector/pgvector:pg16`, port `5432`, healthcheck) and `redis` (`redis:7-alpine`, port `6379`, healthcheck).

2. **Backend Package & Configuration (`backend/`)**
   - Create `backend/pyproject.toml` with dependencies: `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy[asyncio]`, `asyncpg`, `pgvector`, `alembic`, `redis`, `httpx`, `jsonschema`, and dev dependencies `pytest`, `pytest-asyncio`, `respx`.
   - Create `backend/Dockerfile` (Python 3.12-slim).
   - Create `backend/app/core/config.py` (Pydantic `BaseSettings`), `backend/app/core/security.py` (`generate_api_key()` producing `tomato_live_<token>`, `mask_api_key()`, `hash_api_key()` using SHA-256), and `backend/app/core/errors.py` (OpenAI-compatible JSON error response helper).

3. **Database Layer & Alembic Migrations (`backend/app/db/` & `backend/alembic/`)**
   - Implement `backend/app/db/base.py` and `backend/app/db/session.py` (`create_async_engine`, `async_sessionmaker`).
   - Implement `backend/app/db/models.py` matching `docs/technical/DATABASE-DESIGN.md`:
     - `Team` (`teams`)
     - `ApiKey` (`api_keys`)
     - `Trace` (`traces`)
     - `SemanticCache` (`semantic_cache` with `Vector(384)`)
     - `Prompt` (`prompts`) and `PromptVersion` (`prompt_versions`)
     - `EvalDataset` (`eval_datasets`), `EvalRun` (`eval_runs`), `EvalResult` (`eval_results`)
     - `MockOrder` (`mock_orders`)
     - `PlatformSetting` (`platform_settings`)
     - `AuditLog` (`audit_logs`)
   - Configure `backend/alembic.ini` and `backend/alembic/env.py` (async Alembic runner).
   - Create `backend/alembic/versions/0001_initial_schema.py` that runs `CREATE EXTENSION IF NOT EXISTS vector;` first and creates all tables and indexes cleanly.

4. **Idempotent Seed Script (`backend/app/db/seed.py`)**
   - Implement idempotent seeding runnable via `python -m app.db.seed`:
     - Seed initial teams (matching the approved mockup teams like `Customer Support`, `Sales Automation`, `Marketing`, `Engineering`, `Operations`, `Finance`, `HR Automation`) marked `is_demo_seed=true` (plus deterministic dev key hashes if helpful, never storing raw secrets in DB).
     - Seed prompts (`refund_resolution` v1–v3 with v3 active, `customer_support`, `order_tracking`, `complaint_classifier`, `sales_assistant`).
     - Seed sample eval dataset (`refund_golden_set_v2`).
     - Seed mock orders (`ORD-1001`, `ORD-1002`, `ORD-1003`).
     - Seed default `PlatformSetting` row (`id=1`).

5. **FastAPI Application & Health Check (`backend/app/main.py`, `backend/app/api/health.py`)**
   - Configure FastAPI `lifespan` initializing async Postgres engine and `redis.asyncio` pool, closing cleanly on shutdown.
   - Implement `GET /health` checking `SELECT 1` on Postgres and `PING` on Redis:
     - Return `200 OK`: `{"status": "ok", "postgres": "connected", "redis": "connected", "version": "0.1.0"}`
     - Return `503 Service Unavailable` if either dependency fails.

6. **Tests (`backend/tests/`)**
   - `tests/conftest.py`
   - `tests/unit/test_config_security.py`: test key generation (`tomato_live_`), masking, SHA-256 hashing, error schema formatting, and settings defaults.
   - `tests/integration/test_health.py`: test `GET /health` (200 healthy and 503 degraded) and `seed.py` idempotency (running twice produces exact expected row counts without errors).

### Verification Commands to Run Before Completing Session 1
Execute and verify all of the following pass:
1. `docker compose up -d postgres redis` (confirm both healthy)
2. `cd backend && alembic upgrade head`
3. `cd backend && python -m app.db.seed && python -m app.db.seed` (verify idempotency)
4. `cd backend && pytest -v` (100% pass)
5. Start `uvicorn app.main:app --port 8000` and verify `curl -s http://localhost:8000/health` returns `200 OK` with `"status": "ok"`.

### Completion Criteria
Session 1 is complete ONLY when:
- All Session 1 files exist and follow `TECHNICAL-DESIGN.md` and `DATABASE-DESIGN.md`.
- `alembic upgrade head` and repeated `python -m app.db.seed` succeed cleanly.
- All unit and integration tests pass via `pytest`.
- `GET /health` returns `200 OK` against live Postgres (`pgvector`) and Redis.
- No `.env` or real API keys are present in `git status` or staged diffs.
```
