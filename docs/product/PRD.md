# Tomato AI Platform — Product Requirements Document (PRD)

> **Document Scope:** Project-level product requirements for the India AI Open — Round 2 (AI Engineer · Scale) challenge.  
> **Source Authority:** Derived directly from [Your problem statement · AI Engineer .md](../Your%20problem%20statement%20·%20AI%20Engineer%20.md), the Round 2 submission checklist, and the approved frontend baseline [Tomato AI Platform Mockup (1).jsx](../mockup/Tomato%20AI%20Platform%20Mockup%20(1).jsx).

---

## 1. Problem Statement & Product Vision

### 1.1 Problem Statement (Competition Brief)
Tomato has 40 product teams calling 5 LLM providers directly. This causes four concrete operational failures:
1. **Unpredictable spend:** No central budget caps or per-team token/INR (₹) accounting.
2. **Single-provider fragility:** One provider outage took customer support down for 3 hours because there is no automated routing, retry, circuit breaker, or multi-provider fallback.
3. **Uncontrolled prompt changes:** Nobody knows which prompt version is live in production, nor can teams compare prompt versions/models systematically before promoting.
4. **PII leakage:** Customer phone numbers (and other sensitive Indian identifiers like Aadhaar, PAN, and emails) leak into upstream provider calls and observability logs.

### 1.2 Product Vision
Build **Tomato AI**: a production-minded, OpenAI-compatible internal LLM Gateway Platform that centralizes routing, fallbacks, semantic caching, guardrails, INR/token budgets, versioned prompt management, offline evaluations, and async observability behind one unified API — proven end-to-end by a live **Refund Resolution Agent** communicating exclusively through the gateway.

---

## 2. Target Users & Primary Use Cases

| Persona | Role | Primary Jobs-to-be-Done |
|---|---|---|
| **Internal App Developer / AI Agent** | Consumes `POST /v1/chat/completions` via team Bearer key | Send standard OpenAI SDK/HTTP requests (`model: "auto"`, `stream: true`, `tools`), rely on automatic fallback and guardrails without changing app code. |
| **Platform Administrator** | Operates Tomato AI control plane | Onboard teams, issue/revoke API keys, set ₹/token budgets and RPM limits, configure routing policies and semantic cache thresholds, inspect traces & p50/p95 latency. |
| **AI / Prompt Engineer** | Iterates on agent prompts | Version prompts with `{{variables}}`, run 2-prompt × 2-model evaluation comparisons on datasets, promote winning versions without redeploying services. |
| **Automated Competition Grader** | Evaluates deployed submission | Provision test teams via `POST /api/eval/team`, discover providers via `GET /api/eval/providers`, run chaos tests (`X-Tomato-Chaos`), verify streaming, tool calls, 429s, caching, PII redaction, and traces. |

---

## 3. Functional Requirements

Requirements below explicitly distinguish **Competition Mandatory (M1–M8)**, **Competition Good-to-Have (G1–G3)**, **Competition Bonus**, and **Engineering Recommendations** (UI/platform ergonomics from the approved JSX mockup).

### 3.1 Mandatory Competition Requirements
- **M1 — Unified Gateway & Auth:** OpenAI-compatible `POST /v1/chat/completions` supporting SSE streaming (`stream: true`), tool/function calling (`tools`, `tool_choice`), and per-team Bearer API keys across at least 2 real LLM providers (`openai`, `gemini`).
- **M2 — Routing & Resilience:** Route unknown/`"auto"` models via per-team/per-route policy (`CHEAPEST`, `FASTEST`, `BEST_QUALITY`). Automatic fallback on HTTP 429, 5xx, and upstream timeouts using bounded retries, exponential backoff, and a per-provider circuit breaker (`CLOSED` → `OPEN` → `HALF-OPEN`). Must honor `X-Tomato-Chaos: fail-provider=<name>` and still succeed via fallback.
- **M3 — Budgets & Rate Limits:** Per-team token budgets and INR (₹) hard spend caps; per-key requests-per-minute (RPM) rate limits; clear HTTP `429` JSON errors distinguishing RPM exhaustion vs. budget exhaustion. Usage accounting must match actual provider token counts.
- **M4 — Semantic Cache:** Embedding-based similarity cache with configurable similarity threshold and TTL, strictly isolated per `team_id`, bypassing dynamic/tool-call requests to prevent wrong answers, and reporting a hit-rate metric.
- **M5 — Guardrails:**
  1. PII redaction for Indian phone numbers, emails, Aadhaar, and PAN patterns **before** sending prompts to upstream providers and **before** persisting logs/traces.
  2. Per-team blocked-topics policy enforcement returning clear policy violation errors (`400`/`403`).
  3. JSON-schema output validation (when `response_format` specifies a schema) with **one automatic repair retry** before failing or returning.
