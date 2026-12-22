# Tomato AI Platform — Competition Feature Matrix

> **Purpose:** Maps every requirement from the Round 2 competition brief and the approved JSX mockup to its priority tier, implementation session, backend/frontend owners, and verification method.

---

## 1. Mandatory Requirements (90 Feature Points + 10 Engineering Points = 100 Base Points)

| ID | Competition Requirement | Pts | Priority | Source | Implementation Session | Verification / Test |
|---|---|---|---|---|---|---|
| **M1** | OpenAI-compatible `POST /v1/chat/completions`, SSE streaming (`stream: true`), tool calls (`tools`), >= 2 real providers (`openai`, `gemini`), per-team Bearer API keys | 15 | **P0 Mandatory** | Brief M1 | Session 2 (non-stream + auth), Session 3 (SSE + tools) | Unit tests (mocked adapters), live OpenAI/Gemini smoke tests, Playground E2E |
| **M2** | Routing policies (`CHEAPEST`, `FASTEST`, `BEST_QUALITY`) for `"model": "auto"`, automatic fallback on 429/5xx/timeouts with retries, backoff, circuit breaker, `X-Tomato-Chaos: fail-provider=<name>` | 15 | **P0 Mandatory** | Brief M2 & Contract | Session 3 | Chaos header integration tests (`fail-provider=openai`, `fail-provider=gemini`), CB state transition tests |
| **M3** | Per-team token & ₹ (INR) budgets, per-key RPM rate limits, clear `429` errors, usage accounting matching provider token counts | 10 | **P0 Mandatory** | Brief M3 | Session 3 | Redis RPM burst test, INR/token hard cap exhaustion test, provider token reconciliation test |
| **M4** | Embedding-based semantic cache, configurable similarity threshold & TTL, strict `team_id` isolation, hit-rate metric, safety bypasses (no wrong answers) | 8 | **P0 Mandatory** | Brief M4 | Session 4 | Cross-team isolation test, similarity threshold boundary test, tool-call bypass test |
| **M5** | Guardrails: PII redaction (phone, email, Aadhaar, PAN) before provider & in logs, per-team blocked topics policy, JSON-schema validation with 1 automatic repair retry | 12 | **P0 Mandatory** | Brief M5 | Session 4 | PII regex unit tests + trace inspection, blocked-topic 400/403 test, malformed JSON 1-retry repair test |
| **M6** | Prompt registry (versioned prompts with `{{variables}}`), eval datasets, 2 prompts × 2 models comparison runs (accuracy, latency, ₹ cost), promote without deploy | 12 | **P0 Mandatory** | Brief M6 | Session 4 | Prompt CRUD/render/promote API tests, background eval runner integration test |
| **M7** | Async trace pipeline (`Gateway → Redis Streams → Trace Worker → Postgres`), trace fields (route, provider, tokens, ₹, latency, cache hit, fallback), dashboard with p50/p95 latency, error rate, spend by team | 10 | **P0 Mandatory** | Brief M7 | Session 1 (schema), Session 2 (basic emit), Session 4 (full async worker + metrics) | Non-blocking trace emission test, worker persistence test, analytics p50/p95 accuracy test |
| **M8** | Reference Refund Resolution Agent with tools on mock orders DB (`ORD-1001`, `ORD-1002`, `ORD-1003`) talking only via `POST /v1/chat/completions`, traces visible | 8 | **P0 Mandatory** | Brief M8 | Session 5 | Multi-turn tool-calling agent E2E test + trace verification in UI |
| **ENG** | Public GitHub repo (commits across 5 days, no secrets), live deployed link (incognito-accessible), automated test suite, load test, `README.md`, `ARCHITECTURE.md` | 10 | **P0 Mandatory** | Brief Evaluation & Checklist | Session 1–5 (continuous), finalized Session 5 | CI/pytest pass, secret scan, incognito browser smoke test, submission checklist audit |

---

## 2. Required Automated Evaluation Contracts (Gatekeepers)

| Contract | Behavior | Config Flag | Session |
|---|---|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible request/response, Bearer auth, `model: "auto"`, `stream: true`, `tools`, `X-Tomato-Chaos: fail-provider=<name>` | Always on | Session 2 & 3 |
| `POST /api/eval/team` | Optional `{"rpm", "budget_inr", "blocked_topics"}` → creates team + key → returns `{"api_key": "tomato_live_..."}` | `ENABLE_EVAL_TEST_HOOKS=true` | Session 2 (extended S3/S4) |
| `GET /api/eval/providers` | Returns `{"providers": ["openai", "gemini"]}` | `ENABLE_EVAL_TEST_HOOKS=true` | Session 2 |

