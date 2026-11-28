// ---------------------------------------------------------------------------
// Console API — typed access to every OpenJarvis capability the dashboard
// exposes.
//
// `apiFetch` is the single low-level entry point used by the whole frontend;
// this module only adds JSON parsing, uniform error messages and a typed
// wrapper per endpoint, so the dashboard panels never talk raw HTTP.
// ---------------------------------------------------------------------------

import { apiFetch } from './api';

/** One voice of the unified catalog, as returned by ``/v1/speech/tts/voices``. */
export interface TtsVoiceEntry {
  id: string;
  backend: string;
  backend_label?: string;
  voice_id: string;
  name: string;
  language: string;
  language_name: string;
  gender: 'male' | 'female' | 'neutral' | string;
  engine: 'neural' | 'legacy' | string;
  local: boolean;
  cloud: boolean;
  default?: boolean;
}

export interface ConsoleError extends Error {
  status?: number;
  detail?: string;
}

function toError(message: string, status?: number, detail?: string): ConsoleError {
  const err = new Error(message) as ConsoleError;
  err.status = status;
  err.detail = detail;
  return err;
}

/** Pull a human-readable message out of a FastAPI error body. */
function readError(body: string): string | undefined {
  if (!body) return undefined;
  try {
    const parsed = JSON.parse(body);
    if (typeof parsed?.detail === 'string') return parsed.detail;
    if (Array.isArray(parsed?.detail)) {
      // Pydantic validation errors.
      return parsed.detail
        .map((d: { msg?: string; loc?: unknown[] }) =>
          d?.msg ? `${Array.isArray(d.loc) ? d.loc.join('.') : ''} ${d.msg}`.trim() : '',
        )
        .filter(Boolean)
        .join('; ');
    }
    if (parsed?.error) return String(parsed.error);
    if (parsed?.message) return String(parsed.message);
  } catch {
    /* not JSON — fall through */
  }
  return body.slice(0, 300);
}

// ---------------------------------------------------------------------------
// Generic verbs
// ---------------------------------------------------------------------------

export async function getJson<T = unknown>(path: string): Promise<T> {
  const res = await apiFetch(path);
  const text = await res.text();
  if (!res.ok) {
    throw toError(readError(text) || `GET ${path} failed (${res.status})`, res.status, text);
  }
  if (!text) return null as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    return text as unknown as T;
  }
}

export async function sendJson<T = unknown>(
  path: string,
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  body?: unknown,
): Promise<T> {
  const res = await apiFetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  if (!res.ok) {
    throw toError(readError(text) || `${method} ${path} failed (${res.status})`, res.status, text);
  }
  if (!text) return null as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    return text as unknown as T;
  }
}

// ---------------------------------------------------------------------------
// Shapes used by the dashboard
// ---------------------------------------------------------------------------

export interface ServerInfoPayload {
  version?: string;
  model?: string;
  engine?: string;
  device?: string;
  platform?: string;
  python?: string;
  [key: string]: unknown;
}

export interface ModelRow {
  id?: string;
  object?: string;
  created?: number;
  owned_by?: string;
  [key: string]: unknown;
}

export interface SavingsPayload {
  total_calls?: number;
  total_prompt_tokens?: number;
  total_completion_tokens?: number;
  total_tokens?: number;
  local_cost?: number;
  token_counting_version?: number;
  per_provider?: Array<{
    provider?: string;
    label?: string;
    input_cost?: number;
    output_cost?: number;
    total_cost?: number;
    energy_wh?: number;
    energy_joules?: number;
    flops?: number;
    [key: string]: unknown;
  }>;
  [key: string]: unknown;
}

export interface TelemetryStats {
  total_requests?: number;
  total_tokens?: number;
  total_cost?: number;
  total_latency?: number;
  total_energy_joules?: number;
  avg_throughput_tok_per_sec?: number;
  avg_gpu_utilization_pct?: number;
  avg_energy_per_output_token_joules?: number;
  avg_throughput_per_watt?: number;
  total_prefill_energy_joules?: number;
  total_decode_energy_joules?: number;
  avg_mean_itl_ms?: number;
  avg_median_itl_ms?: number;
  avg_p95_itl_ms?: number;
  [key: string]: unknown;
}

export interface EnergyPayload {
  total_energy_j?: number;
  energy_per_token_j?: number;
  avg_power_w?: number;
  cpu_temp_c?: number | null;
  gpu_temp_c?: number | null;
  [key: string]: unknown;
}

export interface TraceRow {
  id?: string;
  trace_id?: string;
  agent?: string;
  model?: string;
  started_at?: string;
  duration_ms?: number;
  status?: string;
  tokens?: number;
  [key: string]: unknown;
}

export interface AgentRow {
  id?: string;
  agent_id?: string;
  agent_type?: string;
  status?: string;
  state?: string;
  model?: string;
  created_at?: string;
  tools?: string[];
  [key: string]: unknown;
}

export interface MemoryStats {
  entries?: number;
  backend?: string;
  status?: string;
  [key: string]: unknown;
}

