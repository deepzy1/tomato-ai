# Tomato AI Platform — Security Design

> **Scope:** API key security, secret management, PII redaction before provider & logs, team isolation, blocked-topic guardrails, and competition deployment safety.

---

## 1. API Key Lifecycle & Storage

- **Format:** `tomato_live_<24_random_urlsafe_chars>` (generated via Python `secrets.token_urlsafe(18)`).
- **One-Time Display:** The plaintext key is returned **only once** in the creation response (`POST /api/admin/keys` and `POST /api/eval/team`).
- **Hashing:** Persisted exclusively as `SHA-256(raw_key)` in `api_keys.key_hash` alongside a non-sensitive masked display prefix (`tomato_live_••••••••••9x2a`).
- **Hot-Path Validation:** Incoming `Authorization: Bearer <token>` is hashed in-memory (`SHA-256`), checked against Redis (`auth:key:{hash}`, 60s TTL), and on miss verified against PostgreSQL (`status == 'Active'`, not expired, team `status != 'Suspended'`).
- **Revocation:** Revoking a key updates Postgres `status = 'Revoked'` and immediately deletes `auth:key:{hash}` from Redis so subsequent requests fail with `401` immediately.

---

## 2. Secret Management & Git Hygiene

- **Zero Secrets in Repo:** `OPENAI_API_KEY`, `GEMINI_API_KEY`, `DATABASE_URL`, and `REDIS_URL` live strictly in `.env` (git-ignored) and hosting provider secret env vars.
- **`.env.example`:** Provided with placeholder values only.
- **Admin Settings Endpoint:** `GET /api/admin/settings` returns boolean configured status and last-4 masked previews only — never full secrets.
- **Pre-Commit Verification:** Before every push, scan `git diff` and `git log` for key prefixes (`sk-`, `AIza`, `tomato_live_`).

---

## 3. PII Redaction Pipeline (Mandatory M5)

PII redaction executes **synchronously on the gateway hot path BEFORE:**
1. Semantic cache embedding/lookup
2. Upstream provider API calls (`OpenAI` / `Gemini`)
3. Trace publication to Redis Streams / PostgreSQL

### Supported Patterns (Regex + Boundary Validation)

| PII Type | Pattern / Heuristic | Replacement Token |
|---|---|---|
| **Indian Phone Number** | `(?:\+91[\-\s]?|0)?[6-9]\d{9}\b` (plus 10-digit `\b\d{10}\b` fallback when not prefixed by `ORD-`) | `[PHONE_REDACTED]` |
| **Email Address** | `[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}` | `[EMAIL_REDACTED]` |
| **PAN Card** | `\b[A-Z]{5}[0-9]{4}[A-Z]\b` | `[PAN_REDACTED]` |
| **Aadhaar Number** | `\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b` | `[AADHAAR_REDACTED]` |

- **Order ID Safety:** Ensure `ORD-1001` is never mistakenly redacted as a phone/Aadhaar pattern; apply negative lookbehind or explicit Aadhaar spacing/digit constraints (`12` digits, starting `2-9`).
- **Response Redaction:** Also scan upstream responses before persisting `traces.response_redacted` to ensure zero accidental PII reflection in logs.
- **Trace Metadata:** `traces.pii_redacted = true` and `traces.redacted_types = ["PHONE", "PAN", ...]` are recorded without storing the original sensitive value anywhere.

---

## 4. Blocked-Topics Policy & JSON Schema Guardrail

- **Blocked Topics (Per Team):** Each team stores `blocked_topics: list[str]` (e.g., `["gambling", "violence"]`). On every request, user/system prompt text is normalized (lowercased, punctuation-stripped) and checked against the team's blocked topic terms and lightweight keyword expansions (e.g., `gambling` → `gambling`, `betting`, `casino`, `wager`, `satta`, `poker`). Matching requests fail fast with HTTP `400` (`code: "blocked_topic"`) before hitting cache or upstream providers.
- **JSON Schema Validation + 1 Repair Retry:** When `response_format` is `{"type": "json_schema", "json_schema": {"schema": ...}}` (or `json_object`), the gateway parses and validates the model output via `jsonschema.validate`. On failure, it triggers **at most 1** repair completion call instructing the provider to return strictly valid JSON matching the schema and validation error.

---

## 5. Multi-Tenant Team Isolation & Incognito Access

- **Team Isolation:** Rate limits (`rl:key:{key_id}`), budgets (`teams.current_spend_inr`), semantic cache (`WHERE team_id = :team_id`), and traces are partitioned by `team_id`.
- **Eval Test Hooks Guard:** `/api/eval/team` and `/api/eval/providers` are only mounted/active when `ENABLE_EVAL_TEST_HOOKS=true`.
- **Incognito Live Link Requirement:** Per the competition submission rules, the live web console and `/health` must load cleanly in an incognito browser without requiring login credentials. Sensitive destructive actions or provider credentials remain protected (provider keys never exposed to frontend; team API keys gated on Bearer auth).
