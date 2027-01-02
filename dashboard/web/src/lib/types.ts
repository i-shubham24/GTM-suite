export interface ApprovalItem {
  id: number;
  pillar: string;
  entity_id: string;
  source_ref: string;
  opportunity_id: number | null;
  platform: string;
  channel_label: string;
  source_url: string;
  title: string;
  context_preview: string;
  draft_text: string;
  edited_text: string;
  matched_case_study_id: string;
  intent_score: number;
  safety_flags_json: string[];
  status: string;
  origin?: string;
  ai_mode?: string;
  send_mode?: string;
  reviewer_notes: string;
  reviewed_by: string;
  reviewed_at: string | null;
  published_at: string | null;
  publish_result_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  workflow?: string;
  task_key?: string;
  confidence?: number | null;
  automation_level?: AutomationLevel | null;
  violations?: ApprovalViolation[];
  second_opinion?: ApprovalSecondOpinion | null;
}

export type AutomationLevel = "L1" | "L2" | "L3";

export interface ApprovalViolation {
  code: string;
  message: string;
}

export interface ApprovalSecondOpinion {
  agree: boolean;
  reasons: string[];
}

export interface QASource {
  id: number;
  entity_id: string;
  platform: string;
  source_key: string;
  display_name: string;
  ingestion_mode: string;
  publish_mode: string;
  enabled: boolean;
  config_json: Record<string, unknown>;
  last_polled_at: string | null;
}

export interface QAOpportunity {
  id: number;
  platform: string;
  title: string;
  body?: string;
  url: string;
  author: string;
  intent_score: number;
  intent_category: string;
  matched_service: string;
  matched_case_study_id: string;
  triage_rationale: string;
  region_match: string;
  origin?: string;
  status: string;
  discovered_at: string;
}

export interface Pillar3Settings {
  entity_id: string;
  min_intent_score: number;
  daily_post_cap: number;
  cooldown_minutes: number;
  worker_enabled: boolean;
  require_target_region: boolean;
  poll_interval_minutes?: number;
}

export interface Pillar3ChannelTelemetry {
  platform: string;
  label: string;
  mode_label: string;
  enabled_sources: number;
  total_fetched: number;
  qualified_count: number;
  pending_drafts: number;
  posted_today: number;
  daily_limit: number;
  cooldown_minutes: number;
  cooldown_remaining_minutes: number;
}

export interface QAWatchlistItem {
  id: number;
  service_line: string;
  keyword: string;
  platform_scope: string;
  is_negative: boolean;
  enabled: boolean;
}

export interface Pillar3RadarData {
  settings: Pillar3Settings;
  channels: Pillar3ChannelTelemetry[];
  watchlists: QAWatchlistItem[];
  last_run: {
    id: number;
    status: string;
    summary: string;
    started_at: string;
  } | null;
}

export interface QADirectoryItem {
  id: number;
  platform: string;
  name: string;
  url: string;
  check_cadence: string;
  notes: string;
  last_checked_at: string | null;
}

export interface QAOutcomeItem {
  id: number;
  approval_id: number | null;
  opportunity_id: number | null;
  platform: string;
  outcome_stage: string;
  utm_link: string;
  notes: string;
  deal_id: number | null;
  logged_at: string;
}

export interface PreviewSourceItem {
  external_id: string;
  platform: string;
  title: string;
  body: string;
  url: string;
  author: string;
  channel_label: string;
  positive_matches: string[];
  negative_matches: string[];
}

export interface SubstackDigest {
  id: number;
  entity_id: string;
  week_label: string;
  title: string;
  source_approval_ids: number[];
  markdown_draft: string;
  status: string;
  created_at: string;
}

export interface CRMDeal {
  id: number;
  entity_id: string;
  company_entity: string;
  source_pillar: string;
  source_detail: string;
  region: string;
  revenue_model: string;
  deal_value: number;
  mrr: number;
  partner_id: number | null;
  commission_rate: number;
  stage: string;
  company_name: string;
  contact_name: string;
  contact_email: string;
  domain: string;
  notes: string;
  pre_call_brief: string;
  cal_booking_uid: string;
  created_at: string;
  updated_at: string;
  stage_changed_at?: string | null;
}

export interface PartnerSummary {
  id: number;
  partner_code: string;
  agency_name: string;
  contact_name: string;
  contact_email: string;
  commission_rate: number;
  active: boolean;
  tracking_link: string;
  deal_count: number;
  total_commission_usd: number;
  created_at: string;
}

export interface PartnerPortalDashboard {
  partner: {
    id: number;
    partner_code: string;
    agency_name: string;
    contact_name: string;
    contact_email: string;
    commission_rate: number;
    tracking_link: string;
  };
  pipeline: Array<{
    id: number;
    client_name: string;
    service_track: string;
    milestone: string;
    submitted_at: string;
    updated_at: string;
  }>;
  commissions: Array<{
    id: number;
    deal_id: number | null;
    invoice_type: string;
    invoice_amount: number;
    commission_rate: number;
    commission_amount: number;
    status: string;
    notes: string;
    created_at: string;
  }>;
  totals: {
    pending_usd: number;
    ready_usd: number;
    paid_usd: number;
  };
  cosell_kit: Array<{
    filename: string;
    title: string;
    download_url: string;
  }>;
}

