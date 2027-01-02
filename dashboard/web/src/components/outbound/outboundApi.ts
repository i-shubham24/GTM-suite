/**
 * Self-contained Outbound v2 API client (Sprint 5).
 * Relative /api/outbound/* URLs, cookies included, server "detail" surfaced as Error message.
 */

export type Origin = "live" | "sample" | "manual" | "import";
export type AiMode = "real" | "practice" | "none";
export type SendMode = "api" | "manual" | "practice" | "not_sent";

export interface OutboundBoardStep {
  count: number;
  label: string;
  [extra: string]: unknown;
}

export interface OutboundSettings {
  min_score: number;
  daily_send_cap: number;
  max_leads_per_pull: number;
  warmed_domains: string[];
  default_sending_domain: string;
}

export interface OutboundOverview {
  client_id: string;
  board: Record<"find" | "check" | "write" | "approve" | "send" | "track" | "learn", OutboundBoardStep> & {
    statuses: Record<string, number>;
  };
  metrics: {
    leads_found: number;
    verified_leads: number;
    dropped_unverified: number;
    dedup_skipped: number;
    campaigns_total: number;
    pilot_campaigns: number;
    active_campaigns: number;
    emails_sent_api: number;
    emails_sent_practice: number;
    replies_logged: number;
    suppressed_count: number;
    calls_logged: number;
    calls_booked: number;
  };
  settings: OutboundSettings;
  icp_count: number;
  connectors: {
    apollo: "real" | "practice";
    email_verifier: "real" | "practice";
    instantly: "real" | "practice";
  };
  controls: {
    stop_all_sending: boolean;
    paused: boolean;
    level: string;
    threshold: number;
    first_email_level: "L2";
    followups_level: "L3";
    raw_smtp: false;
  };
}

export interface IcpTarget {
  id: number;
  name: string;
  active: boolean;
  industries: string[];
  regions: string[];
  titles: string[];
  size_bands: string[];
  tech: string[];
  signals: string[];
  exclude_keywords: string[];
  created_at: string | null;
}

export interface IcpInput {
  name: string;
  industries: string[] | string;
  regions: string[] | string;
  titles: string[] | string;
  size_bands: string[] | string;
  tech?: string[] | string;
  signals?: string[] | string;
  exclude_keywords?: string[] | string;
  active?: boolean;
}

export interface OutboundLeadRow {
  find_id: number;
  opportunity_id: number | null;
  company_name: string;
  website: string;
  domain: string;
  contact_name: string;
  contact_title: string;
  contact_email: string;
  email_status: string;
  email_verified: boolean;
  suppressed: boolean;
  industry: string;
  employees: number | null;
  country: string;
  facts: string[];
  stack: string[];
  signals: string;
  icp_id: number | null;
  campaign_id: number | null;
  score: number | null;
  status: string;
  reasons: string[];
  matched_service: string;
  tier: number;
  dedup_matched: boolean;
  dedup_note: string;
  may_ai_speak: boolean;
  sequence_stopped: boolean;
  stop_reason: string;
  origin: Origin;
  ai_mode: AiMode;
  created_at: string | null;
}

export interface Campaign {
  id: number;
  name: string;
  icp_id: number | null;
  sending_domain: string;
  domain_warmed: boolean;
  instantly_campaign_id: string;
  daily_limit: number;
  active: boolean;
  status: string;
  pilot_sample_size: number;
  pilot_approved_count: number;
  pilot_remaining: number;
  pilot_gate_passed: boolean;
  enrolled_count: number;
  pending_approval_count: number;
  followup_sent_count: number;
  created_at: string | null;
}

export interface SequenceStep {
  step: number;
  subject: string;
  body: string;
  wait_days: number;
  checks?: { passed: boolean; violations: { code: string; message: string }[]; word_count: number };
}

export interface CampaignQueueItem {
  inbox_id: number;
  opportunity_id: number | null;
  find_id: number | null;
  company_name: string;
  contact_name: string;
  contact_email: string;
  email_verified: boolean;
  subject: string;
  body: string;
  word_count: number;
  steps: SequenceStep[];
  sent_steps: number[];
  sequence_stopped: boolean;
  stop_reason: string;
  personal_fact: string;
  score: number;
  decision: string;
  send_mode: SendMode;
  origin: Origin;
  ai_mode: AiMode;
  automation_level: string;
  violations: { code: string; message: string }[];
  created_at: string | null;
}

