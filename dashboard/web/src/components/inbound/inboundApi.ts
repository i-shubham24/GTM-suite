/**
 * Self-contained API client for Sprint 3 Inbound Desk and Calls.
 * Uses relative /api/* URLs with credentials included, matching lib/api.ts.
 */

export type LeadSource = "form" | "gmail" | "calcom" | "whatsapp" | "manual";
export type LeadStatus = "new" | "replied" | "waiting" | "booked" | "closed";
export type EscalationStage = "within_window" | "due_soon" | "owner_alerted" | "backup_escalated" | "resolved";

export interface InboundViolation {
  code: string;
  message: string;
}

export interface InboundGateInfo {
  dedup_matched?: boolean;
  matched_account?: string;
  kept_owner?: string;
  audit_note?: string;
  needs_human_review?: boolean;
  tier?: number;
  tier_signals?: string[];
  may_ai_speak?: boolean;
  ai_block_reason?: string;
  score?: number;
}

export interface InboundLeadItem {
  id: number;
  client_id: string;
  source: LeadSource | string;
  contact_name: string;
  contact_email: string;
  phone: string;
  company: string;
  service: string;
  inquiry_type: string;
  status: LeadStatus | string;
  tier: number;
  may_ai_speak: boolean;
  handoff_reason: string;
  owner_name: string;
  backup_name: string;
  after_hours: boolean;
  reply_window_minutes: number;
  waiting_minutes: number | null;
  sla_remaining_minutes: number | null;
  escalation_stage: EscalationStage;
  escalated_from_name: string;
  first_reply_minutes: number | null;
  first_reply_by: string;
  human_reply_minutes: number | null;
  breached: boolean;
  breach_owner_alerted_at: string | null;
  breach_backup_alerted_at: string | null;
  first_reply_at: string | null;
  human_reply_at: string | null;
  booked_at: string | null;
  wa_link: string;
  inbox_item_id: number | null;
  deal_id: number | null;
  origin: "live" | "sample" | "manual" | string;
  received_at: string | null;
  message?: string;
  gate?: InboundGateInfo;
  first_reply_text?: string;
  draft_text?: string;
  inbox_status?: string;
  automation_level?: string;
  violations?: InboundViolation[];
  held_because?: string[];
}

export interface LeadBoardColumn {
  key: string;
  label: string;
  items: InboundLeadItem[];
}

export interface LeadBoardResponse {
  entity_id: string;
  columns: LeadBoardColumn[];
  total: number;
}

export interface InboundMetrics {
  entity_id: string;
  days: number;
  leads: number;
  median_first_reply_minutes: number | null;
  median_human_reply_minutes: number | null;
  after_hours_share: number | null;
  booked_rate: number | null;
  breaches: number;
  sla_breaches: number;
  escalations: number;
  escalation_count: number;
  tier1_leads: number;
  ai_replied_count: number;
  under_60s_count: number;
  waiting_now: number;
}

export interface InboundSettings {
  form_key: string;
  site_origins: string[];
  reply_window_business_min: number;
  reply_window_offhours_min: number;
  business_hours_start: number;
  business_hours_end: number;
  business_days: number[];
  timezone: string;
  approved_services: string[];
  owner_user_id: number | null;
  backup_user_id: number | null;
  inbound_addresses: string[];
}

export interface ServiceOption {
  value: string;
  label: string;
}

export interface TeamMemberOption {
  id: number;
  name: string;
  email: string;
  team_role: string;
}

export interface InboundSettingsView {
  entity_id: string;
  settings: InboundSettings;
  form_url: string;
  services: ServiceOption[];
  form_options: {
    services: ServiceOption[];
    inquiry_types: ServiceOption[];
  };
  team_members?: TeamMemberOption[];
}

export interface DealBriefOption {
  id: number;
  company_name: string;
  contact_name: string;
  contact_email: string;
  domain: string;
  stage: string;
  pre_call_brief: string;
  cal_booking_uid: string;
}

export interface BriefFact {
  fact: string;
  source_url?: string;
}

export interface PreCallBriefRecord {
  activity_id: number;
  deal_id: number;
  company_name: string;
  contact_name: string;
  contact_email: string;
  subject: string;
  summary: string;
  occurred_at: string | null;
  facts: BriefFact[];
  facts_origin: string;
  ai_mode: string;
  meeting_start: string;
}

