import React, { useState, useEffect, useCallback } from 'react';
import {
  LayoutDashboard,
  Terminal,
  Server,
  Database,
  Users,
  Key,
  Wallet,
  FileText,
  FlaskConical,
  Bot,
  Activity,
  HeartPulse,
  Shield,
  ClipboardList,
  Settings,
  Search,
  Bell,
  HelpCircle,
  LogOut,
  X,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  ChevronRight,
  Menu,
  Code2,
  Sparkles,
  Info,
  Layers
} from 'lucide-react';
import { api } from './api/client.js';
import { Badge, Button, Card, TomatoLogo } from './components/ui.jsx';
import {
  BudgetsScreen,
  CacheScreen,
  DashboardScreen,
  ProvidersScreen,
  TeamsScreen,
  ApiKeysScreen
} from './screens/AdminScreens.jsx';
import {
  AuditLogsScreen,
  EvaluationScreen,
  GuardrailsScreen,
  PlaygroundScreen,
  PromptRegistryScreen,
  RefundAgentScreen,
  SettingsScreen,
  SystemHealthScreen,
  TracesScreen
} from './screens/OperationsScreens.jsx';
import {
  ApiContractsScreen,
  ArchitectureScreen,
  BonusLabsScreen
} from './screens/BlueprintScreens.jsx';

const NAV_GROUPS = [
  {
    label: 'OVERVIEW',
    items: [{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }]
  },
  {
    label: 'GATEWAY',
    items: [
      { id: 'playground', label: 'API Playground', icon: Terminal },
      { id: 'providers', label: 'Providers & Routing', icon: Server },
      { id: 'cache', label: 'Semantic Cache', icon: Database }
    ]
  },
  {
    label: 'MANAGEMENT',
    items: [
      { id: 'teams', label: 'Teams', icon: Users },
      { id: 'keys', label: 'API Keys', icon: Key },
      { id: 'budgets', label: 'Budgets & Usage', icon: Wallet }
    ]
  },
  {
    label: 'AI OPERATIONS',
    items: [
      { id: 'prompts', label: 'Prompt Registry', icon: FileText },
      { id: 'evals', label: 'Evaluations', icon: FlaskConical },
      { id: 'agent', label: 'AI Agents', icon: Bot }
    ]
  },
  {
    label: 'OBSERVABILITY',
    items: [
      { id: 'traces', label: 'Request Traces', icon: Activity },
      { id: 'health', label: 'System Health', icon: HeartPulse }
    ]
  },
  {
    label: 'SECURITY',
    items: [
      { id: 'guardrails', label: 'Guardrails', icon: Shield },
      { id: 'audit', label: 'Audit Logs', icon: ClipboardList }
    ]
  },
  {
    label: 'BLUEPRINT & LABS',
    items: [
      { id: 'architecture', label: 'Architecture', icon: Layers },
      { id: 'api-docs', label: 'API Contracts', icon: Code2 },
      { id: 'bonus', label: 'Bonus Labs', icon: Sparkles },
      { id: 'settings', label: 'Settings', icon: Settings }
    ]
  }
];

const PAGE_META = {
  dashboard: { title: 'Overview', group: 'Overview' },
  playground: { title: 'Gateway Playground', group: 'Gateway' },
  providers: { title: 'Providers & Routing', group: 'Gateway' },
  cache: { title: 'Semantic Cache', group: 'Gateway' },
  teams: { title: 'Teams', group: 'Management' },
  keys: { title: 'API Keys', group: 'Management' },
  budgets: { title: 'Budgets & Usage', group: 'Management' },
  prompts: { title: 'Prompt Registry', group: 'AI Operations' },
  evals: { title: 'Evaluation Centre', group: 'AI Operations' },
  agent: { title: 'Refund Resolution Agent', group: 'AI Operations' },
  traces: { title: 'Request Traces', group: 'Observability' },
  health: { title: 'System Health', group: 'Observability' },
  guardrails: { title: 'Guardrails & Security', group: 'Security' },
  audit: { title: 'Audit Logs', group: 'Security' },
  architecture: { title: 'System Architecture', group: 'Blueprint' },
  'api-docs': { title: 'API Contracts & Eval Hooks', group: 'Blueprint' },
  bonus: { title: 'Bonus Capabilities', group: 'Labs' },
  settings: { title: 'Settings', group: 'System' }
};

