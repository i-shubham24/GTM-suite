/** Assistant + activity feed API helpers (Sprint 11). Kept here so shared lib files stay untouched. */

export interface AgentStepExecution {
  tool: string;
  status: "ok" | "skipped" | "error" | "pending";
  summary: string;
  title?: string;
  items?: Array<{ id?: number | string | null; title: string; sub?: string; chips?: string[]; url?: string }>;
  chips?: string[];
}

export interface NavigationHint {
  domain: string;
  subOption: string;
}

export interface PendingAction {
  token: string;
  tool: string;
  summary: string;
  effect: string;
  client_id: string;
  expires_at: string;
  warnings: string[];
}

export interface AgentCommandResponse {
  reply: string;
  mode: "real" | "practice";
  steps_executed: AgentStepExecution[];
  pending_action?: PendingAction | null;
  navigation_hint?: NavigationHint | null;
}

export type ActivityTone = "done" | "waiting" | "neutral" | "danger";

export interface ActivityEvent {
  id: string;
  kind: "run" | "ai_call" | "alert" | "send";
  helper: string;
  workflow: string;
  text: string;
  at: string | null;
  tone: ActivityTone;
  status: string;
  chips: string[];
  counts: Record<string, number>;
}

export interface ActivityFeedResponse {
  client_id: string;
  events: ActivityEvent[];
  totals: { runs: number; ai_calls: number; alerts: number; sends: number };
  limit: number;
}

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    const body = (await resp.json().catch(() => ({}))) as { detail?: string };
    throw new Error(body.detail || `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

export const agentApi = {
  confirm: (token: string, entityId: string) =>
    call<AgentCommandResponse>("/api/agent/confirm", {
      method: "POST",
      body: JSON.stringify({ token, entity_id: entityId }),
    }),
  cancel: (token: string, entityId: string) =>
    call<AgentCommandResponse>("/api/agent/cancel", {
      method: "POST",
      body: JSON.stringify({ token, entity_id: entityId }),
    }),
  mode: (entityId: string) =>
    call<{ entity_id: string; mode: "real" | "practice"; model: string }>(
      `/api/agent/mode?entity_id=${encodeURIComponent(entityId)}`,
    ),
  activity: (clientId: string, limit = 40) =>
    call<ActivityFeedResponse>(
      `/api/agent/activity?client_id=${encodeURIComponent(clientId)}&limit=${encodeURIComponent(String(limit))}`,
    ),
};

/** The active client is saved by the page shell under this key. */
export function storedClientId(fallback = "humble_solutions"): string {
  if (typeof window === "undefined") return fallback;
  try {
    return window.localStorage.getItem("gtm_active_client_id") || fallback;
  } catch {
    return fallback;
  }
}

export function timeAgo(iso: string | null, now: number = Date.now()): string {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "";
  const mins = Math.max(0, Math.round((now - t) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  return `${days} d ago`;
}
