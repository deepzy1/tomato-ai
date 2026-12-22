# Tomato AI Platform — API Specification

> **Purpose:** Exact HTTP contracts for the Data Plane Gateway, Required Competition Evaluation Hooks, Control Plane Admin APIs, and Reference Refund Agent.

---

## 1. Mandatory Competition Contracts (DO NOT ALTER)

### 1.1 Main Chat Completions Gateway
`POST /v1/chat/completions`

**Required Headers:**
- `Authorization: Bearer <api_key>` (e.g. `tomato_live_xxxxxxxxx`)
- `Content-Type: application/json`
- Optional Chaos Header: `X-Tomato-Chaos: fail-provider=<name>` (accepts `openai` or `gemini`)

**Request Body (OpenAI-compatible):**
```json
{
  "model": "auto",
  "messages": [
    {"role": "system", "content": "You are a helpful assistant."},
    {"role": "user", "content": "Check refund for ORD-1001"}
  ],
  "temperature": 0.2,
  "max_tokens": 512,
  "stream": false,
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "get_order_details",
        "description": "Get order info",
        "parameters": {
          "type": "object",
          "properties": {"order_id": {"type": "string"}},
          "required": ["order_id"]
        }
      }
    }
  ],
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "refund_check",
      "schema": {
        "type": "object",
        "required": ["order_id", "refund_eligible"],
        "properties": {
          "order_id": {"type": "string"},
          "refund_eligible": {"type": "boolean"}
        }
      }
    }
  }
}
```

**Response Headers (Gateway Metadata):**
- `X-Tomato-Trace-Id`: `tr_...`
- `X-Tomato-Provider`: `openai` | `gemini` | `cache`
- `X-Tomato-Model`: resolved model name
- `X-Tomato-Cache`: `HIT` | `MISS` | `BYPASS`
- `X-Tomato-Fallback`: `true` | `false`
- `X-Tomato-Gateway-Overhead-Ms`: integer ms

**Non-Streaming Response (`200 OK`, `application/json`):**
Standard OpenAI `chat.completion` object with `id`, `object`, `created`, `model`, `choices` (`message.content` and/or `message.tool_calls`), and `usage` (`prompt_tokens`, `completion_tokens`, `total_tokens`).

**Streaming Response (`200 OK`, `text/event-stream` when `stream: true`):**
Standard OpenAI SSE frames:
```text
data: {"id":"chatcmpl_...","object":"chat.completion.chunk","created":1734880000,"model":"gemini-2.0-flash","choices":[{"index":0,"delta":{"role":"assistant","content":"Your"},"finish_reason":null}]}

data: {"id":"chatcmpl_...","object":"chat.completion.chunk","created":1734880000,"model":"gemini-2.0-flash","choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":18,"completion_tokens":12,"total_tokens":30}}

data: [DONE]
```

**Standard Error Responses:**
- `401 Unauthorized`: Missing, invalid, or revoked Bearer key (`{"error": {"message": "...", "type": "authentication_error", "code": "invalid_api_key"}}`).
- `400 Bad Request`: Blocked topic triggered (`{"error": {"message": "Request blocked by team topic policy: gambling", "type": "policy_violation", "code": "blocked_topic"}}`).
- `429 Too Many Requests`:
  - RPM exceeded (`code: "rate_limit_exceeded"`, includes `Retry-After` header).
  - Team INR or token budget exceeded (`code: "budget_exceeded"`).
- `502 / 503 Service Unavailable`: All upstream providers failed (`code: "provider_unavailable"`).

---

### 1.2 Automated Evaluation Hooks (`ENABLE_EVAL_TEST_HOOKS=true`)

When `ENABLE_EVAL_TEST_HOOKS` is `false`, both endpoints return `404 Not Found`.

#### Create Eval Team & Key
`POST /api/eval/team`

