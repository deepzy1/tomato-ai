# Session 1 — Engineering Foundation

> **References:** [Technical Design](../technical/TECHNICAL-DESIGN.md) · [Database Design](../technical/DATABASE-DESIGN.md) · [Testing Strategy](../quality/TESTING-STRATEGY.md)

---

## 1. Session Objective
Stand up the complete Python/FastAPI backend skeleton, containerized PostgreSQL (`pgvector`) and Redis infrastructure, Pydantic settings, full SQLAlchemy data models, initial Alembic migration, idempotent demo seed script, `/health` readiness endpoint, and automated `pytest` foundation.

## 2. Why This Stage Is Necessary
Every downstream capability (API key auth, budget ledgers, semantic vector cache, prompt versioning, and async trace persistence) depends on having a clean async database layer, Redis pool, and reproducible local environment before writing gateway logic.

## 3. Exact Features to Implement
1. Backend package structure (`backend/app/...`) with `pyproject.toml`.
2. Environment configuration loader (`pydantic-settings`) reading `.env` with `.env.example` template (no secrets).
3. `docker-compose.yml` running `postgres` (`pgvector/pgvector:pg16`) and `redis` (`redis:7-alpine`).
4. FastAPI app factory with async lifespan managing `AsyncEngine` (Postgres), `redis.asyncio` client, and `httpx.AsyncClient`.
5. Complete SQLAlchemy 2.0 ORM models for all tables defined in [DATABASE-DESIGN.md](../technical/DATABASE-DESIGN.md) + Alembic initial migration enabling `CREATE EXTENSION IF NOT EXISTS vector`.
6. Idempotent database seed script (`app/db/seed.py`) populating initial showcase teams, hashed demo API keys, prompt registry entries (`refund_resolution` v1–v3, etc.), sample eval dataset, and mock orders (`ORD-1001`, `ORD-1002`, `ORD-1003`) flagged `is_demo_seed=true` where appropriate.
7. `GET /health` endpoint verifying Postgres (`SELECT 1`) and Redis (`PING`) connectivity.
8. Root `.gitignore` protecting `.env`, `__pycache__`, `.venv`, and local artifacts.

## 4. Backend Modules and Files Expected
- `tomato-ai/.gitignore`, `tomato-ai/.env.example`, `tomato-ai/docker-compose.yml`
- `tomato-ai/backend/pyproject.toml`, `tomato-ai/backend/Dockerfile`, `tomato-ai/backend/alembic.ini`
- `tomato-ai/backend/alembic/env.py` + `versions/0001_initial_schema.py`
- `tomato-ai/backend/app/__init__.py`, `app/main.py`
- `tomato-ai/backend/app/core/config.py`, `app/core/security.py`, `app/core/errors.py`
- `tomato-ai/backend/app/db/base.py`, `app/db/session.py`, `app/db/models.py`, `app/db/seed.py`
- `tomato-ai/backend/app/api/health.py`
- `tomato-ai/backend/tests/conftest.py`, `tests/unit/test_config_security.py`, `tests/integration/test_health.py`

## 5. Database Models and Schema Changes
Implement all foundational tables from [DATABASE-DESIGN.md](../technical/DATABASE-DESIGN.md):
- `teams`, `api_keys`, `traces`, `semantic_cache` (`VECTOR(384)`), `prompts`, `prompt_versions`, `eval_datasets`, `eval_runs`, `eval_results`, `mock_orders`, `platform_settings`, `audit_logs`.
- Ensure `pgvector` extension creation is the first step in `0001_initial_schema.py`.

## 6. API Endpoints and Expected Behaviour
- `GET /health`:
  - Returns `200 OK` with `{"status": "ok", "postgres": "connected", "redis": "connected", "version": "0.1.0"}` when both dependencies respond.
  - Returns `503 Service Unavailable` with degraded detail if Postgres or Redis is unreachable.

## 7. Redis Responsibilities
- Establish shared `redis.asyncio.Redis` connection pool in FastAPI lifespan (`decode_responses=True`), verified via `PING` in `/health`.

