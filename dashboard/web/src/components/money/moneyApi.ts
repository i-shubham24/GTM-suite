/**
 * Money API client (Sprint 9).
 * Self-contained client matching dashboard/api/routes/money.py (/api/money/*).
 */

export type Origin = "live" | "sample" | "manual" | "import";

export interface TrendMonth {
  month: string;
  one_time_won_usd: number;
  mrr_active_usd: number;
  cash_collected_usd: number | null;
  money_in_usd: number;
  partner_payouts_paid_usd: number;
  ai_spend_usd: number;
  tool_spend_usd: number;
  net_usd: number;
}

export interface PillarRow {
  pillar: string;
  won_deals: number;
  revenue_usd: number;
  qualified_leads: number;
  ai_spend_usd: number;
  revenue_per_lead_usd: number | null;
  cost_per_lead_usd: number | null;
}

export interface RenewalRow {
  deal_id: number;
  company: string;
  renewal_date: string | null;
  days_left: number;
  source: string;
  mrr_usd: number;
  origin: Origin;
}

export interface MoneyRules {
  stale_days: number;
  proposal_no_reply_days: number;
  renewal_window_days: number;
  cooldown_days: number;
  default_commission_rate: number;
  tool_costs_monthly_usd: Record<string, number>;
}

export interface MoneyOverview {
  entity_id?: string;
  client_id?: string;
  one_time_won_usd: number;
  mrr_usd: number;
  active_mrr_usd: number;
  projected_annual_mrr_usd: number;
  pipeline_value_usd: number;
  won_deals_count: number;
  open_deals_count: number;
  partner_payouts: { pending_usd: number; ready_usd: number; due_usd: number; paid_usd: number };
  amc_renewals_due: RenewalRow[];
  amc_renewals_due_count: number;
  amc_renewals_mrr_at_stake_usd: number;
  ai_spend_usd: number;
  ai_spend_this_month_usd: number;
  tool_costs_monthly_usd: Record<string, number>;
  tool_spend_monthly_usd: number;
  qualified_leads_count: number;
  cost_per_qualified_lead_usd: number;
  per_pillar: PillarRow[];
  cash_flow_trend: TrendMonth[];
  cash_basis: "cash_collected" | "won_value";
  cash_tracked: boolean;
  sample_only: boolean;
  practice_note: string;
  rules: MoneyRules;
  month: string;
}

export interface FollowUp {
  id: number;
  deal_id: number;
  company: string;
  contact_email: string;
  stage: string;
  mrr_usd: number;
  reason: "stale_deal" | "proposal_no_reply" | "amc_renewal";
  reason_label: string;
  detail: string;
  days_idle: number;
  due_at: string | null;
  owner_name: string;
  status: "open" | "done" | "dismissed";
  origin: Origin;
  inbox_item_id: number | null;
  draft_status: string | null;
  draft_text: string;
  draft_ai_mode: string | null;
  draft_violations: { code: string; message: string }[];
  created_at: string | null;
}

export interface FollowUpsResponse {
  followups: FollowUp[];
  renewals: RenewalRow[];
  rules: MoneyRules;
}

export interface CheckResult {
  due: number;
  created: number;
  drafted: number;
  skipped: number;
  summary: string;
}

export interface CommissionRow {
  id: number;
  partner_id: number;
  partner_name: string;
  deal_id: number | null;
  deal_name: string;
  origin: Origin | string;
  invoice_type: string;
  period: string;
  invoice_amount: number;
  commission_rate: number;
  commission_amount: number;
  status: "Pending" | "Ready for Payout" | "Paid";
  notes: string;
  created_at: string | null;
  paid_at: string | null;
}

export interface Ledger {
  rows: CommissionRow[];
  totals: { pending_usd: number; ready_usd: number; due_usd: number; paid_usd: number };
  sample_rows: number;
  default_rate: number;
}

export interface ReportSummary {
  id: number;
  week: string;
  period_start: string | null;
  period_end: string | null;
  sample_only: boolean;
  text: string;
  sent_to: { user_id: number; name: string; delivered_via: string; at: string | null }[];
  trigger: string;
  headline: { wins: number; mrr_end_usd: number; mrr_change_usd: number; one_time_revenue_usd: number; new_deals: number };
  created_at: string | null;
}

export interface ReportsResponse {
  reports: ReportSummary[];
  last_full_week: string;
}

export interface ReportRun {
  id: number | null;
  week: string;
  text: string;
  delivered: { user_id: number; name: string; delivered_via: string }[];
  recipients: number;
}

export interface CaseStudy {
  id: number;
  deal_id: number | null;
  title: string;
  text: string;
  status: "draft" | "ready_to_publish" | "published" | "rejected";
  decision: string;
  origin: Origin;
  ai_mode: string;
  send_mode: string;
  numbers_used: string[];
  live_url: string;
  violations: { code: string; message: string }[];
  blocked: boolean;
}