Request (all fields optional):
```json
{
  "rpm": 60,
  "budget_inr": 500,
  "blocked_topics": ["gambling"]
}
```
Response (`200 OK` / `201 Created`):
```json
{
  "api_key": "tomato_live_xxxxxxxxxxxxxxxx"
}
```
*(Creates an active team with default `CHEAPEST` policy, sets `rpm_limit`, `monthly_budget_inr`, and `blocked_topics`, and persists one active API key.)*

#### Discover Chaos-Testable Providers
`GET /api/eval/providers`

Response (`200 OK`):
```json
{
  "providers": ["openai", "gemini"]
}
```

---

## 2. Health & Control Plane Admin APIs (`/api/admin/*`)

| Method & Path | Purpose | Connected UI Screen |
|---|---|---|
| `GET /health` | Liveness + Postgres/Redis connectivity check | Infrastructure & Deployment |
| `GET /api/admin/health` | Detailed status of Gateway, Postgres, Redis, Trace Worker, Eval Worker, OpenAI, Gemini | `SystemHealthScreen` |
| `GET /api/admin/analytics/overview` | KPIs (total requests, spend INR, avg/p50/p95 latency, GW overhead p95, cache hit rate, error rate), 7d series, top teams | `DashboardScreen` |
| `GET /api/admin/teams` / `POST /api/admin/teams` / `PATCH /api/admin/teams/{id}` | List, create, update team limits/policy/blocked topics | `TeamsScreen`, `BudgetsScreen`, `GuardrailsScreen` |
| `GET /api/admin/keys` / `POST /api/admin/keys` / `POST /api/admin/keys/{id}/revoke` | List masked keys, generate new key (returns full secret once), revoke key | `ApiKeysScreen` |
| `GET /api/admin/providers` / `POST /api/admin/providers/{name}/circuit-breaker` | Provider health, rolling latency, circuit breaker state (`CLOSED`/`OPEN`/`HALF-OPEN`) & manual test toggle | `ProvidersScreen` |
| `GET /api/admin/cache` / `PUT /api/admin/cache/config` / `DELETE /api/admin/cache` / `DELETE /api/admin/cache/{id}` | Cache hit metrics, cached entries, threshold/TTL update, invalidate/flush | `CacheScreen` |
| `GET /api/admin/guardrails` / `PUT /api/admin/guardrails` | Global PII toggle rules & JSON repair retry config | `GuardrailsScreen` |
| `GET /api/admin/prompts` / `POST /api/admin/prompts` | List prompts & versions; create new prompt | `PromptRegistryScreen` |
| `POST /api/admin/prompts/{name}/versions` / `POST /api/admin/prompts/{name}/promote` | Add version `vN` (`{{variables}}`) and promote live version without deploy | `PromptRegistryScreen`, `EvaluationScreen` |
| `GET /api/admin/evals/datasets` / `GET /api/admin/evals/runs` / `POST /api/admin/evals/runs` | List datasets/runs; trigger background 2-prompt × 2-model comparison run | `EvaluationScreen` |
| `GET /api/admin/traces` / `GET /api/admin/traces/{id}` | Paginated traces with provider/team filters, p50/p95 summary, and 10-stage timeline | `TracesScreen` |
| `GET /api/admin/audit-logs` | Admin & system event log | `AuditLogsScreen` |
| `GET /api/admin/settings` | Masked provider credential status + active feature flags | `SettingsScreen` |

---

## 3. Reference Refund Agent API (`/api/agent/refund/*`)

| Method & Path | Purpose | Connected UI Screen |
|---|---|---|
| `POST /api/agent/refund/chat` | Accepts `{"message": "...", "history": [...]}` → executes Refund Agent using active `refund_resolution` prompt from Prompt Registry and calls `POST /v1/chat/completions` with mock order tools → returns assistant reply, tool call trace, and `trace_id` | `RefundAgentScreen` |
| `GET /api/agent/refund/orders` | Returns current mock orders (`ORD-1001`, `ORD-1002`, `ORD-1003`) | `RefundAgentScreen` |