- **M6 — Prompt Registry & Evaluations:** Versioned prompts with `{{variable}}` interpolation, stored evaluation datasets, evaluation runs comparing prompt `v1` vs `v2` across 2 models on accuracy, latency, and ₹ cost, and zero-deploy live promotion of a prompt version.
- **M7 — Async Observability:** Non-blocking trace pipeline (`Gateway → Queue → Trace Store`) recording route, provider, model, tokens, ₹ cost, latency, gateway overhead, cache hit, and fallback status per request. Dashboard showing p50/p95 latency, error rate, and spend by team.
- **M8 — Reference Refund Agent:** Customer refund-resolution agent backed by a mock orders database and tools (`get_order_details`, `check_refund_status`, `initiate_refund_request`), talking exclusively to `POST /v1/chat/completions`, with all execution traces visible in the UI.

### 3.2 Required Evaluation & Chaos Contracts
- `POST /v1/chat/completions` (`Authorization: Bearer <key>`, `X-Tomato-Chaos: fail-provider=<name>`).
- `POST /api/eval/team` (gated by `ENABLE_EVAL_TEST_HOOKS=true`, accepts optional `{"rpm", "budget_inr", "blocked_topics"}`, returns `{"api_key"}`).
- `GET /api/eval/providers` (gated by `ENABLE_EVAL_TEST_HOOKS=true`, returns `{"providers": ["openai", "gemini"]}`).

### 3.3 Good-to-Have & Optional Requirements
- **G1 — Admin UI:** Interactive web console matching the approved JSX mockup (Dashboard, Playground, Providers, Cache, Teams, Keys, Budgets, Prompts, Evals, Refund Agent, Traces, Health, Guardrails, Audit Logs, Settings).
- **G2 — Load Test:** 50 concurrent streaming requests demonstrating gateway overhead p95 `< 50 ms` (excluding upstream provider latency), with results documented in `README.md`.
- **G3 — Shadow Traffic (Stretch):** Async traffic mirroring to a candidate model with latency/cost comparison report.
- **Bonus (Stretch, +30 pts):** MCP server over the platform (`which_team_spent_the_most_yesterday`), A/B routing with online metrics, Hindi PII detection.

---

## 4. Non-Functional Requirements

| Category | Requirement | Source |
|---|---|---|
| **Latency / Hot Path** | Gateway overhead p95 `< 50 ms` (excluding LLM provider time); trace persistence must never block response completion. | Competition G2 + M7 |
| **Security & Privacy** | Raw API keys shown once at generation and stored hashed (`SHA-256` with prefix lookup); zero raw PII sent upstream or written to DB/logs; zero secrets committed to Git history. | Competition M5 + Submission Checklist |
| **Availability & Deployment** | Publicly accessible live URL working in incognito mode (no mandatory login wall blocking reviewers/evals) and staying live through Jan 31. | Submission Checklist |
| **Testability** | Deterministic unit/integration suite runnable with mocked providers; optional live-provider smoke tests gated on credentials. | Engineering Principle |
| **Operability** | Single-developer maintainable architecture using Python/FastAPI, PostgreSQL + `pgvector`, and Redis. | Engineering Decision |

---

## 5. Scope Boundaries

### In Scope (Sessions 1–5)
- All mandatory requirements **M1–M8** and exact evaluation/chaos contracts.
- **G1** (connecting the approved JSX UI to real backend APIs) and **G2** (50-stream load test benchmark).
- Complete documentation (`README.md`, `ARCHITECTURE.md`, and `docs/`).

### Out of Scope (Unless Time Remains After M1–M8 + G1–G2)
- Multi-region active-active deployment, Kubernetes/Helm, Kafka/ClickHouse clusters.
- Real payment gateway or real customer order databases (mock orders DB only).
- Full enterprise SSO/RBAC login wall (submission checklist explicitly requires the live link to work in an incognito window).
- G3 (Shadow Traffic) and Bonus features (MCP server, A/B routing, Hindi PII) are **deferred to post-core stretch slots** only if Session 5 verification completes ahead of schedule.
