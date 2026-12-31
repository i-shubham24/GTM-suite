/**
 * Govt Tenders API client (Sprint 10).
 * Self-contained client matching dashboard/api/routes/tenders_v2.py (/api/tenders/*).
 * Nothing here submits a bid: submitting is done by a person on GeM, then the bid reference is logged.
 */

export type Origin = "live" | "sample" | "manual" | "import";
export type AiMode = "real" | "practice" | "none";
export type SendMode = "api" | "manual" | "practice" | "not_sent";
export type RuleStatus = "pass" | "fail" | "unknown";
export type Suggestion = "bid" | "no_bid" | "check";
export type BidView = "all" | "open" | "decide" | "preparing" | "submitted" | "skipped";

export interface TendersSettings {
  keywords: string[];
  categories: string[];
  states: string[];
  min_value_inr: number;
  max_value_inr: number;
  sources: { gem: boolean; cppp: boolean };
  min_score: number;
  max_emd_inr: number | null;
  pull_hours_ist: number[];
}

export interface TendersRun {
  id?: number;
  run_id?: number;
  workflow?: string;
  trigger?: string;
  status: string;
  summary: string;
  counts: Record<string, number | string>;
  warnings: string[];
  started_at?: string | null;
}

export interface TendersBoard {
  find: number;
  found_today: number;
  read: number;
  check: number;
  decide: number;
  prepare: number;
  submit: number;
  track_won: number;
  track_lost: number;
  overdue: number;
  due_soon: number;
  skipped: number;
  statuses: Record<string, number>;
}

export interface TendersOverview {
  client_id: string;
  active: boolean;
  inactive_reason: string;
  board: TendersBoard | Record<string, never>;
  sources: { gem: { mode: "real" | "practice"; detail: string }; cppp: { mode: "practice"; detail: string } };
  controls: { submitting: "manual"; decision: string; reading: string; note: string };
  skip_reasons: string[];
  settings: TendersSettings;
  runs: TendersRun[];
}

export interface BidField {
  name: string;
  label: string;
  value: unknown;
  raw: string;
  page: number | null;
  snippet: string;
  confidence: number;
  source: "regex" | "ai" | "listing";
}

export interface VaultRule {
  rule: string;
  status: RuleStatus;
  required: string;
  have: string;
  reason: string;
  page: number | null;
}

export interface ChecklistItem {
  item: string;
  status: "have" | "missing" | "check" | "todo";
}

export interface BidPack {
  bid_number: string;
  checklist: ChecklistItem[];
  mapped_documents: { required: string; status: string; vault: string[]; note: string }[];
  missing_documents: string[];
  technical_outline: string[];
  price_sheet: { line: string; qty: number; unit_price_inr: number | null; gst_pct: number }[];
  eligibility_gaps: VaultRule[];
  submission: string;
  price_note: string;
}

export interface TenderResult {
  result: "won" | "lost" | "cancelled";
  l1_price_inr: number | null;
  winner: string;
  our_price_inr: number | null;
  our_rank: number | null;
  gap_pct: number | null;
  category: string;
  note: string;
}

export interface Bid {
  find_id: number;
  opportunity_id: number | null;
  inbox_id: number | null;
  bid_number: string;
  platform: string;
  platform_label: string;
  title: string;
  url: string;
  organisation: string;
  ministry: string;
  state: string;
  category: string;
  estimated_value_inr: number | null;
  emd_inr: number | null;
  deadline_ist: string | null;
  days_left: number | null;
  overdue: boolean;
  closed: boolean;
  reminders_sent: string[];
  score: number | null;
  suggestion: Suggestion | null;
  suggestion_label: string;
  reasons: string[];
  status: string;
  decision: string | null;
  skip_reason: string;
  vault_overall: RuleStatus | null;
  rules: VaultRule[];
  fields: BidField[];
  missing_fields: string[];
  read_status: string;
  read_warnings: string[];
  field_confidence: number | null;
  origin: Origin;
  ai_mode: AiMode;
  send_mode: SendMode;
  has_bid_pack: boolean;
  bid_pack: BidPack | null;
  bid_reference: string;
  submitted_at: string | null;
  submitted_by: string;
  result: TenderResult | null;
  found_at: string | null;
}

export interface VaultDocument {
  id: number;
  doc_type: string;
  label: string;
  value_or_url: string;
  turnover_inr: number;
  years_experience: number;
  verified: boolean;
  updated_at: string | null;
}

export interface PricingBucket {
  category?: string;
  results: number;
  won: number;
  lost: number;
  cancelled: number;
  avg_gap_pct: number | null;
  priced_results: number;
  win_rate_pct: number | null;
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

const BASE = "/api/tenders";

function withClient(path: string, clientId: string, params?: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams({ client_id: clientId });
  Object.entries(params ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  });
  return `${BASE}${path}?${qs.toString()}`;
}

