# Session 5 — Integration, Reference Agent & Final Verification

> **References:** [Feature Matrix](../product/FEATURE-MATRIX.md) · [API Spec](../technical/API-SPECIFICATION.md) · [Acceptance Criteria](../quality/ACCEPTANCE-CRITERIA.md) · [Testing Strategy](../quality/TESTING-STRATEGY.md)

---

## 1. Session Objective
Deliver the Control Plane Admin APIs, the live Reference Refund Resolution Agent (M8), full integration of the approved React JSX Admin UI (`frontend/`), the 50-concurrent-stream G2 load test benchmark, full automated evaluation & chaos verification, production deployment (live public URL working in incognito), and complete submission documentation (`README.md` and `ARCHITECTURE.md`).

## 2. Why This Stage Is Necessary
Session 5 ties every backend capability into the approved frontend experience, proves the gateway end-to-end with a real tool-calling agent (M8), validates performance overhead (`< 50 ms` p95) under 50 concurrent streams (G2), and guarantees every competition submission and AI walkthrough requirement is battle-tested before the Sun 27 Dec deadline.

## 3. Exact Features to Implement
1. **Control Plane Admin REST APIs (`app/api/admin.py`):** Expose `/api/admin/*` endpoints covering Dashboard analytics, Teams, API Keys, Budgets, Providers & CB status, Semantic Cache config/entries, Guardrails, Prompt Registry + Promotion, Evaluation Runs, Traces + 10-stage Timeline, Audit Logs, System Health, and Settings.
2. **Reference Refund Resolution Agent (`app/agent/` + `app/api/agent.py`):**
   - Tools operating on Postgres `mock_orders` (`ORD-1001`, `ORD-1002`, `ORD-1003`): `get_order_details`, `check_refund_status`, `initiate_refund_request`.
   - Agent loop fetches active `refund_resolution` production prompt from Prompt Registry, calls `POST /v1/chat/completions` (`model: "auto"`, `tools: [...]`) using the Customer Support team Bearer key, executes returned tool calls locally, sends tool outputs back through `POST /v1/chat/completions`, and returns reply + tool call metadata + `trace_id`.
3. **Frontend Integration (`frontend/`):**
   - Scaffold Vite + React + Tailwind + `lucide-react` + `recharts` project.
   - Mount the approved JSX components from `docs/mockup/Tomato AI Platform Mockup (1).jsx` **preserving exact visual design, colors, typography, and workflows**, replacing simulated `setTimeout`/mock state handlers with real `fetch()` calls to `/api/admin/*`, `/v1/chat/completions`, and `/api/agent/refund/chat`.
   - Clearly label seeded demo rows (`is_demo_seed`) vs live traces.
4. **G2 Load Test Script (`backend/scripts/load_test.py`):** Fires 50 concurrent SSE streaming requests against `/v1/chat/completions` (measuring gateway overhead excluding provider wait) and outputs p50/p95 overhead.
5. **Automated Eval Contract Verification Script (`backend/scripts/verify_eval_hooks.py`):** Exercises `/api/eval/team`, `/api/eval/providers`, `X-Tomato-Chaos`, SSE, tools, 429s, PII redaction, and traces against the live deployed URL.
6. **Public Deployment & Submission Docs:**
   - Deploy backend + worker + Postgres (`pgvector`) + Redis + frontend (e.g., Railway / Render / Fly.io / VPS + Vercel, with CORS properly configured and `ENABLE_EVAL_TEST_HOOKS=true`).
   - Author root `README.md` (setup, `.env.example`, test keys/logins, feature checklist, G2 load test numbers, AI usage log) and root `ARCHITECTURE.md` (diagram, data model, trade-offs, 4 walkthrough answers).

## 4. Backend Modules and Files Expected
- `app/api/admin.py`
- `app/agent/__init__.py`, `app/agent/mock_orders.py`, `app/agent/tools.py`, `app/agent/refund_agent.py`
- `app/api/agent.py`
- Update `app/main.py` (register `admin` & `agent` routers, configure CORS).
- `backend/scripts/load_test.py`, `backend/scripts/verify_eval_hooks.py`
- `frontend/` (`package.json`, `vite.config.js`, `index.html`, `src/App.jsx` adapted from approved mockup + `src/api/client.js`)
- Root `README.md` and `ARCHITECTURE.md`
- Tests: `tests/e2e/test_refund_agent.py`, `tests/integration/test_admin_api.py`.

## 5. Database Models and Schema Changes
- Uses `mock_orders`, `audit_logs`, and all existing tables from Session 1. Ensure `initiate_refund_request` updates `mock_orders.refund_status` safely (or records simulated status) and writes an audit log entry.

## 6. API Endpoints and Expected Behaviour
- Full `/api/admin/*` suite and `/api/agent/refund/chat` + `/api/agent/refund/orders` as defined in [API-SPECIFICATION.md](../technical/API-SPECIFICATION.md).

## 7. Redis Responsibilities
- Agent calls go through `/v1/chat/completions`, exercising live Redis RPM limits, CB checks, semantic cache, and Redis Streams trace publishing.

## 8. Provider Integrations
- Full live verification with real `OPENAI_API_KEY` and `GEMINI_API_KEY` across Playground, Refund Agent, Eval Runner, and Chaos fallback.