## 8. Provider Integrations
- None in Session 1 (only `httpx.AsyncClient` lifecycle placeholder and `OPENAI_API_KEY` / `GEMINI_API_KEY` optional config fields).

## 9. Frontend Screens Connecting Later
- None yet (Session 1 prepares database models and seed records matching `INITIAL_TEAMS`, `INITIAL_PROMPTS`, and `MOCK_ORDERS_DB` for Session 5).

## 10. Step-by-Step Implementation Order
1. Create `.gitignore`, `.env.example`, and `docker-compose.yml` (Postgres `pgvector:pg16` + Redis 7).
2. Create `backend/pyproject.toml` with FastAPI, Uvicorn, SQLAlchemy, `asyncpg`, `pgvector`, Alembic, `redis`, `httpx`, `pydantic-settings`, `pytest`, `pytest-asyncio`.
3. Implement `app/core/config.py`, `app/core/security.py` (SHA-256 key hashing + `tomato_live_` generator), and `app/core/errors.py`.
4. Implement `app/db/session.py` and `app/db/models.py`.
5. Initialize Alembic (`alembic/env.py`) and generate/write `0001_initial_schema.py`.
6. Implement `app/db/seed.py` (idempotent upsert/check-before-insert) and CLI entrypoint `python -m app.db.seed`.
7. Implement `app/api/health.py` and `app/main.py` with lifespan management.
8. Write unit + integration tests and verify end-to-end against running Docker containers.

## 11. Technical Decisions & Recommended Libraries
- **Async SQLAlchemy 2.0 + `asyncpg`:** Essential so DB queries never block the FastAPI event loop.
- **`pgvector` SQLAlchemy column (`pgvector.sqlalchemy.Vector`):** Keeps vector schema inside Alembic migrations.
- **Settings flags:** Include `ENABLE_EVAL_TEST_HOOKS: bool = False`, `USD_TO_INR_RATE: float = 85.0`, `APP_ENV: str = "development"`.

## 12. Unit Tests and Integration Tests
- `tests/unit/test_config_security.py`:
  - Verify `generate_api_key()` returns `tomato_live_` prefix, unique tokens, masked prefix format, and deterministic `hash_api_key()` SHA-256 output.
  - Verify settings load defaults safely without crashing when provider keys are unset.
- `tests/integration/test_health.py`:
  - Verify `GET /health` returns `200 OK` against test/local Postgres & Redis, and `503` when Redis/DB check fails (via mocked dependency).
  - Verify `seed.py` runs cleanly twice without duplicate key errors (idempotency test).

## 13. Exact Manual Testing Scenarios
1. Run `docker compose up -d postgres redis` and verify both containers report `healthy`.
2. Run `alembic upgrade head` and verify all 12 tables exist in Postgres (`\dt` and `\dx` showing `vector`).
3. Run `python -m app.db.seed` twice and verify `SELECT count(*) FROM mock_orders;` returns `3` and `SELECT count(*) FROM prompts;` returns `5`.
4. Start `uvicorn app.main:app --reload` and `curl -s http://localhost:8000/health` → expect `200 OK`.

## 14. Expected Successful Output & Acceptance Criteria
- Docker Postgres (`pgvector`) and Redis start cleanly.
- `alembic upgrade head` applies with zero errors.
- `python -m app.db.seed` is idempotent and populates initial teams, prompts, and mock orders.
- `pytest` passes 100% of Session 1 unit and integration tests.
- `GET /health` returns `{"status": "ok", ...}`.

## 15. Dependencies and Possible Blockers
- **Dependency:** Docker / Docker Compose or local PostgreSQL 16 + `pgvector` and Redis installed on the host.
- **Blocker mitigation:** If `pgvector` isn't installed natively on host Linux, `docker-compose.yml` uses `pgvector/pgvector:pg16` directly so host OS setup is avoided.

## 16. GitHub Commit Deliverables
- Commit `.gitignore`, `.env.example`, `docker-compose.yml`, `backend/` foundation files, Alembic migration, seed script, and Session 1 tests.
- Verify **no `.env` or API keys** are staged (`git status` + `git diff --cached`) and push commit #1 to public GitHub `main`.
