/**
 * Freelance platforms / Jobs API client (Sprint 4).
 * Self-contained client matching dashboard/api/routes/jobs_v2.py (/api/jobs/*).
 */

export type Origin = "live" | "sample" | "manual" | "import";
export type AiMode = "real" | "practice" | "none";
export type SendMode = "api" | "manual" | "practice" | "not_sent";

export interface BoardStep {
  count: number;
  label: string;
  [extra: string]: unknown;
}

export type ScanSourceKey = "freelancer" | "job_boards" | "upwork_api";

export interface JobsSettings {
  min_score: number;
  freelancer_queries: string[];
  freelancer_limit: number;
  max_drafts_per_run: number;
  target_regions: string[];
  /** Scan sources switched on. Each still needs its connection set to Real to go live. */
  sources: Record<ScanSourceKey, boolean>;
  upwork_queries: string[];
  job_board_limit: number;
  job_board_contract_only: boolean;
}

export type PlatformStatus = "live" | "ready" | "practice" | "needs_setup" | "off";

export interface PlatformJobSource {
  via: "api" | "public_feed" | "email_alert" | "none";
  connection: string;
  scan_source: string;
  needs_account: boolean;
  detail: string;
  state: PlatformStatus | "none";
  missing: string[];
}

export interface PlatformInfo {
  key: string;
  label: string;
  group: "marketplace" | "job_board" | "talent_network" | "directory";
  status: PlatformStatus;
  status_label: string;
  sources: PlatformJobSource[];
  needs_account: boolean;
  live_jobs_recent: number;
  has_sample_jobs: boolean;
  last_live_job_at: string | null;
  profile: { key: string; status: string } | null;
  can: string;
  cannot: string;
  alternative: string;
  setup: string[];
  next_steps: string[];
  notes: string[];
  signup_url: string;
}

export interface PlatformsOverview {
  platforms: PlatformInfo[];
  totals: Partial<Record<PlatformStatus, number>>;
  live_window_days: number;
  status_labels: Record<PlatformStatus, string>;
}

export interface JobsRun {
  id?: number;
  run_id?: number;
  kind?: string;
  trigger?: string;
  status: string;
  summary: string;
  counts: Record<string, number | string>;
  warnings: string[];
  started_at?: string | null;
}

export interface JobsOverview {
  client_id: string;
  board: Record<"find" | "check" | "write" | "approve" | "send" | "track" | "learn", BoardStep> & {
    statuses: Record<string, number>;
  };
  sources: {
    freelancer: { mode: "real" | "practice"; detail: string };
    upwork_fiverr_alerts: { mode: string; detail: string; last_run: JobsRun | null };
    job_boards: { mode: string; detail: string };
    upwork_api?: { mode: string; detail: string };
  };
  settings: JobsSettings;
  open_tasks: number;
  controls: {
    stop_all_sending: boolean;
    paused: boolean;
    level: string;
    threshold: number;
    scan_level: string;
    submitting: "manual";
  };
  last_run: JobsRun | null;
}

export interface JobItem {
  find_id: number;
  opportunity_id: number | null;
  inbox_id: number | null;
  title: string;
  snippet: string;
  url: string;
  platform: string;
  platform_label: string;
  source: string;
  budget_label: string;
  budget_band: string;
  budget_band_label: string;
  client_region: string;
  client_payment_verified: boolean | null;
  client_hires: number | null;
  posted_at: string | null;
  found_at: string | null;
  score: number | null;
  status: string;
  reasons: string[];
  red_flags: string[];
  matched_service: string;
  tier: number | null;
  confidence: number | null;
  trap: string;
  origin: Origin;
  ai_mode: AiMode;
  send_mode: SendMode;
  has_draft: boolean;
  parse_warnings: string[];
}

export interface Violation {
  code: string;
  message: string;
}

export interface ProposalItem {
  inbox_id: number;
  opportunity_id: number | null;
  title: string;
  job_url: string;
  platform: string;
  platform_label: string;
  budget_label: string;
  client_region: string;
  score: number;
  status: string;
  decision: string;
  proposal_text: string;
  draft_text: string;
  edited: boolean;
  word_count: number;
  word_limit: number;
  violations: Violation[];
  validator_warnings: string[];
  ai_warnings: string[];
  confidence: number;
  case_study_id: string;
  case_study_title: string;
  versions: number;
  automation_level: string;
  origin: Origin;
  ai_mode: AiMode;
  send_mode: SendMode;
  copied_at: string | null;
  proposal_url: string;
  submitted_by: string;
  submitted_at: string | null;
  created_at: string | null;
}

