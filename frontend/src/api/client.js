/**
 * Tomato AI Platform — Backend API Client
 * Supports same-origin reverse proxy (default '') or explicit VITE_API_BASE_URL.
 */

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

async function request(path, options = {}) {
  const url = `${BASE_URL}${path}`;
  const headers = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {})
  };

  const resp = await fetch(url, {
    ...options,
    headers
  });

  const contentType = resp.headers.get('content-type') || '';
  const data = contentType.includes('application/json')
    ? await resp.json().catch(() => null)
    : await resp.text().catch(() => null);

  if (!resp.ok) {
    const message =
      (data && data.error && data.error.message) ||
      (data && data.detail) ||
      `HTTP ${resp.status} ${resp.statusText}`;
    const err = new Error(message);
    err.status = resp.status;
    err.payload = data;
    throw err;
  }

  return data;
}

export const api = {
  baseUrl: BASE_URL,

  // Health & Overview
  getHealth: () => request('/api/admin/health'),
  getOverview: ({ includeDemo = true, days = 7 } = {}) =>
    request(`/api/admin/analytics/overview?include_demo=${includeDemo}&days=${days}`),

  // Teams
  getTeams: ({ includeDemo = true } = {}) =>
    request(`/api/admin/teams?include_demo=${includeDemo}`),
  createTeam: (payload) =>
    request('/api/admin/teams', { method: 'POST', body: JSON.stringify(payload) }),
  updateTeam: (teamId, payload) =>
    request(`/api/admin/teams/${encodeURIComponent(teamId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    }),

  // API Keys
  getKeys: (teamId) =>
    request(teamId ? `/api/admin/keys?team_id=${encodeURIComponent(teamId)}` : '/api/admin/keys'),
  createKey: (payload) =>
    request('/api/admin/keys', { method: 'POST', body: JSON.stringify(payload) }),
  revokeKey: (keyId) =>
    request(`/api/admin/keys/${encodeURIComponent(keyId)}/revoke`, { method: 'POST' }),

  // Providers & Circuit Breaker
  getProviders: () => request('/api/admin/providers'),
  toggleCircuitBreaker: (provider, payload) =>
    request(`/api/admin/providers/${encodeURIComponent(provider)}/circuit-breaker`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),

  // Semantic Cache
  getCache: () => request('/api/admin/cache'),
  updateCacheConfig: (payload) =>
    request('/api/admin/cache/config', { method: 'PUT', body: JSON.stringify(payload) }),
  clearCache: (teamId) =>
    request(teamId ? `/api/admin/cache?team_id=${encodeURIComponent(teamId)}` : '/api/admin/cache', {
      method: 'DELETE'
    }),
  deleteCacheEntry: (entryId) =>
    request(`/api/admin/cache/${encodeURIComponent(entryId)}`, { method: 'DELETE' }),

  // Guardrails
  getGuardrails: () => request('/api/admin/guardrails'),
  updateGuardrails: (payload) =>
    request('/api/admin/guardrails', { method: 'PUT', body: JSON.stringify(payload) }),

  // Prompts
  getPrompts: () => request('/api/admin/prompts'),
  createPrompt: (payload) =>
    request('/api/admin/prompts', { method: 'POST', body: JSON.stringify(payload) }),
  createPromptVersion: (name, payload) =>
    request(`/api/admin/prompts/${encodeURIComponent(name)}/versions`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  promotePromptVersion: (name, payload) =>
    request(`/api/admin/prompts/${encodeURIComponent(name)}/promote`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  diffPromptVersions: (name, versionA, versionB) =>
    request(
      `/api/admin/prompts/${encodeURIComponent(name)}/diff?version_a=${encodeURIComponent(
        versionA
      )}&version_b=${encodeURIComponent(versionB)}`
    ),

  // Evaluations
  getEvalDatasets: () => request('/api/admin/evals/datasets'),
  getEvalRuns: () => request('/api/admin/evals/runs'),
  getEvalRun: (runId) => request(`/api/admin/evals/runs/${encodeURIComponent(runId)}`),
  createEvalRun: (payload) =>
    request('/api/admin/evals/runs', { method: 'POST', body: JSON.stringify(payload) }),

  // Traces
  getTraces: ({ provider, includeDemo = true, limit = 50, offset = 0 } = {}) => {
    const params = new URLSearchParams({
      include_demo: String(includeDemo),
      limit: String(limit),
      offset: String(offset)
    });
    if (provider && provider !== 'ALL') params.set('provider', provider);
    return request(`/api/admin/traces?${params.toString()}`);
  },
  getTrace: (traceId) => request(`/api/admin/traces/${encodeURIComponent(traceId)}`),

  // Audit Logs & Settings
  getAuditLogs: (limit = 50) => request(`/api/admin/audit-logs?limit=${limit}`),
  getSettings: () => request('/api/admin/settings'),
  updateSettings: (payload) =>
    request('/api/admin/settings', { method: 'PUT', body: JSON.stringify(payload) }),

  // Reference Refund Resolution Agent
  getRefundOrders: () => request('/api/agent/refund/orders'),
  sendRefundAgentChat: (payload) =>
    request('/api/agent/refund/chat', { method: 'POST', body: JSON.stringify(payload) }),

  // Gateway Chat Completions (supports SSE ReadableStream & JSON)
  async chatCompletion({ apiKey, payload, chaosHeader, onChunk }) {
    const headers = {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`
    };
    if (chaosHeader && chaosHeader !== 'none') {
      headers['X-Tomato-Chaos'] = chaosHeader;
    }

    const resp = await fetch(`${BASE_URL}/v1/chat/completions`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload)
    });

    const respHeaders = {
      'x-tomato-trace-id': resp.headers.get('x-tomato-trace-id') || '',
      'x-tomato-provider': resp.headers.get('x-tomato-provider') || '',
      'x-tomato-model': resp.headers.get('x-tomato-model') || '',
      'x-tomato-cache': resp.headers.get('x-tomato-cache') || '',
      'x-tomato-fallback': resp.headers.get('x-tomato-fallback') || 'false',
      'x-tomato-gateway-overhead-ms': resp.headers.get('x-tomato-gateway-overhead-ms') || '0'
    };

    if (!resp.ok) {
      const errData = await resp.json().catch(() => null);
      const msg =
        (errData && errData.error && errData.error.message) ||
        (errData && errData.detail) ||
        `HTTP ${resp.status}`;
      const err = new Error(msg);
      err.status = resp.status;
      err.headers = respHeaders;
      err.payload = errData;
      throw err;
    }

    if (!payload.stream) {
      const json = await resp.json();
      return { json, headers: respHeaders };
    }

    // Parse OpenAI-compatible SSE stream
    const reader = resp.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';
    let fullText = '';
    let resolvedModel = respHeaders['x-tomato-model'] || payload.model;
    let usage = null;
    const toolCalls = [];

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (!line || !line.startsWith('data:')) continue;
        const dataStr = line.slice(5).trim();
        if (dataStr === '[DONE]') continue;
        try {
          const parsed = JSON.parse(dataStr);
          if (parsed.model) resolvedModel = parsed.model;
          if (parsed.usage) usage = parsed.usage;
          const choice = parsed.choices && parsed.choices[0];
          if (choice && choice.delta) {
            if (choice.delta.content) {
              fullText += choice.delta.content;
              if (onChunk) onChunk(fullText);
            }
            if (choice.delta.tool_calls) {
              toolCalls.push(...choice.delta.tool_calls);
            }
          }
        } catch {
          // Ignore partial or non-JSON keepalive lines
        }
      }
    }

    return {
      json: {
        id: `chatcmpl_${respHeaders['x-tomato-trace-id'] || 'stream'}`,
        object: 'chat.completion',
        model: resolvedModel,
        choices: [
          {
            index: 0,
            message: {
              role: 'assistant',
              content: fullText || null,
              ...(toolCalls.length > 0 ? { tool_calls: toolCalls } : {})
            },
            finish_reason: toolCalls.length > 0 ? 'tool_calls' : 'stop'
          }
        ],
        usage: usage || { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 }
      },
      headers: respHeaders
    };
  }
};
