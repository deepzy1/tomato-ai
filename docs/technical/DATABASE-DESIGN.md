# Tomato AI Platform — Database Design

> **Engine:** PostgreSQL 16 with `pgvector` extension (`CREATE EXTENSION IF NOT EXISTS vector;`).  
> **Migrations:** Managed via Alembic (`backend/alembic/`).

---

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    TEAMS ||--o{ API_KEYS : owns
    TEAMS ||--o{ TRACES : generates
    TEAMS ||--o{ SEMANTIC_CACHE : isolates
    PROMPTS ||--o{ PROMPT_VERSIONS : has
    EVAL_DATASETS ||--o{ EVAL_RUNS : tests
    EVAL_RUNS ||--o{ EVAL_RESULTS : produces
    TEAMS ||--o{ AUDIT_LOGS : records
```

---

## 2. Tables & Schemas

### 2.1 `teams`
Stores tenant configuration, routing policies, budgets, and guardrails.
- `id`: `UUID` PK (also supports readable slug/short id or string `tm_...` — **Decision:** `VARCHAR(36)` PK supporting both seeded IDs like `tm_cs_01` and generated `tm_<hex>` IDs).
- `name`: `VARCHAR(120)` NOT NULL UNIQUE
- `description`: `TEXT` DEFAULT `''`
- `owner`: `VARCHAR(120)` DEFAULT `'Platform Admin'`
- `routing_policy`: `VARCHAR(32)` NOT NULL DEFAULT `'CHEAPEST'` (`CHEAPEST` | `FASTEST` | `BEST_QUALITY`)
- `rpm_limit`: `INTEGER` NOT NULL DEFAULT `60`
- `monthly_budget_inr`: `NUMERIC(12, 4)` NOT NULL DEFAULT `5000.0`
- `current_spend_inr`: `NUMERIC(12, 6)` NOT NULL DEFAULT `0.0`
- `token_budget`: `BIGINT` NOT NULL DEFAULT `10000000`
- `tokens_used`: `BIGINT` NOT NULL DEFAULT `0`
- `blocked_topics`: `JSONB` NOT NULL DEFAULT `'[]'` (list of strings, e.g. `["gambling"]`)
- `status`: `VARCHAR(24)` NOT NULL DEFAULT `'Active'` (`Active` | `Near Limit` | `Suspended`)
- `is_demo_seed`: `BOOLEAN` NOT NULL DEFAULT `false` (clearly separates seeded demo rows from live teams)
- `created_at`, `updated_at`: `TIMESTAMPTZ`

### 2.2 `api_keys`
Stores hashed Bearer credentials per team.
- `id`: `VARCHAR(36)` PK
- `team_id`: `VARCHAR(36)` FK → `teams.id` ON DELETE CASCADE
- `name`: `VARCHAR(120)` NOT NULL
- `key_hash`: `VARCHAR(64)` NOT NULL UNIQUE (`SHA-256` hex of raw `tomato_live_...` key)
- `key_prefix`: `VARCHAR(32)` NOT NULL (masked display string, e.g., `tomato_live_••••••9x2a`)
- `rpm_limit_override`: `INTEGER` NULL (falls back to `teams.rpm_limit` when null)
- `status`: `VARCHAR(20)` NOT NULL DEFAULT `'Active'` (`Active` | `Revoked`)
- `expires_at`: `TIMESTAMPTZ` NULL
- `last_used_at`: `TIMESTAMPTZ` NULL
- `request_count`: `BIGINT` NOT NULL DEFAULT `0`
- `created_at`: `TIMESTAMPTZ`
- **Indexes:** `idx_api_keys_hash` UNIQUE (`key_hash`), `idx_api_keys_team` (`team_id`).

### 2.3 `traces`
Asynchronous observability & billing ledger per request. **Never stores raw PII.**
- `id`: `VARCHAR(36)` PK (e.g. `tr_a1b2c3d4`)
- `team_id`: `VARCHAR(36)` FK → `teams.id`
- `api_key_id`: `VARCHAR(36)` NULL FK → `api_keys.id`
- `request_route`: `VARCHAR(64)` NOT NULL DEFAULT `'/v1/chat/completions'`
- `requested_model`: `VARCHAR(64)` NOT NULL
- `resolved_model`: `VARCHAR(64)` NOT NULL
- `provider`: `VARCHAR(32)` NOT NULL (`openai` | `gemini` | `cache` | `none`)
- `routing_policy`: `VARCHAR(32)` NOT NULL
- `input_tokens`: `INTEGER` NOT NULL DEFAULT `0`
- `output_tokens`: `INTEGER` NOT NULL DEFAULT `0`
- `cost_inr`: `NUMERIC(12, 6)` NOT NULL DEFAULT `0.0`
- `latency_ms`: `INTEGER` NOT NULL
- `gateway_overhead_ms`: `INTEGER` NOT NULL DEFAULT `0`
- `cache_hit`: `BOOLEAN` NOT NULL DEFAULT `false`
- `fallback_used`: `BOOLEAN` NOT NULL DEFAULT `false`
- `fallback_reason`: `TEXT` NULL
- `status_code`: `INTEGER` NOT NULL
- `error_code`: `VARCHAR(64)` NULL
- `pii_redacted`: `BOOLEAN` NOT NULL DEFAULT `false`
- `redacted_types`: `JSONB` NOT NULL DEFAULT `'[]'` (`["PHONE", "EMAIL"]`)
- `prompt_redacted`: `TEXT` NOT NULL (PII-stripped summary/snippet)
- `response_redacted`: `TEXT` NOT NULL (PII-stripped summary/snippet)
- `timeline_json`: `JSONB` NOT NULL DEFAULT `'[]'` (stage timings for Trace Inspector)
- `is_demo_seed`: `BOOLEAN` NOT NULL DEFAULT `false`
- `created_at`: `TIMESTAMPTZ` NOT NULL DEFAULT `NOW()`
- **Indexes:** `idx_traces_team_created` (`team_id`, `created_at DESC`), `idx_traces_created` (`created_at DESC`), `idx_traces_provider` (`provider`).

### 2.4 `semantic_cache`
Team-isolated vector cache entries.
- `id`: `UUID` PK
- `team_id`: `VARCHAR(36)` NOT NULL FK → `teams.id` ON DELETE CASCADE
- `query_text_redacted`: `TEXT` NOT NULL
- `prompt_context_hash`: `VARCHAR(64)` NOT NULL (hashes system prompt + resolved model/policy so prompt updates invalidate stale answers)
- `embedding`: `VECTOR(384)` NOT NULL (fixed dimension matching our embedder)
- `response_json`: `JSONB` NOT NULL (cached OpenAI-compatible completion payload)
- `model`: `VARCHAR(64)` NOT NULL
- `provider`: `VARCHAR(32)` NOT NULL
- `hit_count`: `INTEGER` NOT NULL DEFAULT `0`
- `created_at`: `TIMESTAMPTZ` NOT NULL DEFAULT `NOW()`
- `expires_at`: `TIMESTAMPTZ` NOT NULL
- **Indexes:** `idx_semcache_team_expires` (`team_id`, `expires_at`), `idx_semcache_embedding` (`ivfflat` or `hnsw` cosine ops `vector_cosine_ops`).

### 2.5 `prompts` & `prompt_versions`
Versioned prompt registry supporting zero-deploy promotion.
- `prompts`:
  - `id`: `VARCHAR(36)` PK
  - `name`: `VARCHAR(100)` NOT NULL UNIQUE (e.g. `refund_resolution`)
  - `description`: `TEXT`
  - `owner`: `VARCHAR(120)`
  - `production_version`: `VARCHAR(16)` NOT NULL DEFAULT `'v1'`
  - `status`: `VARCHAR(24)` NOT NULL DEFAULT `'Draft'` (`Draft` | `Production`)
  - `variables`: `JSONB` NOT NULL DEFAULT `'[]'`
  - `updated_at`, `created_at`: `TIMESTAMPTZ`
- `prompt_versions`:
  - `id`: `UUID` PK
  - `prompt_id`: `VARCHAR(36)` FK → `prompts.id` ON DELETE CASCADE
  - `version`: `VARCHAR(16)` NOT NULL (`v1`, `v2`, ...)
  - `summary`: `VARCHAR(255)`
  - `model`: `VARCHAR(64)` DEFAULT `'auto'`
  - `temperature`: `REAL` DEFAULT `0.2`
  - `system_template`: `TEXT` NOT NULL
  - `user_template`: `TEXT` NOT NULL
  - `created_at`: `TIMESTAMPTZ`
  - **Constraint:** UNIQUE (`prompt_id`, `version`).

### 2.6 `eval_datasets`, `eval_runs`, `eval_results`
Offline evaluation datasets and 2-prompt × 2-model comparison runs.
- `eval_datasets`:
  - `id`: `VARCHAR(36)` PK
  - `name`: `VARCHAR(120)` NOT NULL UNIQUE
  - `description`: `TEXT`
  - `items`: `JSONB` NOT NULL (list of `{input_vars, expected_keywords_or_json, expected_category}`)
  - `created_at`: `TIMESTAMPTZ`
- `eval_runs`:
  - `id`: `VARCHAR(36)` PK
  - `prompt_id`: `VARCHAR(36)` FK → `prompts.id`
  - `dataset_id`: `VARCHAR(36)` FK → `eval_datasets.id`
  - `versions`: `JSONB` NOT NULL (e.g. `["v1", "v2"]`)
  - `models`: `JSONB` NOT NULL (e.g. `["gpt-4o-mini", "gemini-2.0-flash"]`)
  - `status`: `VARCHAR(24)` NOT NULL (`queued` | `running` | `completed` | `failed`)
  - `summary_matrix`: `JSONB` NULL (4-row aggregated accuracy, avg_latency_ms, avg_cost_inr)
  - `created_at`, `completed_at`: `TIMESTAMPTZ`
- `eval_results`:
  - `id`: `UUID` PK
  - `eval_run_id`: `VARCHAR(36)` FK → `eval_runs.id` ON DELETE CASCADE
  - `version`: `VARCHAR(16)`
  - `model`: `VARCHAR(64)`
  - `case_index`: `INTEGER`
  - `passed`: `BOOLEAN`
  - `score`: `REAL`
  - `latency_ms`: `INTEGER`
  - `cost_inr`: `NUMERIC(12, 6)`
  - `output_snippet`: `TEXT`

### 2.7 `mock_orders`, `guardrail_settings`, `audit_logs`
- `mock_orders`:
  - `order_id`: `VARCHAR(32)` PK (`ORD-1001`, `ORD-1002`, `ORD-1003`)
  - `customer_name`: `VARCHAR(120)`
  - `item`: `VARCHAR(200)`
  - `amount_inr`: `NUMERIC(10, 2)`
  - `order_date`: `DATE`
  - `order_status`: `VARCHAR(40)`
  - `refund_status`: `VARCHAR(80)`
  - `eligible_for_new_refund`: `BOOLEAN`
  - `eta_days`: `VARCHAR(80)`
- `platform_settings`: Singleton row (`id = 1`) storing global `cache_enabled`, `cache_threshold`, `cache_ttl_minutes`, `pii_rules_json`, `json_repair_retries`.
- `audit_logs`: `id`, `actor`, `action`, `target`, `source_ip`, `created_at`.

---

## 3. Team Isolation & Demo vs. Live Data Separation
- **Team Isolation:** `api_keys.team_id`, `traces.team_id`, and `semantic_cache.team_id` are strictly scoped on every query. No cache or budget lookup ever crosses `team_id`.
- **Demo vs. Live Separation:** Seeded showcase records (to populate the Admin UI on first boot) are flagged with `is_demo_seed = true`. Analytics endpoints support `?include_demo=true|false` (defaulting to live + seeded for dashboard continuity, with a clear filter badge in UI, while eval/unit tests query strictly live records).
