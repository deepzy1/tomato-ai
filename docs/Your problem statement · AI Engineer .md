Your problem statement · AI Engineer · Scale
Tomato AI Platform: the LLM gateway 40 teams ship on
Overview
Tomato has 40 product teams calling 5 LLM providers directly. The bill is unpredictable. One provider outage took customer support down for 3 hours. Nobody knows which prompt version is live, and customer phone numbers leak into logs. Build Tomato's internal AI platform: an OpenAI-compatible gateway with routing, fallbacks, caching, guardrails, budgets, a prompt registry, evals and tracing. Then prove it by running a real agent on it.

Architecture expected (multiple services)
Gateway (data plane): OpenAI-compatible API, streaming and tool calls, on the hot path.

Control plane + admin UI: teams, API keys, budgets, routing policies, prompt registry.

Async trace pipeline: gateway → queue → trace store. Never blocks a request.

Eval runner: background jobs that compare prompt versions and models.

Reference app: a Tomato refund-resolution agent that only talks to LLMs through your gateway.

Tech stack
Any. Suggested: Go, Node or Python for the gateway; Postgres for the control plane; Redis for limits and cache; a vector store (pgvector, Qdrant) for the semantic cache; ClickHouse, Postgres or OpenSearch for traces; a queue (Redis Streams, Kafka, SQS). At least 2 real LLM providers.

Required contract
POST /v1/chat/completions (OpenAI-compatible, stream: true and tools supported), key in Authorization: Bearer. Chaos hook for our tests: the header X-Tomato-Chaos: fail-provider=<name> must make the gateway treat that provider as failing for that request.

Test hooks our automated tests use (keep them exactly; enable them with an env flag on your deployment):

POST /api/eval/team with optional {"rpm", "budget_inr", "blocked_topics"} creates a team with one key and returns {"api_key"}.
GET /api/eval/providers returns {"providers": ["<name>", ...]}: the names your chaos header accepts.
Any model name your gateway does not know (we send "model": "auto") must route by the team's policy.
Your GitHub repo must be public, created after the brief unlocks.

Core requirements
Mandatory

M1 Gateway: chat completions with streaming (SSE) and tool calls across at least 2 providers behind one API. Per-team API keys.

M2 Routing and resilience: per-route policy (cheapest, fastest, best quality). Automatic fallback on 429, 5xx and timeouts, with retries, backoff and a circuit breaker. With the chaos header on, requests must still succeed.

M3 Budgets and rate limits: per-team token and ₹ budgets, per-key requests per minute, clear 429s. Usage accounting matches provider token counts.

M4 Semantic cache: embedding-based, configurable similarity threshold and TTL, isolated per team, with a hit-rate metric.

M5 Guardrails: PII redaction (phone, email, Aadhaar and PAN patterns) before the provider and in logs. A blocked-topics policy. JSON-schema output validation with one automatic repair retry.

M6 Prompt registry and evals: versioned prompts with variables, eval datasets, and runs comparing prompt v1 versus v2 across 2 models on accuracy, latency and cost. Promote a version without a deploy.

M7 Observability: a trace per request (route, provider, tokens, ₹, latency, cache hit, fallback). A dashboard with p50 and p95 latency, error rate and spend by team.

M8 Reference agent: a refund agent with tools on a mock orders database, running through the gateway, with its traces visible.

Good to have

G1 Admin UI for teams, keys, budgets and policies.

G2 Load test: 50 concurrent streams, gateway overhead p95 under 50 ms (provider time excluded). Numbers in the README.

G3 Shadow traffic to a candidate model, with a comparison report.

Bonus
An MCP server over the platform ("which team spent the most yesterday?"). A/B routing with online metrics. PII detection for Hindi text.

Evaluation checklist
Area	What we look for	Points
Gateway API	OpenAI compatibility, streaming, tool calls	15
Routing and resilience	Policies, fallback, circuit breaker under our chaos tests	15
Budgets and limits	Correct accounting, enforcement, errors	10
Semantic cache	Hit rate, isolation, no wrong answers served	8
Guardrails	Redaction, policy, schema repair	12
Prompt registry and evals	Versioning, comparison runs, promotion	12
Observability	Async traces, dashboard, spend by team	10
Reference agent	Works end to end through the gateway	8
Engineering	Deployment, load test, docs, tests	10
Bonus	Any bonus feature, working live	+30
Walkthrough will ask about: where the hot path ends, how the circuit breaker opens and closes, how you stop the cache from serving a wrong answer, and what breaks first at 10x traffic.

Submit your project
Closes Sun 27 Dec, 11:59 PM IST. Links lock once you submit.

5 days 1 hr left
GitHub repository link *
https://github.com/your-username/your-repo
Public repo, created after 21 Dec, 12 AM.
Live link to your working solution *
https://your-app.vercel.app
Must work without you and stay up until 31 Jan.
What you built, in 3 lines *
What it does, how it's built, and what you'd do next.

The AI interview starts from this. 0/600
My repo is public and has a README.md and ARCHITECTURE.md. I built this myself and understand every line.