export interface CallSummaryRecord {
  activity_id: number;
  deal_id: number;
  company_name: string;
  contact_name: string;
  contact_email: string;
  subject: string;
  summary: string;
  occurred_at: string | null;
  next_steps: Array<{ text?: string; owner?: string; due?: string }>;
  decisions: Array<{ text?: string }>;
  ai_mode: string;
  follow_up_subject: string;
  follow_up_body: string;
  inbox_item_id: number | null;
  inbox_status: string;
}

export interface CallsAndBriefsResponse {
  entity_id: string;
  deals: DealBriefOption[];
  briefs: PreCallBriefRecord[];
  call_summaries: CallSummaryRecord[];
}

export interface CallSummaryCreateResult {
  deal_id: number;
  summary: string;
  next_steps: Array<{ text?: string; owner?: string; due?: string }>;
  follow_up_subject: string;
  follow_up_body: string;
  inbox_item_id: number | null;
  ai_mode: string;
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error((body as { detail?: string }).detail || `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

const q = (clientId: string) => `entity_id=${encodeURIComponent(clientId)}`;

export const inboundApi = {
  board: (clientId: string) => req<LeadBoardResponse>(`/api/inbound/leads?${q(clientId)}`),
  lead: (clientId: string, leadId: number) => req<InboundLeadItem>(`/api/inbound/leads/${leadId}?${q(clientId)}`),
  replyToLead: (clientId: string, leadId: number, replyText: string, publishNow = true, confirmOverride = false) =>
    req<InboundLeadItem>(`/api/inbound/leads/${leadId}/reply`, {
      method: "POST",
      body: JSON.stringify({ entity_id: clientId, reply_text: replyText, publish_now: publishNow, confirm_override: confirmOverride }),
    }),
  markHumanReply: (clientId: string, leadId: number) =>
    req<InboundLeadItem>(`/api/inbound/leads/${leadId}/human-reply?${q(clientId)}`, { method: "POST" }),
  markBooked: (clientId: string, leadId: number) =>
    req<InboundLeadItem>(`/api/inbound/leads/${leadId}/booked?${q(clientId)}`, { method: "POST" }),
  logWhatsAppLead: (payload: {
    entity_id: string;
    name: string;
    phone: string;
    email?: string;
    company?: string;
    service?: string;
    inquiry_type?: string;
    message: string;
  }) =>
    req<InboundLeadItem>("/api/inbound/whatsapp", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  metrics: (clientId: string, days = 30) =>
    req<InboundMetrics>(`/api/inbound/metrics?${q(clientId)}&days=${days}`),
  checkReplyWindows: (clientId: string) =>
    req<{ checked: number; owner_alerts: number; backup_alerts: number }>(
      `/api/inbound/reply-windows/check?${q(clientId)}`,
      { method: "POST" },
    ),
  settings: (clientId: string) => req<InboundSettingsView>(`/api/inbound/settings?${q(clientId)}`),
  saveSettings: (clientId: string, updates: Partial<InboundSettings>) =>
    req<{ entity_id: string; settings: InboundSettings }>("/api/inbound/settings", {
      method: "PATCH",
      body: JSON.stringify({ entity_id: clientId, ...updates }),
    }),
  rotateKey: (clientId: string) =>
    req<{ entity_id: string; form_key: string }>(`/api/inbound/settings/rotate-key?${q(clientId)}`, {
      method: "POST",
    }),
  snippet: (clientId: string, apiBase = "") =>
    req<{ entity_id: string; snippet: string }>(
      `/api/inbound/snippet?${q(clientId)}${apiBase ? `&api_base=${encodeURIComponent(apiBase)}` : ""}`,
    ),
  callsAndBriefs: (clientId: string) => req<CallsAndBriefsResponse>(`/api/inbound/calls?${q(clientId)}`),
  buildPreCallBrief: (clientId: string, dealId: number) =>
    req<{ created: boolean; deal_id: number; brief: string; activity_id: number }>("/api/inbound/pre-call-brief", {
      method: "POST",
      body: JSON.stringify({ entity_id: clientId, deal_id: dealId }),
    }),
  summarizeCall: (clientId: string, dealId: number, transcript: string, source: "transcript" | "meet_doc" = "transcript") =>
    req<CallSummaryCreateResult>("/api/inbound/call-summary", {
      method: "POST",
      body: JSON.stringify({ entity_id: clientId, deal_id: dealId, transcript, source }),
    }),
};

export default inboundApi;
