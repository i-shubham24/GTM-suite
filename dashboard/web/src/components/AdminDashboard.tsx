"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Bell,
  Handshake,
  Lock,
  PenLine,
  Play,
  Plus,
  RefreshCw,
  Search,
} from "lucide-react";
import { api } from "@/lib/api";
import { getDomainDef, type DomainId } from "@/lib/navigation";
import { useThemeMode } from "@/lib/useTheme";
import type {
  ActivityRunItem,
  AnalyticsOverview,
  ApprovalItem,
  ClientHandleItem,
  ClientSettingsItem,
  ConnectionItem,
  ConnectionsBanner,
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
  PartnerSummary,
  Pillar1ProposalItem,
  Pillar3RadarData,
  Pillar3StrategyPlan,
  QADirectoryItem,
  QAOpportunity,
  QAOutcomeItem,
  QASource,
  SubstackDigest,
  TodayTaskItem,
  WorkflowScheduleItem,
} from "@/lib/types";
import AnalyticsDesk from "./AnalyticsDesk";
import { Avatar, Button, FOCUS_RING, IconCircleButton, MOTION, OBSIDIAN_FILL, PillNav } from "./ui";
import ApprovalInboxSplit from "./ApprovalInboxSplit";
import {
  AutonomyLearningPanel,
  type AutoApproveRuleItem,
  type LearningSuggestionItem,
  type MoneyOverviewData,
} from "./AutonomyAndMoneySection";
import BrandLogo from "./BrandLogo";
import AssistantDrawer from "./AssistantDrawer";
import ClientSetupWizardModal from "./ClientSetupWizardModal";
import ClientsAndHandlesWorkbench from "./ClientsAndHandlesWorkbench";
import ConnectionsWorkbench from "./ConnectionsWorkbench";
import TimeAuditPanel from "./TimeAuditPanel";
import AutomationAccuracyPanel from "./AutomationAccuracyPanel";
import CrmDesk from "./CrmDesk";
import FunnelDonutCard from "./FunnelDonutCard";
import GlassSelect from "./GlassSelect";
import HitlGovernanceBar from "./HitlGovernanceBar";
import JourneyBoard from "./JourneyBoard";
import LeftRail from "./LeftRail";
import EmptyState from "./ui/EmptyState";
import BusinessProfileWizard from "./profile/BusinessProfileWizard";
import MultiChannelStudioModal from "./MultiChannelStudioModal";
import OfflineAndPortfolioWorkbench from "./OfflineAndPortfolioWorkbench";
import OfflineWorkspace, { type OfflineTabId } from "./offline/OfflineWorkspace";
import TendersWorkspace, { type TendersTabId } from "./tenders/TendersWorkspace";
import type { Pillar2HandoffSeed } from "./Pillar2StudiosAndCalendar";
import CommunitiesWorkspace from "./communities/CommunitiesWorkspace";
import ContentWorkspace, { type ContentTabId } from "./content/ContentWorkspace";
import JobsWorkspace, { type JobsTabId } from "./jobs/JobsWorkspace";

const CONTENT_TAB_FOR_SUB: Record<string, ContentTabId> = {
  miner: "topics",
  competitors: "competitors",
  camera: "studio",
  non_camera: "composer",
  calendar: "results",
};
import MoneyWorkspace from "./money/MoneyWorkspace";
import OutboundWorkspace from "./outbound/OutboundWorkspace";

const COMMUNITIES_TAB_FOR_SUB: Record<string, "watchlists" | "threads" | "replies" | "tracking" | "manual"> = {
  watchlists: "watchlists",
  threads: "threads",
  replies: "replies",
  tracking: "tracking",
  manual: "manual",
  radar: "watchlists",
  streams: "watchlists",
  triage: "threads",
  capture: "manual",
  scripting: "replies",
  dispatch: "replies",
};
import TodayAndActivityView from "./TodayAndActivityView";
import TeamTodayPanel from "./team/TeamTodayPanel";
import InboundWorkspace, { InboundMetricsBadge, InboundSettingsPanel } from "./inbound/InboundWorkspace";