export interface AnalyticsOverview {
  funnel: {
    total_opportunities: number;
    filtered_out: number;
    qualified_or_drafted: number;
    pending_approval: number;
    copy_ready: number;
    published: number;
    rejected: number;
  };
  crm_summary: {
    total_deals: number;
    booked_calls: number;
    won_mrr_usd: number;
    ready_partner_payouts_usd: number;
  };
  llm_breakdown: Array<{
    provider: string;
    task_tier: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
  }>;
  llm_by_pillar: Array<{
    pillar: string;
    task_tier: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    actual_cost_usd: number;
    projected_cost_usd: number;
  }>;
  savings_summary: {
    actual_cost_usd: number;
    projected_hybrid_cost_usd: number;
    projected_all_claude_cost_usd: number;
    savings_usd: number;
    savings_pct: number;
  };
  recent_llm_runs: Array<{
    id: number;
    pillar: string;
    entity_id: string;
    task_tier: string;
    task_name: string;
    provider: string;
    model: string;
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number;
    latency_ms: number;
    status: string;
    created_at: string;
  }>;
  provider_status: {
    mode: { effective: string; mock_fallback_active: boolean };
    gemini: { configured: boolean; model: string };
    claude: { configured: boolean; model: string };
    reddit_oauth: { configured: boolean };
    discord_bot: { configured: boolean };
    twenty_crm: { configured: boolean };
    hubspot: { configured: boolean };
    calcom_webhook: { configured: boolean };
    n8n: { configured: boolean };
    worker: { enabled: boolean; poll_interval_minutes: number };
    hosting: { app_domain: string; conversion_hub_url: string; auth_enabled: boolean; environment: string };
  };
  recent_pipeline_runs: Array<{
    id: number;
    pillar: string;
    entity_id: string;
    trigger: string;
    ingested_count: number;
    triaged_count: number;
    qualified_count: number;
    drafted_count: number;
    status: string;
    summary: string;
    started_at: string;
  }>;
}

export interface ClientHandleItem {
  id: number;
  entity_id: string;
  platform: string;
  account_label: string;
  handle_or_url: string;
  publish_mode: string;
  active: boolean;
}

export interface ClientSettingsItem {
  entity_id: string;
  min_intent_score: number;
  daily_post_cap: number;
  cooldown_minutes: number;
  worker_enabled: boolean;
  require_target_region: boolean;
}

export interface EntityProfile {
  id: string;
  name: string;
  parent_entity: string;
  product_name: string;
  tagline: string;
  website_url: string;
  target_regions: string[];
  revenue_model: string[];
  active_pillars: string[];
  /** Live on/off state of pillars for this company (jobs, content, communities, outbound...). */
  pillars_on?: string[];
  service_lines: Array<{ id: string; name: string; billing_model: string; description: string }>;
  case_studies: Array<{ id: string; title: string; service_line: string; outcome_metric: string }>;
  brand_voice?: { tone?: string; cta_style?: string; avoid?: string[] };
  handles?: ClientHandleItem[];
}

export interface ContentTrendItem {
  id: number;
  channel: string;
  topic: string;
  score: number;
  metadata: { keywords?: string[]; angle?: string };
}

export interface ContentQuestionItem {
  id: number;
  source_platform: string;
  question_text: string;
  demand_score: number;
}

export interface TrendTopicPayload {
  channel: "youtube" | "tiktok" | "instagram" | "linkedin" | "x";
  topic: string;
  keyword_cluster: string[];
  demand_score: number;
}

export interface ContentCompetitorItem {
  id: number;
  platform: string;
  profile_handle: string;
  profile_url: string;
  median_views_24h: number;
  notes: string;
}

export interface ContentOutlierItem {
  id: number;
  profile_handle: string;
  platform: string;
  video_title: string;
  video_url: string;
  views_24h: number;
  outlier_multiplier: number;
  hook_pattern: string;
  format_notes: string;
}

export interface ContentStyleSampleItem {
  id: number;
  channel: string;
  title: string;
  sample_text: string;
  created_at: string;
}

export interface ContentDraftSpec {
  entity_id: string;
  channel: string;
  format_type: string;
  hooks: string[];
  script_body: string;
  fact_check_passed: boolean;
}

export interface ContentRenderJobItem {
  id: number;
  channel: string;
  title: string;
  render_mode: string;
  manifest_path: string;
  plan: { mode: string; steps: Array<{ step: string; detail: string; status: string }> };
  status: string;
  created_at: string;
}

export interface ContentScheduleItem {
  id: number;
  entity_id: string;
  approval_id: number | null;
  channel: string;
  format_type: string;
  title: string;
  scheduled_for: string;
  status: string;
  hook: string;
  script_body: string;
  views_48h: number;
  clicks_48h: number;
  leads_7d: number;
  created_at: string;
}

export interface OutboundLeadItem {
  id: number;
  entity_id: string;
  track: string;
  company_name: string;
  contact_email: string;
  region: string;
  icp_score: number;
  audit_summary: string;
  origin?: string;
  status: string;
}