export interface MemorySearchHit {
  id?: string;
  content?: string;
  text?: string;
  score?: number;
  metadata?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface PendingApproval {
  action_id?: string;
  id?: string;
  agent_id?: string;
  tool?: string;
  tool_name?: string;
  arguments?: unknown;
  reason?: string;
  created_at?: string;
  status?: string;
  [key: string]: unknown;
}

export interface ToolRow {
  name?: string;
  description?: string;
  category?: string;
  requires_credentials?: boolean;
  [key: string]: unknown;
}

export interface ConnectorRow {
  id?: string;
  name?: string;
  description?: string;
  category?: string;
  connected?: boolean;
  status?: string;
  auth_type?: string;
  sync_status?: string;
  [key: string]: unknown;
}

export interface ChannelRow {
  name?: string;
  id?: string;
  status?: string;
  connected?: boolean;
  description?: string;
  [key: string]: unknown;
}

export interface SkillRow {
  name?: string;
  description?: string;
  source?: string;
  version?: string;
  [key: string]: unknown;
}

export interface SessionRow {
  id?: string;
  session_id?: string;
  agent?: string;
  created_at?: string;
  updated_at?: string;
  message_count?: number;
  [key: string]: unknown;
}

export interface DigestSchedule {
  enabled?: boolean;
  cron?: string;
  [key: string]: unknown;
}

export interface DigestArtifact {
  text?: string;
  sections?: string[] | Record<string, unknown>;
  sources_used?: string[];
  generated_at?: string;
  model_used?: string;
  voice_used?: string;
  audio_available?: boolean;
  [key: string]: unknown;
}

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export const consoleApi = {
  // System ----------------------------------------------------------------
  health: () => getJson<{ status?: string }>('/health'),
  serverInfo: () => getJson<ServerInfoPayload>('/v1/info'),
  savings: () => getJson<SavingsPayload>('/v1/savings'),
  telemetryStats: () => getJson<TelemetryStats>('/v1/telemetry/stats'),
  energy: () => getJson<EnergyPayload>('/v1/telemetry/energy'),
  traces: (limit = 25) => getJson<{ traces?: TraceRow[] } | TraceRow[]>(`/v1/traces?limit=${limit}`),
  resetTelemetry: () => sendJson('/v1/telemetry/reset', 'POST'),
  securityScan: () => getJson<Record<string, unknown>>('/v1/security/scan'),
  reloadCloud: () => sendJson('/v1/cloud/reload', 'POST'),

  // Models ----------------------------------------------------------------
  models: () => getJson<{ models?: ModelRow[] } | ModelRow[]>('/v1/models'),
  recommendedModel: () => getJson<{ model?: string; reason?: string }>('/v1/recommended-model'),
  pullModel: (name: string) => sendJson('/v1/models/pull', 'POST', { model: name }),
  deleteModel: (name: string) => sendJson(`/v1/models/${encodeURIComponent(name)}`, 'DELETE'),

  // Agents ----------------------------------------------------------------
  agents: () => getJson<{ registered?: unknown[]; running?: AgentRow[] }>('/v1/agents'),
  spawnAgent: (agentType: string, tools?: string[], agentId?: string) =>
    sendJson('/v1/agents', 'POST', { agent_type: agentType, tools, agent_id: agentId }),
  killAgent: (agentId: string) => sendJson(`/v1/agents/${encodeURIComponent(agentId)}`, 'DELETE'),
  messageAgent: (agentId: string, message: string) =>
    sendJson(`/v1/agents/${encodeURIComponent(agentId)}/message`, 'POST', { message }),

  // Managed agents --------------------------------------------------------
  managedAgents: () => getJson<{ agents?: AgentRow[] } | AgentRow[]>('/v1/managed-agents'),
  managedAgentTasks: (agentId: string) =>
    getJson<{ tasks?: unknown[] }>(`/v1/managed-agents/${encodeURIComponent(agentId)}/tasks`),
  managedAgentMessages: (agentId: string) =>
    getJson<{ messages?: unknown[] }>(`/v1/managed-agents/${encodeURIComponent(agentId)}/messages`),
  pauseManagedAgent: (agentId: string) =>
    sendJson(`/v1/managed-agents/${encodeURIComponent(agentId)}/pause`, 'POST'),
  resumeManagedAgent: (agentId: string) =>
    sendJson(`/v1/managed-agents/${encodeURIComponent(agentId)}/resume`, 'POST'),
  runManagedAgent: (agentId: string) =>
    sendJson(`/v1/managed-agents/${encodeURIComponent(agentId)}/run`, 'POST'),

  // Connectors & channels -------------------------------------------------
  connectors: () => getJson<{ connectors?: ConnectorRow[] } | ConnectorRow[]>('/v1/connectors'),
  connector: (id: string) => getJson<ConnectorRow>(`/v1/connectors/${encodeURIComponent(id)}`),
  connectConnector: (id: string, payload: Record<string, unknown> = {}) =>
    sendJson(`/v1/connectors/${encodeURIComponent(id)}/connect`, 'POST', payload),
  disconnectConnector: (id: string) =>
    sendJson(`/v1/connectors/${encodeURIComponent(id)}/disconnect`, 'POST'),
  syncConnector: (id: string) => sendJson(`/v1/connectors/${encodeURIComponent(id)}/sync`, 'POST'),
  connectorSyncStatus: (id: string) =>
    getJson<Record<string, unknown>>(`/v1/connectors/${encodeURIComponent(id)}/sync`),
  channels: () => getJson<{ channels?: ChannelRow[]; status?: string }>('/v1/channels'),
  channelStatus: () => getJson<Record<string, unknown>>('/v1/channels/status'),
  sendChannelMessage: (channel: string, content: string, conversationId?: string) =>
    sendJson('/v1/channels/send', 'POST', {
      channel,
      content,
      conversation_id: conversationId ?? '',
    }),

  // Memory ----------------------------------------------------------------
  memoryStats: () => getJson<MemoryStats>('/v1/memory/stats'),
  memoryConfig: () => getJson<Record<string, unknown>>('/v1/memory/config'),
  memorySearch: (query: string, topK = 8) =>
    sendJson<{ results?: MemorySearchHit[] }>('/v1/memory/search', 'POST', {
      query,
      top_k: topK,
    }),
  memoryStore: (content: string, metadata?: Record<string, unknown>) =>
    sendJson('/v1/memory/store', 'POST', { content, metadata }),
  memoryIndex: (path: string) => sendJson('/v1/memory/index', 'POST', { path }),

  // Skills, sessions, budget, learning ------------------------------------
  skills: () => getJson<{ skills?: SkillRow[] }>('/v1/skills'),
  sessions: (limit = 20) => getJson<{ sessions?: SessionRow[] }>(`/v1/sessions?limit=${limit}`),
  session: (sessionId: string) =>
    getJson<Record<string, unknown>>(`/v1/sessions/${encodeURIComponent(sessionId)}`),
  budget: () => getJson<{ limits?: Record<string, unknown>; usage?: Record<string, unknown> }>('/v1/budget'),
  setBudgetLimits: (limits: { max_tokens_per_day?: number; max_requests_per_hour?: number }) =>
    sendJson('/v1/budget/limits', 'PUT', limits),
  learningStats: () => getJson<Record<string, unknown>>('/v1/learning/stats'),
  learningPolicy: () => getJson<Record<string, unknown>>('/v1/learning/policy'),

  // Tools & approvals -----------------------------------------------------
  tools: () => getJson<{ tools?: ToolRow[] } | ToolRow[]>('/v1/tools'),
  toolCredentialStatus: (toolName: string) =>
    getJson<Record<string, unknown>>(
      `/v1/tools/${encodeURIComponent(toolName)}/credentials/status`,
    ),
  pendingApprovals: () => getJson<{ approvals?: PendingApproval[] } | PendingApproval[]>('/v1/approvals/pending'),
  approveAction: (actionId: string) =>
    sendJson(`/v1/approvals/${encodeURIComponent(actionId)}/approve`, 'POST'),
  denyAction: (actionId: string) =>
    sendJson(`/v1/approvals/${encodeURIComponent(actionId)}/deny`, 'POST'),

  // Digest ----------------------------------------------------------------
  digest: () => getJson<DigestArtifact>('/api/digest'),
  digestSchedule: () => getJson<DigestSchedule>('/api/digest/schedule'),
  setDigestSchedule: (enabled: boolean, cron: string) =>
    sendJson('/api/digest/schedule', 'POST', { enabled, cron }),
  generateDigest: () => sendJson<{ status?: string; text?: string }>('/api/digest/generate', 'POST'),
  digestHistory: () => getJson<Array<Record<string, unknown>>>('/api/digest/history'),

  // Learning loop / feedback ---------------------------------------------
  feedbackStats: () => getJson<Record<string, unknown>>('/v1/feedback/stats'),
  postFeedback: (traceId: string, score: number) =>
    sendJson('/v1/feedback', 'POST', { trace_id: traceId, score, source: 'dashboard' }),
  optimizeRuns: () => getJson<{ runs?: unknown[] } | unknown[]>('/v1/optimize/runs'),
  startOptimizeRun: (benchmark: string, maxTrials = 20, maxSamples = 50) =>
    sendJson('/v1/optimize/runs', 'POST', {
      benchmark,
      max_trials: maxTrials,
      max_samples: maxSamples,
    }),

  // Speech ----------------------------------------------------------------
  speechHealth: () => getJson<Record<string, unknown>>('/v1/speech/health'),
  ttsHealth: () => getJson<Record<string, unknown>>('/v1/speech/tts/health'),
  ttsVoices: () =>
    getJson<{
      available: boolean;
      backend?: string;
      voices?: TtsVoiceEntry[];
      voice_id?: string;
      speed?: number;
      reason?: string;
    }>('/v1/speech/tts/voices'),
  setTtsVoice: (voiceId?: string, speed?: number) =>
    sendJson<{ voice_id?: string; speed?: number }>('/v1/speech/tts/voice', 'PUT', {
      voice_id: voiceId,
      speed,
    }),
};