export default function AdminDashboard() {
  const { darkMode, toggleTheme } = useThemeMode();
  const [authState, setAuthState] = useState<{ loading: boolean; authenticated: boolean; authEnabled: boolean }>({
    loading: true,
    authenticated: false,
    authEnabled: true,
  });
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState("");

  // Dual-Axis Navigation: Domain (Left Rail) + Contextual Sub-Option (Top Pills)
  const [domain, setDomain] = useState<DomainId>("command");
  const [subOption, setSubOption] = useState<string>("overview");
  const [railExpanded, setRailExpanded] = useState(false);

  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [secondCheckBlock, setSecondCheckBlock] = useState<{
    id: number;
    publishNow?: boolean;
    markPosted?: boolean;
    message: string;
  } | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>("pending");
  const [platformFilter, setPlatformFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [showStudioModal, setShowStudioModal] = useState(false);
  const [showSetupWizard, setShowSetupWizard] = useState(false);

  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [allApprovals, setAllApprovals] = useState<ApprovalItem[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [draftEdits, setDraftEdits] = useState<Record<number, string>>({});

  // Pillar 3 Workbench State
  const [radar, setRadar] = useState<Pillar3RadarData | null>(null);
  const [strategyPlan, setStrategyPlan] = useState<Pillar3StrategyPlan | null>(null);
  const [sources, setSources] = useState<QASource[]>([]);
  const [opportunities, setOpportunities] = useState<QAOpportunity[]>([]);
  const [directories, setDirectories] = useState<QADirectoryItem[]>([]);
  const [outcomes, setOutcomes] = useState<QAOutcomeItem[]>([]);
  const [digests, setDigests] = useState<SubstackDigest[]>([]);

  // Shared Core + Pillars 1, 2, 4, 5 State (Strictly Isolated by activeClient)
  const [activeClient, setActiveClient] = useState<string>("humble_solutions");
  const [activeHandles, setActiveHandles] = useState<ClientHandleItem[]>([]);
  const [clientSettings, setClientSettings] = useState<ClientSettingsItem | null>(null);
  const [deals, setDeals] = useState<CRMDeal[]>([]);
  const [partners, setPartners] = useState<PartnerSummary[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsOverview | null>(null);
  const [entities, setEntities] = useState<EntityProfile[]>([]);
  const [selectedEntity, setSelectedEntity] = useState<string>("humble_solutions");
  const [entityYaml, setEntityYaml] = useState<string>("");

  const [p2Trends, setP2Trends] = useState<ContentTrendItem[]>([]);
  const [p2Questions, setP2Questions] = useState<ContentQuestionItem[]>([]);
  const [p2Competitors, setP2Competitors] = useState<ContentCompetitorItem[]>([]);
  const [p2Outliers, setP2Outliers] = useState<ContentOutlierItem[]>([]);
  const [p2StyleSamples, setP2StyleSamples] = useState<ContentStyleSampleItem[]>([]);
  const [p2RenderJobs, setP2RenderJobs] = useState<ContentRenderJobItem[]>([]);
  const [p2Schedule, setP2Schedule] = useState<ContentScheduleItem[]>([]);
  const [p2HandoffSeed, setP2HandoffSeed] = useState<Pillar2HandoffSeed | null>(null);
  const [p1Proposals, setP1Proposals] = useState<Pillar1ProposalItem[]>([]);
  const [p4Leads, setP4Leads] = useState<OutboundLeadItem[]>([]);
  const [p5GemTenders, setP5GemTenders] = useState<GeMTenderSavedItem[]>([]);
  const [connections, setConnections] = useState<ConnectionItem[]>([]);
  const [connectionsBanner, setConnectionsBanner] = useState<ConnectionsBanner | null>(null);
  const [todayTasks, setTodayTasks] = useState<TodayTaskItem[]>([]);
  const [activityRuns, setActivityRuns] = useState<ActivityRunItem[]>([]);
  const [workflowSchedule, setWorkflowSchedule] = useState<WorkflowScheduleItem[]>([]);
  // Kept for older panels; the Money view (components/money) loads its own richer overview.
  const [, setMoneyOverview] = useState<MoneyOverviewData | null>(null);
  const [autonomyRules, setAutonomyRules] = useState<AutoApproveRuleItem[]>([]);
  const [learningSuggestions, setLearningSuggestions] = useState<LearningSuggestionItem[]>([]);

  useEffect(() => {
    try {
      if (window.localStorage.getItem("gtm_left_rail_expanded") === "1") {
        setRailExpanded(true);
      }
      const savedClient = window.localStorage.getItem("gtm_active_client_id");
      if (savedClient) {
        setActiveClient(savedClient);
        setSelectedEntity(savedClient);
      }
    } catch {
      // ignore
    }
  }, []);

  const switchActiveClient = (nextClientId: string) => {
    setActiveClient(nextClientId);
    setSelectedEntity(nextClientId);
    setP2HandoffSeed(null);
    setDraftEdits({});
    try {
      window.localStorage.setItem("gtm_active_client_id", nextClientId);
    } catch {
      // ignore
    }
  };

  const toggleRailExpanded = () => {
    setRailExpanded((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("gtm_left_rail_expanded", next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  };

  const selectDomain = (nextDomain: DomainId, nextSub?: string) => {
    const def = getDomainDef(nextDomain);
    setDomain(nextDomain);
    setSubOption(nextSub ?? def.subOptions[0].id);
    if (railExpanded) {
      setRailExpanded(false);
      try {
        window.localStorage.setItem("gtm_left_rail_expanded", "0");
      } catch {
        // ignore
      }
    }
  };

  const notify = (kind: "ok" | "err", text: string) => {
    setBanner({ kind, text });
    setTimeout(() => setBanner(null), 5000);
  };

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      notify("err", err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  const loadAll = useCallback(async () => {
    try {
      const [
        appRes,
        allAppRes,
        ovRes,
        radarRes,
        planRes,
        srcRes,
        oppRes,
        dirRes,
        outRes,
        digRes,
        entRes,
        handlesRes,
        settingsRes,
        dealRes,
        partRes,
        trRes,
        qRes,
        compRes,
        outlRes,
        styleRes,
        jobRes,
        schedRes,
        propRes,
        leadRes,
        gemRes,
        connRes,
        todayRes,
        actRes,
        moneyRes,
        autRes,
      ] = await Promise.all([
        api.listApprovals({ status: statusFilter, platform: platformFilter, entity_id: activeClient }),
        api.listApprovals({ status: "all", entity_id: activeClient }),
        api.analyticsOverview(activeClient),
        api.getPillar3Radar(activeClient),
        api.getPillar3StrategyPlan(activeClient),
        api.listSources(activeClient),
        api.listOpportunities(activeClient),
        api.listDirectories(activeClient),
        api.listOutcomes(activeClient),
        api.listDigests(activeClient),
        api.listEntities(),
        api.listClientHandles(activeClient),
        api.getClientSettings(activeClient),
        api.listDeals(activeClient),
        api.listPartners(),
        api.listPillar2Trends(activeClient),
        api.listPillar2Questions(activeClient),
        api.listCompetitors(activeClient),
        api.listOutliers(activeClient),
        api.listStyleSamples(activeClient),
        api.listVideoJobs(activeClient),
        api.listSchedule(activeClient),
        api.listPillar1Proposals(activeClient),
        api.listOutboundLeads(activeClient),
        api.listGemTenders(activeClient),
        api.listConnections(activeClient),
        api.getToday(activeClient),
        api.getActivity(activeClient),
        api.getMoneyOverview(activeClient),
        api.getAutonomyRules(activeClient),
      ]);
      setApprovals(appRes.items);
      setAllApprovals(allAppRes.items);
      setCounts(appRes.counts);
      setAnalytics(ovRes);
      setRadar(radarRes);
      setStrategyPlan(planRes);
      setSources(srcRes);
      setOpportunities(oppRes);
      setDirectories(dirRes);
      setOutcomes(outRes);
      setDigests(digRes);
      setEntities(entRes);
      setActiveHandles(handlesRes);
      setClientSettings(settingsRes);
      if (entRes.length > 0 && !entRes.some((e) => e.id === activeClient)) {
        switchActiveClient(entRes[0].id);
      }
      setDeals(dealRes);
      setPartners(partRes);
      setP2Trends(trRes);
      setP2Questions(qRes);
      setP2Competitors(compRes);
      setP2Outliers(outlRes);
      setP2StyleSamples(styleRes);
      setP2RenderJobs(jobRes);
      setP2Schedule(schedRes);
      setP1Proposals(propRes);
      setP4Leads(leadRes);
      setP5GemTenders(gemRes);
      setConnections(connRes.items);
      setConnectionsBanner(connRes.banner);
      setTodayTasks(todayRes.tasks);
      setActivityRuns(actRes.runs);
      setWorkflowSchedule(actRes.schedule);
      setMoneyOverview(moneyRes);
      setAutonomyRules(autRes.rules);
      setLearningSuggestions(autRes.learning_suggestions);
    } catch (err) {
      notify("err", err instanceof Error ? err.message : "Failed to load dashboard data");
    }
  }, [statusFilter, platformFilter, activeClient]);

  useEffect(() => {
    api
      .authMe()
      .then((res) => setAuthState({ loading: false, authenticated: res.authenticated, authEnabled: res.auth_enabled }))
      .catch(() => setAuthState({ loading: false, authenticated: false, authEnabled: true }));
  }, []);

  useEffect(() => {
    if (authState.authenticated) void loadAll();
  }, [authState.authenticated, loadAll]);

  useEffect(() => {
    if (authState.authenticated && domain === "foundation" && subOption === "knowledge") {
      api
        .getEntityYaml(selectedEntity)
        .then((res) => setEntityYaml(res.yaml_text))
        .catch(() => undefined);
    }
  }, [authState.authenticated, domain, subOption, selectedEntity]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError("");
    try {
      await api.login(password);
      setAuthState((prev) => ({ ...prev, authenticated: true }));
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Sign in failed");
    }
  };

  const handleRunScan = async (fixturesOnly: boolean) => {
    await runAction(async () => {
      const res = await api.runScan(fixturesOnly, activeClient);
      notify("ok", res.summary);
      await loadAll();
    });
  };

  const handleApprove = async (
    item: ApprovalItem,
    opts: { publishNow?: boolean; markPosted?: boolean; confirmOverride?: boolean }
  ) => {
    const editedText = draftEdits[item.id] ?? (item.edited_text || item.draft_text);
    await runAction(async () => {
      let updated: ApprovalItem;
      try {
        updated = await api.approveItem(item.id, {
          edited_text: editedText,
          publish_now: Boolean(opts.publishNow),
          mark_posted: Boolean(opts.markPosted),
          ...(opts.confirmOverride ? { confirm_override: true } : {}),
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : "";
        if (msg.startsWith("Second check disagrees")) {
          setSecondCheckBlock({ id: item.id, publishNow: opts.publishNow, markPosted: opts.markPosted, message: msg });
        }
        throw err;
      }
      setSecondCheckBlock((prev) => (prev && prev.id === item.id ? null : prev));
      await navigator.clipboard?.writeText(editedText).catch(() => undefined);
      const detail = String(updated.publish_result_json?.detail || `Status: ${updated.status}`);
      notify("ok", `${detail} (Copied draft to clipboard)`);
      await loadAll();
    });
  };

  if (authState.loading) {
    return <div className="min-h-screen flex items-center justify-center text-slate-500">Loading GTM Suite...</div>;
  }

  if (!authState.authenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4">
        <form onSubmit={handleLogin} className="glass-shell w-full max-w-sm rounded-[28px] p-7 space-y-4">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 flex items-center justify-center">
              <Lock className="h-4 w-4" />
            </div>
            <div>
              <h1 className="font-semibold text-base">GTM Suite Sign-In</h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">Humble Solutions & AssignXperts</p>
            </div>
          </div>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Operator password"
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3.5 py-2.5 text-sm focus:outline-none"
          />
          {authError && <p className="text-xs text-rose-500">{authError}</p>}
          <button
            type="submit"
            className="w-full h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-sm font-semibold hover:opacity-90"
          >
            Unlock GTM Workbench
          </button>
        </form>
      </div>
    );
  }

  const activeDomainDef = getDomainDef(domain);
  const activeEntityProfile = entities.find((e) => e.id === activeClient) ?? entities[0];
  const clientSwitcherOptions = (entities.length > 0
    ? entities
    : [
        { id: "humble_solutions", name: "Humble Solutions", handles: [] },
        { id: "assignxperts", name: "AssignXperts", handles: [] },
      ]
  ).map((ent) => ({
    value: ent.id,
    label: `${ent.name} (${ent.handles?.length ?? 0})`,
  }));
  const filteredApprovals = searchQuery.trim()
    ? approvals.filter((a) =>
        `${a.title} ${a.channel_label} ${a.draft_text}`.toLowerCase().includes(searchQuery.toLowerCase())
      )
    : approvals;

  const geminiCalls =
    analytics?.llm_breakdown.filter((r) => r.task_tier === "triage_fast").reduce((s, r) => s + r.calls, 0) ?? 0;
  const claudeCalls =
    analytics?.llm_breakdown.filter((r) => r.task_tier === "craft_nuance").reduce((s, r) => s + r.calls, 0) ?? 0;
  const totalUsd = analytics?.llm_breakdown.reduce((s, r) => s + r.cost_usd, 0) ?? 0;
  const executedCount = (counts.copy_ready ?? 0) + (counts.published ?? 0);
  const activePending = counts.pending ?? 0;

  return (
    <div className="min-h-screen">
      {/* Pinned Left Rail = Top-Level Domains (+ Nested Sub-Options when Expanded) */}
      <LeftRail
        activeDomain={domain}
        activeSubOption={subOption}
        onSelectDomain={selectDomain}
        pendingCount={activePending}
        darkMode={darkMode}
        onToggleTheme={toggleTheme}
        expanded={railExpanded}
        onToggleExpanded={toggleRailExpanded}
        activeClientName={activeEntityProfile?.name}
      />

      <div className="min-h-screen pl-[72px] sm:pl-[82px] pr-2.5 sm:pr-6 py-3 sm:py-4 pb-32">
        <div className="max-w-[1360px] mx-auto flex flex-col gap-5">
          {/* App header: logo left, black-pill section nav, round icon buttons and avatar right */}
          <header className="flex flex-wrap items-center gap-x-5 gap-y-3 px-1 sm:px-2">
            <div className="flex shrink-0 items-center gap-2.5">
              <BrandLogo brand="gtm_suite" size={30} bare />
              <span className="text-base font-bold tracking-tight text-[var(--gtm-ink)]">GTM Suite</span>
            </div>

            {activeDomainDef.subOptions.length > 1 ? (
              <PillNav
                label={`${activeDomainDef.label} sections`}
                items={activeDomainDef.subOptions.map((sub) => ({ id: sub.id, label: sub.label }))}
                active={subOption}
                onChange={(id) => setSubOption(id)}
                className="order-last w-full lg:order-none lg:w-auto lg:flex-1 lg:flex lg:justify-center"
              />
            ) : (
              <div className="order-last w-full lg:order-none lg:w-auto lg:flex-1 lg:flex lg:justify-center">
                <span className={`inline-flex h-11 items-center rounded-full px-5 text-sm font-semibold shadow-md ${OBSIDIAN_FILL}`}>
                  {activeDomainDef.label}
                </span>
              </div>
            )}

            <div className="ml-auto flex shrink-0 items-center gap-2 lg:ml-0">
              <GlassSelect
                value={activeClient}
                onChange={switchActiveClient}
                options={clientSwitcherOptions}
                rounded="full"
                menuAlign="right"
                className="min-w-[170px] sm:min-w-[210px]"
                ariaLabel="Active Client Project Switcher"
              />
              <IconCircleButton
                icon={Plus}
                label="Add a new client"
                onClick={() => setShowSetupWizard(true)}
              />
              {domain === "command" && (
                <Link
                  href="/partner"
                  aria-label="Open partner portal"
                  title="Open partner portal"
                  className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-slate-300/80 text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)] dark:border-slate-700 ${MOTION} ${FOCUS_RING}`}
                >
                  <Handshake aria-hidden="true" className="h-[18px] w-[18px]" />
                </Link>
              )}
              <IconCircleButton
                icon={Bell}
                label={activePending > 0 ? `Activity log, ${activePending} waiting for review` : "Activity log"}
                badgeDot={activePending > 0}
                onClick={() => selectDomain("command", "activity")}
              />
              <Avatar
                name={activeEntityProfile?.name ?? "Operator"}
                size="lg"
                className="hidden sm:inline-flex"
              />
            </div>
          </header>

          {/* Page title row: big bold title left, search and actions right */}
          <div className="flex flex-wrap items-end justify-between gap-4 px-1 pt-2 sm:px-2">
            <div className="min-w-0">
              <p className="text-sm font-medium text-[var(--gtm-muted)]">
                {activeDomainDef.label} - {activeDomainDef.subtitle}
              </p>
              <h1 className="mt-1 text-3xl font-bold tracking-tight text-[var(--gtm-ink)] sm:text-[42px] sm:leading-[1.1]">
                {activeDomainDef.subOptions.find((s) => s.id === subOption)?.label ?? activeDomainDef.label}
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <label className="flex h-11 items-center gap-2 rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4">
                <button
                  type="button"
                  aria-label="Search queue"
                  onClick={() => {
                    if (domain !== "inbox") selectDomain("inbox", "pending");
                  }}
                  className="shrink-0 text-[var(--gtm-muted)] hover:text-[var(--gtm-ink)]"
                >
                  <Search aria-hidden="true" className="h-4 w-4" />
                </button>
                <span className="sr-only">Search the queue</span>
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && domain !== "inbox") {
                      selectDomain("inbox", "pending");
                    }
                  }}
                  placeholder="Search queue"
                  className="w-28 bg-transparent text-sm text-[var(--gtm-ink)] placeholder:text-[var(--gtm-muted)] focus:outline-none sm:w-40"
                />
              </label>
              <IconCircleButton
                icon={PenLine}
                label="Write a new post"
                onClick={() => setShowStudioModal(true)}
              />
              <Button variant="secondary" icon={Play} disabled={busy} onClick={() => handleRunScan(true)}>
                Load sample data
              </Button>
              <Button
                variant="primary"
                icon={RefreshCw}
                disabled={busy}
                onClick={() => handleRunScan(false)}
                className={busy ? "[&>svg]:animate-spin" : undefined}
              >
                Find buyers live
              </Button>
            </div>
          </div>

          {((analytics && analytics.provider_status.mode.mock_fallback_active) || connectionsBanner?.in_practice) && (
            <div className="px-1 sm:px-2">
              <div className="glass-card flex flex-wrap items-center justify-between gap-3 rounded-[24px] border border-[var(--gtm-coral)] px-5 py-3 text-sm text-[var(--gtm-ink)]">
                <span className="flex items-start gap-2.5">
                  <span aria-hidden="true" className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-[var(--gtm-coral)]" />
                  <span>
                  <strong>Practice mode is on:</strong>{" "}
                  {connectionsBanner
                    ? `${connectionsBanner.practice_services.length} service(s) running on recorded fixtures/stand-ins.`
                    : "AI providers running on deterministic practice rules."}{" "}
                  Sample items and practice sends are labeled on every card.
                  </span>
                </span>
                <Button variant="secondary" size="sm" onClick={() => selectDomain("clients", "connections")}>
                  Open connections
                </Button>
              </div>
            </div>
          )}

          {banner && (
            <div className="px-1 sm:px-2">
              <div
                role="status"
                className={`glass-card flex items-center gap-2.5 rounded-[24px] border px-5 py-3 text-sm font-medium text-[var(--gtm-ink)] ${
                  banner.kind === "ok" ? "border-[var(--gtm-periwinkle)]" : "border-[var(--gtm-coral)]"
                }`}
              >
                <span
                  aria-hidden="true"
                  className={`h-2 w-2 shrink-0 rounded-full ${
                    banner.kind === "ok" ? "bg-[var(--gtm-periwinkle)]" : "bg-[var(--gtm-coral)]"
                  }`}
                />
                {banner.text}
              </div>
            </div>
          )}

          {/* Active Sub-View Canvas with Smooth iOS Entrance */}
          <div key={`${domain}:${subOption}`} className="space-y-6 ios-panel-enter">
            {/* 1. TODAY (ACTION LIST + WORKFLOW LAUNCHER + ACTIVITY LOG) */}
            {domain === "command" && subOption === "team" && (
              <TeamTodayPanel
                clientId={activeClient}
                onNavigate={(tab) => {
                  if (tab === "inbox") selectDomain("inbox", "queue");
                  else if (tab === "deals") selectDomain("deals", "crm");
                  else if (tab === "money") selectDomain("deals", "followups");
                  else selectDomain("command", "overview");
                }}
              />
            )}
            {domain === "command" && subOption !== "team" && (
              <>
                <TodayAndActivityView
                  subView={subOption === "activity" ? "activity" : "overview"}
                  tasks={todayTasks}
                  runs={activityRuns}
                  schedule={workflowSchedule}
                  busy={busy}
                  onTriggerWorkflow={(workflow) =>
                    runAction(async () => {
                      const res = await api.triggerWorkflowRun({ entity_id: activeClient, workflow, limit: 10 });
                      notify("ok", res.summary);
                      await loadAll();
                    })
                  }
                  onNavigate={selectDomain}
                />
                {subOption !== "activity" && (
                  <>
                    <InboundMetricsBadge
                      clientId={activeClient}
                      compact
                      onOpenInbound={() => selectDomain("inbox", "inbound")}
                    />
                    <JourneyBoard
                      totalIngested={analytics?.funnel.total_opportunities ?? 0}
                      filteredOut={analytics?.funnel.filtered_out ?? 0}
                      qualifiedCount={analytics?.funnel.qualified_or_drafted ?? 0}
                      pendingCount={activePending}
                      executedCount={executedCount}
                      dealsCount={deals.length}
                      partnersCount={partners.length}
                      busy={busy}
                      onRunDemoScan={() => handleRunScan(true)}
                      onRunLiveScan={() => handleRunScan(false)}
                      onOpenCapture={() => selectDomain("qa_websites", "capture")}
                      onNavigate={selectDomain}
                    />
                    <FunnelDonutCard
                      executedCount={executedCount}
                      activeCount={activePending}
                      geminiCalls={geminiCalls}
                      claudeCalls={claudeCalls}
                      totalUsd={totalUsd}
                      onGenerateDigest={() =>
                        runAction(async () => {
                          await api.generateDigest(undefined, activeClient);
                          notify("ok", "Weekly Substack digest compiled.");
                          selectDomain("qa_websites", "dispatch");
                          await loadAll();
                        })
                      }
                    />
                  </>
                )}
              </>
            )}

            {/* 1A. INBOX (HUMAN APPROVAL DESK + INBOUND DESK) */}
            {domain === "inbox" && (subOption === "inbound" || subOption === "calls" || subOption === "inbound_settings") && (
              <InboundWorkspace
                clientId={activeClient}
                initialTab={subOption === "calls" ? "calls" : subOption === "inbound_settings" ? "settings" : "desk"}
              />
            )}
            {domain === "inbox" && subOption !== "inbound" && subOption !== "calls" && subOption !== "inbound_settings" && (
              <>
                <ApprovalInboxSplit
                  items={filteredApprovals}
                  allItemsForHistory={allApprovals}
                  counts={counts}
                  statusFilter={statusFilter}
                  platformFilter={platformFilter}
                  draftEdits={draftEdits}
                  busy={busy}
                  onStatusFilter={setStatusFilter}
                  onPlatformFilter={setPlatformFilter}
                  onDraftChange={(id, text) => setDraftEdits({ ...draftEdits, [id]: text })}
                  onSaveDraft={(id, txt) =>
                    runAction(async () => {
                      await api.updateDraft(id, txt);
                      notify("ok", "Draft edit saved.");
                      await loadAll();
                    })
                  }
                  onApprove={handleApprove}
                  secondCheckBlock={secondCheckBlock}
                  onReject={(id) =>
                    runAction(async () => {
                      await api.rejectItem(id, "Rejected by operator");
                      notify("ok", "Item moved to rejected.");
                      await loadAll();
                    })
                  }
                  onReopen={(id) =>
                    runAction(async () => {
                      await api.reopenItem(id);
                      notify("ok", "Action undone. Item restored to Pending Review.");
                      await loadAll();
                    })
                  }
                  onConvertToCrm={(oppId) =>
                    runAction(async () => {
                      await api.convertOpportunityToDeal(oppId);
                      notify("ok", "Lead promoted to Central CRM.");
                      await loadAll();
                    })
                  }
                />
                <HitlGovernanceBar
                  busy={busy}
                  onRunDemoScan={() => handleRunScan(true)}
                  onRunLiveScan={() => handleRunScan(false)}
                  onOpenCapture={() => selectDomain("qa_websites", "capture")}
                />
              </>
            )}

            {/* 1B. SETTINGS -> CONNECTIONS / CLIENTS & ACCOUNTS / REPLY RULES & ROLES */}
            {domain === "clients" && subOption === "connections" && (
              <ConnectionsWorkbench
                items={connections}
                banner={connectionsBanner}
                busy={busy}
                onToggle={(service, mode, apiKey) =>
                  runAction(async () => {
                    const res = await api.toggleConnection({
                      entity_id: activeClient,
                      service,
                      mode,
                      api_key: apiKey,
                    });
                    notify("ok", String(res.health_detail || `${service}: ${mode}`));
                    await loadAll();
                  })
                }
                onCheckHealth={(service) =>
                  runAction(async () => {
                    const res = await api.checkConnection(activeClient, service);
                    notify("ok", String(res.detail || `${service}: checked`));
                    await loadAll();
                  })
                }
              />
            )}

            {domain === "clients" && subOption === "time_audit" && (
              <TimeAuditPanel entityId={activeClient} onNotify={notify} />
            )}

            {domain === "clients" && subOption === "automation" && (
              <AutomationAccuracyPanel entityId={activeClient} onNotify={notify} />
            )}

            {domain === "clients" &&
              subOption !== "connections" &&
              subOption !== "time_audit" &&
              subOption !== "automation" && (
              <ClientsAndHandlesWorkbench
                mode={subOption === "settings" ? "settings" : "projects"}
                entities={entities}
                activeClientId={activeClient}
                activeHandles={activeHandles}
                clientSettings={clientSettings}
                busy={busy}
                onSelectClient={(id) => {
                  switchActiveClient(id);
                  notify("ok", `Switched active workspace to ${entities.find((e) => e.id === id)?.name ?? id}.`);
                }}
                onCreateClient={(payload) =>
                  runAction(async () => {
                    const res = await api.createClientEntity(payload);
                    switchActiveClient(res.profile.id);
                    notify("ok", `Created & switched to ${res.profile.name}!`);
                    await loadAll();
                  })
                }
                onDeleteClient={(id) =>
                  runAction(async () => {
                    await api.deleteClientEntity(id);
                    if (activeClient === id) {
                      switchActiveClient("humble_solutions");
                    }
                    notify("ok", `Removed client workspace: ${id}`);
                    await loadAll();
                  })
                }
                onAddHandle={(payload) =>
                  runAction(async () => {
                    await api.addClientHandle(activeClient, payload);
                    notify("ok", `Connected ${payload.platform} handle (${payload.handle_or_url}).`);
                    await loadAll();
                  })
                }
                onRemoveHandle={(handleId) =>
                  runAction(async () => {
                    await api.removeClientHandle(activeClient, handleId);
                    notify("ok", "Removed handle.");
                    await loadAll();
                  })
                }
                onSaveSettings={(payload) =>
                  runAction(async () => {
                    await api.patchClientSettings(activeClient, payload);
                    notify("ok", `Saved isolated tool settings for ${activeEntityProfile?.name ?? activeClient}.`);
                    await loadAll();
                  })
                }
                onOpenKnowledgeBase={(entityId) => {
                  setSelectedEntity(entityId);
                  selectDomain("foundation", "knowledge");
                }}
              />
            )}

            {domain === "clients" && subOption === "settings" && (
              <AutonomyLearningPanel
                rules={autonomyRules}
                suggestions={learningSuggestions}
                busy={busy}
                onToggleRule={(wf, en) =>
                  runAction(async () => {
                    await api.toggleAutonomyRule(activeClient, wf, en);
                    notify("ok", `${wf}: Auto-approve ${en ? "enabled" : "paused"}.`);
                    await loadAll();
                  })
                }
                onRunLearning={() =>
                  runAction(async () => {
                    const res = await api.runWeeklyLearning(activeClient);
                    notify("ok", `Compiled ${res.created_count} learning update(s) for review.`);
                    await loadAll();
                  })
                }
                onDecideSuggestion={(id, approve) =>
                  runAction(async () => {
                    await api.decideLearningSuggestion(activeClient, id, approve);
                    notify("ok", approve ? "Added example to golden set." : "Dismissed suggestion.");
                    await loadAll();
                  })
                }
              />
            )}
            {domain === "clients" && subOption === "settings" && (
              <InboundSettingsPanel clientId={activeClient} compact />
            )}

            {/* 2. PILLAR 3: 3. Q/A WEBSITES (FULL 6-SUBOPTION OPERATIONAL WORKBENCH) */}
            {domain === "qa_websites" && (
              <CommunitiesWorkspace
                clientId={selectedEntity}
                initialTab={COMMUNITIES_TAB_FOR_SUB[subOption] ?? "replies"}
              />
            )}

            {/* 3. PILLAR 2: 2. CONTENT (FULL 5-SUBOPTION CAMERA & NON CAMERA WORKBENCH) */}
            {domain === "content" && (
              <ContentWorkspace
                clientId={activeClient}
                initialTab={CONTENT_TAB_FOR_SUB[subOption] ?? "topics"}
              />
            )}

            {/* 4. PILLAR 1: 1. PLATFORM LISTING */}
            {domain === "platform_listing" && (
              <JobsWorkspace
                clientId={activeClient}
                initialTab={
                  (["jobs", "proposals", "metrics", "profiles"].includes(subOption)
                    ? subOption
                    : subOption === "rates"
                    ? "profiles"
                    : "jobs") as JobsTabId
                }
              />
            )}

            {/* 5 & 6. PILLARS 4 & 5: OUTBOUND (ASSIGNXPERTS) & GEM PORTAL */}
            {domain === "outbound" && (
              <OutboundWorkspace
                clientId={activeClient}
                initialTab={
                  subOption === "email"
                    ? "campaigns"
                    : subOption === "replies"
                    ? "replies"
                    : subOption === "calls"
                    ? "calls"
                    : "icp"
                }
              />
            )}
            {domain === "gem_portal" && (
              <TendersWorkspace
                clientId={activeClient}
                initialTab={({ tenders: "found", checklist: "eligibility", packs: "packs", results: "results" } as Record<string, TendersTabId>)[subOption] ?? "found"}
              />
            )}

            {/* 7. OFFLINE GTM */}
            {domain === "offline" && (
              <OfflineWorkspace
                clientId={activeClient}
                initialTab={({ qr: "qr", local: "shops", visits: "visits", referrals: "referrals", agencies: "agencies" } as Record<string, OfflineTabId>)[subOption] ?? "shops"}
              />
            )}

            {/* 8. DEALS & WEBSITE + PORTFOLIO */}
            {domain === "deals" && subOption === "followups" && <MoneyWorkspace clientId={activeClient} initialTab="followups" />}
            {domain === "deals" && subOption !== "followups" && (
              <CrmDesk
                deals={deals}
                partners={partners}
                busy={busy}
                onCreateDeal={(payload) =>
                  runAction(async () => {
                    await api.createDeal(payload);
                    notify("ok", "Created CRM deal.");
                    await loadAll();
                  })
                }
                onUpdateDeal={(id, payload) =>
                  runAction(async () => {
                    await api.updateDealStage(id, payload);
                    notify("ok", "Updated CRM deal.");
                    await loadAll();
                  })
                }
                onCreatePartner={(payload) =>
                  runAction(async () => {
                    const res = await api.createPartner(payload);
                    notify("ok", `Partner created (${res.partner_code})`);
                    await loadAll();
                  })
                }
                onCreateCommission={(partnerId, payload) =>
                  runAction(async () => {
                    await api.createCommission(partnerId, payload);
                    notify("ok", "Recorded 20% partner commission.");
                    await loadAll();
                  })
                }
                onDraftCaseStudy={(dealId) =>
                  runAction(async () => {
                    const res = await api.createCaseStudyFromDeal(dealId, activeClient);
                    notify("ok", `Case Study draft queued in Inbox: ${res.title}`);
                    await loadAll();
                  })
                }
              />
            )}

            {domain === "foundation" && subOption === "crm" && (
              <CrmDesk
                deals={deals}
                partners={partners}
                busy={busy}
                onCreateDeal={(payload) =>
                  runAction(async () => {
                    await api.createDeal(payload);
                    notify("ok", "Created CRM deal.");
                    await loadAll();
                  })
                }
                onUpdateDeal={(id, payload) =>
                  runAction(async () => {
                    await api.updateDealStage(id, payload);
                    notify("ok", "Updated CRM deal.");
                    await loadAll();
                  })
                }
                onCreatePartner={(payload) =>
                  runAction(async () => {
                    const res = await api.createPartner(payload);
                    notify("ok", `Partner created (${res.partner_code})`);
                    await loadAll();
                  })
                }
                onCreateCommission={(partnerId, payload) =>
                  runAction(async () => {
                    await api.createCommission(partnerId, payload);
                    notify("ok", "Recorded 20% partner commission.");
                    await loadAll();
                  })
                }
                onDraftCaseStudy={(dealId) =>
                  runAction(async () => {
                    const res = await api.createCaseStudyFromDeal(dealId, activeClient);
                    notify("ok", `Case Study draft queued in Inbox: ${res.title}`);
                    await loadAll();
                  })
                }
              />
            )}

            {domain === "foundation" && subOption === "analytics" &&
              (analytics ? (
                <AnalyticsDesk analytics={analytics} />
              ) : (
                <EmptyState
                  title="AI cost and usage could not load"
                  description="The usage overview did not come back from the API. Check that the API is running, then try again."
                  action={{ label: "Try again", onClick: () => void loadAll() }}
                />
              ))}

            {domain === "foundation" && subOption === "services" && (
              <>
                <MoneyWorkspace clientId={activeClient} initialTab="overview" />
                <OfflineAndPortfolioWorkbench
                  mode="services"
                  partners={partners}
                  entities={entities}
                  onNotify={notify}
                />
              </>
            )}

            {domain === "foundation" && subOption === "knowledge" && (
              <div className="space-y-5">
                <div className="flex flex-wrap gap-2">
                  {entities.map((ent) => (
                    <button
                      key={ent.id}
                      type="button"
                      onClick={() => setSelectedEntity(ent.id)}
                      className={`h-9 rounded-full px-4 text-xs font-semibold transition ${
                        selectedEntity === ent.id
                          ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                          : "glass-card text-[var(--gtm-ink)] hover:brightness-105"
                      }`}
                    >
                      {ent.name}
                    </button>
                  ))}
                </div>
                <BusinessProfileWizard key={selectedEntity} clientId={selectedEntity} />
                <details className="glass-shell rounded-[26px] p-5">
                  <summary className="cursor-pointer text-sm font-semibold">
                    Advanced: edit the raw profile file (<code>config/entities/{selectedEntity}.yaml</code>)
                  </summary>
                  <div className="mt-3 space-y-3">
                    <div className="flex justify-end">
                      <button
                        disabled={busy}
                        onClick={() =>
                          runAction(async () => {
                            await api.saveEntityYaml(selectedEntity, entityYaml);
                            notify("ok", `Saved ${selectedEntity}.yaml`);
                            await loadAll();
                          })
                        }
                        className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold"
                      >
                        Validate & Save YAML
                      </button>
                    </div>
                    <textarea
                      rows={20}
                      value={entityYaml}
                      onChange={(e) => setEntityYaml(e.target.value)}
                      className="w-full rounded-2xl glass-card p-3.5 text-xs font-mono text-slate-900 dark:text-slate-100 focus:outline-none"
                    />
                  </div>
                </details>
              </div>
            )}
          </div>
        </div>
      </div>

      {showStudioModal && (
        <MultiChannelStudioModal
          initialItem={approvals[0] ?? null}
          activeClientId={activeClient}
          activeClientLabel={activeEntityProfile?.name}
          busy={busy}
          onClose={() => setShowStudioModal(false)}
          onSaveToQueue={(payload) =>
            runAction(async () => {
              await api.createApprovalDraft(payload);
              notify("ok", `Queued draft for ${payload.channel_label} in Approval Desk.`);
              await loadAll();
            })
          }
        />
      )}

      {showSetupWizard && (
        <ClientSetupWizardModal
          busy={busy}
          onClose={() => setShowSetupWizard(false)}
          onFinish={(payload) =>
            runAction(async () => {
              const res = await api.createClientEntity(payload);
              switchActiveClient(res.profile.id);
              notify("ok", `Created & switched to ${res.profile.name}!`);
              await loadAll();
            })
          }
          onOpenConnections={() => selectDomain("clients", "connections")}
        />
      )}

      <AssistantDrawer
        currentDomain={domain}
        currentSubOption={subOption}
        activeClientName={activeEntityProfile?.name}
        activeClientId={activeClient}
        onExecuteCommand={(payload) =>
          api.runAgentCommand({
            ...payload,
            entity_id: activeClient,
            current_domain: domain,
            current_sub_option: subOption,
          })
        }
        onRunAutopilot={() => api.runAgentAutopilot(activeClient)}
        onNavigate={(nextDomain, nextSub) => selectDomain(nextDomain as DomainId, nextSub)}
        onReloadAll={loadAll}
      />
    </div>
  );
}
