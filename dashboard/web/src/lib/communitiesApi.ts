/**
 * Communities / Q&A API client (Sprint 6). Same base and credentials style as lib/api.ts:
 * relative /api/* URLs, cookies included, JSON in and out, server "detail" surfaced as the error message.
 */

export type Origin = "live" | "sample" | "manual" | "import";
export type AiMode = "real" | "practice" | "none";
export type SendMode = "api" | "manual" | "practice" | "not_sent";

export interface BoardStep {
  count: number;
  label: string;
  [extra: string]: unknown;
}

export interface BudgetStatus {
  cap: number;
  used: number;
  remaining: number;
  reached: boolean;
}

export interface CommunitiesSettings {
  daily_query_budget: number;
  freshness_days: number;
  max_results_per_query: number;
  max_drafts_per_run: number;
  capture_token_version: number;
}

export interface FinderRun {
  id?: number;
  run_id?: number;
  status: string;
  summary: string;
  counts: Record<string, number | string>;
  warnings: string[];
  mode?: string;
  trigger?: string;
  started_at?: string | null;
}

export interface Overview {
  client_id: string;
  board: Record<"find" | "check" | "write" | "approve" | "send" | "track" | "learn", BoardStep> & { statuses: Record<string, number> };
  budget: BudgetStatus;
  settings: CommunitiesSettings;
  search_mode: "real" | "practice";
  search_detail: string;
  watchlists: number;
  targets: number;
  controls: { stop_all_sending: boolean; paused: boolean; level: string; threshold: number; posting: "manual" };
  last_run: FinderRun | null;
}

export interface Watchlist {
  id: number;
  name: string;
  service: string;
  keywords: string[];
  negative_keywords: string[];
  phrase_variants: boolean;
  freshness_days: number | null;
  platforms: string[];
  active: boolean;
  last_run_at: string | null;
}

export interface WatchlistInput {
  name?: string;
  service?: string;
  keywords: string[] | string;
  negative_keywords?: string[] | string;
  phrase_variants?: boolean;
  freshness_days?: number | null;
  platforms?: string[];
}

export interface CommunityTarget {
  id: number;
  platform: string;
  platform_label: string;
  name: string;
  url: string;
  manual: boolean;
  searchable: boolean;
  cadence: "4h" | "daily" | "weekly" | string;
  services: string[];
  notes: string;
  active: boolean;
  last_checked_at: string | null;
}

export interface TargetType {
  id: string;
  label: string;
  searchable: boolean;
}

export interface WatchlistsResponse {
  watchlists: Watchlist[];
  targets: CommunityTarget[];
  target_types: TargetType[];
  settings: CommunitiesSettings;
}

export interface SearchQueryPreview {
  q: string;
  keyword: string;
  sites: string[];
  watchlist_name: string;
  variant: string;
  freshness_days: number;
}

export interface Thread {
  find_id: number;
  opportunity_id: number | null;
  inbox_id: number | null;
  title: string;
  snippet: string;
  url: string;
  platform: string;
  platform_label: string;
  community: string;
  watchlist: string;
  keyword: string;
  age_hours: number | null;
  found_at: string | null;
  score: number | null;
  status: string;
  reasons: string[];
  matched_service: string;
  region: string;
  tier: number | null;
  tier_signals: string[];
  confidence: number | null;
  trap: string;
  origin: Origin;
  ai_mode: AiMode;
  send_mode: SendMode;
  captured_by: string;
  has_draft: boolean;
}

export interface Violation {
  code: string;
  message: string;
}

export interface Reply {
  inbox_id: number;
  opportunity_id: number | null;
  title: string;
  thread_url: string;
  snippet: string;
  platform: string;
  platform_label: string;
  community: string;
  score: number;
  status: string;
  decision: string;
  reply_text: string;
  edited: boolean;
  versions: number;
  violations: Violation[];
  validator_warnings: string[];
  ai_warnings: string[];
  confidence: number;
  automation_level: string;
  assignee: string;
  origin: Origin;
  ai_mode: AiMode;
  send_mode: SendMode;
  copied_at: string | null;
  live_url: string;
  posted_by: string;
  posted_at: string | null;
}