## 9. Frontend Screens Connecting to Backend
All primary operational screens from `Tomato AI Platform Mockup (1).jsx` connect to live APIs:
- `DashboardScreen` → `/api/admin/analytics/overview`
- `PlaygroundScreen` → `POST /v1/chat/completions` (real SSE + `X-Tomato-Chaos`)
- `ProvidersScreen` → `/api/admin/providers`
- `CacheScreen` → `/api/admin/cache`
- `TeamsScreen` & `BudgetsScreen` → `/api/admin/teams`
- `ApiKeysScreen` → `/api/admin/keys`
- `PromptRegistryScreen` → `/api/admin/prompts`
- `EvaluationScreen` → `/api/admin/evals/*`
- `RefundAgentScreen` → `/api/agent/refund/chat`
- `TracesScreen` → `/api/admin/traces`
- `SystemHealthScreen` → `/api/admin/health`
- `GuardrailsScreen` → `/api/admin/guardrails`
- `AuditLogsScreen` & `SettingsScreen` → `/api/admin/audit-logs`, `/api/admin/settings`

## 10. Step-by-Step Implementation Order
1. Implement `app/api/admin.py` + `tests/integration/test_admin_api.py`.
2. Implement `app/agent/` (mock orders, tools, multi-turn gateway tool loop) + `app/api/agent.py` + `tests/e2e/test_refund_agent.py`.
3. Scaffold `frontend/`, integrate the approved JSX layout preserving all visual tokens/components, and wire `src/api/client.js` to backend endpoints.
4. Run full `pytest` suite (unit + integration + E2E + live smoke test).
5. Run `scripts/load_test.py` (50 concurrent streams) and verify gateway overhead p95 `< 50 ms`; record actual measured numbers in `README.md`.
6. Deploy all services publicly, verify `ENABLE_EVAL_TEST_HOOKS=true`, run `scripts/verify_eval_hooks.py` against the **live URL**, and manually test in an **incognito browser window**.
7. Finalize `README.md` and `ARCHITECTURE.md`, perform secret-history audit (`git log -p`), and verify every item in [ACCEPTANCE-CRITERIA.md](../quality/ACCEPTANCE-CRITERIA.md).

## 11. Technical Decisions & Recommended Libraries
- **Frontend API integration without rewriting UI:** Extract API calls into `frontend/src/api/client.js` and load initial state via `useEffect` inside the existing JSX screens, keeping every Tailwind class, Lucide icon, Recharts chart, and Tomato Red (`#D93636`) component intact.
- **SSE in Browser Playground:** Use native `fetch()` + `ReadableStream` (`TextDecoder`) so custom `Authorization` and `X-Tomato-Chaos` headers work cleanly (since `EventSource` does not support custom headers or POST bodies).

## 12. Unit Tests and Integration Tests
- `tests/integration/test_admin_api.py`: CRUD for teams, keys (create + revoke), prompts (create + promote), eval runs, cache config/clear, trace listing.
- `tests/e2e/test_refund_agent.py`: Query `"Check refund for ORD-1001"` and `"Initiate refund for ORD-1002"` → verify agent calls `POST /v1/chat/completions`, executes mock order tool, returns accurate answer, and trace exists in Postgres.

## 13. Exact Manual Testing Scenarios
1. Open live deployed URL in a fresh **Incognito Window** (no cookies/local storage): verify Dashboard loads cleanly.
2. Open **Refund Resolution Agent**: ask `"Can I get a refund for ORD-1002?"` → verify tool call card renders, then click `"View Complete Trace"` → confirm trace appears in **Request Traces** with 10-stage timeline.
3. Open **API Playground**: select `X-Tomato-Chaos: fail-provider=openai`, enable Streaming, send message with phone `9876543210` → confirm streaming response succeeds via Gemini fallback and trace shows `[PHONE_REDACTED]`.
4. Run `python scripts/verify_eval_hooks.py --base-url https://<live-url>` → confirm all automated evaluation assertions pass.

## 14. Expected Successful Output & Acceptance Criteria
- Refund Agent works end-to-end through the gateway with visible traces (M8).
- Approved JSX Admin UI is live and connected to real backend endpoints (G1).
- 50-concurrent-stream load test reports gateway overhead p95 `< 50 ms` in `README.md` (G2).
- Public repo has commits across 5 days, zero secrets, complete `README.md` + `ARCHITECTURE.md`, and live incognito-accessible deployment stays up through Jan 31.

## 15. Dependencies and Possible Blockers
- **Depends on:** Sessions 1–4 complete and passing.
- **Possible blocker:** CORS / SSE buffering on reverse proxies (e.g., Nginx/Vercel/Render) → set `X-Accel-Buffering: no` and `Cache-Control: no-cache` headers on `StreamingResponse` and configure `CORS_ORIGINS` explicitly.

## 16. GitHub Commit Deliverables
- Commit `admin.py`, `agent/`, `frontend/`, load test & verification scripts, `README.md`, and `ARCHITECTURE.md`.
- Push final commit(s) to GitHub `main`, tag `v1.0-round2`, and verify repo + live link in incognito before submitting.