export interface SortedReplyItem {
  find_id: number;
  inbox_id: number | null;
  company_name: string;
  contact_email: string;
  category: string;
  reply_text: string;
  draft_text: string;
  decision: string;
  send_mode: SendMode;
  deal_id: number | null;
  created_at: string | null;
}

export interface SuppressionRow {
  id: number;
  email: string;
  reason: string;
  source_detail: string;
  created_at: string | null;
}

export interface CallBrief {
  who: string;
  company: { name: string; industry: string; employees: number | null; country: string; website: string };
  facts: { fact: string; source: string }[];
  opener: string;
  question: string;
  likely_objection: string;
  score: number;
  ai_mode: AiMode;
  ai_summary?: string;
}

export interface CallQueueItem {
  opportunity_id: number;
  find_id: number;
  company_name: string;
  contact_name: string;
  contact_title: string;
  contact_email: string;
  phone: string;
  website: string;
  industry: string;
  employees: number | null;
  country: string;
  score: number;
  tier: number;
  status: string;
  origin: Origin;
  call_brief: CallBrief;
  last_outcome: string;
  last_called_at: string | null;
  call_attempts: number;
  deal_id: number | null;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const { headers, ...rest } = init ?? {};
  const resp = await fetch(url, {
    credentials: "include",
    ...rest,
    headers: { "Content-Type": "application/json", ...(headers ?? {}) },
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    const detail = (body as { detail?: unknown }).detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

const BASE = "/api/outbound";

function withClient(
  path: string,
  clientId: string,
  params?: Record<string, string | number | boolean | undefined | null>,
): string {
  const qs = new URLSearchParams({ client_id: clientId });
  Object.entries(params ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "" && v !== "all") qs.set(k, String(v));
  });
  return `${BASE}${path}?${qs.toString()}`;
}

const post = <T>(path: string, clientId: string, body?: unknown) =>
  request<T>(withClient(path, clientId), { method: "POST", body: JSON.stringify(body ?? {}) });

const put = <T>(path: string, clientId: string, body: unknown) =>
  request<T>(withClient(path, clientId), { method: "PUT", body: JSON.stringify(body) });

const patch = <T>(path: string, clientId: string, body: unknown) =>
  request<T>(withClient(path, clientId), { method: "PATCH", body: JSON.stringify(body) });

export const outboundApi = {
  overview: (clientId: string) => request<OutboundOverview>(withClient("/overview", clientId)),
  updateSettings: (clientId: string, body: Partial<OutboundSettings>) => put<OutboundSettings>("/settings", clientId, body),

  icps: (clientId: string) => request<{ icps: IcpTarget[]; size_bands: string[] }>(withClient("/icps", clientId)),
  createIcp: (clientId: string, body: IcpInput) => post<IcpTarget>("/icps", clientId, body),
  updateIcp: (clientId: string, icpId: number, body: Partial<IcpInput>) => put<IcpTarget>(`/icps/${icpId}`, clientId, body),
  deleteIcp: (clientId: string, icpId: number) =>
    request<{ deleted: boolean; id: number }>(withClient(`/icps/${icpId}`, clientId), { method: "DELETE" }),

  discoverLeads: (clientId: string, body: { icp_id?: number | null; limit?: number; prospects?: Array<Record<string, unknown>> } = {}) =>
    post<{ run_id: number; status: string; mode: string; summary: string; counts: Record<string, number | string>; warnings: string[] }>(
      "/leads/discover",
      clientId,
      body,
    ),
  discoverWebLeads: (clientId: string, body: { icp_id?: number | null; limit?: number } = {}) =>
    post<{ run_id: number; status: string; mode: string; summary: string; discovered_sites?: number; counts: Record<string, number | string>; warnings: string[] }>(
      "/leads/discover-web",
      clientId,
      body,
    ),
  leads: (clientId: string, filters: { status?: string; verified_only?: boolean; min_score?: number; icp_id?: number } = {}) =>
    request<{ leads: OutboundLeadRow[]; counts: Record<string, number>; total: number }>(withClient("/leads", clientId, filters)),

  campaigns: (clientId: string) => request<{ campaigns: Campaign[] }>(withClient("/campaigns", clientId)),
  createCampaign: (
    clientId: string,
    body: { name: string; icp_id?: number | null; sending_domain?: string; domain_warmed?: boolean; instantly_campaign_id?: string; daily_limit?: number },
  ) => post<Campaign>("/campaigns", clientId, body),
  updateCampaign: (clientId: string, campaignId: number, body: Partial<Campaign>) =>
    patch<Campaign>(`/campaigns/${campaignId}`, clientId, body),
  enrollCampaign: (clientId: string, campaignId: number, body: { opportunity_ids?: number[]; limit?: number } = {}) =>
    post<{ campaign: Campaign; enrolled_count: number; blocked_count: number }>(`/campaigns/${campaignId}/enroll`, clientId, body),
  campaignQueue: (clientId: string, campaignId: number) =>
    request<{ campaign: Campaign; items: CampaignQueueItem[] }>(withClient(`/campaigns/${campaignId}/queue`, clientId)),
  editSequence: (clientId: string, inboxId: number, text: string) =>
    put<{ inbox_id: number; body: string; checks: { passed: boolean; violations: { code: string; message: string }[]; word_count: number } }>(
      `/sequences/${inboxId}`,
      clientId,
      { text },
    ),
  redraftSequence: (clientId: string, inboxId: number, note = "") =>
    post<{ inbox_id: number; subject: string; body: string }>(`/sequences/${inboxId}/redraft`, clientId, { note }),
  approveEmail: (clientId: string, campaignId: number, inboxId: number, editedText?: string) =>
    post<{ inbox_id: number; decision: string; send_mode: SendMode; campaign: Campaign }>(
      `/campaigns/${campaignId}/approve/${inboxId}`,
      clientId,
      { edited_text: editedText },
    ),
  rejectEmail: (clientId: string, campaignId: number, inboxId: number, reason = "") =>
    post<{ inbox_id: number; decision: string }>(`/campaigns/${campaignId}/reject/${inboxId}`, clientId, { reason }),
  approveBatch: (clientId: string, campaignId: number, limit = 20) =>
    post<{ approved_count: number; campaign: Campaign }>(`/campaigns/${campaignId}/approve-batch?limit=${limit}`, clientId, {}),
  runFollowups: (clientId: string, campaignId: number, forceDue = false) =>
    post<{ sent_count: number; stopped_count: number; skipped_count: number }>(
      `/campaigns/${campaignId}/followups/run`,
      clientId,
      { force_due: forceDue, require_pilot_gate: true },
    ),

  replies: (clientId: string) =>
    request<{ replies: SortedReplyItem[]; suppression: SuppressionRow[]; recent_classifications: { id: number; summary: string; at: string | null }[] }>(
      withClient("/replies", clientId),
    ),
  classifyReply: (
    clientId: string,
    body: { sender_email: string; reply_text: string; company_name?: string; subject?: string; is_bounce?: boolean },
  ) =>
    post<{ category: string; suppressed: boolean; deal_id: number | null; inbox_id: number | null }>(
      "/replies/classify",
      clientId,
      body,
    ),
  approveReplyDraft: (clientId: string, inboxId: number, editedText?: string) =>
    post<{ inbox_id: number; decision: string; send_mode: SendMode }>(`/replies/${inboxId}/approve`, clientId, {
      edited_text: editedText,
    }),
  addSuppression: (clientId: string, email: string, reason = "manual") =>
    post<{ id: number; email: string; reason: string; created: boolean }>("/suppression", clientId, { email, reason }),
  removeSuppression: (clientId: string, entryId: number) =>
    request<{ deleted: boolean; id: number }>(withClient(`/suppression/${entryId}`, clientId), { method: "DELETE" }),

  calls: (clientId: string, includeCompleted = false) =>
    request<{ calls: CallQueueItem[]; outcomes: string[] }>(withClient("/calls", clientId, { include_completed: includeCompleted })),
  refreshCallBrief: (clientId: string, opportunityId: number) =>
    post<{ opportunity_id: number; brief: CallBrief }>(`/calls/${opportunityId}/brief`, clientId, {}),
  logCallOutcome: (clientId: string, opportunityId: number, outcome: string, notes = "") =>
    post<{ opportunity_id: number; outcome_id: number; outcome: string; deal_id: number | null }>(
      `/calls/${opportunityId}/outcome`,
      clientId,
      { outcome, notes },
    ),
};

export default outboundApi;
