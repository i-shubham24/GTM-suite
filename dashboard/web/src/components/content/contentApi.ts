/**
 * Self-contained API client for Content Machine v2 (/api/content/*).
 * Mirrors dashboard/api/routes/content_v2.py without touching lib/api.ts.
 */

export type ContentPlatform = "youtube" | "tiktok" | "instagram" | "linkedin" | "x" | "facebook";
export type ContentOrigin = "live" | "sample" | "manual";
export type ContentAiMode = "real" | "practice" | "none";

export interface ContentBoardStep {
  label: string;
  count: number;
  [extra: string]: number | string | boolean | undefined;
}

export interface PauseRuleItem {
  id: string;
  trigger: string;
  action: string;
  triggered: boolean;
  active_count: number;
  detail: string;
}

export interface PendingPauseReview {
  inbox_id: number;
  kind: "viral_review" | "negative_comment";
  platform: string;
  title: string;
  summary: string;
  suggested_action: string;
  source_url: string;
  created_at: string | null;
}

export interface PauseRulesStatus {
  paused: boolean;
  stop_all_sending: boolean;
  pause_reason: string;
  thresholds: {
    rejections: number;
    negative_comments: number;
    viral_multiplier: number;
  };
  counts: {
    rejected_posts: number;
    twice_rejected_posts: number;
    blocked_drafts: number;
    negative_comment_alerts: number;
    viral_alerts: number;
    pending_operator_reviews: number;
  };
  rules: PauseRuleItem[];
  pending_reviews: PendingPauseReview[];
}

export interface ContentOverview {
  client_id: string;
  week: string;
  board: Record<"find" | "watch" | "write" | "video" | "approve" | "post" | "learn", ContentBoardStep>;
  statuses: Record<string, number>;
  modes: {
    youtube: string;
    postiz: string;
    telegram: string;
    keywords: string;
    media: Record<string, string>;
  };
  controls: {
    stop_all_sending: boolean;
    stop_reason: string;
    paused: boolean;
    pause_reason?: string;
    posting: string;
  };
  pause_rules: Array<{ trigger: string; action: string }>;
  pause_rules_status?: PauseRulesStatus;
}

export interface TopicEvidence {
  kind: string;
  text: string;
  platform?: string;
  score?: number;
  origin?: string;
  url?: string;
  handle?: string;
  multiplier?: number;
  views?: number;
}

export interface ContentTopic {
  id: number;
  topic: string;
  channel: string;
  score: number;
  status: string;
  week: string;
  evidence: TopicEvidence[];
  origin: ContentOrigin;
  ai_mode: ContentAiMode;
  keyword_mode: string;
  learned_bonus: number;
  rejections: Array<{ reason: string; schedule_id: number }>;
  source_url: string;
  created_at: string | null;
}

export interface CompetitorItem {
  id: number;
  platform: string;
  platform_label: string;
  profile_handle: string;
  profile_url: string;
  median_views: number;
  notes: string;
  created_at: string | null;
}

export interface CompetitorSuggestion {
  platform: string;
  platform_label: string;
  profile_handle: string;
  profile_url: string;
  title: string;
  notes: string;
  origin: ContentOrigin;
}

export interface OutlierItem {
  id: number;
  profile_handle: string;
  platform: string;
  platform_label: string;
  video_title: string;
  video_url: string;
  views: number;
  multiplier: number;
  hook_pattern: string;
  format_notes: string;
  origin: ContentOrigin;
  ai_mode: ContentAiMode;
  created_at: string | null;
}

export interface ScriptBeat {
  start: number;
  end: number;
  role: string;
  text: string;
  visual?: string;
}

export interface HookScore {
  hook: string;
  score: number;
  reason: string;
}

export interface FactCheckResult {
  passed: boolean;
  unverified_claims: string[];
  ai_mode: string;
}

