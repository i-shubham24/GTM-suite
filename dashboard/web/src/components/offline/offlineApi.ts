/**
 * Offline & Partners API client (Sprint 10).
 * Self-contained client matching dashboard/api/routes/offline_v2.py (/api/offline/*).
 * Nothing here messages a shop or an agency: WhatsApp follow-ups are wa.me links a person opens.
 */

export type Origin = "live" | "sample" | "manual" | "import";
export type SendMode = "api" | "manual" | "practice" | "not_sent";
export type VisitStatus = "planned" | "visited" | "interested" | "follow_up" | "not_interested" | "won";
export type RewardStatus = "pending" | "approved" | "paid" | "rejected";

export interface OfflineSettings {
  landing_url: string;
  home_lat: number | null;
  home_lng: number | null;
  min_shop_score: number;
  reward_inr: number;
  whatsapp_template: string;
}

export interface OfflineRun {
  id: number;
  workflow: string;
  status: string;
  summary: string;
  counts: Record<string, number | string>;
  warnings: string[];
  started_at: string | null;
}

export interface OfflineOverview {
  client_id: string;
  active: boolean;
  inactive_reason: string;
  sources: { places: { mode: "real" | "practice"; detail: string } };
  numbers: {
    campaigns: number;
    scans: number;
    bookings: number;
    shops: number;
    good_fit_shops: number;
    visits: Record<string, number>;
    referral_codes: number;
    referred_leads: number;
    rewards: Record<RewardStatus, number>;
    agencies: number;
    agency_leads: number;
  };
  controls: { whatsapp: "link_only"; shop_messages: string; rewards: string };
  settings: OfflineSettings;
  runs: OfflineRun[];
}

export interface QrCampaign {
  id: number;
  name: string;
  owner: string;
  kind: string;
  code: string;
  active: boolean;
  landing_url: string;
  tracked_url: string;
  scan_url: string;
  utm_source: string;
  utm_medium: string;
  utm_campaign: string;
  utm_content: string;
  scans: number;
  unique_scans: number;
  last_scan_at: string | null;
  leads: number;
  bookings: number;
  deals: number;
  origin: Origin;
  created_at: string | null;
}

export interface Shop {
  find_id: number;
  name: string;
  category: string;
  area: string;
  address: string;
  lat: number | null;
  lng: number | null;
  phone: string;
  website: string;
  rating: number | null;
  reviews: number;
  online_ordering: boolean | null;
  score: number | null;
  status: string;
  reasons: string[];
  angles: string[];
  visit_id: number | null;
  visit_status: VisitStatus | null;
  origin: Origin;
  ai_mode: "real" | "practice" | "none";
  send_mode: SendMode;
  found_at: string | null;
}

export interface RouteStop {
  stop: number;
  find_id: number;
  name: string;
  address: string;
  area: string;
  phone: string;
  lat: number | null;
  lng: number | null;
  leg_km: number | null;
  score: number | null;
  visit_id: number | null;
  visit_status: VisitStatus | null;
  origin: Origin;
}

export interface RoutePlan {
  stops: RouteStop[];
  total_km: number;
  start: { lat: number; lng: number } | null;
  maps_url: string;
  note: string;
}

export interface Visit {
  id: number;
  shop_name: string;
  category: string;
  area: string;
  phone: string;
  has_website: boolean;
  status: VisitStatus;
  status_label: string;
  follow_up_date: string;
  follow_up_due: boolean;
  notes: string;
  deal_id: number | null;
  deal_stage: string | null;
  find_id: number | null;
  origin: Origin;
  send_mode: SendMode;
  created_at: string | null;
}

export interface ReferralCode {
  id: number;
  code: string;
  active: boolean;
  referrer_name: string;
  referrer_kind: string;
  reward_inr: number;
  link: string;
  leads: number;
  won: number;
  created_at: string | null;
}

export interface ReferredLead {
  id: number;
  code: string;
  name: string;
  company: string;
  phone: string;
  email: string;
  source: string;
  status: string;
  deal_id: number | null;
  deal_stage: string | null;
  created_at: string | null;
}

export interface Reward {
  id: number;
  code: string;
  referrer_name: string;
  lead_id: number;
  amount_inr: number;
  status: RewardStatus;
  paid_reference: string;
  history: { status: string; by: string; at: string; note?: string }[];
  created_at: string | null;
}

export interface Agency {
  find_id: number;
  name: string;
  area: string;
  address: string;
  phone: string;
  website: string;
  rating: number | null;
  reviews: number;
  services: string[];
  score: number | null;
  status: string;
  reasons: string[];
  outbound_lead_id: number | null;
  outbound_status: string | null;
  origin: Origin;
  send_mode: SendMode;
  found_at: string | null;
}

export interface FindRun {
  run_id: number;
  status: string;
  summary: string;
  counts: Record<string, number | string>;
  warnings: string[];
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

const BASE = "/api/offline";

export function offlineUrl(path: string, clientId: string, params?: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams({ client_id: clientId });
  Object.entries(params ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  });
  return `${BASE}${path}?${qs.toString()}`;
}