export interface CopyProposalPayload {
  inbox_id: number;
  opportunity_id: number;
  proposal_text: string;
  job_url: string;
  open_label: string;
  platform: string;
  platform_label: string;
  title: string;
  submit_steps: string[];
  word_count: number;
  violations: Violation[];
  warnings: string[];
  ready: boolean;
  sending_stopped: boolean;
  stopped_reason: string;
  send_mode: "manual";
  origin: Origin;
  ai_mode: AiMode;
}

export interface SubmitProposalResult {
  send_id: number;
  tracker_id?: number;
  status: string;
  send_mode?: string;
  proposal_url?: string;
  duplicate: boolean;
  warnings: string[];
}

export interface TrackedProposal {
  tracker_id: number;
  opportunity_id: number;
  inbox_id: number | null;
  title: string;
  platform: string;
  platform_label: string;
  status: string;
  proposal_url: string;
  job_url: string;
  service: string;
  budget_band: string;
  history: { status: string; at: string; by: string; note?: string }[];
  won_value: number;
  submitted_by: string;
  origin: Origin;
  send_mode: "manual";
  ai_mode: AiMode;
}

export interface WinRateBucket {
  submitted: number;
  viewed: number;
  replied: number;
  interview: number;
  hired: number;
  lost: number;
  open: number;
  won_value: number;
  view_rate?: number;
  reply_rate: number;
  win_rate: number;
}

export interface WinRatesData {
  total: WinRateBucket;
  by_service: ({ service: string } & WinRateBucket)[];
  by_budget_band: ({ band: string; band_label: string } & WinRateBucket)[];
  by_platform: ({ platform: string; platform_label: string } & WinRateBucket)[];
}

export interface JobsMetricsResponse {
  client_id: string;
  win_rates: WinRatesData;
  funnel: WinRateBucket & {
    found: number;
    skipped: number;
    traps: number;
    bad_fit_rejected_rate: number;
    qualified: number;
    drafted: number;
    edited_by_person: number;
    light_or_no_edit_rate: number;
  };
}

export interface ProfileFieldSpec {
  key: string;
  label: string;
  kind: "text" | "tags" | "packages";
  limit: number;
  item_limit?: number;
}

export interface FiverrPackage {
  name: string;
  kind: "one-time" | "monthly" | string;
  description: string;
  price: string;
}

export interface PlatformProfile {
  id: number | null;
  platform: string;
  label: string;
  edit_url: string;
  field_specs: ProfileFieldSpec[];
  fields: Record<string, unknown>;
  counts: Record<string, number>;
  status: string;
  violations: Violation[];
  warnings: string[];
  ai_mode: AiMode;
  origin: Origin;
  send_mode: SendMode;
  versions: number;
  approved_by: string;
  approved_at: string | null;
  pasted_at: string | null;
  updated_at: string | null;
  limit_note: string;
  health_items: string[];
}

export interface HealthChecklistItem {
  key: string;
  label: string;
  done: boolean;
}