export interface CopyPayload {
  inbox_id: number;
  reply_text: string;
  thread_url: string;
  open_label: string;
  platform_label: string;
  posting_steps: string[];
  word_count: number;
  char_count: number;
  violations: Violation[];
  warnings: string[];
  ready: boolean;
  sending_stopped: boolean;
  stopped_reason: string;
}

export interface PostedResult {
  send_id: number;
  status: string;
  send_mode?: string;
  live_url?: string;
  tracker_id?: number;
  duplicate: boolean;
  warnings: string[];
}

export interface TrackerCheck {
  label: string;
  at: string;
  method: string;
  reachable: boolean;
  check_by_hand: boolean;
  new_replies: number;
  detail: string;
}

export interface TrackedReply {
  tracker_id: number;
  opportunity_id: number | null;
  inbox_id: number | null;
  title: string;
  platform: string;
  platform_label: string;
  community: string;
  thread_url: string;
  comment_url: string;
  posted_by: string;
  posted_at: string | null;
  status: string;
  checks: TrackerCheck[];
  next_check: { label: string; at: string | null } | null;
  check_due_now: boolean;
  check_by_hand: boolean;
  new_replies: { id?: string; author?: string; text?: string; url?: string }[];
  replied: boolean;
  deal_id: number | null;
  origin: Origin;
}

export interface TrackerResponse {
  tracked: TrackedReply[];
  reply_inbox: { inbox_id: number; title: string; preview: string; url: string; decision: string; opportunity_id: number | null; created_at: string | null; origin: Origin }[];
}

export interface ManualRoundItem extends CommunityTarget {
  due: boolean;
  checked_today: boolean;
  captured_today: number;
  next_due_at: string | null;
}

export interface ManualRound {
  items: ManualRoundItem[];
  due_count: number;
  checked_today: number;
  captured_today: number;
  total: number;
}

export interface CaptureResult {
  find_id: number;
  opportunity_id: number;
  inbox_id: number | null;
  score: number;
  status: string;
  duplicate: boolean;
  platform_label: string;
  reasons: string[];
  trap?: string;
  warnings?: string[];
  message: string;
}

export interface DigestResult {
  week_label: string;
  title: string;
  markdown: string;
  items: { question: string; platform_label: string; community: string; got_replies: boolean }[];
  digest_id: number | null;
  publish_mode: "manual";
  message: string;
  topics: { pushed: { question: string; score: number }[]; count: number };
}

export interface CommunitiesMetrics {
  window_days: number;
  threads_found: number;
  threads_live: number;
  threads_sample: number;
  threads_captured: number;
  qualified: number;
  pct_qualified: number;
  traps_rejected: number;
  replies_posted: number;
  replies_per_day: number;
  conversations: number;
  reply_to_conversation_rate: number;
  deals: number;
  conversation_to_deal_rate: number;
  per_teammate: { teammate: string; posted: number; conversations: number; deals: number; conversation_rate: number }[];
  by_platform: { platform: string; platform_label: string; found: number; qualified: number }[];
}