export default function App() {
  const [activePage, setActivePage] = useState('dashboard');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [dateRange, setDateRange] = useState('Last 7 days');
  const [includeDemo, setIncludeDemo] = useState(true);
  const [globalSearch, setGlobalSearch] = useState('');
  const [toast, setToast] = useState(null);
  const [confirmDialog, setConfirmDialog] = useState(null);

  const [teams, setTeams] = useState([]);
  const [teamsLoading, setTeamsLoading] = useState(true);
  const [teamsError, setTeamsError] = useState(null);
  const [selectedTeamId, setSelectedTeamId] = useState(null);

  const [apiKeys, setApiKeys] = useState([]);
  const [keysLoading, setKeysLoading] = useState(true);
  const [keysError, setKeysError] = useState(null);
  const [sessionKeys, setSessionKeys] = useState([]);

  const [prompts, setPrompts] = useState([]);
  const [promptsLoading, setPromptsLoading] = useState(true);
  const [promptsError, setPromptsError] = useState(null);

  const [selectedTraceId, setSelectedTraceId] = useState(null);
  const [backendConnected, setBackendConnected] = useState(true);

  const notify = (message, type = 'success') => {
    setToast({ message, type, id: Date.now() });
  };

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const loadTeams = useCallback(async () => {
    setTeamsLoading(true);
    setTeamsError(null);
    try {
      const res = await api.getTeams({ includeDemo: true });
      setTeams(res.items || []);
      setBackendConnected(true);
    } catch (err) {
      setTeamsError(err.message || 'Failed loading teams');
      setBackendConnected(false);
    } finally {
      setTeamsLoading(false);
    }
  }, []);

  const loadKeys = useCallback(async () => {
    setKeysLoading(true);
    setKeysError(null);
    try {
      const res = await api.getKeys();
      setApiKeys(res.items || []);
    } catch (err) {
      setKeysError(err.message || 'Failed loading API keys');
    } finally {
      setKeysLoading(false);
    }
  }, []);

  const loadPrompts = useCallback(async () => {
    setPromptsLoading(true);
    setPromptsError(null);
    try {
      const res = await api.getPrompts();
      setPrompts(res.items || []);
    } catch (err) {
      setPromptsError(err.message || 'Failed loading prompts');
    } finally {
      setPromptsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTeams();
    loadKeys();
    loadPrompts();
  }, [loadTeams, loadKeys, loadPrompts]);

  const navigate = (page) => {
    setActivePage(page);
    setSidebarOpen(false);
    if (page !== 'teams') setSelectedTeamId(null);
  };

  const inspectTrace = (traceId) => {
    setSelectedTraceId(traceId);
    setActivePage('traces');
  };

  const handleSessionKeyCreated = (entry) => {
    setSessionKeys((prev) => [entry, ...prev]);
    loadKeys();
  };

  const meta = PAGE_META[activePage] || { title: 'Overview', group: 'Overview' };

  return (
    <div className="min-h-screen bg-[#F7F7F7] text-[#252525] flex font-sans antialiased">
      {sidebarOpen && (
        <div className="fixed inset-0 bg-black/25 z-30 lg:hidden" onClick={() => setSidebarOpen(false)} />
      )}

      {/* LEFT SIDEBAR (Fixed 240px, Pure White) */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-40 h-screen w-[240px] bg-white border-r border-[#E8E8E8] flex flex-col shrink-0 transition-transform duration-150 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-14 px-4 flex items-center justify-between border-b border-[#E8E8E8]">
          <div className="flex items-center gap-2.5 cursor-pointer" onClick={() => navigate('dashboard')}>
            <TomatoLogo />
            <div>
              <div className="text-[14px] font-bold tracking-tight text-[#252525] leading-none">
                TOMATO AI
              </div>
              <div className="text-[10px] text-[#737373] mt-0.5 leading-none">
                LLM Gateway Platform
              </div>
            </div>
          </div>
          <button className="lg:hidden p-1 text-[#737373] hover:text-[#252525]" onClick={() => setSidebarOpen(false)}>
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-3 py-2.5 border-b border-[#E8E8E8]">
          <div className="flex items-center justify-between px-2.5 py-1.5 rounded-md bg-[#F7F7F7] border border-[#E8E8E8]">
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-5 h-5 rounded bg-[#D93636] text-white text-[10px] font-bold flex items-center justify-center shrink-0">
                TC
              </div>
              <span className="text-[12px] font-medium text-[#252525] truncate">
                Tomato Corporation
              </span>
            </div>
            <Badge variant="neutral">{teams.length} Teams</Badge>
          </div>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-4">
          {NAV_GROUPS.map((group) => (
            <div key={group.label}>
              <div className="px-2.5 mb-1 text-[10px] font-semibold tracking-wider text-[#737373] uppercase">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const isActive = activePage === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => navigate(item.id)}
                      className={`w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-[13px] font-medium transition-colors ${
                        isActive
                          ? 'bg-[#FFF1F1] text-[#D93636]'
                          : 'text-[#525252] hover:bg-[#F7F7F7] hover:text-[#252525]'
                      }`}
                    >
                      <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-[#D93636]' : 'text-[#737373]'}`} />
                      <span className="truncate">{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="p-3 border-t border-[#E8E8E8] bg-white space-y-2">
          <button
            onClick={() => navigate('api-docs')}
            className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-md text-[12px] text-[#737373] hover:bg-[#F7F7F7] hover:text-[#252525]"
          >
            <HelpCircle className="w-3.5 h-3.5" />
            <span>Help & API Contracts</span>
          </button>
          <div className="flex items-center justify-between px-2 py-1.5 rounded-md border border-[#E8E8E8] bg-[#FAFAFA]">
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-7 h-7 rounded-full bg-[#FFF1F1] border border-[#FAD4D4] text-[#D93636] text-[11px] font-semibold flex items-center justify-center shrink-0">
                AK
              </div>
              <div className="min-w-0">
                <div className="text-[12px] font-medium text-[#252525] truncate">Aarav Kulkarni</div>
                <div className="text-[10px] text-[#737373] truncate">Platform Admin</div>
              </div>
            </div>
            <button
              title="Open Control Plane"
              onClick={() => notify('Public Control Plane active — incognito accessible.', 'info')}
              className="p-1 text-[#737373] hover:text-[#D93636]"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </aside>

      {/* MAIN SHELL */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-14 bg-white border-b border-[#E8E8E8] px-4 lg:px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden p-1.5 rounded-md border border-[#E8E8E8] text-[#525252]"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-1.5 text-[13px] truncate">
              <span className="text-[#737373] hidden sm:inline">{meta.group}</span>
              <ChevronRight className="w-3.5 h-3.5 text-[#A3A3A3] hidden sm:inline" />
              <span className="font-semibold text-[#252525] truncate">{meta.title}</span>
            </div>
            <Badge variant={backendConnected ? 'success' : 'error'}>
              {backendConnected ? 'Live API Connected' : 'API Unreachable'}
            </Badge>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="relative hidden md:block">
              <Search className="w-3.5 h-3.5 text-[#737373] absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={globalSearch}
                onChange={(e) => setGlobalSearch(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && globalSearch.trim()) {
                    const q = globalSearch.toLowerCase();
                    if (q.includes('trace')) navigate('traces');
                    else if (q.includes('team')) navigate('teams');
                    else if (q.includes('prompt')) navigate('prompts');
                    else if (q.includes('cache')) navigate('cache');
                    else if (q.includes('agent') || q.includes('refund')) navigate('agent');
                    else notify(`Jumped search query "${globalSearch}"`, 'info');
                  }
                }}
                placeholder="Jump to traces, teams, prompts..."
                className="w-56 pl-8 pr-3 py-1.5 text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] rounded-md focus:bg-white focus:border-[#D93636] focus:outline-none"
              />
            </div>

            <select
              value={dateRange}
              onChange={(e) => setDateRange(e.target.value)}
              className="hidden sm:block text-[12px] bg-white border border-[#E8E8E8] rounded-md px-2.5 py-1.5 text-[#252525] focus:outline-none focus:border-[#D93636]"
            >
              <option>Last 24 hours</option>
              <option>Last 7 days</option>
              <option>Last 30 days</option>
            </select>

            <button
              onClick={() => navigate('api-docs')}
              className="hidden sm:inline-flex items-center gap-1 text-[12px] font-medium text-[#525252] hover:text-[#D93636] px-2 py-1.5"
            >
              <Code2 className="w-3.5 h-3.5" />
              <span>API Docs</span>
            </button>

            <button
              onClick={() => {
                const nearLimit = teams.filter(
                  (t) => t.monthly_budget_inr > 0 && t.current_spend_inr / t.monthly_budget_inr >= 0.8
                ).length;
                notify(`${nearLimit} team(s) are at >=80% monthly budget.`, 'info');
              }}
              className="relative p-1.5 rounded-md border border-[#E8E8E8] text-[#525252] hover:bg-[#F7F7F7]"
              title="Notifications"
            >
              <Bell className="w-4 h-4" />
              <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-[#D93636]" />
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1440px] w-full mx-auto">
          {activePage === 'dashboard' && (
            <DashboardScreen
              dateRange={dateRange}
              includeDemo={includeDemo}
              setIncludeDemo={setIncludeDemo}
              navigate={navigate}
              onSelectTeam={(id) => {
                setSelectedTeamId(id);
                setActivePage('teams');
              }}
            />
          )}
          {activePage === 'playground' && (
            <PlaygroundScreen
              teams={teams}
              sessionKeys={sessionKeys}
              onSessionKeyCreated={handleSessionKeyCreated}
              onInspectTrace={inspectTrace}
              notify={notify}
            />
          )}
          {activePage === 'providers' && <ProvidersScreen notify={notify} />}
          {activePage === 'cache' && <CacheScreen notify={notify} setConfirmDialog={setConfirmDialog} />}
          {activePage === 'teams' && (
            <TeamsScreen
              teams={teams}
              teamsLoading={teamsLoading}
              teamsError={teamsError}
              onReloadTeams={loadTeams}
              apiKeys={apiKeys}
              selectedTeamId={selectedTeamId}
              setSelectedTeamId={setSelectedTeamId}
              notify={notify}
            />
          )}
          {activePage === 'keys' && (
            <ApiKeysScreen
              apiKeys={apiKeys}
              keysLoading={keysLoading}
              keysError={keysError}
              onReloadKeys={loadKeys}
              teams={teams}
              onSessionKeyCreated={handleSessionKeyCreated}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'budgets' && (
            <BudgetsScreen teams={teams} onReloadTeams={loadTeams} notify={notify} />
          )}
          {activePage === 'prompts' && (
            <PromptRegistryScreen
              prompts={prompts}
              promptsLoading={promptsLoading}
              promptsError={promptsError}
              onReloadPrompts={loadPrompts}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'evals' && (
            <EvaluationScreen
              prompts={prompts}
              onReloadPrompts={loadPrompts}
              notify={notify}
              setConfirmDialog={setConfirmDialog}
            />
          )}
          {activePage === 'agent' && (
            <RefundAgentScreen prompts={prompts} onInspectTrace={inspectTrace} notify={notify} />
          )}
          {activePage === 'traces' && (
            <TracesScreen selectedTraceId={selectedTraceId} setSelectedTraceId={setSelectedTraceId} />
          )}
          {activePage === 'health' && <SystemHealthScreen />}
          {activePage === 'guardrails' && (
            <GuardrailsScreen teams={teams} onReloadTeams={loadTeams} notify={notify} />
          )}
          {activePage === 'audit' && <AuditLogsScreen />}
          {activePage === 'architecture' && <ArchitectureScreen navigate={navigate} />}
          {activePage === 'api-docs' && <ApiContractsScreen notify={notify} />}
          {activePage === 'bonus' && <BonusLabsScreen notify={notify} />}
          {activePage === 'settings' && <SettingsScreen notify={notify} />}
        </main>
      </div>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 bg-white border border-[#E8E8E8] shadow-md rounded-lg px-4 py-3 flex items-center gap-2.5 max-w-md">
          {toast.type === 'success' && <CheckCircle2 className="w-4 h-4 text-[#16803C] shrink-0" />}
          {toast.type === 'error' && <XCircle className="w-4 h-4 text-[#DC2626] shrink-0" />}
          {toast.type === 'info' && <Info className="w-4 h-4 text-[#2563EB] shrink-0" />}
          <span className="text-[13px] text-[#252525]">{toast.message}</span>
          <button onClick={() => setToast(null)} className="text-[#737373] hover:text-[#252525] ml-2">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {confirmDialog && (
        <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
          <Card className="w-full max-w-md p-5">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-full bg-[#FFF1F1] text-[#D93636]">
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div className="flex-1">
                <h3 className="text-[15px] font-semibold text-[#252525]">{confirmDialog.title}</h3>
                <p className="text-[13px] text-[#737373] mt-1">{confirmDialog.message}</p>
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <Button variant="secondary" size="sm" onClick={() => setConfirmDialog(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => {
                  confirmDialog.onConfirm();
                  setConfirmDialog(null);
                }}
              >
                {confirmDialog.confirmLabel || 'Confirm'}
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