export interface JobsTask {
  id: number;
  pillar: string;
  kind: string;
  title: string;
  details: Record<string, unknown>;
  checklist: HealthChecklistItem[];
  owner: string;
  ref: string;
  due_at: string | null;
  overdue: boolean;
  done: boolean;
  done_by: string;
  done_at: string | null;
  created_at: string | null;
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

const BASE = "/api/jobs";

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

export const jobsApi = {
  overview: (clientId: string) => request<JobsOverview>(withClient("/overview", clientId)),
  metrics: (clientId: string) => request<JobsMetricsResponse>(withClient("/metrics", clientId)),
  getSettings: (clientId: string) => request<JobsSettings>(withClient("/settings", clientId)),
  updateSettings: (
    clientId: string,
    body: Partial<{
      min_score: number;
      freelancer_queries: string[] | string;
      max_drafts_per_run: number;
      target_regions: string[] | string;
      sources: Partial<Record<ScanSourceKey, boolean>>;
      upwork_queries: string[] | string;
      job_board_limit: number;
      job_board_contract_only: boolean;
    }>,
  ) => put<JobsSettings>("/settings", clientId, body),
  platforms: (clientId: string) => request<PlatformsOverview>(withClient("/platforms", clientId)),

  scan: (
    clientId: string,
    opts: { include_freelancer?: boolean; include_job_boards?: boolean; sources?: ScanSourceKey[] } = {},
  ) => post<JobsRun>("/scan", clientId, opts),
  ingestAlerts: (clientId: string, body: { messages?: Record<string, unknown>[]; raw_emls?: string[] }) =>
    post<JobsRun>("/alerts/ingest", clientId, body),
  practiceAlerts: (clientId: string) => post<JobsRun>("/alerts/practice", clientId),
  pullGmailAlerts: (clientId: string) => post<JobsRun>("/alerts/pull-gmail", clientId),
  runs: (clientId: string) => request<{ runs: JobsRun[] }>(withClient("/runs", clientId)),

  listJobs: (clientId: string, filters: { min_score?: number; platform?: string; status?: string; origin?: string } = {}) =>
    request<{ jobs: JobItem[]; counts: Record<string, number>; total: number }>(withClient("/list", clientId, filters)),
  draftProposal: (clientId: string, opportunityId: number, body: { note?: string; force?: boolean } = {}) =>
    post<ProposalItem>(`/list/${opportunityId}/draft`, clientId, body),

  proposals: (clientId: string, state: "open" | "submitted" | "skipped" | "all" = "open") =>
    request<{ proposals: ProposalItem[] }>(withClient("/proposals", clientId, { state: state === "all" ? "everything" : state })),
  editProposal: (clientId: string, inboxId: number, text: string) =>
    put<ProposalItem>(`/proposals/${inboxId}`, clientId, { text }),
  copyProposal: (clientId: string, inboxId: number) =>
    request<CopyProposalPayload>(withClient(`/proposals/${inboxId}/copy`, clientId)),
  approveProposal: (clientId: string, inboxId: number) =>
    post<ProposalItem>(`/proposals/${inboxId}/approve`, clientId),
  skipProposal: (clientId: string, inboxId: number, reason: string) =>
    post<ProposalItem>(`/proposals/${inboxId}/skip`, clientId, { reason }),
  markSubmitted: (clientId: string, inboxId: number, proposalUrl: string, finalText = "") =>
    post<SubmitProposalResult>(`/proposals/${inboxId}/submitted`, clientId, {
      proposal_url: proposalUrl,
      final_text: finalText,
    }),

  tracking: (clientId: string) =>
    request<{ proposals: TrackedProposal[]; win_rates: WinRatesData }>(withClient("/tracking", clientId)),
  updateTrackingStatus: (
    clientId: string,
    opportunityId: number,
    body: { status: "viewed" | "replied" | "interview" | "hired" | "lost"; won_value?: number; note?: string },
  ) =>
    post<{ opportunity_id: number; status: string; workflow_status: string; review_task_id: number | null }>(
      `/tracking/${opportunityId}/status`,
      clientId,
      body,
    ),

  profiles: (clientId: string) =>
    request<{ profiles: PlatformProfile[]; health_tasks: JobsTask[] }>(withClient("/profiles", clientId)),
  draftProfile: (clientId: string, platform: string, note = "") =>
    post<PlatformProfile>(`/profiles/${platform}/draft`, clientId, { note }),
  editProfile: (clientId: string, platform: string, fields: Record<string, unknown>) =>
    put<PlatformProfile>(`/profiles/${platform}`, clientId, { fields }),
  approveProfile: (clientId: string, platform: string) =>
    post<PlatformProfile>(`/profiles/${platform}/approve`, clientId),
  markProfilePasted: (clientId: string, platform: string) =>
    post<PlatformProfile>(`/profiles/${platform}/pasted`, clientId),
  createHealthTasks: (clientId: string) =>
    post<{ month: string; created: number; platforms: number }>("/profiles/health-tasks", clientId),

  tasks: (clientId: string, openOnly = false) =>
    request<{ tasks: JobsTask[] }>(withClient("/tasks", clientId, { open_only: openOnly })),
  completeTask: (clientId: string, taskId: number, checklistDone?: string[]) =>
    post<JobsTask>(`/tasks/${taskId}/done`, clientId, checklistDone ? { checklist_done: checklistDone } : {}),
};

export default jobsApi;
