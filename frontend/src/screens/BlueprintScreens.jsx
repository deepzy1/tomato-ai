import React, { useState } from 'react';
import { ArrowRight, Copy, Play } from 'lucide-react';
import { Badge, Button, Card, SectionHeader } from '../components/ui.jsx';

// ============================================================================
// SCREEN 15 — SYSTEM ARCHITECTURE BLUEPRINT
// ============================================================================

export function ArchitectureScreen({ navigate }) {
  return (
    <div className="space-y-5">
      <SectionHeader
        title="System Architecture"
        subtitle="Multi-service blueprint separating the synchronous hot path from asynchronous tracing and evaluations."
        actions={
          <Button variant="secondary" size="sm" onClick={() => navigate('api-docs')}>
            View API Contracts →
          </Button>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold text-[#D93636]">1. Synchronous Data Plane (Hot Path &lt; 50ms GW)</h3>
            <Badge variant="brand">FastAPI Gateway</Badge>
          </div>
          <div className="space-y-2 text-[12px]">
            {[
              'Client Apps & Refund Agent → POST /v1/chat/completions',
              'Auth & Team Identification (SHA-256 Bearer Key via Redis/PG cache)',
              'Rate Limit (Redis RPM) + Budget Check (INR / Tokens)',
              'Guardrails: PII Redaction (Phone/Email/Aadhaar/PAN) & Blocked Topics',
              'Semantic Cache Lookup (pgvector, isolated by team_id)',
              'Routing Policy (CHEAPEST/FASTEST/BEST_QUALITY) + Circuit Breaker',
              'Provider Adapters (OpenAI / Gemini) with SSE Streaming & Tool Calls',
              'JSON Schema Validation + 1 Automatic Repair Retry'
            ].map((step, i) => (
              <div key={i} className="p-2 rounded bg-[#FAFAFA] border border-[#E8E8E8] flex items-center gap-2">
                <span className="w-5 h-5 rounded-full bg-[#FFF1F1] text-[#D93636] text-[11px] font-bold flex items-center justify-center shrink-0">
                  {i + 1}
                </span>
                <span>{step}</span>
              </div>
            ))}
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[14px] font-semibold">2. Async Trace Pipeline (Non-Blocking)</h3>
              <Badge variant="info">Redis Streams → Worker</Badge>
            </div>
            <p className="text-[12px] text-[#737373]">
              Hot path ends as soon as the final SSE chunk is flushed. Trace payloads (already PII-redacted) are pushed to Redis Streams (`tomato:traces`) and persisted asynchronously by the Trace Worker into PostgreSQL.
            </p>
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              {['Gateway', 'XADD Redis Stream', 'Trace Worker', 'PostgreSQL Traces', 'Observability UI'].map((s, i, arr) => (
                <React.Fragment key={s}>
                  <span className="px-2 py-1 rounded bg-[#EFF6FF] border border-[#BFDBFE] text-[#1E40AF] font-medium">{s}</span>
                  {i < arr.length - 1 && <ArrowRight className="w-3 h-3 text-[#2563EB]" />}
                </React.Fragment>
              ))}
            </div>
          </Card>

          <Card className="p-4 space-y-2.5">
            <h3 className="text-[14px] font-semibold">3. Control Plane & Eval Runner</h3>
            <ul className="list-disc pl-4 text-[12px] text-[#525252] space-y-1">
              <li><strong>PostgreSQL + pgvector:</strong> Teams, hashed API keys, INR/token budgets, routing policies, versioned prompts, eval runs, semantic cache.</li>
              <li><strong>Redis:</strong> Sliding-window RPM rate limits, circuit-breaker counters, EWMA latency, Redis Streams.</li>
              <li><strong>Eval Runner:</strong> Background jobs comparing Prompt v1 vs v2 across 2 models on accuracy, latency, and ₹ cost.</li>
              <li><strong>Reference App:</strong> Refund Resolution Agent calling only POST /v1/chat/completions with mock_orders tools.</li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 16 — REQUIRED API CONTRACTS & TEST HOOKS
// ============================================================================

export function ApiContractsScreen({ notify }) {
  const origin = typeof window !== 'undefined' ? window.location.origin : 'https://your-app.example.com';

  const copy = (txt) => {
    navigator.clipboard?.writeText(txt);
    notify('Contract snippet copied.');
  };

  const contracts = [
    {
      title: '1. Main OpenAI-Compatible Gateway',
      endpoint: 'POST /v1/chat/completions',
      desc: 'Supports stream: true (SSE), tools, Authorization: Bearer <API_KEY>, and model: "auto" (routes via team policy).',
      snippet: `curl -X POST ${origin}/v1/chat/completions \\
  -H "Authorization: Bearer tomato_live_xxxxxxxxx" \\
  -H "Content-Type: application/json" \\
  -H "X-Tomato-Chaos: fail-provider=openai" \\
  -d '{"model":"auto","stream":true,"messages":[{"role":"user","content":"Where is my refund?"}]}'`
    },
    {
      title: '2. Automated Test Hook — Create Team',
      endpoint: 'POST /api/eval/team',
      desc: 'Enabled via ENABLE_EVAL_TEST_HOOKS=true. Accepts optional rpm, budget_inr, blocked_topics and returns {"api_key"}.',
      snippet: `// Request
{ "rpm": 60, "budget_inr": 500, "blocked_topics": ["gambling"] }

// Response
{ "api_key": "tomato_live_xxxxxxxxx" }`
    },
    {
      title: '3. Automated Test Hook — List Providers',
      endpoint: 'GET /api/eval/providers',
      desc: 'Returns exact provider names accepted by the X-Tomato-Chaos: fail-provider=<name> header.',
      snippet: `// Response
{ "providers": ["openai", "gemini"] }`
    }
  ];

  return (
    <div className="space-y-5 max-w-4xl">
      <SectionHeader
        title="API Contracts & Automated Eval Hooks"
        subtitle="Exact endpoint paths, headers, and JSON fields required for Round 2 automated verification."
      />
      {contracts.map((c) => (
        <Card key={c.title} className="p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold">{c.title}</h3>
            <Badge variant="brand">{c.endpoint}</Badge>
          </div>
          <p className="text-[12px] text-[#737373]">{c.desc}</p>
          <div className="relative">
            <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded p-3 overflow-x-auto">
              {c.snippet}
            </pre>
            <button
              onClick={() => copy(c.snippet)}
              className="absolute top-2 right-2 p-1.5 bg-white border border-[#E0E0E0] rounded text-[#525252] hover:text-[#D93636]"
            >
              <Copy className="w-3.5 h-3.5" />
            </button>
          </div>
        </Card>
      ))}
    </div>
  );
}

// ============================================================================
// SCREEN 17 — BONUS LABS (Optional Preview)
// ============================================================================

export function BonusLabsScreen({ notify }) {
  const [tab, setTab] = useState('mcp');
  const [mcpResult, setMcpResult] = useState(null);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Bonus Capabilities (Preview Labs)"
        subtitle="Separated from mandatory M1–M8 features: MCP Server, Shadow Traffic, and A/B Routing."
      />

      <div className="flex border-b border-[#E8E8E8] gap-5 text-[13px]">
        {[
          { id: 'mcp', label: 'MCP Server Tools' },
          { id: 'shadow', label: 'Shadow Traffic (G3)' },
          { id: 'ab', label: 'A/B Routing Experiments' }
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`pb-2.5 font-medium border-b-2 ${
              tab === t.id ? 'border-[#D93636] text-[#D93636]' : 'border-transparent text-[#737373]'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'mcp' && (
        <Card className="p-4 space-y-3 max-w-2xl">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-[14px] font-semibold font-mono">which_team_spent_the_most_yesterday</h3>
              <p className="text-[12px] text-[#737373]">Preview tool concept querying platform usage analytics over Tomato AI.</p>
            </div>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                setMcpResult({
                  tool: 'which_team_spent_the_most_yesterday',
                  top_team: 'Customer Support',
                  spend_inr: 1940.5,
                  requests: 71200,
                  primary_provider: 'gemini'
                });
                notify('Preview MCP tool executed.');
              }}
            >
              <Play className="w-3.5 h-3.5" /> Test Tool
            </Button>
          </div>
          {mcpResult && (
            <pre className="text-[12px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded p-3">
              {JSON.stringify(mcpResult, null, 2)}
            </pre>
          )}
        </Card>
      )}

      {tab === 'shadow' && (
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold">Shadow Traffic Mirroring (Concept Preview)</h3>
            <Badge variant="info">Non-Blocking · Customer Never Sees Candidate</Badge>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
            <div className="p-3 border border-[#E8E8E8] rounded bg-[#FAFAFA]">
              <div className="font-semibold">Production: gpt-4o-mini</div>
              <div className="text-[#737373] mt-1">Avg Latency: 760 ms · Avg Cost: ₹0.08/req</div>
            </div>
            <div className="p-3 border border-[#FAD4D4] rounded bg-[#FFF1F1]/40">
              <div className="font-semibold text-[#D93636]">Candidate (Shadow): gemini-2.0-flash</div>
              <div className="text-[#737373] mt-1">Avg Latency: 640 ms (-15.8%) · Avg Cost: ₹0.04/req (-50%)</div>
            </div>
          </div>
        </Card>
      )}

      {tab === 'ab' && (
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-[14px] font-semibold">Experiment: Refund Triage 50/50 Split (Concept Preview)</h3>
            <Badge variant="neutral">Preview</Badge>
          </div>
          <div className="text-[12px] text-[#525252]">
            Variant A (50%): <strong>gpt-4o-mini</strong> · 90.4% resolution · 780ms · ₹0.08<br />
            Variant B (50%): <strong>gemini-2.0-flash</strong> · 89.8% resolution · 650ms · ₹0.04
          </div>
        </Card>
      )}
    </div>
  );
}
