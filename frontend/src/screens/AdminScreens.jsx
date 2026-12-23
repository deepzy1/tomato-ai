import React, { useState, useEffect, useCallback } from 'react';
import {
  Activity,
  Terminal,
  Plus,
  Server,
  Users,
  Key,
  FileText,
  Bot,
  X,
  AlertTriangle,
  Copy,
  ArrowRight,
  Trash2,
  RefreshCw
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend
} from 'recharts';
import { api } from '../api/client.js';
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
  SectionHeader
} from '../components/ui.jsx';

// ============================================================================
// SCREEN 01 — OVERVIEW DASHBOARD
// ============================================================================

export function DashboardScreen({ dateRange, includeDemo, setIncludeDemo, navigate, onSelectTeam }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const days = dateRange === 'Last 24 hours' ? 1 : dateRange === 'Last 30 days' ? 30 : 7;

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getOverview({ includeDemo, days });
      setData(res);
    } catch (err) {
      setError(err.message || 'Failed to load dashboard overview');
    } finally {
      setLoading(false);
    }
  }, [includeDemo, days]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const ov = data?.overview || {};
  const timeseries = data?.timeseries || [];
  const topTeams = data?.top_teams || [];
  const providers = data?.providers || [];
  const recentActivity = data?.recent_activity || [];

  const volumeData = timeseries.map((p) => ({
    day: p.date ? p.date.slice(5) : '',
    total: p.requests || 0,
    success: Math.max(0, (p.requests || 0) - (p.errors || 0)),
    failed: p.errors || 0
  }));

  const spendData = timeseries.map((p) => ({
    day: p.date ? p.date.slice(5) : '',
    openai: Number((p.openai_cost_inr || 0).toFixed(4)),
    gemini: Number((p.gemini_cost_inr || 0).toFixed(4))
  }));

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Overview"
        subtitle="Monitor your AI infrastructure, spending, model performance and operational health."
        actions={
          <>
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[#525252] bg-white border border-[#E8E8E8] rounded-md px-2.5 py-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeDemo}
                onChange={(e) => setIncludeDemo(e.target.checked)}
                className="accent-[#D93636]"
              />
              <span>Include Seeded Teams</span>
            </label>
            <Button variant="secondary" size="sm" onClick={loadOverview} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('traces')}>
              <Activity className="w-3.5 h-3.5" /> View Traces
            </Button>
            <Button variant="secondary" size="sm" onClick={() => navigate('playground')}>
              <Terminal className="w-3.5 h-3.5" /> Test Gateway
            </Button>
            <Button variant="primary" size="sm" onClick={() => navigate('teams')}>
              <Plus className="w-3.5 h-3.5" /> Create Team
            </Button>
          </>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadOverview} />}

      {loading && !data ? (
        <LoadingState label="Loading live dashboard metrics from PostgreSQL..." />
      ) : (
        <>
          {/* 5 KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
            <KpiCard
              label="Total Requests"
              value={(ov.total_requests || 0).toLocaleString('en-IN')}
              subtext={`${ov.live_trace_count || 0} live · ${ov.demo_trace_count || 0} seeded`}
              onClick={() => navigate('traces')}
            />
            <KpiCard
              label="Total AI Spend"
              value={`₹${Number(ov.total_cost_inr || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`}
              subtext={`Across ${topTeams.length} teams`}
              onClick={() => navigate('budgets')}
            />
            <KpiCard
              label="Average Latency"
              value={`${ov.avg_latency_ms || 0} ms`}
              subtext={`p50: ${ov.p50_latency_ms || 0} ms · p95: ${ov.p95_latency_ms || 0} ms · GW: ${ov.p95_gateway_overhead_ms || 0} ms`}
              onClick={() => navigate('traces')}
            />
            <KpiCard
              label="Cache Hit Rate"
              value={`${((ov.cache_hit_rate || 0) * 100).toFixed(1)}%`}
              subtext={`${ov.cache_hits || 0} semantic cache hits`}
              onClick={() => navigate('cache')}
            />
            <KpiCard
              label="Error Rate"
              value={`${((ov.error_rate || 0) * 100).toFixed(2)}%`}
              subtext={`${ov.fallback_count || 0} auto-fallbacks · ${ov.pii_redacted_count || 0} PII redactions`}
              onClick={() => navigate('providers')}
            />
          </div>

          {/* Charts Row */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="p-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <h2 className="text-[14px] font-semibold text-[#252525]">Request Volume</h2>
                  <p className="text-[12px] text-[#737373]">Daily total, successful, and failed gateway requests</p>
                </div>
                <Badge variant="success">Live PostgreSQL</Badge>
              </div>
              {volumeData.length === 0 ? (
                <div className="h-56 flex items-center justify-center text-[12px] text-[#737373]">
                  No trace traffic recorded in this window yet. Send a request in Playground or Refund Agent!
                </div>
              ) : (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={volumeData} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#F0F0F0" />
                      <XAxis dataKey="day" tick={{ fontSize: 11, fill: '#737373' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#737373' }} />
                      <Tooltip contentStyle={{ fontSize: 12, borderRadius: 6, border: '1px solid #E8E8E8' }} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="total" name="Total" stroke="#252525" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="success" name="Successful" stroke="#16803C" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="failed" name="Failed" stroke="#D93636" strokeWidth={1.5} dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <h2 className="text-[14px] font-semibold text-[#252525]">AI Spending (INR)</h2>
                  <p className="text-[12px] text-[#737373]">Daily provider-wise spend across OpenAI and Google Gemini</p>
                </div>
                <Badge variant="neutral">₹{Number(ov.total_cost_inr || 0).toFixed(4)} Total</Badge>
              </div>
              {spendData.length === 0 ? (
                <div className="h-56 flex items-center justify-center text-[12px] text-[#737373]">
                  No provider spend recorded in this window yet.
                </div>
              ) : (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={spendData} margin={{ top: 5, right: 10, left: -15, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#F0F0F0" />
                      <XAxis dataKey="day" tick={{ fontSize: 11, fill: '#737373' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#737373' }} tickFormatter={(v) => `₹${v}`} />
                      <Tooltip contentStyle={{ fontSize: 12, borderRadius: 6, border: '1px solid #E8E8E8' }} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="openai" name="OpenAI (₹)" stackId="a" fill="#D93636" />
                      <Bar dataKey="gemini" name="Google Gemini (₹)" stackId="a" fill="#525252" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          {/* Provider Health + Quick Actions */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            {providers.map((p) => (
              <Card key={p.name} className="p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Server className="w-4 h-4 text-[#252525]" />
                    <span className="text-[14px] font-semibold">{p.display_name}</span>
                  </div>
                  <Badge
                    variant={
                      p.circuit_breaker === 'CLOSED'
                        ? p.configured
                          ? 'success'
                          : 'warning'
                        : 'error'
                    }
                  >
                    {p.configured ? (p.circuit_breaker === 'CLOSED' ? 'Operational' : p.circuit_breaker) : 'Key Missing'}
                  </Badge>
                </div>
                <div className="grid grid-cols-2 gap-3 mt-4 text-[12px]">
                  <div>
                    <div className="text-[#737373]">Availability</div>
                    <div className="font-semibold text-[#252525] mt-0.5">{p.availability_pct}%</div>
                  </div>
                  <div>
                    <div className="text-[#737373]">Avg Latency</div>
                    <div className="font-semibold text-[#252525] mt-0.5">{p.avg_latency_ms} ms</div>
                  </div>
                </div>
                <div className="mt-3 pt-3 border-t border-[#F0F0F0] flex items-center justify-between text-[11px] text-[#737373]">
                  <span>Circuit Breaker: {p.circuit_breaker}</span>
                  <button onClick={() => navigate('providers')} className="text-[#D93636] font-medium hover:underline">
                    Configure →
                  </button>
                </div>
              </Card>
            ))}

            <Card className="p-4">
              <h3 className="text-[14px] font-semibold text-[#252525] mb-3">Quick Actions</h3>
              <div className="grid grid-cols-2 gap-2">
                <Button variant="secondary" size="sm" onClick={() => navigate('teams')} className="justify-start">
                  <Users className="w-3.5 h-3.5 text-[#D93636]" /> Create Team
                </Button>
                <Button variant="secondary" size="sm" onClick={() => navigate('keys')} className="justify-start">
                  <Key className="w-3.5 h-3.5 text-[#D93636]" /> Generate Key
                </Button>
                <Button variant="secondary" size="sm" onClick={() => navigate('playground')} className="justify-start">
                  <Terminal className="w-3.5 h-3.5 text-[#D93636]" /> Test Gateway
                </Button>
                <Button variant="secondary" size="sm" onClick={() => navigate('prompts')} className="justify-start">
                  <FileText className="w-3.5 h-3.5 text-[#D93636]" /> Create Prompt
                </Button>
                <Button variant="secondary" size="sm" onClick={() => navigate('agent')} className="justify-start col-span-2">
                  <Bot className="w-3.5 h-3.5 text-[#D93636]" /> Launch Refund Resolution Agent
                </Button>
              </div>
            </Card>
          </div>

          {/* Top Teams Table + Recent Activity */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <Card className="lg:col-span-2 overflow-hidden">
              <div className="px-4 py-3 border-b border-[#E8E8E8] flex items-center justify-between">
                <h2 className="text-[14px] font-semibold text-[#252525]">Top Teams by Spending</h2>
                <button onClick={() => navigate('budgets')} className="text-[12px] text-[#D93636] font-medium hover:underline">
                  View all budgets
                </button>
              </div>
              {topTeams.length === 0 ? (
                <div className="p-6 text-center text-[12px] text-[#737373]">No teams found.</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse">
                    <thead>
                      <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                        <th className="py-2.5 px-4">Team</th>
                        <th className="py-2.5 px-4">Live Reqs</th>
                        <th className="py-2.5 px-4">Tokens</th>
                        <th className="py-2.5 px-4">Spend</th>
                        <th className="py-2.5 px-4">Budget Used</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
                      {topTeams.slice(0, 6).map((t) => {
                        const pct = t.monthly_budget_inr > 0 ? Math.round((t.current_spend_inr / t.monthly_budget_inr) * 100) : 0;
                        return (
                          <tr
                            key={t.team_id}
                            onClick={() => onSelectTeam(t.team_id)}
                            className="hover:bg-[#FAFAFA] cursor-pointer"
                          >
                            <td className="py-2.5 px-4 font-medium text-[#252525]">{t.team_name}</td>
                            <td className="py-2.5 px-4 text-[#525252]">{t.request_count.toLocaleString('en-IN')}</td>
                            <td className="py-2.5 px-4 text-[#525252]">{t.tokens_used.toLocaleString('en-IN')}</td>
                            <td className="py-2.5 px-4 font-medium">₹{t.current_spend_inr.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</td>
                            <td className="py-2.5 px-4">
                              <div className="flex items-center gap-2">
                                <div className="w-20 h-1.5 bg-[#EFEFEF] rounded-full overflow-hidden">
                                  <div
                                    className={`h-full rounded-full ${
                                      pct >= 80 ? 'bg-[#D93636]' : pct >= 60 ? 'bg-[#D97706]' : 'bg-[#16803C]'
                                    }`}
                                    style={{ width: `${Math.min(pct, 100)}%` }}
                                  />
                                </div>
                                <span className="text-[12px] text-[#525252]">{pct}%</span>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            <Card className="p-4">
              <h2 className="text-[14px] font-semibold text-[#252525] mb-3">Recent Platform Activity</h2>
              {recentActivity.length === 0 ? (
                <div className="text-[12px] text-[#737373] py-6 text-center">No recent audit events recorded.</div>
              ) : (
                <div className="space-y-3 text-[12px]">
                  {recentActivity.map((ev) => (
                    <div key={ev.id} className="flex items-start justify-between gap-2 pb-2.5 border-b border-[#F2F2F2] last:border-0 last:pb-0">
                      <div className="min-w-0">
                        <div className="font-medium text-[#252525] truncate">{ev.action}</div>
                        <div className="text-[#737373] mt-0.5 truncate">{ev.actor} · {ev.target}</div>
                      </div>
                      <span className="text-[11px] text-[#737373] shrink-0">
                        {ev.created_at ? ev.created_at.slice(11, 16) : ''}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 03 — TEAMS MANAGEMENT (List + Create Modal + Detail View)
// ============================================================================

export function TeamsScreen({
  teams,
  teamsLoading,
  teamsError,
  onReloadTeams,
  apiKeys,
  selectedTeamId,
  setSelectedTeamId,
  notify
}) {
  const [showModal, setShowModal] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [detailTab, setDetailTab] = useState('overview');
  const [form, setForm] = useState({
    name: '',
    description: '',
    owner: '',
    rpm_limit: 120,
    token_budget: 10000000,
    monthly_budget_inr: 10000,
    blockedTopics: 'gambling, violence',
    routing_policy: 'CHEAPEST'
  });

  const activeTeam = teams.find((t) => t.id === selectedTeamId);

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!form.name.trim()) return;
    setSubmitting(true);
    try {
      const created = await api.createTeam({
        name: form.name.trim(),
        description: form.description || 'Internal Tomato product team.',
        owner: form.owner || 'Platform Admin',
        rpm_limit: Number(form.rpm_limit) || 60,
        token_budget: Number(form.token_budget) || 5000000,
        monthly_budget_inr: Number(form.monthly_budget_inr) || 5000,
        routing_policy: form.routing_policy,
        blocked_topics: form.blockedTopics
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean)
      });
      await onReloadTeams();
      setShowModal(false);
      setForm({
        name: '',
        description: '',
        owner: '',
        rpm_limit: 120,
        token_budget: 10000000,
        monthly_budget_inr: 10000,
        blockedTopics: 'gambling, violence',
        routing_policy: 'CHEAPEST'
      });
      notify(`Team "${created.name}" created with policy ${created.routing_policy}.`);
    } catch (err) {
      notify(err.message || 'Failed to create team', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  if (activeTeam) {
    const teamKeys = apiKeys.filter((k) => k.team_id === activeTeam.id);
    const pct =
      activeTeam.monthly_budget_inr > 0
        ? Math.round((activeTeam.current_spend_inr / activeTeam.monthly_budget_inr) * 100)
        : 0;
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2 text-[12px] text-[#737373]">
          <button onClick={() => setSelectedTeamId(null)} className="hover:text-[#D93636] font-medium">
            ← Back to Teams
          </button>
          <span>/</span>
          <span className="text-[#252525] font-medium">{activeTeam.name}</span>
        </div>

        <SectionHeader
          title={activeTeam.name}
          subtitle={`${activeTeam.description || 'Team workspace'} · Owner: ${activeTeam.owner} · ID: ${activeTeam.id}`}
          actions={
            <div className="flex items-center gap-2">
              <Badge variant={activeTeam.is_demo_seed ? 'neutral' : 'info'}>
                {activeTeam.is_demo_seed ? 'Seeded Demo' : 'Live Team'}
              </Badge>
              <Badge variant={activeTeam.status === 'Active' ? 'success' : activeTeam.status === 'Suspended' ? 'error' : 'warning'}>
                {activeTeam.status}
              </Badge>
            </div>
          }
        />

        <div className="flex border-b border-[#E8E8E8] gap-5 text-[13px] overflow-x-auto">
          {['overview', 'keys', 'budgets', 'routing'].map((tab) => (
            <button
              key={tab}
              onClick={() => setDetailTab(tab)}
              className={`pb-2.5 font-medium capitalize border-b-2 whitespace-nowrap ${
                detailTab === tab
                  ? 'border-[#D93636] text-[#D93636]'
                  : 'border-transparent text-[#737373] hover:text-[#252525]'
              }`}
            >
              {tab === 'keys' ? 'API Keys' : tab === 'routing' ? 'Routing Policy' : tab}
            </button>
          ))}
        </div>

        {detailTab === 'overview' && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3.5">
            <KpiCard label="Recorded Traces" value={(activeTeam.request_count || 0).toLocaleString('en-IN')} />
            <KpiCard
              label="Current Spend"
              value={`₹${activeTeam.current_spend_inr.toLocaleString('en-IN')}`}
              subtext={`of ₹${activeTeam.monthly_budget_inr.toLocaleString('en-IN')} (${pct}%)`}
            />
            <KpiCard label="Rate Limit" value={`${activeTeam.rpm_limit} RPM`} subtext="Per-key enforcement" />
            <KpiCard label="Routing Policy" value={activeTeam.routing_policy} subtext="Applied to model: auto" />
          </div>
        )}

        {detailTab === 'keys' && (
          <Card className="p-4">
            <h3 className="text-[13px] font-semibold mb-3">Team API Keys ({teamKeys.length})</h3>
            {teamKeys.length === 0 ? (
              <p className="text-[12px] text-[#737373]">No API keys generated for this team yet.</p>
            ) : (
              <div className="space-y-2">
                {teamKeys.map((k) => (
                  <div key={k.id} className="flex items-center justify-between p-2.5 border border-[#E8E8E8] rounded-md text-[12px]">
                    <div>
                      <div className="font-medium">{k.name}</div>
                      <div className="font-mono text-[#737373]">{k.key_prefix}</div>
                    </div>
                    <Badge variant={k.status === 'Active' ? 'success' : 'error'}>{k.status}</Badge>
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}

        {detailTab === 'budgets' && (
          <Card className="p-4 max-w-lg space-y-3">
            <h3 className="text-[13px] font-semibold">Team Budget & Limits</h3>
            <div className="text-[12px] space-y-2">
              <div className="flex justify-between">
                <span className="text-[#737373]">Monthly INR Cap</span>
                <span className="font-medium">₹{activeTeam.monthly_budget_inr.toLocaleString('en-IN')}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#737373]">Token Budget</span>
                <span className="font-medium">{(activeTeam.token_budget / 1000000).toFixed(1)}M tokens</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#737373]">Blocked Topics</span>
                <span className="font-medium">{(activeTeam.blocked_topics || []).join(', ') || 'None'}</span>
              </div>
            </div>
          </Card>
        )}

        {detailTab === 'routing' && (
          <Card className="p-4 max-w-lg space-y-3">
            <h3 className="text-[13px] font-semibold">Active Routing Policy</h3>
            <select
              value={activeTeam.routing_policy}
              onChange={async (e) => {
                const nextPolicy = e.target.value;
                try {
                  await api.updateTeam(activeTeam.id, { routing_policy: nextPolicy });
                  await onReloadTeams();
                  notify(`Updated ${activeTeam.name} routing policy to ${nextPolicy}.`);
                } catch (err) {
                  notify(err.message || 'Failed updating routing policy', 'error');
                }
              }}
              className="w-full text-[13px] border border-[#E0E0E0] rounded-md px-3 py-2 bg-white"
            >
              <option value="CHEAPEST">CHEAPEST — Lowest-cost eligible model</option>
              <option value="FASTEST">FASTEST — Lowest measured EWMA latency</option>
              <option value="BEST_QUALITY">BEST_QUALITY — Highest capability model</option>
            </select>
          </Card>
        )}
      </div>
    );
  }

  const totalTeams = teams.length;
  const activeCount = teams.filter((t) => t.status === 'Active').length;
  const suspendedCount = teams.filter((t) => t.status === 'Suspended').length;
  const nearLimitCount = teams.filter(
    (t) => t.monthly_budget_inr > 0 && t.current_spend_inr / t.monthly_budget_inr >= 0.8
  ).length;

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Teams"
        subtitle="Manage internal teams, routing policies, and access limits in PostgreSQL."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={onReloadTeams} disabled={teamsLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${teamsLoading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
            <Button variant="primary" size="sm" onClick={() => setShowModal(true)}>
              <Plus className="w-3.5 h-3.5" /> Create Team
            </Button>
          </>
        }
      />

      {teamsError && <ErrorBanner message={teamsError} onRetry={onReloadTeams} />}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Teams" value={totalTeams} subtext="Seeded + live teams in DB" />
        <KpiCard label="Active Teams" value={activeCount} />
        <KpiCard label="Suspended Teams" value={suspendedCount} subtext="Budget / policy suspended" />
        <KpiCard label="Teams Near Budget Limit" value={nearLimitCount} subtext=">=80% monthly spend" />
      </div>

      {teamsLoading && teams.length === 0 ? (
        <LoadingState label="Loading teams..." />
      ) : teams.length === 0 ? (
        <EmptyState
          title="No teams found"
          description="Create your first team to issue Bearer API keys and enforce INR budgets."
          action={
            <Button variant="primary" size="sm" onClick={() => setShowModal(true)}>
              <Plus className="w-3.5 h-3.5" /> Create Team
            </Button>
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Team Name</th>
                  <th className="py-2.5 px-4">Origin</th>
                  <th className="py-2.5 px-4">Owner</th>
                  <th className="py-2.5 px-4">Keys</th>
                  <th className="py-2.5 px-4">Policy</th>
                  <th className="py-2.5 px-4">Monthly Budget</th>
                  <th className="py-2.5 px-4">Current Spend</th>
                  <th className="py-2.5 px-4">Status</th>
                  <th className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
                {teams.map((t) => (
                  <tr key={t.id} className="hover:bg-[#FAFAFA]">
                    <td className="py-2.5 px-4 font-medium text-[#252525]">{t.name}</td>
                    <td className="py-2.5 px-4">
                      <Badge variant={t.is_demo_seed ? 'neutral' : 'info'}>
                        {t.is_demo_seed ? 'Demo Seed' : 'Live'}
                      </Badge>
                    </td>
                    <td className="py-2.5 px-4 text-[#525252]">{t.owner}</td>
                    <td className="py-2.5 px-4">{t.api_keys_count}</td>
                    <td className="py-2.5 px-4 font-mono text-[11px]">{t.routing_policy}</td>
                    <td className="py-2.5 px-4">₹{t.monthly_budget_inr.toLocaleString('en-IN')}</td>
                    <td className="py-2.5 px-4 font-medium">₹{t.current_spend_inr.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</td>
                    <td className="py-2.5 px-4">
                      <Badge variant={t.status === 'Active' ? 'success' : t.status === 'Suspended' ? 'error' : 'warning'}>
                        {t.status}
                      </Badge>
                    </td>
                    <td className="py-2.5 px-4 text-right">
                      <button
                        onClick={() => setSelectedTeamId(t.id)}
                        className="text-[12px] font-medium text-[#D93636] hover:underline"
                      >
                        Inspect →
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-lg p-5">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-[15px] font-semibold text-[#252525]">Create New Team</h3>
              <button onClick={() => setShowModal(false)} className="text-[#737373] hover:text-[#252525]">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreate} className="space-y-3 text-[12px]">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Team Name *</label>
                  <input
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g. Payments Risk"
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Team Owner</label>
                  <input
                    value={form.owner}
                    onChange={(e) => setForm({ ...form, owner: e.target.value })}
                    placeholder="e.g. Nisha Gupta"
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div>
                <label className="block font-medium text-[#525252] mb-1">Description</label>
                <input
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  placeholder="Primary AI workloads for this team"
                  className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block font-medium text-[#525252] mb-1">RPM Limit</label>
                  <input
                    type="number"
                    value={form.rpm_limit}
                    onChange={(e) => setForm({ ...form, rpm_limit: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">INR Budget (₹)</label>
                  <input
                    type="number"
                    value={form.monthly_budget_inr}
                    onChange={(e) => setForm({ ...form, monthly_budget_inr: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Routing Policy</label>
                  <select
                    value={form.routing_policy}
                    onChange={(e) => setForm({ ...form, routing_policy: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2 py-1.5 bg-white"
                  >
                    <option value="CHEAPEST">CHEAPEST</option>
                    <option value="FASTEST">FASTEST</option>
                    <option value="BEST_QUALITY">BEST_QUALITY</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block font-medium text-[#525252] mb-1">Blocked Topics (comma-separated)</label>
                <input
                  value={form.blockedTopics}
                  onChange={(e) => setForm({ ...form, blockedTopics: e.target.value })}
                  className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                />
              </div>
              <div className="flex justify-end gap-2 pt-3 border-t border-[#F0F0F0]">
                <Button variant="secondary" size="sm" onClick={() => setShowModal(false)}>Cancel</Button>
                <Button variant="primary" size="sm" type="submit" disabled={submitting}>
                  {submitting ? 'Creating...' : 'Create Team'}
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 04 — API KEY MANAGEMENT
// ============================================================================

export function ApiKeysScreen({
  apiKeys,
  keysLoading,
  keysError,
  onReloadKeys,
  teams,
  onSessionKeyCreated,
  notify,
  setConfirmDialog
}) {
  const [showModal, setShowModal] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [generatedKey, setGeneratedKey] = useState(null);
  const [form, setForm] = useState({ name: '', team_id: teams[0]?.id || '', expires_in_days: 90 });

  useEffect(() => {
    if (!form.team_id && teams.length > 0) {
      setForm((prev) => ({ ...prev, team_id: teams[0].id }));
    }
  }, [teams, form.team_id]);

  const handleGenerate = async (e) => {
    e.preventDefault();
    if (!form.name.trim() || !form.team_id) return;
    setSubmitting(true);
    try {
      const created = await api.createKey({
        name: form.name.trim(),
        team_id: form.team_id,
        expires_in_days: form.expires_in_days ? Number(form.expires_in_days) : null
      });
      setGeneratedKey(created.api_key);
      if (onSessionKeyCreated) {
        onSessionKeyCreated({
          id: created.id,
          name: created.name,
          team_id: created.team_id,
          secret: created.api_key
        });
      }
      await onReloadKeys();
      setForm({ name: '', team_id: teams[0]?.id || '', expires_in_days: 90 });
      notify('API key created and persisted (hashed with SHA-256).');
    } catch (err) {
      notify(err.message || 'Failed generating API key', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="API Keys"
        subtitle="Create, rotate and revoke SHA-256 hashed Bearer credentials for internal applications."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={onReloadKeys} disabled={keysLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${keysLoading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
            <Button variant="primary" size="sm" onClick={() => { setGeneratedKey(null); setShowModal(true); }}>
              <Plus className="w-3.5 h-3.5" /> Generate API Key
            </Button>
          </>
        }
      />

      {keysError && <ErrorBanner message={keysError} onRetry={onReloadKeys} />}

      {keysLoading && apiKeys.length === 0 ? (
        <LoadingState label="Loading API keys..." />
      ) : apiKeys.length === 0 ? (
        <EmptyState
          title="No API keys yet"
          description="Generate a Bearer key to authenticate POST /v1/chat/completions requests."
          action={
            <Button variant="primary" size="sm" onClick={() => { setGeneratedKey(null); setShowModal(true); }}>
              <Plus className="w-3.5 h-3.5" /> Generate API Key
            </Button>
          }
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Key Name</th>
                  <th className="py-2.5 px-4">Team</th>
                  <th className="py-2.5 px-4">Key Prefix</th>
                  <th className="py-2.5 px-4">Created</th>
                  <th className="py-2.5 px-4">Last Used</th>
                  <th className="py-2.5 px-4">Requests</th>
                  <th className="py-2.5 px-4">Status</th>
                  <th className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
                {apiKeys.map((k) => (
                  <tr key={k.id} className="hover:bg-[#FAFAFA]">
                    <td className="py-2.5 px-4 font-medium text-[#252525]">{k.name}</td>
                    <td className="py-2.5 px-4 text-[#525252]">{k.team_name}</td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-[#525252]">{k.key_prefix}</td>
                    <td className="py-2.5 px-4 text-[#737373]">{k.created_at ? k.created_at.slice(0, 10) : '—'}</td>
                    <td className="py-2.5 px-4 text-[#737373]">{k.last_used_at ? k.last_used_at.slice(0, 16).replace('T', ' ') : 'Never'}</td>
                    <td className="py-2.5 px-4">{(k.request_count || 0).toLocaleString('en-IN')}</td>
                    <td className="py-2.5 px-4">
                      <Badge variant={k.status === 'Active' ? 'success' : 'error'}>{k.status}</Badge>
                    </td>
                    <td className="py-2.5 px-4 text-right space-x-2">
                      <button
                        onClick={() => {
                          navigator.clipboard?.writeText(k.key_prefix);
                          notify('Masked prefix copied (full key is only visible at creation).', 'info');
                        }}
                        className="text-[12px] text-[#525252] hover:text-[#252525]"
                      >
                        Copy
                      </button>
                      {k.status === 'Active' && (
                        <button
                          onClick={() =>
                            setConfirmDialog({
                              title: 'Revoke API Key?',
                              message: `Revoking "${k.name}" will immediately return 401 Unauthorized for any service using this key.`,
                              confirmLabel: 'Revoke Key',
                              onConfirm: async () => {
                                try {
                                  await api.revokeKey(k.id);
                                  await onReloadKeys();
                                  notify(`Key "${k.name}" revoked and evicted from Redis cache.`);
                                } catch (err) {
                                  notify(err.message || 'Failed revoking key', 'error');
                                }
                              }
                            })
                          }
                          className="text-[12px] text-[#DC2626] hover:underline"
                        >
                          Revoke
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-md p-5">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[15px] font-semibold">Generate New API Key</h3>
              <button onClick={() => setShowModal(false)} className="text-[#737373]">
                <X className="w-4 h-4" />
              </button>
            </div>

            {generatedKey ? (
              <div className="space-y-3">
                <div className="p-3 rounded-md bg-[#FFFBEB] border border-[#FDE68A] text-[12px] text-[#92400E] flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <span>Full API key is displayed only once when generated. Store it securely or test it immediately in the Playground.</span>
                </div>
                <div className="flex items-center gap-2">
                  <code className="flex-1 bg-[#F7F7F7] border border-[#E8E8E8] rounded px-3 py-2 text-[12px] font-mono break-all">
                    {generatedKey}
                  </code>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      navigator.clipboard?.writeText(generatedKey);
                      notify('API key copied to clipboard.');
                    }}
                  >
                    <Copy className="w-3.5 h-3.5" />
                  </Button>
                </div>
                <div className="flex justify-end pt-2">
                  <Button variant="primary" size="sm" onClick={() => setShowModal(false)}>Done</Button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleGenerate} className="space-y-3 text-[12px]">
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Key Name *</label>
                  <input
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g. Refund Agent Staging"
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Team</label>
                  <select
                    value={form.team_id}
                    onChange={(e) => setForm({ ...form, team_id: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
                  >
                    {teams.map((t) => (
                      <option key={t.id} value={t.id}>{t.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-medium text-[#525252] mb-1">Expiration</label>
                  <select
                    value={form.expires_in_days}
                    onChange={(e) => setForm({ ...form, expires_in_days: e.target.value })}
                    className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
                  >
                    <option value={30}>30 days</option>
                    <option value={90}>90 days</option>
                    <option value={365}>1 year</option>
                    <option value="">Never</option>
                  </select>
                </div>
                <div className="flex justify-end gap-2 pt-3 border-t border-[#F0F0F0]">
                  <Button variant="secondary" size="sm" onClick={() => setShowModal(false)}>Cancel</Button>
                  <Button variant="primary" size="sm" type="submit" disabled={submitting}>
                    {submitting ? 'Generating...' : 'Generate Key'}
                  </Button>
                </div>
              </form>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 05 — PROVIDERS & ROUTING (+ Circuit Breaker State Machine)
// ============================================================================

export function ProvidersScreen({ notify }) {
  const [providers, setProviders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedPolicy, setSelectedPolicy] = useState('FASTEST');

  const loadProviders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getProviders();
      setProviders(res.items || []);
    } catch (err) {
      setError(err.message || 'Failed loading providers');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProviders();
  }, [loadProviders]);

  const cycleCircuit = async (providerName) => {
    try {
      const res = await api.toggleCircuitBreaker(providerName, { action: 'cycle' });
      await loadProviders();
      notify(`${providerName.toUpperCase()} circuit breaker → ${res.state} (Redis persisted)`, 'info');
    } catch (err) {
      notify(err.message || 'Failed updating circuit breaker', 'error');
    }
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Providers & Routing"
        subtitle="Manage LLM provider adapters, routing policies, automatic fallbacks, and live Redis circuit breakers."
        actions={
          <Button variant="secondary" size="sm" onClick={loadProviders} disabled={loading}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </Button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadProviders} />}

      {loading && providers.length === 0 ? (
        <LoadingState label="Loading provider adapters & Redis circuit breaker state..." />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {providers.map((p) => {
            const cb = p.circuit_breaker || {};
            return (
              <Card key={p.name} className="p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Server className="w-4 h-4 text-[#D93636]" />
                    <span className="text-[15px] font-semibold">{p.display_name}</span>
                    <Badge variant={p.configured ? 'success' : 'warning'}>
                      {p.configured ? 'API Key Set' : 'Key Not Configured'}
                    </Badge>
                  </div>
                  <Badge variant={cb.state === 'CLOSED' ? 'success' : cb.state === 'HALF-OPEN' ? 'warning' : 'error'}>
                    CB: {cb.state}
                  </Badge>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(p.models || []).map((m) => (
                    <span key={m} className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] px-2 py-0.5 rounded">
                      {m}
                    </span>
                  ))}
                </div>
                <div className="grid grid-cols-3 gap-2 pt-2 border-t border-[#F0F0F0] text-[12px]">
                  <div>
                    <div className="text-[#737373]">EWMA Latency</div>
                    <div className="font-semibold">{p.ewma_latency_ms} ms</div>
                  </div>
                  <div>
                    <div className="text-[#737373]">Live Requests</div>
                    <div className="font-semibold">{(p.stats?.requests || 0).toLocaleString('en-IN')}</div>
                  </div>
                  <div>
                    <div className="text-[#737373]">Live Spend</div>
                    <div className="font-semibold">₹{(p.stats?.cost_inr || 0).toFixed(4)}</div>
                  </div>
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-[#F0F0F0]">
                  <span className="text-[11px] text-[#737373]">
                    Failures: {cb.failures || 0}/{cb.threshold || 5} · Cooldown: {cb.cooldown_seconds || 30}s
                  </span>
                  <Button variant="secondary" size="sm" onClick={() => cycleCircuit(p.name)}>
                    Cycle CB State
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Routing Policies */}
      <div>
        <h2 className="text-[14px] font-semibold text-[#252525] mb-3">Routing Policies (Applied when model: "auto")</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            { id: 'CHEAPEST', title: 'CHEAPEST', primary: 'gemini-2.0-flash', fallback: 'gpt-4o-mini', desc: 'Selects the lowest INR-per-1K-token eligible healthy model.' },
            { id: 'FASTEST', title: 'FASTEST', primary: 'Lowest EWMA provider', fallback: 'Next healthy provider', desc: 'Selects the healthy provider with lowest rolling EWMA latency in Redis.' },
            { id: 'BEST_QUALITY', title: 'BEST QUALITY', primary: 'gpt-4o', fallback: 'gemini-1.5-pro', desc: 'Routes to flagship reasoning models for complex workflows.' }
          ].map((pol) => (
            <Card
              key={pol.id}
              className={`p-4 cursor-pointer transition-colors ${
                selectedPolicy === pol.id ? 'border-[#D93636] bg-[#FFF1F1]/40' : 'hover:border-[#D4D4D4]'
              }`}
            >
              <div onClick={() => setSelectedPolicy(pol.id)}>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[13px] font-bold text-[#252525]">{pol.title}</span>
                  {selectedPolicy === pol.id && <Badge variant="brand">Selected</Badge>}
                </div>
                <p className="text-[12px] text-[#737373] mb-3">{pol.desc}</p>
                <div className="text-[11px] space-y-1 bg-white border border-[#E8E8E8] rounded p-2">
                  <div><span className="text-[#737373]">Primary:</span> <span className="font-mono font-medium">{pol.primary}</span></div>
                  <div><span className="text-[#737373]">Fallback:</span> <span className="font-mono font-medium">{pol.fallback}</span></div>
                  <div><span className="text-[#737373]">Retries:</span> Single jittered backoff + cross-provider fallback</div>
                </div>
              </div>
            </Card>
          ))}
        </div>
      </div>

      {/* Visual Routing & Circuit Breaker Diagram */}
      <Card className="p-4">
        <h3 className="text-[13px] font-semibold text-[#252525] mb-3">Hot-Path Resilience Flow</h3>
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          {[
            'Incoming Request',
            `Team Policy (${selectedPolicy})`,
            'Check Circuit Breaker',
            'Primary Provider',
            '429 / 5xx / Timeout?',
            'Fallback Provider',
            'Stream Response'
          ].map((step, idx, arr) => (
            <React.Fragment key={step}>
              <div className="px-3 py-1.5 rounded-md bg-[#FAFAFA] border border-[#E8E8E8] font-medium text-[#252525]">
                {step}
              </div>
              {idx < arr.length - 1 && <ArrowRight className="w-3.5 h-3.5 text-[#D93636]" />}
            </React.Fragment>
          ))}
        </div>
      </Card>
    </div>
  );
}

// ============================================================================
// SCREEN 06 — BUDGETS & USAGE
// ============================================================================

export function BudgetsScreen({ teams, onReloadTeams, notify }) {
  const [editingTeam, setEditingTeam] = useState(null);
  const [newBudget, setNewBudget] = useState(10000);
  const [saving, setSaving] = useState(false);
  const [teamFilter, setTeamFilter] = useState('ALL');
  const [traces, setTraces] = useState([]);
  const [tracesLoading, setTracesLoading] = useState(true);

  const loadTraces = useCallback(async () => {
    setTracesLoading(true);
    try {
      const res = await api.getTraces({ limit: 50 });
      setTraces(res.items || []);
    } catch {
      setTraces([]);
    } finally {
      setTracesLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTraces();
  }, [loadTraces]);

  const totalSpend = teams.reduce((acc, t) => acc + t.current_spend_inr, 0);
  const totalBudget = teams.reduce((acc, t) => acc + t.monthly_budget_inr, 0);
  const totalTokens = teams.reduce((acc, t) => acc + (t.tokens_used || 0), 0);
  const filteredTraces = teamFilter === 'ALL' ? traces : traces.filter((t) => t.team_id === teamFilter);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Budgets & Usage"
        subtitle="Control AI expenditure across every internal team in INR (₹) with hard spend caps and token accounting."
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Spend (All Teams)" value={`₹${totalSpend.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`} />
        <KpiCard label="Monthly Budget Pool" value={`₹${totalBudget.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`} />
        <KpiCard label="Remaining Budget" value={`₹${Math.max(0, totalBudget - totalSpend).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`} />
        <KpiCard label="Total Tokens Accounted" value={totalTokens.toLocaleString('en-IN')} subtext="Matched to provider token counts" />
      </div>

      {/* Team Budgets Table */}
      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#E8E8E8]">
          <h2 className="text-[14px] font-semibold text-[#252525]">Team Budgets & Enforcement</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Team</th>
                <th className="py-2.5 px-4">Monthly Budget</th>
                <th className="py-2.5 px-4">Current Spend</th>
                <th className="py-2.5 px-4">Remaining</th>
                <th className="py-2.5 px-4">Usage</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Edit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0] text-[13px]">
              {teams.map((t) => {
                const pct = t.monthly_budget_inr > 0 ? Math.round((t.current_spend_inr / t.monthly_budget_inr) * 100) : 0;
                const status = pct >= 100 ? 'Exceeded' : pct >= 80 ? 'Critical' : pct >= 60 ? 'Warning' : 'Healthy';
                const variant = status === 'Exceeded' || status === 'Critical' ? 'error' : status === 'Warning' ? 'warning' : 'success';
                return (
                  <tr key={t.id} className="hover:bg-[#FAFAFA]">
                    <td className="py-2.5 px-4 font-medium">{t.name}</td>
                    <td className="py-2.5 px-4">₹{t.monthly_budget_inr.toLocaleString('en-IN')}</td>
                    <td className="py-2.5 px-4 font-medium">₹{t.current_spend_inr.toLocaleString('en-IN', { maximumFractionDigits: 4 })}</td>
                    <td className="py-2.5 px-4 text-[#525252]">₹{Math.max(0, t.monthly_budget_inr - t.current_spend_inr).toLocaleString('en-IN', { maximumFractionDigits: 2 })}</td>
                    <td className="py-2.5 px-4">
                      <div className="flex items-center gap-2">
                        <div className="w-24 h-1.5 bg-[#EFEFEF] rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${pct >= 80 ? 'bg-[#D93636]' : pct >= 60 ? 'bg-[#D97706]' : 'bg-[#16803C]'}`}
                            style={{ width: `${Math.min(pct, 100)}%` }}
                          />
                        </div>
                        <span className="text-[12px]">{pct}%</span>
                      </div>
                    </td>
                    <td className="py-2.5 px-4"><Badge variant={variant}>{status}</Badge></td>
                    <td className="py-2.5 px-4 text-right">
                      <button
                        onClick={() => { setEditingTeam(t); setNewBudget(t.monthly_budget_inr); }}
                        className="text-[12px] font-medium text-[#D93636] hover:underline"
                      >
                        Configure
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Usage Ledger */}
      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-[#E8E8E8] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold text-[#252525]">Usage Ledger (Live Traces)</h2>
          <select
            value={teamFilter}
            onChange={(e) => setTeamFilter(e.target.value)}
            className="text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1 bg-white"
          >
            <option value="ALL">All Teams</option>
            {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </div>
        {tracesLoading ? (
          <div className="p-6 text-center text-[12px] text-[#737373]">Loading usage ledger...</div>
        ) : filteredTraces.length === 0 ? (
          <div className="p-6 text-center text-[12px] text-[#737373]">No trace entries yet for this filter.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Timestamp</th>
                  <th className="py-2.5 px-4">Team</th>
                  <th className="py-2.5 px-4">Model</th>
                  <th className="py-2.5 px-4">Provider</th>
                  <th className="py-2.5 px-4">In / Out Tokens</th>
                  <th className="py-2.5 px-4">Cost (₹)</th>
                  <th className="py-2.5 px-4">Request ID</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0] text-[12px]">
                {filteredTraces.map((tr) => (
                  <tr key={tr.id} className="hover:bg-[#FAFAFA]">
                    <td className="py-2.5 px-4 text-[#737373]">{tr.created_at ? tr.created_at.slice(0, 19).replace('T', ' ') : ''}</td>
                    <td className="py-2.5 px-4 font-medium">{tr.team_name}</td>
                    <td className="py-2.5 px-4 font-mono">{tr.resolved_model}</td>
                    <td className="py-2.5 px-4 capitalize">{tr.provider}</td>
                    <td className="py-2.5 px-4">{tr.input_tokens} / {tr.output_tokens}</td>
                    <td className="py-2.5 px-4 font-medium">₹{Number(tr.cost_inr || 0).toFixed(4)}</td>
                    <td className="py-2.5 px-4 font-mono text-[#737373]">{tr.id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {editingTeam && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-sm p-5 space-y-4">
            <h3 className="text-[15px] font-semibold">Edit Budget · {editingTeam.name}</h3>
            <div className="text-[12px]">
              <label className="block font-medium text-[#525252] mb-1">Monthly INR Hard Limit (₹)</label>
              <input
                type="number"
                value={newBudget}
                onChange={(e) => setNewBudget(e.target.value)}
                className="w-full border border-[#E0E0E0] rounded-md px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" size="sm" onClick={() => setEditingTeam(null)}>Cancel</Button>
              <Button
                variant="primary"
                size="sm"
                disabled={saving}
                onClick={async () => {
                  setSaving(true);
                  try {
                    await api.updateTeam(editingTeam.id, { monthly_budget_inr: Number(newBudget) });
                    await onReloadTeams();
                    notify(`Updated ${editingTeam.name} monthly budget to ₹${Number(newBudget).toLocaleString('en-IN')}.`);
                    setEditingTeam(null);
                  } catch (err) {
                    notify(err.message || 'Failed updating budget', 'error');
                  } finally {
                    setSaving(false);
                  }
                }}
              >
                {saving ? 'Saving...' : 'Save Limit'}
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 07 — SEMANTIC CACHE
// ============================================================================

export function CacheScreen({ notify, setConfirmDialog }) {
  const [data, setData] = useState(null);
  const [config, setConfig] = useState({
    cache_enabled: true,
    cache_threshold: 0.92,
    cache_ttl_minutes: 60
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadCache = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getCache();
      setData(res);
      if (res.config) setConfig(res.config);
    } catch (err) {
      setError(err.message || 'Failed loading semantic cache');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadCache();
  }, [loadCache]);

  const stats = data?.stats || { hits: 0, misses: 0, hit_rate: 0, active_entries: 0, estimated_savings_inr: 0 };
  const entries = data?.entries || [];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Semantic Cache"
        subtitle="Reduce AI costs and latency using pgvector similarity lookup with strict team isolation."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={loadCache} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
            <Button
              variant="danger"
              size="sm"
              onClick={() =>
                setConfirmDialog({
                  title: 'Clear All Cached Entries?',
                  message: 'This will flush all pgvector semantic cache entries across teams.',
                  confirmLabel: 'Clear Cache',
                  onConfirm: async () => {
                    try {
                      const res = await api.clearCache();
                      await loadCache();
                      notify(`Cleared ${res.deleted} semantic cache entries.`);
                    } catch (err) {
                      notify(err.message || 'Failed clearing cache', 'error');
                    }
                  }
                })
              }
            >
              <Trash2 className="w-3.5 h-3.5" /> Clear Cache
            </Button>
          </>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadCache} />}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Cache Hits" value={stats.hits.toLocaleString('en-IN')} />
        <KpiCard label="Cache Misses" value={stats.misses.toLocaleString('en-IN')} />
        <KpiCard label="Cache Hit Rate" value={`${((stats.hit_rate || 0) * 100).toFixed(1)}%`} subtext={`Threshold: ${config.cache_threshold}`} />
        <KpiCard label="Active Entries / Est. Saved" value={`${stats.active_entries} · ₹${stats.estimated_savings_inr}`} />
      </div>

      {/* Visual Flow + Safety Note */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[13px] font-semibold">Semantic Lookup Pipeline</h3>
          <div className="flex gap-2">
            <Badge variant="success">Team-Isolated Vector Partition</Badge>
            <Badge variant="warning">Tool-Call & Dynamic Queries Bypassed</Badge>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[12px]">
          {[
            'User Query (PII Redacted)',
            'Bypass if Tools / Temp > 0.7?',
            'Generate 384d Embedding',
            'pgvector Search (team_id = X)',
            `Cosine >= ${config.cache_threshold}?`,
            'HIT (Serve ~25ms) / MISS (Call LLM)'
          ].map((s, i, arr) => (
            <React.Fragment key={s}>
              <span className="px-2.5 py-1 rounded bg-[#FAFAFA] border border-[#E8E8E8] font-medium">{s}</span>
              {i < arr.length - 1 && <ArrowRight className="w-3.5 h-3.5 text-[#D93636]" />}
            </React.Fragment>
          ))}
        </div>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Config */}
        <Card className="p-4 space-y-3 text-[12px]">
          <h3 className="text-[13px] font-semibold border-b border-[#F0F0F0] pb-2">Cache Configuration</h3>
          <label className="flex items-center justify-between">
            <span>Enable Semantic Cache</span>
            <input
              type="checkbox"
              checked={config.cache_enabled}
              onChange={(e) => setConfig({ ...config, cache_enabled: e.target.checked })}
              className="accent-[#D93636]"
            />
          </label>
          <div>
            <div className="flex justify-between mb-1">
              <span>Similarity Threshold</span>
              <span className="font-mono font-semibold text-[#D93636]">{config.cache_threshold}</span>
            </div>
            <input
              type="range"
              min="0.80"
              max="0.99"
              step="0.01"
              value={config.cache_threshold}
              onChange={(e) => setConfig({ ...config, cache_threshold: Number(e.target.value) })}
              className="w-full accent-[#D93636]"
            />
          </div>
          <div>
            <label className="block mb-1">TTL (Minutes)</label>
            <input
              type="number"
              value={config.cache_ttl_minutes}
              onChange={(e) => setConfig({ ...config, cache_ttl_minutes: Number(e.target.value) })}
              className="w-full border border-[#E0E0E0] rounded px-2.5 py-1.5"
            />
          </div>
          <label className="flex items-center justify-between">
            <span>Strict Team Isolation (team_id scoped)</span>
            <input type="checkbox" checked readOnly className="accent-[#D93636]" />
          </label>
          <label className="flex items-center justify-between">
            <span>Skip Cache for Tool Calls</span>
            <input type="checkbox" checked readOnly className="accent-[#D93636]" />
          </label>
          <Button
            variant="primary"
            size="sm"
            className="w-full"
            onClick={async () => {
              try {
                await api.updateCacheConfig(config);
                await loadCache();
                notify('Semantic cache policy saved to PostgreSQL.');
              } catch (err) {
                notify(err.message || 'Failed saving cache config', 'error');
              }
            }}
          >
            Save Configuration
          </Button>
        </Card>

        {/* Cache Table */}
        <Card className="lg:col-span-2 overflow-hidden">
          <div className="px-4 py-3 border-b border-[#E8E8E8]">
            <h3 className="text-[13px] font-semibold">Cached Entries ({entries.length})</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Redacted Query</th>
                  <th className="py-2.5 px-4">Team</th>
                  <th className="py-2.5 px-4">Hits</th>
                  <th className="py-2.5 px-4">Model</th>
                  <th className="py-2.5 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0] text-[12px]">
                {entries.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-[#737373]">
                      Cache is empty. Send a non-tool query in API Playground to populate it.
                    </td>
                  </tr>
                ) : (
                  entries.map((e) => (
                    <tr key={e.id} className="hover:bg-[#FAFAFA]">
                      <td className="py-2.5 px-4 max-w-xs truncate font-medium">{e.query_text_redacted}</td>
                      <td className="py-2.5 px-4"><Badge variant="neutral">{e.team_name}</Badge></td>
                      <td className="py-2.5 px-4 font-mono text-[#16803C]">{e.hit_count}</td>
                      <td className="py-2.5 px-4 font-mono">{e.model}</td>
                      <td className="py-2.5 px-4 text-right">
                        <button
                          onClick={async () => {
                            try {
                              await api.deleteCacheEntry(e.id);
                              await loadCache();
                              notify('Cache entry invalidated.');
                            } catch (err) {
                              notify(err.message || 'Failed invalidating entry', 'error');
                            }
                          }}
                          className="text-[#DC2626] hover:underline"
                        >
                          Invalidate
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}