export interface Pillar1ProposalItem {
  id: number;
  platform: string;
  channel_label: string;
  title: string;
  context_preview: string;
  draft_text: string;
  intent_score: number;
  status: string;
  outcome?: string;
  created_at: string;
}

export interface GeMTenderSavedItem {
  id: number;
  department: string;
  fit_score: number;
  audit_summary: string;
  status: string;
  checklist_text: string;
  created_at: string;
}

export interface OutboundPackResponse {
  sequence: { subject_lines: string[]; steps: string[] };
  call_brief: {
    opener: string;
    diagnostic_questions: string[];
    likely_objections?: Record<string, string>;
  };
}

export interface Pillar3AutoFindItem {
  external_id: string;
  platform: string;
  channel_label: string;
  title: string;
  body: string;
  url: string;
  author: string;
  intent_score: number;
  drafted: boolean;
  matched_service: string;
  rationale: string;
}

export interface Pillar3AutoFindResponse {
  query: string;
  scope: string;
  searched_count: number;
  qualified_count: number;
  drafted_count: number;
  warnings: string[];
  items: Pillar3AutoFindItem[];
}

export interface Pillar3StrategyPlan {
  headline: string;
  daily_steps: Array<{
    step: string;
    title: string;
    description: string;
    action_label: string;
    target_sub: string;
  }>;
  recommended_keywords: string[];
  content_ideas_from_qa: string[];
  competitor_focus: string;
  auto_reply_tip: string;
}

export interface ConnectionItem {
  id: number;
  client_id: string;
  service: string;
  display_name: string;
  category: string;
  mode: "real" | "practice";
  health_status: "healthy" | "practice" | "missing_key" | "error";
  health_detail: string;
  requires_env_vars: string[];
  /** Keys that add detail but are not needed to switch to Real (e.g. the Freelancer.com token). */
  optional_env_vars?: string[];
  notes: string;
  has_saved_key: boolean;
  last_checked_at: string | null;
}

export interface ConnectionsBanner {
  client_id: string;
  in_practice: boolean;
  practice_services: string[];
  real_services: string[];
  missing_key_services: string[];
}

export interface TodayTaskItem {
  id: string;
  title: string;
  pillar: string;
  origin: string;
  score: number;
  action_label: string;
  target_tab: string;
}

export interface ActivityRunItem {
  id: number;
  workflow: string;
  trigger: string;
  status: string;
  summary: string;
  counts: Record<string, number>;
  warnings: string[];
  duration_ms: number;
  started_at: string | null;
}

export interface WorkflowScheduleItem {
  workflow: string;
  pillar: string;
  schedule: string;
  label: string;
}

// ---------------------------------------------------------------- Time audit, automation levels, controls, accuracy

export interface TimeAuditTask {
  key: string;
  label: string;
  owner: string;
  estimate_hours_per_week: number;
}

export interface TimeAuditEntry {
  id: number;
  teammate: string;
  task_key: string;
  task_label: string;
  minutes: number;
  tool_used: string;
  date: string;
  note: string;
}

export interface TimeAuditSummary {
  weeks_covered: number;
  total_hours_per_week: number;
  entries: number;
  by_task: Array<{
    task_key: string;
    label: string;
    hours_per_week: number;
    estimate_hours_per_week: number;
    entries: number;
  }>;
  by_person: Array<{
    teammate: string;
    hours_per_week: number;
    top_tasks: Array<{ task_key: string; hours_per_week: number }>;
  }>;
}

export interface AutomationLevelItem {
  task_key: string;
  label: string;
  owner: string;
  level: AutomationLevel;
  default_level: AutomationLevel;
  target_level: AutomationLevel;
  confidence_threshold: number;
  accuracy_bar: number;
  note: string;
  updated_by: string;
}

export interface ControlsState {
  client_id: string;
  stop_all_sending: boolean;
  stop_reason: string;
  stop_set_by: string;
  paused_workflows: string[];
  workflows: string[];
}

export interface SpotCheckItem {
  id: number;
  task_key: string;
  task_label: string;
  inbox_item_id: number | null;
  title: string;
  text: string;
  week_label: string;
  result: string;
  note: string;
  checked_by: string;
}

export interface SpotCheckResult {
  id: number;
  result: string;
  task_key: string;
  error_rate: number | null;
  checked: number;
  demoted: boolean;
}

export interface AccuracyHelperRow {
  helper: string;
  task_key: string;
  task_label: string;
  holdout_accuracy: number | null;
  holdout_count: number;
  eval_set: string;
  approve_without_edit_rate: number | null;
  decided_count: number;
  spot_check_error_rate: number | null;
  spot_checks: number;
  level: AutomationLevel | string;
  confidence_threshold: number;
  hours_saved_this_week: number;
}

export interface AccuracyDashboard {
  client_id: string;
  week: string;
  hours_saved_this_week: number;
  helpers: AccuracyHelperRow[];
}

export interface AlertItem {
  id: number;
  kind: string;
  severity: string;
  message: string;
  delivered_via: string;
  created_at: string;
}