export interface ContentScript {
  id: number;
  warnings?: string[];
  topic_id: number | null;
  topic: string;
  channel: string;
  channel_label: string;
  format_type: string;
  hooks: string[];
  hook_scores: HookScore[];
  best_hook: string;
  beats: ScriptBeat[];
  script_text: string;
  fact_check: FactCheckResult;
  status: "ready" | "blocked";
  blocked_reason: string;
  ai_mode: ContentAiMode;
  versions: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface VideoStep {
  name: string;
  mode: string;
  provider: string;
  executed: boolean;
  detail: string;
  error: string;
  fallback_from: string;
}

export interface VideoBuild {
  id: number;
  draft_id: number | null;
  topic_id: number | null;
  channel: string;
  channel_label: string;
  title: string;
  mode: "camera" | "ai_voice";
  status: "rendered" | "practice_not_rendered" | "render_failed" | "blocked";
  rendered: boolean;
  publishable: boolean;
  publish_blockers: string[];
  blocked_reason: string;
  warnings: string[];
  steps: VideoStep[];
  video_path: string | null;
  props_path: string | null;
  props?: Record<string, unknown>;
  composition: string;
  duration_sec?: number | null;
  thumbnail_path: string | null;
  created_at: string | null;
}

export interface WrittenPost {
  warnings?: string[];
  id: number;
  kind: string;
  platform: string;
  platform_label: string;
  topic_id: number | null;
  topic: string;
  blocks: string[];
  limits: {
    platform: string;
    limit: number;
    counts: number[];
    over: number[];
    ok: boolean;
    issues: string[];
  };
  fact_check: FactCheckResult;
  status: "ready" | "blocked" | "over_limit";
  ai_mode: ContentAiMode;
  created_at: string | null;
}

export interface ContentAccount {
  id: number;
  platform: ContentPlatform;
  platform_label: string;
  label: string;
  handle: string;
  owner: string;
  publish_mode: string;
  active: boolean;
}

export interface ComposePayload {
  title: string;
  account_ids: number[];
  text: string;
  variants: Record<string, string>;
  thread: string[];
  tags: string[];
  repeat: "none" | "daily" | "weekly" | "monthly";
  scheduled_for: string;
  media: { render_job_id?: number | null; paths?: string[] };
  source_draft_id?: number | null;
}

export interface AccountResult {
  platform: string;
  label: string;
  status: string;
  send_mode: string;
  live_url: string;
  error?: string;
  detail?: string;
  duplicate_blocked?: boolean;
}

export interface ScheduleItem {
  id: number;
  title: string;
  channel: string;
  format_type: string;
  scheduled_for: string;
  status: string;
  compose: ComposePayload;
  issues: string[];
  accounts_result: Record<string, AccountResult>;
  reason: string;
  rejection_count?: number;
  pause_triggered?: string;
  fix_note: string;
  telegram: Record<string, unknown>;
  approval_id: number | null;
  inbox_decision: string | null;
  send_mode: string;
  sent_at: string | null;
  results: Record<string, unknown>;
  alerts: Array<{ kind: string; message: string; at?: string }>;
  views_48h: number;
  clicks_48h: number;
  leads_7d: number;
  created_at: string | null;
}

export interface ContentAlert {
  id: number;
  kind: string;
  severity: string;
  message: string;
  delivered_via: string;
  created_at: string | null;
}

export interface ContentResultsOverview {
  measured: number;
  views_48h_total: number;
  clicks_48h_total: number;
  leads_7d_total: number;
  alerts: ContentAlert[];
}

export interface TelegramPreviewResponse {
  schedule_id: number;
  payload: {
    text: string;
    reply_markup?: { inline_keyboard: Array<Array<{ text: string; url?: string; callback_data?: string }>> };
  } | null;
  sent: boolean;
  note: string;
}

export interface WeeklyPlanItem {
  day: string;
  platform: ContentPlatform | string;
  platform_label: string;
  format: string;
  topic: string;
  hook: string;
  caption: string;
  image_prompt: string;
  video_prompt: string;
  /** "template" when AI did not fill this day (the plan's warnings say why). */
  source?: "ai" | "template";
}

export interface WeeklyPlanResponse {
  id?: number;
  week: string;
  theme: string;
  focus?: string;
  ai_mode: string;
  items: WeeklyPlanItem[];
  warnings?: string[];
  updated_at: string | null;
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

const BASE = "/api/content";

function urlWithClient(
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

const get = <T>(path: string, clientId: string, params?: Record<string, string | number | boolean | undefined | null>) =>
  request<T>(urlWithClient(path, clientId, params));

const post = <T>(path: string, clientId: string, body?: unknown, params?: Record<string, string | number | boolean | undefined | null>) =>
  request<T>(urlWithClient(path, clientId, params), { method: "POST", body: JSON.stringify(body ?? {}) });

const put = <T>(path: string, clientId: string, body: unknown) =>
  request<T>(urlWithClient(path, clientId), { method: "PUT", body: JSON.stringify(body) });

export const contentApi = {
  overview: (clientId: string) => get<ContentOverview>("/overview", clientId),

  topics: (clientId: string, filters?: { week?: string; status?: string }) =>
    get<{ week: string; topics: ContentTopic[] }>("/topics", clientId, filters),
  addTopic: (clientId: string, body: { title: string; channel?: string; note?: string; score?: number }) =>
    post<ContentTopic>("/topics", clientId, body),
  rankTopics: (clientId: string, limit = 10) =>
    post<{ week: string; topics: ContentTopic[]; summary: string; warnings: string[]; ai_mode: string }>("/topics/rank", clientId, { limit }),
  discoverTrending: (clientId: string, body?: { niche?: string; limit?: number }) =>
    post<{ week: string; mode: string; added_count: number; added: ContentTopic[]; topics: ContentTopic[]; warnings: string[] }>("/topics/trending", clientId, body ?? {}),
  weeklyPlan: (clientId: string) => get<WeeklyPlanResponse>("/weekly-plan", clientId),
  generateWeeklyPlan: (clientId: string, body?: { focus?: string; platforms?: string[] }) =>
    post<WeeklyPlanResponse>("/weekly-plan", clientId, body ?? {}),
  pickTopics: (clientId: string, body: { topic_ids?: number[]; auto_top?: number }) =>
    post<{ picked: ContentTopic[] }>("/topics/pick", clientId, body),
  skipTopic: (clientId: string, topicId: number) => post<ContentTopic>(`/topics/${topicId}/skip`, clientId),

  competitors: (clientId: string) =>
    get<{ competitors: CompetitorItem[]; outliers: OutlierItem[] }>("/competitors", clientId),
  suggestCompetitors: (clientId: string, body: { platform?: string; topic?: string; limit?: number }) =>
    post<{ mode: string; platform: string; suggestions: CompetitorSuggestion[]; warnings: string[] }>("/competitors/suggest", clientId, body),
  addCompetitor: (clientId: string, body: { platform: string; profile_handle: string; profile_url?: string; notes?: string }) =>
    post<CompetitorItem>("/competitors", clientId, body),
  addPracticeCompetitors: (clientId: string) =>
    post<{ added: CompetitorItem[] }>("/competitors/practice", clientId),
  deleteCompetitor: (clientId: string, competitorId: number) =>
    request<{ deleted: number }>(urlWithClient(`/competitors/${competitorId}`, clientId), { method: "DELETE" }),
  addManualVideos: (clientId: string, competitorId: number, text: string) =>
    post<{ competitor_id: number; added: number; pasted: number }>(`/competitors/${competitorId}/videos`, clientId, { text }),
  watchCompetitors: (clientId: string, useRss = false) =>
    post<{ run_id: number; summary: string; warnings: string[]; counts: Record<string, number> }>("/competitors/watch", clientId, { use_rss: useRss }),

  scripts: (clientId: string) => get<{ scripts: ContentScript[] }>("/scripts", clientId),
  writeScript: (clientId: string, body: { topic_id: number; channel: string; format_type?: string; note?: string }) =>
    post<ContentScript>("/scripts", clientId, body),
  updateScript: (clientId: string, draftId: number, body: { hooks?: string[]; beats?: ScriptBeat[] }) =>
    put<ContentScript>(`/scripts/${draftId}`, clientId, body),

  videos: (clientId: string) => get<{ videos: VideoBuild[]; media_modes: Record<string, string> }>("/videos", clientId),
  videoServiceHealth: (clientId: string) =>
    get<{ healthy: boolean; mode: string; status: string; detail: string }>("/video-service/health", clientId),
  videoProps: (clientId: string, jobId: number) => get<VideoBuild>(`/videos/${jobId}/props`, clientId),
  videoFileUrl: (clientId: string, jobId: number, kind: "video" | "thumbnail") =>
    urlWithClient(`/videos/${jobId}/file`, clientId, { kind }),
  uploadCameraClip: async (clientId: string, file: File): Promise<{ path: string; name: string; bytes: number }> => {
    const resp = await fetch(urlWithClient("/videos/upload", clientId, { filename: file.name }), {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      const detail = (body as { detail?: unknown }).detail;
      throw new Error(typeof detail === "string" ? detail : `Upload failed (${resp.status})`);
    }
    return resp.json() as Promise<{ path: string; name: string; bytes: number }>;
  },
  makeVideo: (
    clientId: string,
    body: {
      draft_id: number;
      mode: "camera" | "ai_voice";
      camera_clip_path?: string | null;
      composition?: string | null;
      broll_query?: string | null;
      music_path?: string | null;
    },
  ) => post<VideoBuild>("/videos", clientId, body),

  posts: (clientId: string) => get<{ posts: WrittenPost[] }>("/posts", clientId),
  buildPost: (clientId: string, body: { kind: string; topic_id?: number; script_id?: number; blocks?: string[] }) =>
    post<WrittenPost>("/posts", clientId, body),
  updatePost: (clientId: string, draftId: number, blocks: string[]) =>
    put<WrittenPost>(`/posts/${draftId}`, clientId, { blocks }),

  accounts: (clientId: string) => get<{ accounts: ContentAccount[] }>("/accounts", clientId),
  addAccount: (clientId: string, body: { platform: ContentPlatform; handle: string; label?: string }) =>
    post<ContentAccount>("/accounts", clientId, body),
  checkCompose: (clientId: string, body: ComposePayload) =>
    post<{ ok: boolean; issues: string[]; fact_check: FactCheckResult }>("/composer/check", clientId, body),
  saveDraft: (clientId: string, body: ComposePayload, scheduleId?: number) =>
    scheduleId
      ? put<ScheduleItem>(`/composer/drafts/${scheduleId}`, clientId, body)
      : post<ScheduleItem>("/composer/drafts", clientId, body),
  requestApproval: (clientId: string, scheduleId: number) =>
    post<{ ok: boolean; issues: string[]; schedule: ScheduleItem; telegram?: Record<string, unknown> }>(
      `/schedule/${scheduleId}/request-approval`,
      clientId,
    ),
  approveSchedule: (clientId: string, scheduleId: number) =>
    post<{ schedule: ScheduleItem; connector_mode: string }>(`/schedule/${scheduleId}/approve`, clientId),
  rejectSchedule: (clientId: string, scheduleId: number, reason: string) =>
    post<ScheduleItem>(`/schedule/${scheduleId}/reject`, clientId, { reason }),
  fixSchedule: (clientId: string, scheduleId: number, reason: string) =>
    post<ScheduleItem>(`/schedule/${scheduleId}/fix`, clientId, { reason }),
  confirmLiveUrl: (clientId: string, scheduleId: number, accountId: number, liveUrl: string) =>
    post<ScheduleItem>(`/schedule/${scheduleId}/live-url`, clientId, { account_id: accountId, live_url: liveUrl, source: "manual" }),
  schedule: (clientId: string, status?: string) =>
    get<{ items: ScheduleItem[] }>("/schedule", clientId, status ? { status } : undefined),
  telegramPreview: (clientId: string, scheduleId: number) =>
    get<TelegramPreviewResponse>(`/schedule/${scheduleId}/telegram-preview`, clientId),

  results: (clientId: string) => get<ContentResultsOverview>("/results", clientId),
  runResults: (clientId: string, force = false) =>
    post<{ summary: string; checked: Array<{ schedule_id: number; checkpoint: string; measured: number }>; warnings: string[] }>(
      "/results/run",
      clientId,
      {},
      force ? { force: true } : undefined,
    ),

  pauseRules: (clientId: string) => get<PauseRulesStatus>("/pause-rules", clientId),
  resumePauseRules: (clientId: string, reason: string) =>
    post<{ resumed: boolean; status: PauseRulesStatus }>("/pause-rules/resume", clientId, { reason }),
  acknowledgeReview: (clientId: string, inboxId: number) =>
    post<{ inbox_id: number; decision: string; pause_rules: PauseRulesStatus }>(`/pause-rules/reviews/${inboxId}/acknowledge`, clientId),
};

export default contentApi;