---

## 3. Good-to-Have & Bonus Features

| ID | Feature | Priority | Mockup Screen | Implementation Plan |
|---|---|---|---|---|
| **G1** | Admin UI for teams, keys, budgets, policies, prompts, evals, traces, cache, guardrails, agent | **P1 High** | All 18 screens in JSX | Session 5 (connect existing JSX to real backend APIs; clearly separate seeded demo vs live data) |
| **G2** | Load test: 50 concurrent streams, gateway overhead p95 `< 50 ms`, results in `README.md` | **P1 High** | Traces KPI (`GW Overhead p95`) | Session 5 (`locust` or `asyncio`/`httpx` streaming load script) |
| **G3** | Shadow traffic to candidate model + comparison report | **P2 Stretch** | `BonusLabsScreen` (`shadow` tab) | Post-M8 stretch only (not in critical path) |
| **B1** | MCP server over platform (`which_team_spent_the_most_yesterday`) | **P3 Bonus (+)** | `BonusLabsScreen` (`mcp` tab) | Post-M8 stretch only (lightweight FastAPI MCP/JSON-RPC endpoint if time permits) |
| **B2** | A/B routing with online metrics | **P3 Bonus (+)** | `BonusLabsScreen` (`ab` tab) | Post-M8 stretch only |
| **B3** | PII detection for Hindi text | **P3 Bonus (+)** | `GuardrailsScreen` | Post-M8 stretch only |

---

## 4. Mockup Screens → Backend Integration Status Plan

| Mockup Screen | Mockup Data Used Initially | Target Real Backend Integration (Session 5) |
|---|---|---|
| `DashboardScreen` | `REQUEST_VOLUME_DATA`, `SPEND_DATA`, `INITIAL_TEAMS` | `GET /api/admin/analytics/overview`, `GET /api/admin/providers` |
| `PlaygroundScreen` | `setTimeout` / `setInterval` simulated response | Live `POST /v1/chat/completions` (SSE + JSON + `X-Tomato-Chaos`) |
| `ProvidersScreen` | `circuitBreakers` React state | `GET /api/admin/providers`, `POST /api/admin/providers/{name}/circuit-breaker` |
| `CacheScreen` | `INITIAL_CACHE_ENTRIES` | `GET /api/admin/cache`, `PUT /api/admin/cache/config`, `DELETE /api/admin/cache` |
| `TeamsScreen` | `INITIAL_TEAMS` | `GET /api/admin/teams`, `POST /api/admin/teams`, `PATCH /api/admin/teams/{id}` |
| `ApiKeysScreen` | `INITIAL_API_KEYS` | `GET /api/admin/keys`, `POST /api/admin/keys`, `POST /api/admin/keys/{id}/revoke` |
| `BudgetsScreen` | `INITIAL_TEAMS` + `INITIAL_TRACES` | `GET /api/admin/budgets`, `PATCH /api/admin/teams/{id}` |
| `PromptRegistryScreen` | `INITIAL_PROMPTS` | `GET/POST /api/admin/prompts`, `POST /api/admin/prompts/{name}/versions`, `POST .../promote` |
| `EvaluationScreen` | Static 4-row matrix | `GET /api/admin/evals/datasets`, `POST /api/admin/evals/runs`, `GET /api/admin/evals/runs/{id}` |
| `RefundAgentScreen` | Regex matching `ORD-\d{4}` | `POST /api/agent/refund/chat` (runs real tool-calling agent via `/v1/chat/completions`) |
| `TracesScreen` | `INITIAL_TRACES` | `GET /api/admin/traces`, `GET /api/admin/traces/{id}` |
| `SystemHealthScreen` | Static 7 service cards | `GET /health` & `GET /api/admin/health` |
| `GuardrailsScreen` | Client-side regex simulator | `GET/PUT /api/admin/guardrails`, `PATCH /api/admin/teams/{id}` |
| `AuditLogsScreen` | `AUDIT_LOGS_DATA` | `GET /api/admin/audit-logs` |
| `SettingsScreen` | Masked placeholder inputs | `GET /api/admin/settings` (masked status of env flags & providers) |
| `ArchitectureScreen` / `ApiContractsScreen` | Static reference | Kept as live documentation tabs (URLs updated dynamically to current origin) |
| `BonusLabsScreen` | Simulated MCP/Shadow/AB | Kept labeled as Labs / Bonus (wired if stretch implemented) |
