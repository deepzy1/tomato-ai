import React, { useState, useMemo, useEffect, useCallback } from 'react';
import {
  Terminal,
  Plus,
  X,
  Play,
  Copy,
  Zap,
  ArrowRight,
  GitBranch,
  CheckCircle2,
  Send,
  RefreshCw,
  Key
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip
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
// SCREEN 02 — API PLAYGROUND (Real POST /v1/chat/completions + SSE + Chaos)
// ============================================================================

export function PlaygroundScreen({
  teams,
  sessionKeys,
  onSessionKeyCreated,
  onInspectTrace,
  notify
}) {
  const [selectedTeamId, setSelectedTeamId] = useState(teams[0]?.id || '');
  const [manualApiKey, setManualApiKey] = useState('');
  const [model, setModel] = useState('auto');
  const [temperature, setTemperature] = useState(0.2);
  const [maxTokens, setMaxTokens] = useState(512);
  const [stream, setStream] = useState(true);
  const [toolsEnabled, setToolsEnabled] = useState(false);
  const [chaosHeader, setChaosHeader] = useState('none');
  const [messages, setMessages] = useState([
    { role: 'system', content: 'You are Tomato AI support assistant. Be concise and accurate.' },
    { role: 'user', content: 'Where is my refund for order ORD-1001? My phone is 9876543210.' }
  ]);
  const [inspectorTab, setInspectorTab] = useState('response');
  const [isStreaming, setIsStreaming] = useState(false);
  const [reqError, setReqError] = useState(null);
  const [responseState, setResponseState] = useState(null);

  useEffect(() => {
    if (!selectedTeamId && teams.length > 0) {
      setSelectedTeamId(teams[0].id);
    }
  }, [teams, selectedTeamId]);

  const teamSessionKey = useMemo(
    () => sessionKeys.find((k) => k.team_id === selectedTeamId) || null,
    [sessionKeys, selectedTeamId]
  );

  useEffect(() => {
    if (teamSessionKey?.secret) {
      setManualApiKey(teamSessionKey.secret);
    }
  }, [teamSessionKey]);

  const requestPayload = useMemo(() => {
    const payload = {
      model,
      messages,
      temperature: Number(temperature),
      max_tokens: Number(maxTokens),
      stream
    };
    if (toolsEnabled) {
      payload.tools = [
        {
          type: 'function',
          function: {
            name: 'get_order_details',
            description: 'Fetch order and refund status from mock orders DB',
            parameters: {
              type: 'object',
              properties: { order_id: { type: 'string' } },
              required: ['order_id']
            }
          }
        }
      ];
    }
    return payload;
  }, [model, messages, temperature, maxTokens, stream, toolsEnabled]);

  const provisionSandboxKey = async () => {
    if (!selectedTeamId) throw new Error('Select a team first.');
    const created = await api.createKey({
      team_id: selectedTeamId,
      name: 'Playground Sandbox Key',
      expires_in_days: 7
    });
    if (onSessionKeyCreated) {
      onSessionKeyCreated({
        id: created.id,
        name: created.name,
        team_id: created.team_id,
        secret: created.api_key
      });
    }
    setManualApiKey(created.api_key);
    return created.api_key;
  };

  const runLiveRequest = async () => {
    setIsStreaming(true);
    setReqError(null);
    const t0 = performance.now();

    try {
      let activeKey = manualApiKey.trim();
      if (!activeKey) {
        activeKey = await provisionSandboxKey();
        notify('Auto-provisioned a sandbox Bearer key for this team.', 'info');
      }

      setResponseState({
        traceId: 'pending...',
        text: '',
        rawJson: null,
        provider: 'pending',
        model,
        inputTokens: 0,
        outputTokens: 0,
        costInr: null,
        latencyMs: 0,
        gatewayOverheadMs: 0,
        cache: 'MISS',
        fallback: false,
        headers: {}
      });

      const { json, headers } = await api.chatCompletion({
        apiKey: activeKey,
        payload: requestPayload,
        chaosHeader,
        onChunk: (partialText) => {
          setResponseState((prev) => (prev ? { ...prev, text: partialText } : prev));
        }
      });

      const elapsedMs = Math.max(1, Math.round(performance.now() - t0));
      const msg = json?.choices?.[0]?.message || {};
      const displayText =
        msg.content ||
        (msg.tool_calls ? `Tool calls requested:\n${JSON.stringify(msg.tool_calls, null, 2)}` : '');

      setResponseState({
        traceId: headers['x-tomato-trace-id'],
        text: displayText,
        rawJson: json,
        provider: headers['x-tomato-provider'] || 'unknown',
        model: headers['x-tomato-model'] || json?.model || model,
        inputTokens: json?.usage?.prompt_tokens || 0,
        outputTokens: json?.usage?.completion_tokens || 0,
        latencyMs: elapsedMs,
        gatewayOverheadMs: Number(headers['x-tomato-gateway-overhead-ms'] || 0),
        cache: headers['x-tomato-cache'] || 'MISS',
        fallback: headers['x-tomato-fallback'] === 'true',
        headers
      });
    } catch (err) {
      setReqError(err.message || 'Gateway request failed');
      setResponseState((prev) =>
        err.payload
          ? {
              traceId: err.headers?.['x-tomato-trace-id'] || 'error',
              text: err.message,
              rawJson: err.payload,
              provider: err.headers?.['x-tomato-provider'] || 'none',
              model: err.headers?.['x-tomato-model'] || model,
              inputTokens: 0,
              outputTokens: 0,
              latencyMs: Math.round(performance.now() - t0),
              gatewayOverheadMs: Number(err.headers?.['x-tomato-gateway-overhead-ms'] || 0),
              cache: err.headers?.['x-tomato-cache'] || 'MISS',
              fallback: false,
              headers: err.headers || {}
            }
          : null
      );
    } finally {
      setIsStreaming(false);
    }
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Gateway Playground"
        subtitle="Send real requests to POST /v1/chat/completions with SSE streaming, PII redaction, and X-Tomato-Chaos."
        actions={<Badge variant="success">Live Gateway Endpoint</Badge>}
      />

      {reqError && <ErrorBanner message={reqError} />}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* LEFT PANEL: Request Configuration */}
        <Card className="lg:col-span-3 p-4 space-y-3.5 h-fit">
          <h3 className="text-[13px] font-semibold text-[#252525] border-b border-[#F0F0F0] pb-2">
            Request Configuration
          </h3>

          <div>
            <label className="block text-[11px] font-medium text-[#737373] mb-1">Team</label>
            <select
              value={selectedTeamId}
              onChange={(e) => {
                setSelectedTeamId(e.target.value);
                setManualApiKey('');
              }}
              className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              {teams.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.routing_policy})
                </option>
              ))}
            </select>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-[11px] font-medium text-[#737373]">Bearer API Key</label>
              <button
                type="button"
                onClick={async () => {
                  try {
                    await provisionSandboxKey();
                    notify('Generated and attached sandbox Bearer key.');
                  } catch (err) {
                    notify(err.message, 'error');
                  }
                }}
                className="text-[11px] text-[#D93636] hover:underline font-medium flex items-center gap-0.5"
              >
                <Key className="w-3 h-3" /> Generate Key
              </button>
            </div>
            <input
              type="text"
              value={manualApiKey}
              onChange={(e) => setManualApiKey(e.target.value)}
              placeholder="Auto-provisions if left blank"
              className="w-full text-[11px] font-mono border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            />
          </div>

          <div>
            <label className="block text-[11px] font-medium text-[#737373] mb-1">Model</label>
            <select
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="auto">auto (Route by Team Policy)</option>
              <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite (Gemini)</option>
              <option value="gemini-2.0-flash">gemini-2.0-flash (Gemini)</option>
              <option value="gpt-4o-mini">gpt-4o-mini (OpenAI)</option>
              <option value="gpt-4o">gpt-4o (OpenAI)</option>
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[11px] font-medium text-[#737373] mb-1">
                Temp: {temperature}
              </label>
              <input
                type="range"
                min="0"
                max="1"
                step="0.1"
                value={temperature}
                onChange={(e) => setTemperature(e.target.value)}
                className="w-full accent-[#D93636]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[#737373] mb-1">Max Tokens</label>
              <input
                type="number"
                value={maxTokens}
                onChange={(e) => setMaxTokens(e.target.value)}
                className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2 py-1"
              />
            </div>
          </div>

          <div className="space-y-2 pt-1">
            <label className="flex items-center justify-between text-[12px] cursor-pointer">
              <span className="text-[#252525]">Streaming (SSE)</span>
              <input
                type="checkbox"
                checked={stream}
                onChange={(e) => setStream(e.target.checked)}
                className="accent-[#D93636]"
              />
            </label>
            <label className="flex items-center justify-between text-[12px] cursor-pointer">
              <span className="text-[#252525]">Enable Tool Calling</span>
              <input
                type="checkbox"
                checked={toolsEnabled}
                onChange={(e) => setToolsEnabled(e.target.checked)}
                className="accent-[#D93636]"
              />
            </label>
          </div>

          <div className="pt-3 border-t border-[#E8E8E8]">
            <div className="flex items-center gap-1.5 mb-1.5">
              <Zap className="w-3.5 h-3.5 text-[#D93636]" />
              <span className="text-[12px] font-semibold text-[#252525]">Chaos Testing Hook</span>
            </div>
            <p className="text-[11px] text-[#737373] mb-2">
              Injects <code className="bg-[#F7F7F7] px-1 rounded">X-Tomato-Chaos</code> header to force provider failure and test fallback.
            </p>
            <select
              value={chaosHeader}
              onChange={(e) => setChaosHeader(e.target.value)}
              className="w-full text-[12px] border border-[#FAD4D4] bg-[#FFF1F1] text-[#B92C2C] font-medium rounded-md px-2.5 py-1.5"
            >
              <option value="none">None (Normal Routing)</option>
              <option value="fail-provider=openai">fail-provider=openai</option>
              <option value="fail-provider=gemini">fail-provider=gemini</option>
            </select>
          </div>
        </Card>

        {/* CENTRE PANEL: Request Editor */}
        <Card className="lg:col-span-5 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
            <h3 className="text-[13px] font-semibold text-[#252525]">Messages & Request Payload</h3>
            <button
              onClick={() => setMessages([...messages, { role: 'user', content: '' }])}
              className="text-[11px] font-medium text-[#D93636] hover:underline flex items-center gap-1"
            >
              <Plus className="w-3 h-3" /> Add Message
            </button>
          </div>

          <div className="space-y-2.5 max-h-60 overflow-y-auto pr-1">
            {messages.map((m, idx) => (
              <div key={idx} className="border border-[#E8E8E8] rounded-md p-2.5 bg-[#FAFAFA]">
                <div className="flex items-center justify-between mb-1.5">
                  <select
                    value={m.role}
                    onChange={(e) => {
                      const next = [...messages];
                      next[idx] = { ...next[idx], role: e.target.value };
                      setMessages(next);
                    }}
                    className="text-[11px] font-semibold uppercase bg-white border border-[#E0E0E0] rounded px-1.5 py-0.5"
                  >
                    <option value="system">system</option>
                    <option value="user">user</option>
                    <option value="assistant">assistant</option>
                  </select>
                  {messages.length > 1 && (
                    <button
                      onClick={() => setMessages(messages.filter((_, i) => i !== idx))}
                      className="text-[#737373] hover:text-[#DC2626]"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
                <textarea
                  rows={2}
                  value={m.content}
                  onChange={(e) => {
                    const next = [...messages];
                    next[idx] = { ...next[idx], content: e.target.value };
                    setMessages(next);
                  }}
                  className="w-full text-[12px] bg-white border border-[#E8E8E8] rounded p-2 focus:outline-none focus:border-[#D93636]"
                />
              </div>
            ))}
          </div>

          <div>
            <div className="text-[11px] font-semibold text-[#737373] mb-1">
              POST /v1/chat/completions
            </div>
            <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded-md p-3 overflow-x-auto max-h-44 text-[#252525]">
              {JSON.stringify(requestPayload, null, 2)}
            </pre>
          </div>

          <div className="flex items-center gap-2 pt-1 flex-wrap">
            <Button variant="primary" size="sm" onClick={runLiveRequest} disabled={isStreaming}>
              <Play className="w-3.5 h-3.5" /> {isStreaming ? 'Streaming...' : 'Send Request'}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                navigator.clipboard?.writeText(JSON.stringify(requestPayload, null, 2));
                notify('Request JSON copied to clipboard.');
              }}
            >
              <Copy className="w-3.5 h-3.5" /> Copy JSON
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setResponseState(null);
                setReqError(null);
                setChaosHeader('none');
              }}
            >
              Reset
            </Button>
          </div>
        </Card>

        {/* RIGHT PANEL: Response Inspector */}
        <Card className="lg:col-span-4 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
            <h3 className="text-[13px] font-semibold text-[#252525]">Response Inspector</h3>
            {responseState && (
              <Badge variant={reqError ? 'error' : responseState.fallback ? 'warning' : 'success'}>
                {reqError ? 'Error' : responseState.fallback ? 'Fallback Succeeded' : '200 OK'}
              </Badge>
            )}
          </div>

          <div className="flex border-b border-[#E8E8E8] gap-4 text-[12px]">
            {['response', 'json', 'headers', 'trace'].map((tab) => (
              <button
                key={tab}
                onClick={() => setInspectorTab(tab)}
                className={`pb-2 font-medium capitalize border-b-2 transition-colors ${
                  inspectorTab === tab
                    ? 'border-[#D93636] text-[#D93636]'
                    : 'border-transparent text-[#737373] hover:text-[#252525]'
                }`}
              >
                {tab === 'json' ? 'Raw JSON' : tab}
              </button>
            ))}
          </div>

          {!responseState ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center py-12 text-[#737373]">
              <Terminal className="w-7 h-7 mb-2 text-[#D4D4D4]" />
              <p className="text-[13px] font-medium text-[#252525]">Ready to test live gateway</p>
              <p className="text-[12px] mt-1 max-w-xs">
                Click Send Request to call POST /v1/chat/completions with real SSE streaming, guardrails, and optional Chaos fallback.
              </p>
            </div>
          ) : (
            <div className="space-y-3 flex-1 flex flex-col">
              {responseState.fallback && (
                <div className="p-2.5 rounded-md bg-[#FFFBEB] border border-[#FDE68A] text-[11px] text-[#92400E]">
                  <div className="font-semibold mb-0.5">Fallback Activated</div>
                  Primary provider failed or was skipped by X-Tomato-Chaos; served via {responseState.provider}.
                </div>
              )}

              {inspectorTab === 'response' && (
                <div className="p-3 bg-[#FAFAFA] border border-[#E8E8E8] rounded-md text-[13px] text-[#252525] whitespace-pre-wrap min-h-[120px]">
                  {responseState.text}
                  {isStreaming && <span className="inline-block w-1.5 h-3.5 bg-[#D93636] ml-1 align-middle" />}
                </div>
              )}

              {inspectorTab === 'json' && (
                <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded-md p-3 overflow-x-auto max-h-60">
                  {JSON.stringify(responseState.rawJson, null, 2)}
                </pre>
              )}

              {inspectorTab === 'headers' && (
                <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded-md p-3 overflow-x-auto">
                  {JSON.stringify(responseState.headers, null, 2)}
                </pre>
              )}

              {inspectorTab === 'trace' && (
                <div className="space-y-2 text-[12px]">
                  <div className="flex justify-between py-1 border-b border-[#F0F0F0]">
                    <span className="text-[#737373]">Trace ID</span>
                    <span className="font-mono font-medium">{responseState.traceId}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-[#F0F0F0]">
                    <span className="text-[#737373]">Gateway Overhead</span>
                    <span className="font-medium text-[#16803C]">{responseState.gatewayOverheadMs} ms</span>
                  </div>
                  {responseState.traceId && responseState.traceId !== 'pending...' && (
                    <Button
                      variant="secondary"
                      size="sm"
                      className="w-full mt-2"
                      onClick={() => onInspectTrace(responseState.traceId)}
                    >
                      Open Full Trace Inspector →
                    </Button>
                  )}
                </div>
              )}

              <div className="grid grid-cols-2 gap-2 pt-2 border-t border-[#F0F0F0] text-[12px] mt-auto">
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Selected Provider</div>
                  <div className="font-semibold capitalize">{responseState.provider} ({responseState.model})</div>
                </div>
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Latency / Overhead</div>
                  <div className="font-semibold">{responseState.latencyMs} ms ({responseState.gatewayOverheadMs} ms GW)</div>
                </div>
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Tokens (In / Out)</div>
                  <div className="font-semibold">{responseState.inputTokens} / {responseState.outputTokens}</div>
                </div>
                <div className="p-2 bg-[#FAFAFA] rounded border border-[#EFEFEF]">
                  <div className="text-[10px] text-[#737373]">Cache / Fallback</div>
                  <div className="font-semibold">{responseState.cache} · {responseState.fallback ? 'Fallback' : 'Primary'}</div>
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 08 — GUARDRAILS & SECURITY
// ============================================================================

export function GuardrailsScreen({ teams, onReloadTeams, notify }) {
  const [piiRules, setPiiRules] = useState({ phone: true, email: true, aadhaar: true, pan: true });
  const [jsonRepairRetries, setJsonRepairRetries] = useState(1);
  const [piiRedactedCount, setPiiRedactedCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [sampleText, setSampleText] = useState(
    'My phone number is 9876543210, email is rahul@gmail.com, PAN is ABCDE1234F, and Aadhaar is 2345 6789 0123.'
  );
  const [selectedTeamId, setSelectedTeamId] = useState(teams[0]?.id || '');
  const [newTopic, setNewTopic] = useState('');

  useEffect(() => {
    if (!selectedTeamId && teams.length > 0) setSelectedTeamId(teams[0].id);
  }, [teams, selectedTeamId]);

  const loadGuardrails = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getGuardrails();
      setPiiRules(res.pii_rules || { phone: true, email: true, aadhaar: true, pan: true });
      setJsonRepairRetries(res.json_repair_retries ?? 1);
      setPiiRedactedCount(res.pii_redacted_count ?? 0);
    } catch (err) {
      setError(err.message || 'Failed loading guardrails');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadGuardrails();
  }, [loadGuardrails]);

  const toggleRule = async (key, checked) => {
    const nextRules = { ...piiRules, [key]: checked };
    setPiiRules(nextRules);
    try {
      await api.updateGuardrails({ pii_rules: nextRules });
      notify(`Updated PII rule "${key}" (${checked ? 'enabled' : 'disabled'}).`);
    } catch (err) {
      notify(err.message || 'Failed updating guardrail rule', 'error');
    }
  };

  const redactedText = useMemo(() => {
    let out = sampleText;
    if (piiRules.phone) out = out.replace(/\b[6-9]\d{9}\b/g, '[PHONE_REDACTED]');
    if (piiRules.email) out = out.replace(/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/g, '[EMAIL_REDACTED]');
    if (piiRules.pan) out = out.replace(/\b[A-Z]{5}[0-9]{4}[A-Z]\b/g, '[PAN_REDACTED]');
    if (piiRules.aadhaar) out = out.replace(/\b\d{4}\s?\d{4}\s?\d{4}\b/g, '[AADHAAR_REDACTED]');
    return out;
  }, [sampleText, piiRules]);

  const activeTeam = teams.find((t) => t.id === selectedTeamId) || teams[0];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Guardrails & Security"
        subtitle="Protect customer PII before upstream LLM calls, enforce blocked topics, and validate JSON schemas."
      />

      {error && <ErrorBanner message={error} onRetry={loadGuardrails} />}

      {loading ? (
        <LoadingState label="Loading guardrail rules..." />
      ) : (
        <>
          <Card className="p-4 space-y-4">
            <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
              <div>
                <h2 className="text-[14px] font-semibold">A. PII Redaction (Pre-Provider & Pre-Log)</h2>
                <p className="text-[12px] text-[#737373]">
                  {piiRedactedCount} traces redacted in PostgreSQL · 0 raw leaks in traces
                </p>
              </div>
              <Badge variant="success">Active on Hot Path</Badge>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-[12px]">
              {[
                { key: 'phone', label: 'Phone Number (IN)' },
                { key: 'email', label: 'Email Address' },
                { key: 'aadhaar', label: 'Aadhaar (12-digit)' },
                { key: 'pan', label: 'PAN Card Pattern' }
              ].map((rule) => (
                <label key={rule.key} className="flex items-center justify-between p-2.5 border border-[#E8E8E8] rounded-md bg-[#FAFAFA] cursor-pointer">
                  <span className="font-medium">{rule.label}</span>
                  <input
                    type="checkbox"
                    checked={Boolean(piiRules[rule.key])}
                    onChange={(e) => toggleRule(rule.key, e.target.checked)}
                    className="accent-[#D93636]"
                  />
                </label>
              ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
              <div>
                <label className="block font-semibold text-[#737373] mb-1">Before (Raw Input Simulator)</label>
                <textarea
                  rows={3}
                  value={sampleText}
                  onChange={(e) => setSampleText(e.target.value)}
                  className="w-full border border-[#E0E0E0] rounded-md p-2.5 font-mono text-[12px]"
                />
              </div>
              <div>
                <label className="block font-semibold text-[#16803C] mb-1">After (Sent to LLM Provider & Trace Store)</label>
                <div className="w-full min-h-[76px] border border-[#BBF7D0] bg-[#ECFDF5]/40 rounded-md p-2.5 font-mono text-[12px] text-[#252525]">
                  {redactedText}
                </div>
              </div>
            </div>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card className="p-4 space-y-3">
              <h2 className="text-[14px] font-semibold">B. Blocked Topics Policy (Per Team)</h2>
              {activeTeam ? (
                <>
                  <select
                    value={selectedTeamId}
                    onChange={(e) => setSelectedTeamId(e.target.value)}
                    className="w-full text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
                  >
                    {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </select>
                  <div className="flex flex-wrap gap-1.5">
                    {(activeTeam.blocked_topics || []).map((topic) => (
                      <span key={topic} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#FFF1F1] border border-[#FAD4D4] text-[#D93636] text-[12px]">
                        {topic}
                        <button
                          onClick={async () => {
                            const nextTopics = (activeTeam.blocked_topics || []).filter((x) => x !== topic);
                            try {
                              await api.updateTeam(activeTeam.id, { blocked_topics: nextTopics });
                              await onReloadTeams();
                              notify(`Removed blocked topic "${topic}".`);
                            } catch (err) {
                              notify(err.message || 'Failed removing topic', 'error');
                            }
                          }}
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                  <div className="flex gap-2">
                    <input
                      value={newTopic}
                      onChange={(e) => setNewTopic(e.target.value)}
                      placeholder="Add blocked topic (e.g. gambling)"
                      className="flex-1 text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5"
                    />
                    <Button
                      variant="primary"
                      size="sm"
                      onClick={async () => {
                        if (!newTopic.trim()) return;
                        const nextTopics = [...new Set([...(activeTeam.blocked_topics || []), newTopic.trim()])];
                        try {
                          await api.updateTeam(activeTeam.id, { blocked_topics: nextTopics });
                          await onReloadTeams();
                          setNewTopic('');
                          notify('Blocked topic persisted to team policy.');
                        } catch (err) {
                          notify(err.message || 'Failed adding topic', 'error');
                        }
                      }}
                    >
                      Add
                    </Button>
                  </div>
                </>
              ) : (
                <p className="text-[12px] text-[#737373]">No teams available.</p>
              )}
            </Card>

            <Card className="p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-[14px] font-semibold">C. JSON Schema Validation & Repair</h2>
                <Badge variant="info">Auto-Repair Retries: {jsonRepairRetries}</Badge>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                {['Model Response', 'Validate JSON Schema', 'Invalid? Auto-Repair Prompt', 'Re-Validate', 'Return'].map((s, i, arr) => (
                  <React.Fragment key={s}>
                    <span className="px-2 py-1 rounded bg-[#FAFAFA] border border-[#E8E8E8] font-medium">{s}</span>
                    {i < arr.length - 1 && <ArrowRight className="w-3 h-3 text-[#D93636]" />}
                  </React.Fragment>
                ))}
              </div>
              <pre className="text-[11px] font-mono bg-[#F7F7F7] border border-[#E8E8E8] rounded p-2.5 overflow-x-auto">
{`{
  "type": "object",
  "required": ["order_id", "refund_eligible", "reason"],
  "properties": {
    "order_id": { "type": "string" },
    "refund_eligible": { "type": "boolean" },
    "reason": { "type": "string" }
  }
}`}
              </pre>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 09 — PROMPT REGISTRY
// ============================================================================

export function PromptRegistryScreen({ prompts, promptsLoading, promptsError, onReloadPrompts, notify, setConfirmDialog }) {
  const [selectedId, setSelectedId] = useState(prompts[0]?.id || '');
  const activePrompt = prompts.find((p) => p.id === selectedId) || prompts[0];
  const [selectedVer, setSelectedVer] = useState(activePrompt?.production_version || 'v1');
  const [compareMode, setCompareMode] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!selectedId && prompts.length > 0) {
      setSelectedId(prompts[0].id);
      setSelectedVer(prompts[0].production_version);
    }
  }, [prompts, selectedId]);

  const currentVerObj =
    activePrompt?.versions?.find((v) => v.version === selectedVer) ||
    activePrompt?.versions?.[activePrompt.versions.length - 1];

  const [draftSystem, setDraftSystem] = useState(currentVerObj?.system_template || '');
  const [draftUser, setDraftUser] = useState(currentVerObj?.user_template || '');

  useEffect(() => {
    if (currentVerObj) {
      setDraftSystem(currentVerObj.system_template || '');
      setDraftUser(currentVerObj.user_template || '');
    }
  }, [selectedId, selectedVer, activePrompt?.id]);

  const handleSaveNewVersion = async () => {
    if (!activePrompt || !draftSystem.trim()) return;
    setSaving(true);
    try {
      const createdVer = await api.createPromptVersion(activePrompt.name, {
        system_template: draftSystem,
        user_template: draftUser,
        summary: 'Updated via Prompt Registry',
        model: currentVerObj?.model || 'auto',
        temperature: currentVerObj?.temperature ?? 0.2
      });
      await onReloadPrompts();
      setSelectedVer(createdVer.version);
      notify(`Created ${activePrompt.name} ${createdVer.version} in PostgreSQL.`);
    } catch (err) {
      notify(err.message || 'Failed creating prompt version', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handlePromote = (ver) => {
    setConfirmDialog({
      title: `Promote ${activePrompt.name} ${ver} to Production?`,
      message: 'All applications resolving this prompt through the gateway will immediately use this version without a code deploy.',
      confirmLabel: 'Promote Live',
      onConfirm: async () => {
        try {
          await api.promotePromptVersion(activePrompt.name, { version: ver });
          await onReloadPrompts();
          notify(`Promoted ${activePrompt.name} ${ver} to Production (Redis cache invalidated).`);
        } catch (err) {
          notify(err.message || 'Failed promoting version', 'error');
        }
      }
    });
  };

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Prompt Registry"
        subtitle="Version, compare and promote production prompts without redeploying services."
        actions={
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" onClick={onReloadPrompts} disabled={promptsLoading}>
              <RefreshCw className={`w-3.5 h-3.5 ${promptsLoading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setCompareMode(!compareMode)}>
              <GitBranch className="w-3.5 h-3.5" /> {compareMode ? 'Back to Editor' : 'Compare Versions'}
            </Button>
          </div>
        }
      />

      {promptsError && <ErrorBanner message={promptsError} onRetry={onReloadPrompts} />}

      {promptsLoading && prompts.length === 0 ? (
        <LoadingState label="Loading prompt registry..." />
      ) : !activePrompt ? (
        <EmptyState title="No prompts registered" description="Seeded or user-created prompts will appear here." />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <Card className="lg:col-span-3 p-3 space-y-1 h-fit">
            <div className="text-[11px] font-semibold text-[#737373] uppercase px-2 pb-1">Registered Prompts</div>
            {prompts.map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  setSelectedId(p.id);
                  setSelectedVer(p.production_version);
                }}
                className={`w-full text-left px-2.5 py-2 rounded-md text-[12px] transition-colors ${
                  p.id === activePrompt.id ? 'bg-[#FFF1F1] text-[#D93636]' : 'hover:bg-[#F7F7F7] text-[#252525]'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold">{p.name}</span>
                  <Badge variant={p.id === activePrompt.id ? 'brand' : 'neutral'}>{p.production_version}</Badge>
                </div>
                <div className="text-[11px] text-[#737373] truncate mt-0.5">{p.description}</div>
              </button>
            ))}
          </Card>

          <Card className="lg:col-span-9 p-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#F0F0F0] pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-[15px] font-semibold font-mono">{activePrompt.name}</h2>
                  <Badge variant="success">Prod: {activePrompt.production_version}</Badge>
                </div>
                <p className="text-[12px] text-[#737373] mt-0.5">
                  {activePrompt.description} · Owner: {activePrompt.owner}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={selectedVer}
                  onChange={(e) => setSelectedVer(e.target.value)}
                  className="text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
                >
                  {(activePrompt.versions || []).map((v) => (
                    <option key={v.version} value={v.version}>
                      {v.version} — {v.summary || 'Snapshot'} {v.version === activePrompt.production_version ? '(PROD)' : ''}
                    </option>
                  ))}
                </select>
                {selectedVer !== activePrompt.production_version && (
                  <Button variant="primary" size="sm" onClick={() => handlePromote(selectedVer)}>
                    Promote {selectedVer}
                  </Button>
                )}
              </div>
            </div>

            {compareMode && activePrompt.versions.length >= 2 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-[12px]">
                <div className="border border-[#FECACA] bg-[#FEF2F2]/40 rounded-md p-3">
                  <div className="font-semibold text-[#DC2626] mb-1.5">
                    {activePrompt.versions[0].version} ({activePrompt.versions[0].summary})
                  </div>
                  <pre className="whitespace-pre-wrap font-mono text-[12px] text-[#252525]">
                    {activePrompt.versions[0].system_template}
                  </pre>
                </div>
                <div className="border border-[#BBF7D0] bg-[#ECFDF5]/40 rounded-md p-3">
                  <div className="font-semibold text-[#16803C] mb-1.5">
                    {activePrompt.versions[activePrompt.versions.length - 1].version} ({activePrompt.versions[activePrompt.versions.length - 1].summary})
                  </div>
                  <pre className="whitespace-pre-wrap font-mono text-[12px] text-[#252525]">
                    {activePrompt.versions[activePrompt.versions.length - 1].system_template}
                  </pre>
                </div>
              </div>
            ) : (
              <div className="space-y-3 text-[12px]">
                <div>
                  <label className="block font-semibold text-[#525252] mb-1">System Instructions</label>
                  <textarea
                    rows={5}
                    value={draftSystem}
                    onChange={(e) => setDraftSystem(e.target.value)}
                    className="w-full border border-[#E0E0E0] rounded-md p-3 font-mono text-[12px] focus:border-[#D93636] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-[#525252] mb-1">User Template</label>
                  <textarea
                    rows={3}
                    value={draftUser}
                    onChange={(e) => setDraftUser(e.target.value)}
                    className="w-full border border-[#E0E0E0] rounded-md p-3 font-mono text-[12px] focus:border-[#D93636] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-[#525252] mb-1">Template Variables</label>
                  <div className="flex flex-wrap gap-1.5">
                    {(activePrompt.variables || []).map((v) => (
                      <span key={v} className="font-mono text-[11px] bg-[#FFF1F1] text-[#D93636] border border-[#FAD4D4] px-2 py-0.5 rounded">
                        {v}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="flex items-center gap-2 pt-2">
                  <Button variant="primary" size="sm" onClick={handleSaveNewVersion} disabled={saving}>
                    {saving ? 'Saving...' : 'Create New Version'}
                  </Button>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 10 — EVALUATION CENTRE
// ============================================================================

export function EvaluationScreen({ prompts, onReloadPrompts, notify, setConfirmDialog }) {
  const [datasets, setDatasets] = useState([]);
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [running, setRunning] = useState(false);

  const [selectedPromptId, setSelectedPromptId] = useState(prompts[0]?.id || '');
  const [selectedDatasetId, setSelectedDatasetId] = useState('');
  const [versionPair, setVersionPair] = useState('v1,v2');
  const [modelPair, setModelPair] = useState('gemini-3.5-flash-lite,gpt-4o-mini');

  const loadEvalData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dsRes, runsRes] = await Promise.all([api.getEvalDatasets(), api.getEvalRuns()]);
      const dsList = dsRes.items || [];
      setDatasets(dsList);
      setRuns(runsRes.items || []);
      if (!selectedDatasetId && dsList.length > 0) setSelectedDatasetId(dsList[0].id);
    } catch (err) {
      setError(err.message || 'Failed loading evaluation data');
    } finally {
      setLoading(false);
    }
  }, [selectedDatasetId]);

  useEffect(() => {
    loadEvalData();
  }, [loadEvalData]);

  useEffect(() => {
    if (!selectedPromptId && prompts.length > 0) setSelectedPromptId(prompts[0].id);
  }, [prompts, selectedPromptId]);

  const activePrompt = prompts.find((p) => p.id === selectedPromptId) || prompts[0];
  const latestRun = runs[0] || null;
  const matrixRows = latestRun?.summary_matrix || [];

  const startEvaluation = async () => {
    if (!selectedPromptId || !selectedDatasetId) return;
    setRunning(true);
    try {
      const versions = versionPair.split(',').map((s) => s.trim()).filter(Boolean);
      const models = modelPair.split(',').map((s) => s.trim()).filter(Boolean);
      const created = await api.createEvalRun({
        prompt_id: selectedPromptId,
        dataset_id: selectedDatasetId,
        versions,
        models,
        execute_sync: false
      });
      notify(`Evaluation run ${created.id} started.`, 'info');

      // Poll until completed/failed (up to 30s)
      for (let i = 0; i < 30; i++) {
        await new Promise((r) => setTimeout(r, 1000));
        const detail = await api.getEvalRun(created.id);
        if (detail.status === 'completed' || detail.status === 'failed') {
          await loadEvalData();
          notify(
            detail.status === 'completed'
              ? `Evaluation ${created.id} completed!`
              : `Evaluation ${created.id} failed.`,
            detail.status === 'completed' ? 'success' : 'error'
          );
          break;
        }
      }
      await loadEvalData();
    } catch (err) {
      notify(err.message || 'Failed starting evaluation run', 'error');
    } finally {
      setRunning(false);
    }
  };

  const chartData = matrixRows.map((r) => ({
    config: `${r.version} · ${r.model}`,
    accuracy: Math.round((r.accuracy || 0) * 100),
    latency: r.avg_latency_ms || 0,
    cost: r.avg_cost_inr || 0,
    version: r.version
  }));

  const bestRow = [...matrixRows].sort((a, b) => (b.accuracy || 0) - (a.accuracy || 0))[0];

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Evaluation Centre"
        subtitle="Run 2-prompt × 2-model evaluations against PostgreSQL datasets before promoting to production."
        actions={
          <Button variant="secondary" size="sm" onClick={loadEvalData} disabled={loading}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </Button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadEvalData} />}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <KpiCard label="Total Eval Runs" value={runs.length} />
        <KpiCard
          label="Best Accuracy (Latest)"
          value={bestRow ? `${Math.round((bestRow.accuracy || 0) * 100)}%` : '—'}
          subtext={bestRow ? `${bestRow.version} · ${bestRow.model}` : 'No runs yet'}
        />
        <KpiCard
          label="Latest Status"
          value={latestRun ? latestRun.status : 'Idle'}
          subtext={latestRun ? latestRun.id : ''}
        />
        <KpiCard
          label="Datasets Available"
          value={datasets.length}
          subtext={datasets[0] ? `${datasets[0].name} (${datasets[0].case_count} cases)` : ''}
        />
      </div>

      {/* Run Configuration Bar */}
      <Card className="p-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end text-[12px]">
          <div>
            <label className="block font-medium text-[#737373] mb-1">1. Prompt</label>
            <select
              value={selectedPromptId}
              onChange={(e) => setSelectedPromptId(e.target.value)}
              className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              {prompts.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>
          <div>
            <label className="block font-medium text-[#737373] mb-1">2. Versions</label>
            <input
              value={versionPair}
              onChange={(e) => setVersionPair(e.target.value)}
              className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white font-mono"
            />
          </div>
          <div>
            <label className="block font-medium text-[#737373] mb-1">3. Models</label>
            <input
              value={modelPair}
              onChange={(e) => setModelPair(e.target.value)}
              className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white font-mono"
            />
          </div>
          <div>
            <label className="block font-medium text-[#737373] mb-1">4. Dataset</label>
            <select
              value={selectedDatasetId}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="w-full border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              {datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  {ds.name} ({ds.case_count} cases)
                </option>
              ))}
            </select>
          </div>
          <Button variant="primary" size="sm" onClick={startEvaluation} disabled={running} className="w-full">
            <Play className="w-3.5 h-3.5" /> {running ? 'Running Eval...' : 'Start Evaluation'}
          </Button>
        </div>
      </Card>

      {loading && runs.length === 0 ? (
        <LoadingState label="Loading evaluation runs..." />
      ) : matrixRows.length === 0 ? (
        <EmptyState
          title="No evaluation matrix yet"
          description="Click Start Evaluation above to run a 2-prompt × 2-model comparison against the golden dataset."
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <Card className="lg:col-span-7 overflow-hidden">
            <div className="px-4 py-3 border-b border-[#E8E8E8] flex items-center justify-between">
              <h3 className="text-[14px] font-semibold">Comparison Matrix ({latestRun.id})</h3>
              {bestRow && activePrompt && (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() =>
                    setConfirmDialog({
                      title: `Promote Winning Version (${bestRow.version})?`,
                      message: `${bestRow.version} on ${bestRow.model} achieved ${Math.round((bestRow.accuracy || 0) * 100)}% accuracy. Promote to Production?`,
                      confirmLabel: 'Promote Winner',
                      onConfirm: async () => {
                        try {
                          await api.promotePromptVersion(activePrompt.name, { version: bestRow.version });
                          await onReloadPrompts();
                          notify(`Promoted ${activePrompt.name} ${bestRow.version} to Production.`);
                        } catch (err) {
                          notify(err.message || 'Failed promoting version', 'error');
                        }
                      }
                    })
                  }
                >
                  Promote {bestRow.version}
                </Button>
              )}
            </div>
            <table className="w-full text-left border-collapse text-[13px]">
              <thead>
                <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                  <th className="py-2.5 px-4">Configuration</th>
                  <th className="py-2.5 px-4">Accuracy</th>
                  <th className="py-2.5 px-4">Avg Latency</th>
                  <th className="py-2.5 px-4">Avg Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0F0F0]">
                {matrixRows.map((r, i) => (
                  <tr key={i} className={bestRow && r === bestRow ? 'bg-[#FFF1F1]/40' : ''}>
                    <td className="py-2.5 px-4 font-medium">
                      {r.version} · <span className="font-mono">{r.model}</span>{' '}
                      {bestRow && r === bestRow && <Badge variant="brand">Top</Badge>}
                    </td>
                    <td className="py-2.5 px-4 font-semibold text-[#16803C]">
                      {Math.round((r.accuracy || 0) * 100)}% ({r.passed_cases}/{r.total_cases})
                    </td>
                    <td className="py-2.5 px-4">{r.avg_latency_ms} ms</td>
                    <td className="py-2.5 px-4">₹{Number(r.avg_cost_inr || 0).toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>

          <Card className="lg:col-span-5 p-4">
            <h3 className="text-[14px] font-semibold mb-3">Accuracy Comparison (%)</h3>
            <div className="h-52">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} layout="vertical" margin={{ top: 0, right: 15, left: 10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#F0F0F0" />
                  <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <YAxis type="category" dataKey="config" width={140} tick={{ fontSize: 10 }} />
                  <Tooltip contentStyle={{ fontSize: 12 }} />
                  <Bar dataKey="accuracy" fill="#D93636" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 11 — REQUEST TRACES & OBSERVABILITY
// ============================================================================

export function TracesScreen({ selectedTraceId, setSelectedTraceId }) {
  const [providerFilter, setProviderFilter] = useState('ALL');
  const [includeDemo, setIncludeDemo] = useState(true);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadTraces = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getTraces({ provider: providerFilter, includeDemo, limit: 50 });
      setData(res);
    } catch (err) {
      setError(err.message || 'Failed loading traces');
    } finally {
      setLoading(false);
    }
  }, [providerFilter, includeDemo]);

  useEffect(() => {
    loadTraces();
  }, [loadTraces]);

  const traces = data?.items || [];
  const summary = data?.summary || {};
  const activeTrace = traces.find((t) => t.id === selectedTraceId) || traces[0];
  const timelineSteps = activeTrace?.timeline_stages || [];

  const totalReqs = summary.total_requests || 0;
  const successRate = totalReqs > 0 ? ((1 - (summary.error_rate || 0)) * 100).toFixed(2) : '100.00';

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Request Traces"
        subtitle="Inspect every AI request lifecycle. Traces are persisted asynchronously and never contain raw customer PII."
        actions={
          <div className="flex items-center gap-2">
            <select
              value={providerFilter}
              onChange={(e) => setProviderFilter(e.target.value)}
              className="text-[12px] border border-[#E0E0E0] rounded-md px-2.5 py-1.5 bg-white"
            >
              <option value="ALL">All Providers</option>
              <option value="openai">OpenAI</option>
              <option value="gemini">Google Gemini</option>
              <option value="cache">Semantic Cache</option>
            </select>
            <Button variant="secondary" size="sm" onClick={loadTraces} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadTraces} />}

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3.5">
        <KpiCard label="Total Requests" value={totalReqs.toLocaleString('en-IN')} />
        <KpiCard label="Success Rate" value={`${successRate}%`} />
        <KpiCard label="Error Rate" value={`${((summary.error_rate || 0) * 100).toFixed(2)}%`} />
        <KpiCard label="P50 Latency" value={`${summary.p50_latency_ms || 0} ms`} />
        <KpiCard
          label="P95 Latency"
          value={`${summary.p95_latency_ms || 0} ms`}
          subtext={`GW Overhead p95: ${summary.p95_gateway_overhead_ms || 0} ms`}
        />
      </div>

      {loading && traces.length === 0 ? (
        <LoadingState label="Loading traces from PostgreSQL..." />
      ) : traces.length === 0 ? (
        <EmptyState
          title="No traces recorded yet"
          description="Send a request through API Playground or Refund Resolution Agent to generate live traces."
        />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <Card className="lg:col-span-7 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                    <th className="py-2.5 px-3">ID</th>
                    <th className="py-2.5 px-3">Team</th>
                    <th className="py-2.5 px-3">Provider / Model</th>
                    <th className="py-2.5 px-3">Cost</th>
                    <th className="py-2.5 px-3">Latency</th>
                    <th className="py-2.5 px-3">Cache</th>
                    <th className="py-2.5 px-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F0F0F0]">
                  {traces.map((tr) => (
                    <tr
                      key={tr.id}
                      onClick={() => setSelectedTraceId(tr.id)}
                      className={`cursor-pointer ${activeTrace?.id === tr.id ? 'bg-[#FFF1F1]' : 'hover:bg-[#FAFAFA]'}`}
                    >
                      <td className="py-2.5 px-3 font-mono font-medium text-[#D93636]">{tr.id}</td>
                      <td className="py-2.5 px-3 font-medium">{tr.team_name}</td>
                      <td className="py-2.5 px-3">
                        <span className="capitalize">{tr.provider}</span> · <span className="font-mono text-[#737373]">{tr.resolved_model}</span>
                      </td>
                      <td className="py-2.5 px-3">₹{Number(tr.cost_inr || 0).toFixed(4)}</td>
                      <td className="py-2.5 px-3">{tr.latency_ms} ms</td>
                      <td className="py-2.5 px-3">
                        <Badge variant={tr.cache_hit ? 'success' : 'neutral'}>{tr.cache_hit ? 'HIT' : 'MISS'}</Badge>
                      </td>
                      <td className="py-2.5 px-3">
                        <Badge variant={tr.status_code < 400 ? 'success' : 'error'}>{tr.status_code}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card className="lg:col-span-5 p-4 space-y-3">
            {activeTrace ? (
              <>
                <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
                  <div>
                    <h3 className="text-[14px] font-semibold font-mono">{activeTrace.id}</h3>
                    <div className="text-[11px] text-[#737373]">
                      {activeTrace.created_at ? activeTrace.created_at.slice(0, 19).replace('T', ' ') : ''}
                    </div>
                  </div>
                  <Badge variant={activeTrace.fallback_used ? 'warning' : activeTrace.status_code < 400 ? 'success' : 'error'}>
                    {activeTrace.fallback_used ? 'Fallback Used' : `HTTP ${activeTrace.status_code}`}
                  </Badge>
                </div>

                <div className="p-2.5 bg-[#FAFAFA] border border-[#E8E8E8] rounded text-[12px] space-y-1">
                  <div className="text-[10px] font-semibold text-[#737373] uppercase">Redacted Prompt Log (PII Safe)</div>
                  <div className="text-[#252525] break-words">{activeTrace.prompt_redacted}</div>
                </div>

                <div className="p-2.5 bg-[#FAFAFA] border border-[#E8E8E8] rounded text-[12px] space-y-1">
                  <div className="text-[10px] font-semibold text-[#737373] uppercase">Redacted Response Snippet</div>
                  <div className="text-[#252525] break-words">{activeTrace.response_redacted}</div>
                </div>

                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold text-[#737373] uppercase">Execution Timeline (10 Stages)</div>
                  {timelineSteps.map((s) => (
                    <div key={s.step} className="flex items-start justify-between text-[11px] py-1 border-b border-[#F5F5F5] last:border-0">
                      <div>
                        <div className="font-medium text-[#252525]">{s.step}</div>
                        <div className="text-[#737373]">{s.detail}</div>
                      </div>
                      <span className="font-mono text-[#525252] shrink-0">{s.ms}</span>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <div className="text-[13px] text-[#737373]">Select a trace to inspect.</div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 12 — REFUND RESOLUTION AI AGENT (Live Gateway + Mock Orders DB)
// ============================================================================

export function RefundAgentScreen({ prompts, onInspectTrace, notify }) {
  const refundPrompt = prompts.find((p) => p.name === 'refund_resolution') || prompts[0];
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [orders, setOrders] = useState([]);
  const [chat, setChat] = useState([
    { role: 'user', content: 'Hi, I ordered a product last week. Can you check my refund?' },
    {
      role: 'assistant',
      content: 'Sure! Could you please provide your order ID (e.g., ORD-1001, ORD-1002, or ORD-1003)?'
    }
  ]);
  const [lastStats, setLastStats] = useState(null);

  const loadOrders = useCallback(async () => {
    try {
      const res = await api.getRefundOrders();
      setOrders(res.items || []);
    } catch {
      setOrders([]);
    }
  }, []);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  const sendMessage = async (e) => {
    e.preventDefault();
    if (!input.trim() || sending) return;
    const userText = input.trim();
    setInput('');
    setSending(true);

    const historyPayload = chat
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .map((m) => ({ role: m.role, content: m.content }));

    setChat((prev) => [...prev, { role: 'user', content: userText }]);

    try {
      const res = await api.sendRefundAgentChat({
        message: userText,
        history: historyPayload,
        model: 'auto'
      });

      const toolEntries = (res.tool_calls || []).map((tc) => ({
        role: 'tool',
        toolName: tc.tool_name,
        args: tc.arguments,
        result: tc.result
      }));

      setChat((prev) => [...prev, ...toolEntries, { role: 'assistant', content: res.reply }]);
      setLastStats({
        traceId: res.trace_id,
        provider: `${res.provider} (${res.model})`,
        tokens: res.tokens_used,
        latency: res.gateway_overhead_ms,
        toolCalls: (res.tool_calls || []).length,
        promptVersion: res.prompt_version
      });
      await loadOrders();
    } catch (err) {
      notify(err.message || 'Refund Agent call failed', 'error');
      setChat((prev) => [
        ...prev,
        { role: 'assistant', content: `Error calling gateway: ${err.message}` }
      ]);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="space-y-4">
      <SectionHeader
        title="Refund Resolution Agent"
        subtitle="Reference AI agent communicating exclusively through POST /v1/chat/completions on the Tomato AI Gateway."
        actions={<Badge variant="warning">Mock Orders DB Only · No Real Transactions</Badge>}
      />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* LEFT: Agent Config + Live Mock Orders */}
        <Card className="lg:col-span-3 p-4 space-y-3 text-[12px] h-fit">
          <h3 className="text-[13px] font-semibold border-b border-[#F0F0F0] pb-2">Agent Configuration</h3>
          <div>
            <div className="text-[#737373]">Agent Name</div>
            <div className="font-semibold">Tomato Refund Resolver</div>
          </div>
          <div>
            <div className="text-[#737373]">Gateway Endpoint</div>
            <div className="font-mono text-[11px] bg-[#F7F7F7] px-2 py-1 rounded mt-0.5">POST /v1/chat/completions</div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <div className="text-[#737373]">Model</div>
              <div className="font-mono font-semibold">auto</div>
            </div>
            <div>
              <div className="text-[#737373]">Prompt Ver</div>
              <div className="font-mono font-semibold text-[#D93636]">
                {refundPrompt?.production_version || 'v3'}
              </div>
            </div>
          </div>
          <div>
            <div className="text-[#737373] mb-1.5">Enabled Tools (Postgres Mock DB)</div>
            <div className="space-y-1.5">
              {['get_order_details', 'check_refund_status', 'initiate_refund_request'].map((tool) => (
                <div key={tool} className="flex items-center gap-1.5 px-2 py-1 rounded bg-[#FAFAFA] border border-[#E8E8E8] font-mono text-[11px]">
                  <CheckCircle2 className="w-3 h-3 text-[#16803C]" /> {tool}
                </div>
              ))}
            </div>
          </div>
          <div className="pt-2 border-t border-[#F0F0F0] space-y-1.5">
            <div className="text-[11px] font-semibold text-[#737373] uppercase">Mock Orders</div>
            {orders.map((o) => (
              <div key={o.order_id} className="p-2 rounded bg-[#FAFAFA] border border-[#E8E8E8] text-[11px]">
                <div className="flex justify-between font-mono font-semibold">
                  <span>{o.order_id}</span>
                  <span>₹{o.amount_inr}</span>
                </div>
                <div className="text-[#737373] truncate">{o.refund_status}</div>
              </div>
            ))}
          </div>
        </Card>

        {/* CENTRE: Conversation */}
        <Card className="lg:col-span-6 p-4 flex flex-col h-[540px]">
          <div className="text-[13px] font-semibold border-b border-[#F0F0F0] pb-2 mb-3">
            Customer Conversation
          </div>
          <div className="flex-1 overflow-y-auto space-y-3 pr-1">
            {chat.map((msg, i) => {
              if (msg.role === 'tool') {
                return (
                  <div key={i} className="p-2.5 rounded-md bg-[#FAFAFA] border border-[#E8E8E8] text-[11px] font-mono">
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-semibold text-[#D93636]">Tool Call: {msg.toolName}</span>
                      <Badge variant="success">Executed (Mock DB)</Badge>
                    </div>
                    <div className="text-[#737373]">Args: {JSON.stringify(msg.args)}</div>
                    <div className="mt-1 text-[#252525] bg-white p-1.5 rounded border border-[#EFEFEF]">
                      Order: {msg.result?.order_id} · Status: {msg.result?.order_status || '—'} · Refund: {msg.result?.refund_status || msg.result?.message || JSON.stringify(msg.result)}
                    </div>
                  </div>
                );
              }
              const isUser = msg.role === 'user';
              return (
                <div key={i} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                  <div
                    className={`max-w-[85%] px-3 py-2 rounded-lg text-[13px] whitespace-pre-wrap ${
                      isUser
                        ? 'bg-[#D93636] text-white'
                        : 'bg-[#F7F7F7] border border-[#E8E8E8] text-[#252525]'
                    }`}
                  >
                    {msg.content}
                  </div>
                </div>
              );
            })}
            {sending && (
              <div className="flex justify-start">
                <div className="px-3 py-2 rounded-lg text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] text-[#737373] flex items-center gap-2">
                  <RefreshCw className="w-3.5 h-3.5 animate-spin text-[#D93636]" />
                  <span>Calling Gateway & executing order tools...</span>
                </div>
              </div>
            )}
          </div>
          <form onSubmit={sendMessage} className="mt-3 pt-3 border-t border-[#F0F0F0] flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={sending}
              placeholder="Ask about ORD-1001, ORD-1002, or ORD-1003..."
              className="flex-1 text-[13px] border border-[#E0E0E0] rounded-md px-3 py-2 focus:border-[#D93636] focus:outline-none"
            />
            <Button variant="primary" size="md" type="submit" disabled={sending}>
              <Send className="w-3.5 h-3.5" /> {sending ? 'Sending...' : 'Send'}
            </Button>
          </form>
        </Card>

        {/* RIGHT: Live Observability */}
        <Card className="lg:col-span-3 p-4 space-y-3 text-[12px] h-fit">
          <div className="flex items-center justify-between border-b border-[#F0F0F0] pb-2">
            <h3 className="text-[13px] font-semibold">Live Observability</h3>
            <Badge variant="success">Via Gateway</Badge>
          </div>
          {!lastStats ? (
            <p className="text-[#737373]">Send a message to inspect the live gateway trace and tool calls.</p>
          ) : (
            <>
              <div className="space-y-2">
                <div className="flex justify-between"><span className="text-[#737373]">Last Trace ID</span><span className="font-mono font-medium">{lastStats.traceId}</span></div>
                <div className="flex justify-between"><span className="text-[#737373]">Provider</span><span className="font-medium">{lastStats.provider}</span></div>
                <div className="flex justify-between"><span className="text-[#737373]">Prompt Ver</span><span className="font-mono font-medium">{lastStats.promptVersion}</span></div>
                <div className="flex justify-between"><span className="text-[#737373]">Tokens Used</span><span className="font-medium">{lastStats.tokens}</span></div>
                <div className="flex justify-between"><span className="text-[#737373]">GW Overhead</span><span className="font-medium">{lastStats.latency} ms</span></div>
                <div className="flex justify-between"><span className="text-[#737373]">Tool Calls</span><span className="font-medium">{lastStats.toolCalls}</span></div>
              </div>
              {lastStats.traceId && (
                <Button variant="secondary" size="sm" className="w-full" onClick={() => onInspectTrace(lastStats.traceId)}>
                  View Complete Trace →
                </Button>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  );
}

// ============================================================================
// SCREEN 13 — SYSTEM HEALTH
// ============================================================================

export function SystemHealthScreen() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getHealth();
      setData(res);
    } catch (err) {
      setError(err.message || 'Failed fetching system health');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  const services = data?.services || [];
  const overall = data?.overall_status || 'Checking';

  return (
    <div className="space-y-5">
      <SectionHeader
        title="System Health"
        subtitle="Monitor live connectivity, Redis stream queue depth, worker heartbeat, and provider status."
        actions={
          <div className="flex items-center gap-2">
            <Badge variant={overall === 'Operational' ? 'success' : 'warning'}>{overall}</Badge>
            <Button variant="secondary" size="sm" onClick={loadHealth} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </Button>
          </div>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadHealth} />}

      {loading && services.length === 0 ? (
        <LoadingState label="Checking platform services..." />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {services.map((s) => (
            <Card key={s.name} className="p-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[13px] font-semibold">{s.name}</span>
                <Badge
                  variant={
                    s.status === 'Operational'
                      ? 'success'
                      : s.status === 'Standby' || s.status === 'Unconfigured'
                      ? 'warning'
                      : 'error'
                  }
                >
                  {s.status}
                </Badge>
              </div>
              <div className="grid grid-cols-2 gap-2 text-[12px] pt-1">
                <div><span className="text-[#737373]">Uptime:</span> <span className="font-medium">{s.uptime}</span></div>
                <div><span className="text-[#737373]">Latency:</span> <span className="font-medium">{s.latency_ms} ms</span></div>
              </div>
              <div className="text-[11px] text-[#737373] pt-1 border-t border-[#F0F0F0]">{s.meta}</div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

// ============================================================================
// SCREEN 14 — AUDIT LOGS & SETTINGS
// ============================================================================

export function AuditLogsScreen() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAuditLogs(50);
      setLogs(res.items || []);
    } catch (err) {
      setError(err.message || 'Failed loading audit logs');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Audit Logs"
        subtitle="Immutable PostgreSQL record of administrative actions, key events, and automated policy triggers."
        actions={
          <Button variant="secondary" size="sm" onClick={loadLogs} disabled={loading}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </Button>
        }
      />
      {error && <ErrorBanner message={error} onRetry={loadLogs} />}
      {loading && logs.length === 0 ? (
        <LoadingState label="Loading audit logs..." />
      ) : logs.length === 0 ? (
        <EmptyState title="No audit logs yet" description="Team, key, prompt, and guardrail changes are recorded here." />
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b border-[#E8E8E8] bg-[#FAFAFA] text-[11px] font-semibold text-[#737373] uppercase">
                <th className="py-2.5 px-4">Timestamp</th>
                <th className="py-2.5 px-4">Actor</th>
                <th className="py-2.5 px-4">Action</th>
                <th className="py-2.5 px-4">Target</th>
                <th className="py-2.5 px-4">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0F0F0]">
              {logs.map((log) => (
                <tr key={log.id} className="hover:bg-[#FAFAFA]">
                  <td className="py-2.5 px-4 text-[#737373]">
                    {log.created_at ? log.created_at.slice(0, 19).replace('T', ' ') : ''}
                  </td>
                  <td className="py-2.5 px-4 font-medium">{log.actor}</td>
                  <td className="py-2.5 px-4 font-mono">{log.action}</td>
                  <td className="py-2.5 px-4"><Badge variant="neutral">{log.target}</Badge></td>
                  <td className="py-2.5 px-4 font-mono text-[#737373]">{log.source_ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}

export function SettingsScreen({ notify }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [evalHooksEnabled, setEvalHooksEnabled] = useState(true);
  const [cacheEnabled, setCacheEnabled] = useState(true);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getSettings();
      setData(res);
      setEvalHooksEnabled(Boolean(res.flags?.ENABLE_EVAL_TEST_HOOKS));
      setCacheEnabled(Boolean(res.flags?.SEMANTIC_CACHE_ENABLED));
    } catch (err) {
      setError(err.message || 'Failed loading settings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSettings();
  }, [loadSettings]);

  return (
    <div className="space-y-5 max-w-4xl">
      <SectionHeader title="Settings" subtitle="Workspace configuration, masked provider credentials, and test-hook flags." />
      {error && <ErrorBanner message={error} onRetry={loadSettings} />}
      {loading && !data ? (
        <LoadingState label="Loading platform settings..." />
      ) : (
        <Card className="p-4 space-y-4 text-[13px]">
          <h3 className="text-[14px] font-semibold border-b border-[#F0F0F0] pb-2">Provider Credentials (Masked)</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-[#737373] mb-1">OPENAI_API_KEY</label>
              <input
                readOnly
                value={data?.providers?.openai?.masked_preview || 'Not configured'}
                className="w-full font-mono text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] rounded px-3 py-1.5"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[#737373] mb-1">GEMINI_API_KEY</label>
              <input
                readOnly
                value={data?.providers?.gemini?.masked_preview || 'Not configured'}
                className="w-full font-mono text-[12px] bg-[#F7F7F7] border border-[#E8E8E8] rounded px-3 py-1.5"
              />
            </div>
          </div>

          <h3 className="text-[14px] font-semibold border-b border-[#F0F0F0] pb-2 pt-2">Runtime Feature Flags</h3>
          <label className="flex items-center justify-between text-[12px] cursor-pointer">
            <span>ENABLE_EVAL_TEST_HOOKS (Enables /api/eval/team & /api/eval/providers)</span>
            <input
              type="checkbox"
              checked={evalHooksEnabled}
              onChange={(e) => setEvalHooksEnabled(e.target.checked)}
              className="accent-[#D93636]"
            />
          </label>
          <label className="flex items-center justify-between text-[12px] cursor-pointer">
            <span>SEMANTIC_CACHE_ENABLED (pgvector semantic cache lookup)</span>
            <input
              type="checkbox"
              checked={cacheEnabled}
              onChange={(e) => setCacheEnabled(e.target.checked)}
              className="accent-[#D93636]"
            />
          </label>
          <div className="text-[11px] text-[#737373]">
            Embedding Provider: <span className="font-mono">{data?.flags?.EMBEDDING_PROVIDER}</span> · FX Rate:{' '}
            <span className="font-mono">₹{data?.flags?.USD_TO_INR_RATE}/USD</span> · CB Threshold:{' '}
            <span className="font-mono">{data?.flags?.CB_FAILURE_THRESHOLD}</span>
          </div>
          <Button
            variant="primary"
            size="sm"
            onClick={async () => {
              try {
                await api.updateSettings({
                  ENABLE_EVAL_TEST_HOOKS: evalHooksEnabled,
                  SEMANTIC_CACHE_ENABLED: cacheEnabled
                });
                await loadSettings();
                notify('Runtime settings saved.');
              } catch (err) {
                notify(err.message || 'Failed saving settings', 'error');
              }
            }}
          >
            Save Settings
          </Button>
        </Card>
      )}
    </div>
  );
}