const send = <T>(method: string, path: string, clientId: string, body?: unknown) =>
  request<T>(offlineUrl(path, clientId), { method, body: JSON.stringify(body ?? {}) });

export const offlineApi = {
  overview: (clientId: string) => request<OfflineOverview>(offlineUrl("/overview", clientId)),
  updateSettings: (clientId: string, body: Partial<OfflineSettings>) => send<OfflineSettings>("PUT", "/settings", clientId, body),

  campaigns: (clientId: string) => request<{ campaigns: QrCampaign[] }>(offlineUrl("/qr", clientId)),
  createCampaign: (
    clientId: string,
    body: { name: string; owner?: string; landing_url?: string; kind?: string; utm_campaign?: string; utm_content?: string },
  ) => send<QrCampaign>("POST", "/qr", clientId, body),
  setCampaignActive: (clientId: string, id: number, active: boolean) => send<QrCampaign>("POST", `/qr/${id}/active`, clientId, { active }),
  qrPngUrl: (clientId: string, id: number, scale = 10) => offlineUrl(`/qr/${id}/png`, clientId, { scale }),

  findShops: (clientId: string, body: { area: string; category: string; limit?: number }) => send<FindRun>("POST", "/shops/find", clientId, body),
  shops: (clientId: string, minScore = 0) => request<{ shops: Shop[]; total: number }>(offlineUrl("/shops", clientId, { min_score: minScore })),
  pitch: (clientId: string, findId: number) => request<{ find_id: number; name: string; text: string; origin: Origin }>(offlineUrl(`/shops/${findId}/pitch`, clientId)),
  route: (clientId: string, body: { find_ids: number[]; start_lat?: number | null; start_lng?: number | null }) =>
    send<RoutePlan>("POST", "/shops/route", clientId, body),
  addToVisits: (clientId: string, findIds: number[]) => send<{ visits: Visit[] }>("POST", "/shops/visits", clientId, { find_ids: findIds }),

  visits: (clientId: string, status = "all") =>
    request<{ visits: Visit[]; counts: Record<string, number>; statuses: VisitStatus[] }>(offlineUrl("/visits", clientId, { status })),
  logVisit: (
    clientId: string,
    body: { shop_name: string; category?: string; area?: string; phone?: string; has_website?: boolean; status?: VisitStatus; follow_up_date?: string; notes?: string },
  ) => send<Visit>("POST", "/visits", clientId, body),
  updateVisit: (clientId: string, id: number, body: Partial<{ status: VisitStatus; follow_up_date: string; phone: string; has_website: boolean; notes: string }>) =>
    send<Visit>("PATCH", `/visits/${id}`, clientId, body),
  visitToDeal: (clientId: string, id: number, body: { deal_value?: number; mrr?: number; contact_name?: string } = {}) =>
    send<{ visit_id: number; deal_id: number; stage: string; duplicate: boolean }>("POST", `/visits/${id}/deal`, clientId, body),
  whatsappLink: (clientId: string, id: number, body: { offer?: string; sender?: string; company?: string; name?: string } = {}) =>
    send<{ visit_id: number; wa_link: string; text: string; send_mode: "not_sent"; sent: false; note: string }>("POST", `/visits/${id}/whatsapp`, clientId, body),

  referrals: (clientId: string) =>
    request<{ codes: ReferralCode[]; leads: ReferredLead[]; rewards: Reward[]; ledger_totals: Record<RewardStatus, number> }>(offlineUrl("/referrals", clientId)),
  createCode: (clientId: string, body: { referrer_name: string; referrer_kind?: string; referrer_contact?: string; reward_inr?: number | null; landing_url?: string }) =>
    send<{ id: number; code: string; link: string }>("POST", "/referrals/codes", clientId, body),
  addReferredLead: (clientId: string, body: { code: string; name?: string; company?: string; phone?: string; email?: string }) =>
    send<ReferredLead>("POST", "/referrals/leads", clientId, body),
  syncReferrals: (clientId: string) => send<{ linked: number }>("POST", "/referrals/sync", clientId),
  referralWon: (clientId: string, leadId: number, dealValue = 0) =>
    send<{ lead_id: number; reward_id: number; duplicate: boolean }>("POST", `/referrals/leads/${leadId}/won`, clientId, { deal_value: dealValue }),
  setRewardStatus: (clientId: string, rewardId: number, body: { status: RewardStatus; note?: string; paid_reference?: string }) =>
    send<Reward>("POST", `/referrals/rewards/${rewardId}/status`, clientId, body),

  findAgencies: (clientId: string, area: string) => send<FindRun>("POST", "/agencies/find", clientId, { area }),
  agencies: (clientId: string) => request<{ agencies: Agency[]; total: number }>(offlineUrl("/agencies", clientId)),
  agenciesToOutbound: (clientId: string, findIds: number[]) =>
    send<{ created: number[]; already_listed: number[]; track: string; note: string }>("POST", "/agencies/outbound", clientId, { find_ids: findIds }),
};

export function rupees(value: number | null | undefined): string {
  if (value == null) return "Not given";
  return `Rs ${Math.round(value).toLocaleString("en-IN")}`;
}

export default offlineApi;