const post = <T>(path: string, clientId: string, body?: unknown) =>
  request<T>(withClient(path, clientId), { method: "POST", body: JSON.stringify(body ?? {}) });

const put = <T>(path: string, clientId: string, body: unknown) =>
  request<T>(withClient(path, clientId), { method: "PUT", body: JSON.stringify(body) });

type WithBid<T> = T & { bid: Bid };

export const tendersApi = {
  overview: (clientId: string) => request<TendersOverview>(withClient("/overview", clientId)),
  updateSettings: (
    clientId: string,
    body: Partial<{
      keywords: string[] | string;
      categories: string[] | string;
      states: string[] | string;
      min_value_inr: number;
      max_value_inr: number;
      min_score: number;
      max_emd_inr: number | null;
      sources: { gem?: boolean; cppp?: boolean };
    }>,
  ) => put<TendersSettings>("/settings", clientId, body),

  pull: (clientId: string) => post<TendersRun>("/pull", clientId),
  addBid: (
    clientId: string,
    body: { bid_number: string; title?: string; category?: string; state?: string; deadline?: string; url?: string; text?: string },
  ) => post<{ find_id: number | null; counts: Record<string, number>; warnings: string[]; bid: Bid | null }>("/bids", clientId, body),
  bids: (clientId: string, view: BidView = "all") => request<{ bids: Bid[]; total: number }>(withClient("/bids", clientId, { view })),
  bid: (clientId: string, findId: number) => request<Bid>(withClient(`/bids/${findId}`, clientId)),
  attach: (clientId: string, findId: number, body: { text?: string; pdf_base64?: string }) =>
    post<WithBid<{ status: string; warnings: string[] }>>(`/bids/${findId}/attach`, clientId, body),

  decideBid: (clientId: string, findId: number, note = "") =>
    post<WithBid<{ status: string; bid_pack: BidPack; bid_pack_text: string }>>(`/bids/${findId}/bid`, clientId, { note }),
  skipBid: (clientId: string, findId: number, reason: string) =>
    post<WithBid<{ status: string; reason: string }>>(`/bids/${findId}/skip`, clientId, { reason }),
  bidAnyway: (clientId: string, findId: number) => post<WithBid<{ status: string }>>(`/bids/${findId}/bid-anyway`, clientId),
  markSubmitted: (clientId: string, findId: number, bidReference: string, ourPriceInr?: number | null) =>
    post<WithBid<{ send_id: number; status: string; send_mode: "manual"; duplicate: boolean }>>(`/bids/${findId}/submitted`, clientId, {
      bid_reference: bidReference,
      our_price_inr: ourPriceInr ?? null,
    }),
  recordResult: (
    clientId: string,
    findId: number,
    body: { result: "won" | "lost" | "cancelled"; l1_price_inr?: number | null; winner?: string; our_price_inr?: number | null; our_rank?: number | null; note?: string },
  ) => post<WithBid<{ status: string; result: TenderResult }>>(`/bids/${findId}/result`, clientId, body),
  pack: (clientId: string, findId: number) =>
    request<{ bid_number: string; pack: BidPack; text: string }>(withClient(`/bids/${findId}/pack`, clientId)),

  pricing: (clientId: string) => request<{ by_category: PricingBucket[]; total: PricingBucket }>(withClient("/pricing", clientId)),
  vault: (clientId: string) => request<{ documents: VaultDocument[]; facts: Record<string, unknown> }>(withClient("/vault", clientId)),
  addVault: (
    clientId: string,
    body: { doc_type: string; label: string; value_or_url?: string; turnover_inr?: number | null; years_experience?: number | null; verified?: boolean },
  ) => post<{ id: number; rechecked_bids: number }>("/vault", clientId, body),
  runReminders: (clientId: string) => post<{ sent: number; overdue: string[] }>("/reminders/run", clientId),
  runs: (clientId: string) => request<{ runs: TendersRun[] }>(withClient("/runs", clientId)),
};

export function inr(value: number | null | undefined): string {
  if (value == null) return "Not given";
  if (value >= 1e7) return `Rs ${(value / 1e7).toFixed(2).replace(/\.?0+$/, "")} crore`;
  if (value >= 1e5) return `Rs ${(value / 1e5).toFixed(2).replace(/\.?0+$/, "")} lakh`;
  return `Rs ${Math.round(value).toLocaleString("en-IN")}`;
}

export function deadlineText(bid: Pick<Bid, "deadline_ist" | "days_left" | "closed">): string {
  if (!bid.deadline_ist) return "End date not found";
  const d = new Date(bid.deadline_ist);
  const when = Number.isNaN(d.getTime())
    ? bid.deadline_ist
    : d.toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  if (bid.closed) return `Closed ${when}`;
  if (bid.days_left == null) return when;
  const days = bid.days_left;
  return days < 1 ? `${when} (under a day left)` : `${when} (${Math.floor(days)} days left)`;
}

export default tendersApi;
