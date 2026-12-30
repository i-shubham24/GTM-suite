import type { AgentCommandResponse } from "@/components/AssistantDrawer";
import type {
  AnalyticsOverview,
  ApprovalItem,
  ClientHandleItem,
  ClientSettingsItem,
  ContentDraftSpec,
  ContentCompetitorItem,
  ContentOutlierItem,
  ContentQuestionItem,
  ContentRenderJobItem,
  ContentScheduleItem,
  ContentStyleSampleItem,
  ContentTrendItem,
  CRMDeal,
  EntityProfile,
  GeMTenderSavedItem,
  OutboundLeadItem,
  OutboundPackResponse,
  PartnerPortalDashboard,
  PartnerSummary,
  Pillar1ProposalItem,
  Pillar3AutoFindResponse,
  Pillar3RadarData,
  Pillar3StrategyPlan,
  PreviewSourceItem,
  QADirectoryItem,
  QAOpportunity,
  QAOutcomeItem,
  QASource,
  QAWatchlistItem,
  SubstackDigest,
  TrendTopicPayload,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  authMe: () => request<{ authenticated: boolean; auth_enabled: boolean; user: string | null }>("/api/auth/me"),
  login: (password: string) =>
    request<{ authenticated: boolean; user: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  logout: () => request<{ authenticated: boolean }>("/api/auth/logout", { method: "POST" }),

  listApprovals: (params: { status?: string; platform?: string; entity_id?: string; spot_check?: boolean }) => {
    const qs = new URLSearchParams();
    if (params.status && params.status !== "all") qs.set("status", params.status);
    if (params.platform && params.platform !== "all") qs.set("platform", params.platform);
    if (params.entity_id) qs.set("entity_id", params.entity_id);
    if (params.spot_check) qs.set("spot_check", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ items: ApprovalItem[]; counts: Record<string, number> }>(`/api/approvals${suffix}`);
  },
  createApprovalDraft: (payload: {
    pillar: string;
    entity_id: string;
    platform: string;
    channel_label: string;
    title: string;
    draft_text: string;
    context_preview?: string;
    safety_flags?: string[];
  }) =>
    request<ApprovalItem>("/api/approvals", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  approveItem: (
    id: number,
    payload: { edited_text?: string; publish_now?: boolean; mark_posted?: boolean; confirm_override?: boolean }
  ) =>
    request<ApprovalItem>(`/api/approvals/${id}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDraft: (id: number, edited_text: string, reviewer_notes?: string) =>
    request<ApprovalItem>(`/api/approvals/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ edited_text, reviewer_notes }),
    }),
  rejectItem: (id: number, reason: string) =>
    request<ApprovalItem>(`/api/approvals/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  reopenItem: (id: number) =>
    request<ApprovalItem>(`/api/approvals/${id}/reopen`, {
      method: "POST",
    }),

  runScan: (fixturesOnly: boolean, entityId = "humble_solutions") =>
    request<{ summary: string; drafted_count: number; triaged_count: number }>("/api/pillar3/scan", {
      method: "POST",
      body: JSON.stringify({
        entity_id: entityId,
        include_fixtures: fixturesOnly,
        fixtures_only: fixturesOnly,
      }),
    }),
  captureThread: (payload: {
    entity_id?: string;
    platform: string;
    title: string;
    body: string;
    url: string;
    channel_label: string;
  }) =>
    request<{ qualified: boolean; drafted: boolean; opportunity: { intent_score: number; triage_rationale: string } | null }>(
      "/api/pillar3/capture",
      { method: "POST", body: JSON.stringify({ entity_id: "humble_solutions", ...payload }) }
    ),
  listSources: (entityId?: string) =>
    request<QASource[]>(entityId ? `/api/pillar3/sources?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar3/sources"),
  createSource: (payload: {
    entity_id?: string;
    platform: string;
    source_key: string;
    display_name: string;
    ingestion_mode: string;
  }) =>
    request<QASource>("/api/pillar3/sources", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  toggleSource: (id: number, enabled: boolean) =>
    request<QASource>(`/api/pillar3/sources/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),
  listOpportunities: (entityId?: string) =>
    request<QAOpportunity[]>(
      entityId ? `/api/pillar3/opportunities?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar3/opportunities"
    ),
  listDigests: (entityId?: string) =>
    request<SubstackDigest[]>(
      entityId ? `/api/pillar3/digests?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar3/digests"
    ),
  generateDigest: (approvalIds?: number[], entityId = "humble_solutions") =>
    request<SubstackDigest>("/api/pillar3/digests/generate", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, approval_ids: approvalIds ?? null }),
    }),
  getPillar3Radar: (entityId = "humble_solutions") =>
    request<Pillar3RadarData>(`/api/pillar3/radar?entity_id=${encodeURIComponent(entityId)}`),
  updatePillar3Settings: (payload: Partial<Pillar3RadarData["settings"]>, entityId = "humble_solutions") =>
    request<Pillar3RadarData["settings"]>(`/api/pillar3/settings?entity_id=${encodeURIComponent(entityId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  createWatchlist: (payload: {
    entity_id?: string;
    service_line: string;
    keyword: string;
    platform_scope?: string;
    is_negative?: boolean;
  }) =>
    request<QAWatchlistItem>("/api/pillar3/watchlists", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  deleteWatchlist: (id: number) =>
    request(`/api/pillar3/watchlists/${id}`, { method: "DELETE" }),
  listDirectories: (entityId = "humble_solutions") =>
    request<QADirectoryItem[]>(`/api/pillar3/directories?entity_id=${encodeURIComponent(entityId)}`),
  createDirectory: (payload: {
    entity_id?: string;
    platform: string;
    name: string;
    url: string;
    check_cadence: string;
    notes: string;
  }) =>
    request<QADirectoryItem>("/api/pillar3/directories", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  markDirectoryChecked: (id: number) =>
    request(`/api/pillar3/directories/${id}/checked`, { method: "POST" }),
  deleteDirectory: (id: number) =>
    request(`/api/pillar3/directories/${id}`, { method: "DELETE" }),
  fetchCaptureUrl: (url: string, preferChromium = true) =>
    request<{
      url: string;
      title: string;
      body: string;
      platform_hint: string;
      engine: string;
      load_ms: number;
      detected_stack: string[];
      gated: boolean;
      gate_reason: string;
    }>("/api/pillar3/capture/fetch-url", {
      method: "POST",
      body: JSON.stringify({ url, prefer_chromium: preferChromium }),
    }),
  previewSource: (sourceId: number) =>
    request<{ source_id: number; display_name: string; count: number; items: PreviewSourceItem[] }>(
      `/api/pillar3/sources/${sourceId}/preview`,
      { method: "POST" }
    ),
  deleteSource: (sourceId: number) =>
    request(`/api/pillar3/sources/${sourceId}`, { method: "DELETE" }),
  dryRunTriage: (payload: { entity_id?: string; platform: string; channel_label: string; title: string; body: string }) =>
    request<{
      intent_score: number;
      intent_category: string;
      matched_service: string;
      region_match: string;
      rationale: string;
      would_qualify: boolean;
      threshold: number;
      provider: string;
      model: string;
    }>("/api/pillar3/triage/dry-run", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  promoteOpportunity: (oppId: number, payload?: { angle?: string; case_study_id?: string }) =>
    request<ApprovalItem>(`/api/pillar3/opportunities/${oppId}/promote`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  regenerateDraft: (
    approvalId: number,
    payload: { platform_preset?: string; angle: string; case_study_id?: string; cta_mode: string; tone_modifier: string }
  ) =>
    request<ApprovalItem>(`/api/pillar3/drafts/${approvalId}/regenerate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  generateVariations: (oppId: number) =>
    request<{ opportunity_id: number; variations: Array<{ label: string; hook_style: string; reply_text: string }> }>(
      `/api/pillar3/opportunities/${oppId}/variations`,
      { method: "POST" }
    ),
  generateFollowup: (approvalId: number, payload: { op_reply_text: string; booking_url?: string }) =>
    request<{ followup_text: string; cta_type: string }>(`/api/pillar3/drafts/${approvalId}/followup`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listOutcomes: (entityId?: string) =>
    request<QAOutcomeItem[]>(
      entityId ? `/api/pillar3/outcomes?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar3/outcomes"
    ),
  createOutcome: (payload: {
    approval_id?: number | null;
    opportunity_id?: number | null;
    platform: string;
    outcome_stage: string;
    utm_link?: string;
    notes?: string;
    deal_id?: number | null;
  }) =>
    request<QAOutcomeItem>("/api/pillar3/outcomes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  autoFindPillar3: (payload: {
    query: string;
    entity_id?: string;
    scope?: string;
    auto_draft?: boolean;
    limit_per_source?: number;
  }) =>
    request<Pillar3AutoFindResponse>("/api/pillar3/auto-find", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  getPillar3StrategyPlan: (entityId = "humble_solutions") =>
    request<Pillar3StrategyPlan>(`/api/pillar3/strategy-plan?entity_id=${encodeURIComponent(entityId)}`),
  checkOpportunityReplies: (oppId: number) =>
    request<{ opportunity_id: number; reachable: boolean; excerpt: string; note: string }>(
      `/api/pillar3/opportunities/${oppId}/check-replies`,
      { method: "POST" }
    ),

  // Central CRM & Partners (Admin)
  listDeals: (entityId?: string) =>
    request<CRMDeal[]>(entityId ? `/api/crm/deals?entity_id=${encodeURIComponent(entityId)}` : "/api/crm/deals"),
  createDeal: (payload: {
    entity_id: string;
    source_pillar: string;
    source_detail: string;
    region: string;
    revenue_model: string;
    deal_value: number;
    mrr: number;
    company_name: string;
    contact_name: string;
    contact_email: string;
    partner_code?: string;
  }) =>
    request<CRMDeal>("/api/crm/deals", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDealStage: (id: number, payload: { stage?: string; deal_value?: number; mrr?: number; notes?: string }) =>
    request<CRMDeal>(`/api/crm/deals/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  convertOpportunityToDeal: (opportunityId: number) =>
    request<CRMDeal>(`/api/crm/deals/from-opportunity/${opportunityId}`, {
      method: "POST",
    }),
  listPartners: () => request<PartnerSummary[]>("/api/partners"),
  createPartner: (payload: {
    agency_name: string;
    contact_name: string;
    contact_email: string;
    password: string;
    partner_code?: string;
  }) =>
    request<{ partner_code: string; tracking_link: string }>("/api/partners", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createCommission: (
    partnerId: number,
    payload: { invoice_type: string; invoice_amount: number; status: string; notes: string }
  ) =>
    request(`/api/partners/${partnerId}/commissions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Scoped Agency Partner Portal
  partnerMe: () =>
    request<{ authenticated: boolean; partner: { agency_name: string; partner_code: string } | null }>(
      "/api/partner-portal/me"
    ),
  partnerLogin: (identifier: string, password: string) =>
    request<{ authenticated: boolean; agency_name: string }>("/api/partner-portal/login", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),
  partnerLogout: () => request("/api/partner-portal/logout", { method: "POST" }),
  partnerDashboard: () => request<PartnerPortalDashboard>("/api/partner-portal/dashboard"),
  partnerSubmitLead: (payload: {
    company_name: string;
    contact_name: string;
    contact_email: string;
    service_interest: string;
    region: string;
  }) =>
    request<{ deal_id: number; milestone: string }>("/api/partner-portal/leads", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  analyticsOverview: (entityId?: string) =>
    request<AnalyticsOverview>(
      entityId ? `/api/analytics/overview?entity_id=${encodeURIComponent(entityId)}` : "/api/analytics/overview"
    ),
  listEntities: () => request<EntityProfile[]>("/api/entities"),
  createClientEntity: (payload: {
    name: string;
    tagline?: string;
    website_url?: string;
    target_regions?: string[];
    primary_service?: string;
    brand_tone?: string;
    cta_style?: string;
    initial_handles?: Array<{ platform: string; account_label: string; handle_or_url: string; publish_mode: string }>;
  }) =>
    request<{ created: boolean; profile: EntityProfile }>("/api/entities", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteClientEntity: (entityId: string) =>
    request<{ deleted: boolean; entity_id: string }>(`/api/entities/${encodeURIComponent(entityId)}`, {
      method: "DELETE",
    }),
  listClientHandles: (entityId: string) =>
    request<ClientHandleItem[]>(`/api/entities/${encodeURIComponent(entityId)}/handles`),
  addClientHandle: (
    entityId: string,
    payload: { platform: string; account_label: string; handle_or_url: string; publish_mode: string }
  ) =>
    request<ClientHandleItem>(`/api/entities/${encodeURIComponent(entityId)}/handles`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  removeClientHandle: (entityId: string, handleId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/entities/${encodeURIComponent(entityId)}/handles/${handleId}`, {
      method: "DELETE",
    }),
  getClientSettings: (entityId: string) =>
    request<ClientSettingsItem>(`/api/entities/${encodeURIComponent(entityId)}/settings`),
  patchClientSettings: (entityId: string, payload: Partial<ClientSettingsItem>) =>
    request<ClientSettingsItem>(`/api/entities/${encodeURIComponent(entityId)}/settings`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getEntityYaml: (id: string) => request<{ entity_id: string; yaml_text: string }>(`/api/entities/${id}/yaml`),
  saveEntityYaml: (id: string, yaml_text: string) =>
    request<{ saved: boolean }>(`/api/entities/${id}/yaml`, {
      method: "PUT",
      body: JSON.stringify({ yaml_text }),
    }),

  // Pillar 2 - Content Engine
  listPillar2Trends: (entityId?: string) =>
    request<ContentTrendItem[]>(
      entityId ? `/api/pillar2/trends?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/trends"
    ),
  deletePillar2Trend: (trendId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/pillar2/trends/${trendId}`, { method: "DELETE" }),
  listPillar2Questions: (entityId?: string) =>
    request<ContentQuestionItem[]>(
      entityId ? `/api/pillar2/questions?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/questions"
    ),
  importPillar2Questions: (entityId = "humble_solutions") =>
    request<{ imported: number }>(`/api/pillar2/questions/import?entity_id=${encodeURIComponent(entityId)}`, {
      method: "POST",
    }),
  runPillar2Research: (targetChannel: string, seedSignals: string[], entityId = "humble_solutions") =>
    request<{ discovered: number; topics: TrendTopicPayload[] }>("/api/pillar2/research/run", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, target_channel: targetChannel, seed_signals: seedSignals }),
    }),
  listCompetitors: (entityId?: string) =>
    request<ContentCompetitorItem[]>(
      entityId ? `/api/pillar2/competitors?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/competitors"
    ),
  createCompetitor: (payload: {
    entity_id?: string;
    platform: string;
    profile_handle: string;
    profile_url?: string;
    median_views_24h?: number;
    notes?: string;
  }) =>
    request<ContentCompetitorItem>("/api/pillar2/competitors", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  deleteCompetitor: (compId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/pillar2/competitors/${compId}`, { method: "DELETE" }),
  crawlCompetitor: (compId: number) =>
    request<{
      id: number;
      profile_handle: string;
      url: string;
      title: string;
      excerpt: string;
      engine: string;
      load_ms: number;
      gated: boolean;
      gate_reason: string;
    }>(`/api/pillar2/competitors/${compId}/crawl`, { method: "POST" }),
  pullCompetitorRss: (compId: number) =>
    request<{ channel_id: string; videos_pulled: number; outliers_saved: number }>(
      `/api/pillar2/competitors/${compId}/pull-rss`,
      { method: "POST" }
    ),
  listOutliers: (entityId?: string) =>
    request<ContentOutlierItem[]>(
      entityId ? `/api/pillar2/outliers?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/outliers"
    ),
  decodeCompetitors: (handles: string[], entityId = "humble_solutions") =>
    request<Array<{ profile_handle: string; outlier_multiplier: number; hook_pattern: string; format_notes: string }>>(
      "/api/pillar2/competitors/decode",
      { method: "POST", body: JSON.stringify({ entity_id: entityId, handles }) }
    ),
  listStyleSamples: (entityId?: string) =>
    request<ContentStyleSampleItem[]>(
      entityId ? `/api/pillar2/style-samples?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/style-samples"
    ),
  createStyleSample: (payload: { entity_id?: string; channel: string; title: string; sample_text: string }) =>
    request<ContentStyleSampleItem>("/api/pillar2/style-samples", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  deleteStyleSample: (sampleId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/pillar2/style-samples/${sampleId}`, { method: "DELETE" }),
  generatePillar2Script: (
    topic: TrendTopicPayload,
    options?: { entity_id?: string; format_override?: string; style_notes?: string; queue_for_approval?: boolean }
  ) =>
    request<ContentDraftSpec>("/api/pillar2/scripts/generate", {
      method: "POST",
      body: JSON.stringify({
        entity_id: options?.entity_id ?? "humble_solutions",
        topic,
        queue_for_approval: options?.queue_for_approval ?? true,
        format_override: options?.format_override ?? null,
        style_notes: options?.style_notes ?? "",
      }),
    }),
  listVideoJobs: (entityId?: string) =>
    request<ContentRenderJobItem[]>(
      entityId ? `/api/pillar2/video/jobs?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/video/jobs"
    ),
  createVideoPlan: (payload: {
    draft: ContentDraftSpec;
    config: { mode: "local_ffmpeg" | "api_avatar"; tts_provider: string; captions_enabled: boolean; avatar_provider?: string };
    title: string;
  }) =>
    request<{
      job_id: number;
      manifest_path: string;
      plan: { mode: string; steps: Array<{ step: string; detail: string; status: string }> };
      postiz_payload: Record<string, unknown>;
    }>("/api/pillar2/video/plan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  renderRealVideoAssets: (payload: {
    draft: ContentDraftSpec;
    config: { mode: "local_ffmpeg" | "api_avatar"; tts_provider: string; captions_enabled: boolean; avatar_provider?: string };
    title: string;
  }) =>
    request<{
      job_id: number;
      status: string;
      srt_download_url: string;
      voiceover_download_url: string;
      mp4_download_url: string | null;
      executed_local_media: boolean;
      note: string;
    }>("/api/pillar2/video/render-real", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  dispatchScheduleItem: (itemId: number) =>
    request<{ id: number; status: string; dispatched_remote: boolean; detail: string }>(
      `/api/pillar2/schedule/${itemId}/publish`,
      { method: "POST" }
    ),
  listSchedule: (entityId?: string) =>
    request<ContentScheduleItem[]>(
      entityId ? `/api/pillar2/schedule?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar2/schedule"
    ),
  createScheduleItem: (payload: {
    entity_id?: string;
    approval_id?: number | null;
    channel: string;
    format_type: string;
    title: string;
    scheduled_for: string;
    script_body: string;
    hook: string;
  }) =>
    request<ContentScheduleItem>("/api/pillar2/schedule", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  updateScheduleMetrics: (
    itemId: number,
    payload: { status?: string; views_48h?: number; clicks_48h?: number; leads_7d?: number }
  ) =>
    request<ContentScheduleItem>(`/api/pillar2/schedule/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteScheduleItem: (itemId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/pillar2/schedule/${itemId}`, { method: "DELETE" }),

  // Pillar 4 - AssignXperts Outbound & GeM
  listOutboundLeads: (entityId?: string) =>
    request<OutboundLeadItem[]>(
      entityId ? `/api/pillar4/leads?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar4/leads"
    ),
  enrichProspects: (prospects: Array<Record<string, string>>, fetchLiveSites = false, entityId = "assignxperts") =>
    request<{
      qualified_count: number;
      prospects: Array<{
        entity_id: string;
        track: string;
        company_name: string;
        website: string;
        region: string;
        contact_name: string;
        contact_role: string;
        contact_email: string;
        trigger_signals: string[];
        icp_score: number;
      }>;
    }>("/api/pillar4/enrich", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, prospects, fetch_live_sites: fetchLiveSites }),
    }),
  enrichProspectsCsv: (payload: { entity_id?: string; track?: string; csv_text: string; fetch_live_sites?: boolean }) =>
    request<{
      imported_rows: number;
      qualified_count: number;
      prospects: Array<Record<string, unknown>>;
    }>("/api/pillar4/enrich-csv", {
      method: "POST",
      body: JSON.stringify({ entity_id: "assignxperts", ...payload }),
    }),
  patchOutboundLead: (leadId: number, payload: { status?: string; promote_to_crm?: boolean; notes?: string }) =>
    request<{ id: number; status: string; audit_summary: string; crm_deal_id: number | null }>(
      `/api/pillar4/leads/${leadId}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),
  generateOutboundPack: (prospect: Record<string, unknown>) =>
    request<OutboundPackResponse>("/api/pillar4/sequences/generate", {
      method: "POST",
      body: JSON.stringify({ prospect, queue_for_approval: true }),
    }),
  evaluateGemTenders: (
    tenders: Array<{ tender_id: string; title: string; department: string; deadline: string; scope?: string }>,
    entityId = "assignxperts"
  ) =>
    request<Array<{ tender_id: string; title: string; department: string; deadline: string; fit_score: number; eligibility_summary: string }>>(
      "/api/pillar4/gem/evaluate",
      { method: "POST", body: JSON.stringify({ entity_id: entityId, tenders }) }
    ),
  listGemTenders: (entityId?: string) =>
    request<GeMTenderSavedItem[]>(
      entityId ? `/api/pillar4/gem/tenders?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar4/gem/tenders"
    ),
  discoverDomainProspect: (payload: {
    url: string;
    entity_id?: string;
    track?: string;
    region?: string;
    notes?: string;
  }) =>
    request<{
      url: string;
      engine: string;
      load_ms: number;
      detected_stack: string[];
      discovered_emails: string[];
      qualified_count: number;
      prospect: Record<string, unknown> | null;
    }>("/api/pillar4/discover-domain", {
      method: "POST",
      body: JSON.stringify({ entity_id: "assignxperts", ...payload }),
    }),
  sendOutboundEmail: (payload: {
    approval_id?: number | null;
    recipient_email: string;
    subject: string;
    body_text: string;
  }) =>
    request<{ sent_live: boolean; channel: string; detail: string; mailto_url: string }>(
      "/api/pillar4/sequences/send",
      { method: "POST", body: JSON.stringify(payload) }
    ),
  discoverGemTenders: (query: string, entityId = "assignxperts") =>
    request<{ pulled: number; qualified: number; warnings: string[] }>("/api/pillar4/gem/discover", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, query, limit: 3 }),
    }),

  // Pillar 1 - Platform Listings
  listPillar1Proposals: (entityId?: string) =>
    request<Pillar1ProposalItem[]>(
      entityId ? `/api/pillar1/proposals?entity_id=${encodeURIComponent(entityId)}` : "/api/pillar1/proposals"
    ),
  autoWatchPlatformFeeds: (payload: { entity_id?: string; query: string; feed_url?: string; limit?: number }) =>
    request<{ fetched_count: number; scored_count: number; queued_count: number; skipped_duplicates: number }>(
      "/api/pillar1/auto-watch",
      { method: "POST", body: JSON.stringify({ entity_id: "humble_solutions", ...payload }) }
    ),
  updateProposalOutcome: (
    approvalId: number,
    payload: { outcome: "sent" | "replied" | "interview" | "won" | "lost"; deal_value?: number; mrr?: number; notes?: string }
  ) =>
    request<{ id: number; outcome: string; status: string; crm_deal_id: number | null }>(
      `/api/pillar1/proposals/${approvalId}/outcome`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),
  scoreAndDraftListing: (
    listing: {
      platform: string;
      external_id: string;
      title: string;
      description: string;
      budget_label: string;
      client_region: string;
      url?: string;
    },
    entityId = "humble_solutions"
  ) =>
    request<{ fit_score: number; matched_service: string; cover_letter: string; amc_upsell_angle: string }>(
      `/api/pillar1/score-and-draft?entity_id=${encodeURIComponent(entityId)}`,
      { method: "POST", body: JSON.stringify(listing) }
    ),

  // Assistant & Workflow Automation
  runAgentCommand: (payload: {
    message: string;
    entity_id?: string;
    current_domain: string;
    current_sub_option: string;
    voice_input: boolean;
  }) =>
    request<AgentCommandResponse>("/api/agent/command", {
      method: "POST",
      body: JSON.stringify({ entity_id: "humble_solutions", ...payload }),
    }),
  runAgentAutopilot: (entityId = "humble_solutions") =>
    request<AgentCommandResponse>(`/api/agent/autopilot?entity_id=${encodeURIComponent(entityId)}`, {
      method: "POST",
    }),

  // Phase 1 Core APIs: Connections, Today, Activity Log, QR
  listConnections: (entityId = "humble_solutions") =>
    request<{ entity_id: string; banner: import("./types").ConnectionsBanner; items: import("./types").ConnectionItem[] }>(
      `/api/connections?entity_id=${encodeURIComponent(entityId)}`
    ),
  toggleConnection: (payload: { entity_id: string; service: string; mode: "real" | "practice"; api_key?: string }) =>
    request<Record<string, unknown>>("/api/connections/toggle", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  checkConnection: (entityId: string, service: string) =>
    request<Record<string, unknown>>("/api/connections/check", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, service }),
    }),
  getToday: (entityId = "humble_solutions") =>
    request<{ entity_id: string; count: number; tasks: import("./types").TodayTaskItem[] }>(
      `/api/today?entity_id=${encodeURIComponent(entityId)}`
    ),
  getActivity: (entityId = "humble_solutions") =>
    request<{
      entity_id: string;
      schedule: import("./types").WorkflowScheduleItem[];
      runs: import("./types").ActivityRunItem[];
    }>(`/api/activity?entity_id=${encodeURIComponent(entityId)}`),
  triggerWorkflowRun: (payload: { entity_id: string; workflow: string; limit?: number; query?: string }) =>
    request<{ id: number; summary: string; status: string }>("/api/runs/trigger", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  qrImageUrl: (url: string) => `/api/tools/qr?url=${encodeURIComponent(url)}`,
  getEntityOfferCheck: (entityId = "humble_solutions") =>
    request<{
      client_id: string;
      ready_for_live: boolean;
      can_run_practice: boolean;
      checks: Record<string, boolean | number>;
      missing: string[];
      warnings: string[];
    }>(`/api/entities/${encodeURIComponent(entityId)}/offer-check`),

  // Phase 2-4 Governance: Money, Case Studies, Autonomy & Weekly Learning
  getMoneyOverview: (entityId = "humble_solutions") =>
    request<import("../components/AutonomyAndMoneySection").MoneyOverviewData>(
      `/api/money/overview?entity_id=${encodeURIComponent(entityId)}`
    ),
  createCaseStudyFromDeal: (dealId: number, entityId = "humble_solutions") =>
    request<{ approval_id: number; title: string; status: string }>(
      `/api/case-studies/from-deal/${dealId}?entity_id=${encodeURIComponent(entityId)}`,
      { method: "POST" }
    ),
  getAutonomyRules: (entityId = "humble_solutions") =>
    request<{
      rules: import("../components/AutonomyAndMoneySection").AutoApproveRuleItem[];
      learning_suggestions: import("../components/AutonomyAndMoneySection").LearningSuggestionItem[];
    }>(`/api/autonomy/rules?entity_id=${encodeURIComponent(entityId)}`),
  toggleAutonomyRule: (entityId: string, workflow: string, enabled: boolean) =>
    request<Record<string, unknown>>("/api/autonomy/toggle", {
      method: "POST",
      body: JSON.stringify({ entity_id: entityId, workflow, enabled }),
    }),
  runWeeklyLearning: (entityId: string) =>
    request<{ created_count: number }>(`/api/learning/run?entity_id=${encodeURIComponent(entityId)}`, {
      method: "POST",
    }),
  decideLearningSuggestion: (entityId: string, suggestionId: number, approve: boolean) =>
    request<Record<string, unknown>>(
      `/api/learning/${suggestionId}/decision?entity_id=${encodeURIComponent(entityId)}&approve=${approve}`,
      { method: "POST" }
    ),

  // Time audit (Sprint 0)
  getTimeAuditTasks: () => request<{ tasks: import("./types").TimeAuditTask[] }>("/api/time-audit/tasks"),
  logTime: (payload: {
    entity_id: string;
    teammate: string;
    task_key: string;
    minutes: number;
    tool_used: string;
    date?: string;
    note: string;
  }) =>
    request<{ id: number; teammate: string; task_key: string; minutes: number; date: string }>("/api/time-audit", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listTimeLogs: (entityId: string) =>
    request<{ entity_id: string; items: import("./types").TimeAuditEntry[] }>(
      `/api/time-audit?entity_id=${encodeURIComponent(entityId)}`
    ),
  getTimeAuditSummary: (entityId: string) =>
    request<import("./types").TimeAuditSummary>(`/api/time-audit/summary?entity_id=${encodeURIComponent(entityId)}`),

  // Automation levels
  listAutomationLevels: (entityId: string) =>
    request<{ items: import("./types").AutomationLevelItem[] }>(
      `/api/automation-levels?entity_id=${encodeURIComponent(entityId)}`
    ),
  setAutomationLevel: (payload: {
    entity_id: string;
    task_key: string;
    level: import("./types").AutomationLevel;
    confidence_threshold?: number;
    note?: string;
  }) =>
    request<{ task_key: string; level: string; confidence_threshold: number }>("/api/automation-levels", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Kill switches
  getControls: (entityId: string) =>
    request<import("./types").ControlsState>(`/api/controls?entity_id=${encodeURIComponent(entityId)}`),
  setStopAllSending: (active: boolean, reason: string) =>
    request<Record<string, unknown>>("/api/controls/stop-all", {
      method: "POST",
      body: JSON.stringify({ active, reason }),
    }),
  setWorkflowPaused: (payload: { entity_id: string; workflow: string; paused: boolean; reason: string }) =>
    request<Record<string, unknown>>("/api/controls/pause-workflow", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Weekly spot-checks
  listSpotChecks: (entityId: string, status = "pending") =>
    request<{ items: import("./types").SpotCheckItem[] }>(
      `/api/spot-checks?entity_id=${encodeURIComponent(entityId)}&status=${encodeURIComponent(status)}`
    ),
  recordSpotCheck: (id: number, payload: { entity_id: string; result: "ok" | "error"; note: string }) =>
    request<import("./types").SpotCheckResult>(`/api/spot-checks/${id}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // AI accuracy
  getAccuracy: (entityId: string) =>
    request<import("./types").AccuracyDashboard>(`/api/accuracy?entity_id=${encodeURIComponent(entityId)}`),
  runAccuracyEval: (entityId: string) =>
    request<{ stored: number; all_passed: boolean; helpers: unknown }>(
      `/api/accuracy/eval?entity_id=${encodeURIComponent(entityId)}`,
      { method: "POST" }
    ),
  listAlerts: (entityId: string) =>
    request<{ items: import("./types").AlertItem[] }>(`/api/alerts?entity_id=${encodeURIComponent(entityId)}`),
};