export interface DealOption {
  id: number;
  company: string;
  stage: string;
  origin: Origin;
  deal_value: number;
  mrr: number;
  partner_id: number | null;
  contact_email: string;
  amc_renewal_date: string | null;
  won_at: string | null;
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

const BASE = "/api/money";
const q = (clientId: string) => `entity_id=${encodeURIComponent(clientId)}`;
const post = <T>(url: string, body?: unknown) =>
  request<T>(url, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

const moneyApi = {
  overview: (clientId: string) => request<MoneyOverview>(`${BASE}/overview?${q(clientId)}`),
  deals: (clientId: string) => request<DealOption[]>(`${BASE}/deals?${q(clientId)}`),
  saveRules: (clientId: string, rules: Partial<MoneyRules>) =>
    request<MoneyRules>(`${BASE}/rules`, { method: "PUT", body: JSON.stringify({ entity_id: clientId, ...rules }) }),

  followups: (clientId: string, status = "open") =>
    request<FollowUpsResponse>(`${BASE}/followups?${q(clientId)}&status=${encodeURIComponent(status)}`),
  runCheck: (clientId: string) => post<CheckResult>(`${BASE}/followups/check?${q(clientId)}`),
  draftFollowUp: (clientId: string, id: number) => post<FollowUp>(`${BASE}/followups/${id}/draft?${q(clientId)}`),
  setFollowUpStatus: (clientId: string, id: number, status: "done" | "dismissed" | "open") =>
    post<FollowUp>(`${BASE}/followups/${id}/status`, { entity_id: clientId, status }),
  draftForDeal: (clientId: string, dealId: number, reason: FollowUp["reason"]) =>
    post<FollowUp>(`${BASE}/deals/${dealId}/draft-followup`, { entity_id: clientId, reason }),
  setRenewal: (clientId: string, dealId: number, date: string | null) =>
    post<{ deal_id: number; amc_renewal_date: string | null }>(`${BASE}/deals/${dealId}/renewal`, {
      entity_id: clientId,
      amc_renewal_date: date,
    }),
  cashReceived: (clientId: string, dealId: number, body: { amount: number; kind: "one_time" | "monthly"; period?: string; note?: string }) =>
    post<{ commissions_ready: number[] }>(`${BASE}/deals/${dealId}/cash`, { entity_id: clientId, ...body }),

  commissions: (clientId: string, status?: string) =>
    request<Ledger>(`${BASE}/commissions?${q(clientId)}${status && status !== "all" ? `&status=${encodeURIComponent(status)}` : ""}`),
  syncCommissions: (clientId: string) => post<{ created: number; period: string }>(`${BASE}/commissions/sync?${q(clientId)}`),
  commissionCash: (clientId: string, id: number) => post<{ commission: CommissionRow }>(`${BASE}/commissions/${id}/cash-received?${q(clientId)}`),
  commissionStatus: (clientId: string, id: number, status: CommissionRow["status"]) =>
    post<CommissionRow>(`${BASE}/commissions/${id}/status`, { entity_id: clientId, status }),
  payoutPreview: (clientId: string) => post<{ text: string; ready_count: number; ready_usd: number }>(`${BASE}/commissions/payout-reminder?${q(clientId)}`),

  reports: (clientId: string) => request<ReportsResponse>(`${BASE}/reports?${q(clientId)}`),
  runReport: (clientId: string, send: boolean, week?: string) =>
    post<ReportRun>(`${BASE}/reports/run`, { entity_id: clientId, send, week: week || null }),

  caseStudies: (clientId: string) => request<CaseStudy[]>(`${BASE}/case-studies?${q(clientId)}`),
  draftCaseStudy: (clientId: string, dealId: number) => post<CaseStudy>(`${BASE}/case-studies/from-deal/${dealId}?${q(clientId)}`),
  approveCaseStudy: (clientId: string, id: number, editedText?: string) =>
    post<CaseStudy>(`${BASE}/case-studies/${id}/approve`, { entity_id: clientId, edited_text: editedText || null }),
  markPublished: (clientId: string, id: number, liveUrl: string) =>
    post<CaseStudy>(`${BASE}/case-studies/${id}/published`, { entity_id: clientId, live_url: liveUrl }),
};

export default moneyApi;

export function usd(n: number | null | undefined, digits = 0): string {
  if (n == null) return "Not tracked";
  return `$${Number(n).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

export const PILLAR_LABELS: Record<string, string> = {
  jobs: "Get Listed & Win Jobs",
  content: "Content",
  communities: "Communities",
  outbound: "Outbound",
  tenders: "Govt Tenders",
  offline: "Offline & Partners",
  inbound: "Inbound Desk",
};