export interface TelegramPreview {
  payload: { text: string; reply_markup: { inline_keyboard: { text: string; url?: string; callback_data?: string }[][] } };
  practice_secret: boolean;
  sent: false;
  note: string;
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

const BASE = "/api/communities";

function withClient(path: string, clientId: string, params?: Record<string, string | number | boolean | undefined | null>): string {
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

export const communitiesApi = {
  overview: (clientId: string) => request<Overview>(withClient("/overview", clientId)),
  updateSettings: (clientId: string, body: Partial<CommunitiesSettings>) => put<CommunitiesSettings>("/settings", clientId, body),

  watchlists: (clientId: string) => request<WatchlistsResponse>(withClient("/watchlists", clientId)),
  previewQueries: (clientId: string) =>
    request<{ count: number; within_budget_today: number; budget: BudgetStatus; queries: SearchQueryPreview[] }>(withClient("/watchlists/queries", clientId)),
  createWatchlist: (clientId: string, body: WatchlistInput) => post<Watchlist>("/watchlists", clientId, body),
  starterWatchlists: (clientId: string) => post<{ created: Watchlist[] }>("/watchlists/starter", clientId),
  resetWatchlists: (clientId: string) => post<{ paused: number; created: Watchlist[] }>("/watchlists/reset", clientId),
  updateWatchlist: (clientId: string, id: number, body: Partial<Watchlist>) => put<Watchlist>(`/watchlists/${id}`, clientId, body),
  deleteWatchlist: (clientId: string, id: number) => request<{ deleted: number }>(withClient(`/watchlists/${id}`, clientId), { method: "DELETE" }),
  createTarget: (clientId: string, body: Partial<CommunityTarget> & { platform: string; name: string }) => post<CommunityTarget>("/targets", clientId, body),
  updateTarget: (clientId: string, id: number, body: Partial<CommunityTarget>) => put<CommunityTarget>(`/targets/${id}`, clientId, body),
  deleteTarget: (clientId: string, id: number) => request<{ deleted: number }>(withClient(`/targets/${id}`, clientId), { method: "DELETE" }),

  runFinder: (clientId: string, maxQueries?: number) => post<FinderRun>("/finder/run", clientId, maxQueries ? { max_queries: maxQueries } : {}),
  finderRuns: (clientId: string) => request<{ runs: FinderRun[]; budget: BudgetStatus }>(withClient("/finder/runs", clientId)),
  threads: (clientId: string, filters: { min_score?: number; platform?: string; status?: string; origin?: string } = {}) =>
    request<{ threads: Thread[]; counts: Record<string, number>; total: number }>(withClient("/threads", clientId, filters)),
  draft: (clientId: string, opportunityId: number, body: { note?: string; force?: boolean } = {}) => post<Reply>(`/threads/${opportunityId}/draft`, clientId, body),

  replies: (clientId: string, state: "open" | "posted" | "skipped" | "all" = "open") =>
    request<{ replies: Reply[] }>(withClient("/replies", clientId, { state: state === "all" ? "everything" : state })),
  editReply: (clientId: string, inboxId: number, text: string) => put<Reply>(`/replies/${inboxId}`, clientId, { text }),
  copyReply: (clientId: string, inboxId: number) => request<CopyPayload>(withClient(`/replies/${inboxId}/copy`, clientId)),
  approveReply: (clientId: string, inboxId: number) => post<Reply>(`/replies/${inboxId}/approve`, clientId),
  skipReply: (clientId: string, inboxId: number, reason: string) => post<Reply>(`/replies/${inboxId}/skip`, clientId, { reason }),
  markPosted: (clientId: string, inboxId: number, liveUrl: string, finalText?: string) =>
    post<PostedResult>(`/replies/${inboxId}/posted`, clientId, { live_url: liveUrl, final_text: finalText ?? "" }),

  runTracker: (clientId: string, force = false) => post<{ counts: Record<string, number>; warnings: string[] }>("/tracker/run", clientId, { force }),
  tracker: (clientId: string) => request<TrackerResponse>(withClient("/tracker", clientId)),
  convertToDeal: (clientId: string, trackerId: number, body: { contact_name?: string; company_name?: string; notes?: string; deal_value?: number } = {}) =>
    post<{ deal_id: number; stage: string; duplicate: boolean }>(`/tracker/${trackerId}/deal`, clientId, body),

  capture: (clientId: string, body: { url?: string; text?: string; title?: string; platform?: string; target_id?: number | null }) =>
    post<CaptureResult>("/capture", clientId, body),
  bookmarklet: (clientId: string, baseUrl: string) =>
    request<{ bookmarklet: string; post_url: string; token_owner: string }>(withClient("/capture/bookmarklet", clientId, { base_url: baseUrl })),
  rotateBookmarklet: (clientId: string) => post<{ capture_token_version: number; message: string }>("/capture/bookmarklet/rotate", clientId),

  manualRound: (clientId: string) => request<ManualRound>(withClient("/manual-round", clientId)),
  markChecked: (clientId: string, targetId: number, note = "") => post<CommunityTarget>(`/manual-round/${targetId}/checked`, clientId, { note }),

  digest: (clientId: string, days = 7) => post<DigestResult>("/digest", clientId, { days, push_topics: true }),
  metrics: (clientId: string, days = 7) => request<CommunitiesMetrics>(withClient("/metrics", clientId, { days })),
  telegramPreview: (clientId: string, inboxId: number, stage: "approval" | "approved" = "approval") =>
    request<TelegramPreview>(withClient(`/telegram/preview/${inboxId}`, clientId, { stage })),
};

export default communitiesApi;
