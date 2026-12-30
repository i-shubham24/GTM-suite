"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Handshake,
  Lock,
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
import ApprovalInboxSplit from "./ApprovalInboxSplit";
import {
  AutonomyLearningPanel,
  MoneyCashflowPanel,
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
import MultiChannelStudioModal from "./MultiChannelStudioModal";
import OfflineAndPortfolioWorkbench from "./OfflineAndPortfolioWorkbench";
import Pillar1ListingsWorkbench from "./Pillar1ListingsWorkbench";
import Pillar2ResearchAndSpy from "./Pillar2ResearchAndSpy";
import Pillar2StudiosAndCalendar, { type Pillar2HandoffSeed } from "./Pillar2StudiosAndCalendar";
import Pillar3CaptureAndTriage from "./Pillar3CaptureAndTriage";
import Pillar3RadarAndStreams from "./Pillar3RadarAndStreams";
import Pillar3ScriptingAndDispatch from "./Pillar3ScriptingAndDispatch";
import Pillar4And5OutboundWorkbench from "./Pillar4And5OutboundWorkbench";
import TodayAndActivityView from "./TodayAndActivityView";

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
  const [moneyOverview, setMoneyOverview] = useState<MoneyOverviewData | null>(null);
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
        <div className="max-w-[1360px] mx-auto flex flex-col gap-4">
          {/* Top Pill Bar ("Above Options") = Contextual Sub-Options ONLY for Pillars with Sub-Pages */}
          <header className="flex flex-wrap items-center justify-between gap-2.5 px-1 sm:px-2">
            {activeDomainDef.subOptions.length > 1 ? (
              <nav
                aria-label={`${activeDomainDef.label} sub-navigation`}
                className="flex items-center gap-1 overflow-x-auto py-0.5 [&::-webkit-scrollbar]:hidden max-w-full"
              >
                {activeDomainDef.subOptions.map((sub) => {
                  const active = subOption === sub.id;
                  return (
                    <button
                      key={sub.id}
                      onClick={() => setSubOption(sub.id)}
                      className={`h-9 px-3.5 rounded-full text-xs font-semibold whitespace-nowrap transition-all ${
                        active
                          ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                          : "text-slate-700 dark:text-slate-300 hover:bg-white/80 hover:text-slate-950 dark:hover:bg-slate-800 dark:hover:text-white"
                      }`}
                    >
                      {sub.label}
                    </button>
                  );
                })}
              </nav>
            ) : (
              <div className="h-9 inline-flex items-center gap-2 rounded-full icon-orb px-3.5 text-xs font-semibold text-slate-700 dark:text-slate-200">
                <BrandLogo brand="gtm_suite" size={18} bare />
                <span>{activeDomainDef.label} · {activeEntityProfile?.name ?? activeClient}</span>
              </div>
            )}

            <div className="flex items-center gap-2 shrink-0">
              <div className="flex items-center gap-1.5">
                <GlassSelect
                  value={activeClient}
                  onChange={switchActiveClient}
                  options={clientSwitcherOptions}
                  rounded="full"
                  menuAlign="right"
                  className="min-w-[190px] sm:min-w-[220px]"
                  ariaLabel="Active Client Project Switcher"
                />
                <button
                  type="button"
                  onClick={() => setShowSetupWizard(true)}
                  title="Launch Guided 5-Step Client Setup Wizard"
                  className="h-9 px-3 rounded-full icon-orb text-xs font-semibold text-indigo-700 dark:text-indigo-300 whitespace-nowrap inline-flex items-center gap-1"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span className="hidden md:inline">New Client</span>
                </button>
              </div>
              {domain === "command" && (
                <Link
                  href="/partner"
                  className="h-9 px-3.5 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300 whitespace-nowrap"
                >
                  <Handshake className="h-3.5 w-3.5" />
                  /partner
                </Link>
              )}
            </div>
          </header>

          {/* Row 2: Active Pillar Heading & Action Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-3 px-1 sm:px-2">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-300">
                {activeDomainDef.label} · {activeDomainDef.subtitle}
              </p>
              <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">
                {activeDomainDef.subOptions.find((s) => s.id === subOption)?.label ?? activeDomainDef.label}
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1.5 icon-orb rounded-full h-9 px-3.5">
                <Search className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search queue..."
                  className="bg-transparent text-xs w-28 sm:w-36 focus:outline-none text-slate-900 dark:text-slate-100 placeholder:text-slate-400"
                />
              </div>
              <button
                onClick={() => selectDomain("command", "activity")}
                className="h-9 px-3.5 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1.5 text-indigo-700 dark:text-indigo-300 whitespace-nowrap"
              >
                <Activity className="h-3.5 w-3.5" />
                Activity Log
              </button>
              <button
                onClick={() => setShowStudioModal(true)}
                className="h-9 px-4 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1.5 text-indigo-700 dark:text-indigo-300 whitespace-nowrap"
              >
                <Plus className="h-3.5 w-3.5" />
                Write New Post
              </button>
              <button
                disabled={busy}
                onClick={() => handleRunScan(true)}
                className="h-9 px-4 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
              >
                <Play className="h-3.5 w-3.5 text-emerald-600" />
                Load Sample Data
              </button>
              <button
                disabled={busy}
                onClick={() => handleRunScan(false)}
                className="h-9 px-4 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
                Find Buyers Live
              </button>
            </div>
          </div>

          {((analytics && analytics.provider_status.mode.mock_fallback_active) || connectionsBanner?.in_practice) && (
            <div className="px-1 sm:px-2">
              <div className="rounded-2xl px-4 py-2.5 text-xs glass-card border border-amber-500/35 flex flex-wrap items-center justify-between gap-2 text-amber-800 dark:text-amber-200">
                <span>
                  <strong>Practice Mode Active:</strong>{" "}
                  {connectionsBanner
                    ? `${connectionsBanner.practice_services.length} service(s) running on recorded fixtures/stand-ins.`
                    : "AI providers running on deterministic practice rules."}{" "}
                  Sample items and practice sends are labeled on every card.
                </span>
                <button
                  type="button"
                  onClick={() => selectDomain("clients", "connections")}
                  className="h-7 px-3 rounded-full bg-amber-500/20 hover:bg-amber-500/30 text-amber-900 dark:text-amber-100 font-semibold whitespace-nowrap"
                >
                  Open Connections
                </button>
              </div>
            </div>
          )}

          {banner && (
            <div className="px-1 sm:px-2">
              <div
                className={`rounded-2xl px-4 py-2.5 text-xs font-medium glass-card ${
                  banner.kind === "ok"
                    ? "border-emerald-500/40 text-emerald-800 dark:text-emerald-200"
                    : "border-rose-500/40 text-rose-700 dark:text-rose-200"
                }`}
              >
                {banner.text}
              </div>
            </div>
          )}

          {/* Active Sub-View Canvas with Smooth iOS Entrance */}
          <div key={`${domain}:${subOption}`} className="space-y-5 ios-panel-enter">
            {/* 1. TODAY (ACTION LIST + WORKFLOW LAUNCHER + ACTIVITY LOG) */}
            {domain === "command" && (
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

            {/* 1A. INBOX (HUMAN APPROVAL DESK) */}
            {domain === "inbox" && (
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

            {/* 2. PILLAR 3: 3. Q/A WEBSITES (FULL 6-SUBOPTION OPERATIONAL WORKBENCH) */}
            {domain === "qa_websites" && (subOption === "radar" || subOption === "streams") && (
              <Pillar3RadarAndStreams
                mode={subOption}
                radar={radar}
                strategyPlan={strategyPlan}
                sources={sources}
                busy={busy}
                onRefresh={loadAll}
                onNotify={notify}
                onRunScan={handleRunScan}
                onNavigateSub={(sub) => setSubOption(sub)}
                onSaveSettings={(payload) =>
                  runAction(async () => {
                    await api.updatePillar3Settings(payload, activeClient);
                    notify("ok", "Updated Pillar 3 listener guardrails.");
                    await loadAll();
                  })
                }
                onCreateWatchlist={(payload) =>
                  runAction(async () => {
                    await api.createWatchlist({ ...payload, entity_id: activeClient });
                    notify("ok", `Added watchlist rule: ${payload.keyword}`);
                    await loadAll();
                  })
                }
                onDeleteWatchlist={(id) =>
                  runAction(async () => {
                    await api.deleteWatchlist(id);
                    await loadAll();
                  })
                }
                onCreateSource={(payload) =>
                  runAction(async () => {
                    await api.createSource({ ...payload, entity_id: activeClient });
                    notify("ok", `Added stream: ${payload.display_name}`);
                    await loadAll();
                  })
                }
                onToggleSource={(id, enabled) =>
                  runAction(async () => {
                    await api.toggleSource(id, enabled);
                    await loadAll();
                  })
                }
                onDeleteSource={(id) =>
                  runAction(async () => {
                    await api.deleteSource(id);
                    notify("ok", "Stream deleted.");
                    await loadAll();
                  })
                }
                onPreviewSource={(id) => api.previewSource(id)}
                onCapturePreviewItem={(item) =>
                  runAction(async () => {
                    const res = await api.captureThread({
                      entity_id: activeClient,
                      platform: item.platform,
                      title: item.title,
                      body: item.body,
                      url: item.url,
                      channel_label: item.channel_label || item.platform,
                    });
                    notify(
                      "ok",
                      res.drafted
                        ? `Triaged ${res.opportunity?.intent_score}/10 and drafted into AI Scripting.`
                        : `Triaged (${res.opportunity?.intent_score ?? 0}/10): ${res.opportunity?.triage_rationale}`
                    );
                    await loadAll();
                  })
                }
              />
            )}

            {domain === "qa_websites" && (subOption === "capture" || subOption === "triage") && (
              <Pillar3CaptureAndTriage
                mode={subOption}
                directories={directories}
                opportunities={opportunities}
                busy={busy}
                onNotify={notify}
                onNavigateSub={(sub) => setSubOption(sub)}
                onAutoFind={async (payload) => {
                  const res = await api.autoFindPillar3({ ...payload, entity_id: activeClient });
                  await loadAll();
                  return res;
                }}
                onCaptureSubmit={(payload) =>
                  runAction(async () => {
                    const res = await api.captureThread({ ...payload, entity_id: activeClient });
                    notify(
                      "ok",
                      res.drafted
                        ? `Qualified (${res.opportunity?.intent_score}/10). Claude reply drafted!`
                        : `Triaged (${res.opportunity?.intent_score ?? 0}/10): ${res.opportunity?.triage_rationale}`
                    );
                    await loadAll();
                  })
                }
                onFetchUrl={(url) => api.fetchCaptureUrl(url)}
                onCreateDirectory={(payload) =>
                  runAction(async () => {
                    await api.createDirectory({ ...payload, entity_id: activeClient });
                    notify("ok", `Saved watchlink: ${payload.name}`);
                    await loadAll();
                  })
                }
                onMarkDirectoryChecked={(id) =>
                  runAction(async () => {
                    await api.markDirectoryChecked(id);
                    await loadAll();
                  })
                }
                onDeleteDirectory={(id) =>
                  runAction(async () => {
                    await api.deleteDirectory(id);
                    await loadAll();
                  })
                }
                onDryRunTriage={(payload) => api.dryRunTriage({ ...payload, entity_id: activeClient })}
                onPromoteOpportunity={(oppId) =>
                  runAction(async () => {
                    await api.promoteOpportunity(oppId);
                    notify("ok", "Promoted to AI Agents Scripting Studio!");
                    await loadAll();
                    setSubOption("scripting");
                  })
                }
              />
            )}

            {domain === "qa_websites" && (subOption === "scripting" || subOption === "dispatch") && (
              <Pillar3ScriptingAndDispatch
                mode={subOption}
                approvals={allApprovals}
                opportunities={opportunities}
                entities={entities}
                digests={digests}
                outcomes={outcomes}
                busy={busy}
                onRegenerateDraft={(approvalId, payload) =>
                  runAction(async () => {
                    await api.regenerateDraft(approvalId, payload);
                    notify("ok", "Rewrote reply using Claude Brand-Voice Studio.");
                    await loadAll();
                  })
                }
                onSaveDraft={(id, txt) =>
                  runAction(async () => {
                    await api.updateDraft(id, txt);
                    notify("ok", "Saved scripted edit.");
                    await loadAll();
                  })
                }
                onGenerateVariations={(oppId) => api.generateVariations(oppId).then((r) => r.variations)}
                onGenerateFollowup={(approvalId, opReply, bookingUrl) =>
                  api.generateFollowup(approvalId, { op_reply_text: opReply, booking_url: bookingUrl })
                }
                onApproveItem={handleApprove}
                onLogOutcome={(payload) =>
                  runAction(async () => {
                    await api.createOutcome(payload);
                    notify("ok", `Logged outcome stage: ${payload.outcome_stage}`);
                    await loadAll();
                  })
                }
                onGenerateDigest={(ids) =>
                  runAction(async () => {
                    await api.generateDigest(ids, activeClient);
                    notify("ok", "Compiled Substack digest issue.");
                    await loadAll();
                  })
                }
                onCheckOpportunityReplies={(oppId) => api.checkOpportunityReplies(oppId)}
                onNotify={notify}
              />
            )}

            {/* 3. PILLAR 2: 2. CONTENT (FULL 5-SUBOPTION CAMERA & NON CAMERA WORKBENCH) */}
            {domain === "content" && (subOption === "miner" || subOption === "competitors") && (
              <Pillar2ResearchAndSpy
                mode={subOption}
                trends={p2Trends}
                questions={p2Questions}
                competitors={p2Competitors}
                outliers={p2Outliers}
                busy={busy}
                onImportQuestions={() =>
                  runAction(async () => {
                    const res = await api.importPillar2Questions(activeClient);
                    notify("ok", `Synced ${res.imported} buyer question(s) from Pillar 3 Q/A.`);
                    await loadAll();
                  })
                }
                onRunResearch={(targetChannel, seedSignals) =>
                  runAction(async () => {
                    const res = await api.runPillar2Research(targetChannel, seedSignals, activeClient);
                    notify("ok", `AI Researcher ranked ${res.discovered} topic(s) into Content Topics.`);
                    await loadAll();
                  })
                }
                onDeleteTrend={(trendId) =>
                  runAction(async () => {
                    await api.deletePillar2Trend(trendId);
                    notify("ok", "Topic removed from Content Topics.");
                    await loadAll();
                  })
                }
                onCreateCompetitor={(payload) =>
                  runAction(async () => {
                    await api.createCompetitor({ ...payload, entity_id: activeClient });
                    notify("ok", `Added competitor ${payload.profile_handle}.`);
                    await loadAll();
                  })
                }
                onDeleteCompetitor={(compId) =>
                  runAction(async () => {
                    await api.deleteCompetitor(compId);
                    await loadAll();
                  })
                }
                onCrawlCompetitor={(compId) => api.crawlCompetitor(compId)}
                onPullCompetitorRss={(compId) =>
                  runAction(async () => {
                    const res = await api.pullCompetitorRss(compId);
                    notify("ok", `Pulled ${res.videos_pulled} YouTube videos -> ${res.outliers_saved} outlier(s) saved.`);
                    await loadAll();
                  })
                }
                onDecodeCompetitors={(handles) =>
                  runAction(async () => {
                    const out = await api.decodeCompetitors(handles, activeClient);
                    notify("ok", `Decoded ${out.length} >= 2.5x viral outlier(s).`);
                    await loadAll();
                  })
                }
                onHandoffToStudio={(targetSub, seed) => {
                  setP2HandoffSeed(seed);
                  setSubOption(targetSub);
                }}
              />
            )}

            {domain === "content" &&
              (subOption === "camera" || subOption === "non_camera" || subOption === "calendar") && (
                <Pillar2StudiosAndCalendar
                  mode={subOption}
                  styleSamples={p2StyleSamples}
                  renderJobs={p2RenderJobs}
                  scheduleItems={p2Schedule}
                  handoffSeed={p2HandoffSeed}
                  busy={busy}
                  onNotify={notify}
                  onCreateStyleSample={(payload) =>
                    runAction(async () => {
                      await api.createStyleSample({ ...payload, entity_id: activeClient });
                      notify("ok", `Saved Brand Style sample: ${payload.title}`);
                      await loadAll();
                    })
                  }
                  onDeleteStyleSample={(id) =>
                    runAction(async () => {
                      await api.deleteStyleSample(id);
                      await loadAll();
                    })
                  }
                  onGenerateScript={async (topic, options) => {
                    const res = await api.generatePillar2Script(topic, { ...options, entity_id: activeClient });
                    await loadAll();
                    return res;
                  }}
                  onBuildVideoPlan={async (payload) => {
                    const res = await api.createVideoPlan({
                      ...payload,
                      draft: { ...payload.draft, entity_id: activeClient },
                    });
                    await loadAll();
                    return res;
                  }}
                  onRenderRealAssets={async (payload) => {
                    const res = await api.renderRealVideoAssets({
                      ...payload,
                      draft: { ...payload.draft, entity_id: activeClient },
                    });
                    await loadAll();
                    return res;
                  }}
                  onCreateScheduleItem={(payload) =>
                    runAction(async () => {
                      await api.createScheduleItem({ ...payload, entity_id: activeClient });
                      notify("ok", `Scheduled "${payload.title}" in Content Calendar.`);
                      await loadAll();
                    })
                  }
                  onUpdateScheduleMetrics={(id, payload) =>
                    runAction(async () => {
                      await api.updateScheduleMetrics(id, payload);
                      notify("ok", "Updated Content Calendar analytics & status.");
                      await loadAll();
                    })
                  }
                  onDispatchScheduleItem={(id) =>
                    runAction(async () => {
                      const res = await api.dispatchScheduleItem(id);
                      notify("ok", res.detail);
                      await loadAll();
                    })
                  }
                  onDeleteScheduleItem={(id) =>
                    runAction(async () => {
                      await api.deleteScheduleItem(id);
                      await loadAll();
                    })
                  }
                  onNavigateSub={(sub) => setSubOption(sub)}
                />
              )}

            {/* 4. PILLAR 1: 1. PLATFORM LISTING */}
            {domain === "platform_listing" && (
              <Pillar1ListingsWorkbench
                mode={subOption === "rates" ? "rates" : "scorer"}
                proposals={p1Proposals}
                busy={busy}
                onNotify={notify}
                onScoreAndDraft={async (listing) => {
                  const res = await api.scoreAndDraftListing(listing, activeClient);
                  await loadAll();
                  return res;
                }}
                onAutoWatchFeeds={(payload) =>
                  runAction(async () => {
                    const res = await api.autoWatchPlatformFeeds({ ...payload, entity_id: activeClient });
                    notify("ok", `Fetched ${res.fetched_count} live jobs -> queued ${res.queued_count} qualified bids.`);
                    await loadAll();
                  })
                }
                onUpdateOutcome={(approvalId, outcome) =>
                  runAction(async () => {
                    const res = await api.updateProposalOutcome(approvalId, { outcome });
                    notify(
                      "ok",
                      res.crm_deal_id
                        ? `Proposal marked WON and promoted to CRM Deal #${res.crm_deal_id}!`
                        : `Proposal outcome saved: ${outcome}.`
                    );
                    await loadAll();
                  })
                }
              />
            )}

            {/* 5 & 6. PILLARS 4 & 5: OUTBOUND (ASSIGNXPERTS) & GEM PORTAL */}
            {(domain === "outbound" || domain === "gem_portal") && (
              <Pillar4And5OutboundWorkbench
                domain={domain}
                subOption={subOption}
                leads={p4Leads}
                gemTenders={p5GemTenders}
                busy={busy}
                onNotify={notify}
                onNavigateSub={(sub) => setSubOption(sub)}
                onEnrichProspects={async (prospects, fetchLiveSites) => {
                  const res = await api.enrichProspects(prospects, fetchLiveSites, activeClient);
                  await loadAll();
                  return res;
                }}
                onEnrichCsv={async (payload) => {
                  const res = await api.enrichProspectsCsv({ ...payload, entity_id: activeClient });
                  await loadAll();
                  return res;
                }}
                onGeneratePack={async (prospect) => {
                  const res = await api.generateOutboundPack(prospect);
                  await loadAll();
                  return res;
                }}
                onPatchLead={(leadId, payload) =>
                  runAction(async () => {
                    await api.patchOutboundLead(leadId, payload);
                    await loadAll();
                  })
                }
                onEvaluateGem={(tenders) =>
                  runAction(async () => {
                    const alerts = await api.evaluateGemTenders(tenders, activeClient);
                    notify("ok", `Evaluated ${alerts.length} qualifying GeM tender(s) and queued checklist.`);
                    await loadAll();
                  })
                }
                onDiscoverDomain={(payload) =>
                  runAction(async () => {
                    const res = await api.discoverDomainProspect({ ...payload, entity_id: activeClient });
                    notify(
                      "ok",
                      `Crawled ${res.url} (${res.engine}): found ${res.discovered_emails.length} email(s), stack: ${res.detected_stack.join(", ") || "Custom"}.`
                    );
                    await loadAll();
                  })
                }
                onSendEmail={(payload) => api.sendOutboundEmail(payload)}
                onDiscoverGem={(query) =>
                  runAction(async () => {
                    const res = await api.discoverGemTenders(query, activeClient);
                    notify("ok", `Pulled ${res.pulled} tender signal(s) -> ${res.qualified} qualified into review.`);
                    await loadAll();
                  })
                }
              />
            )}

            {/* 7. OFFLINE GTM */}
            {domain === "offline" && (
              <OfflineAndPortfolioWorkbench
                mode={subOption === "local" ? "local" : "agencies"}
                partners={partners}
                entities={entities}
                onNotify={notify}
              />
            )}

            {/* 8. DEALS & WEBSITE + PORTFOLIO */}
            {domain === "deals" && (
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

            {domain === "foundation" && subOption === "analytics" && analytics && <AnalyticsDesk analytics={analytics} />}

            {domain === "foundation" && subOption === "services" && (
              <>
                {moneyOverview && <MoneyCashflowPanel data={moneyOverview} />}
                <OfflineAndPortfolioWorkbench
                  mode="services"
                  partners={partners}
                  entities={entities}
                  onNotify={notify}
                />
              </>
            )}

            {domain === "foundation" && subOption === "knowledge" && (
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-5 space-y-3">
                  {entities.map((ent) => (
                    <div
                      key={ent.id}
                      onClick={() => setSelectedEntity(ent.id)}
                      className={`cursor-pointer glass-shell rounded-[24px] p-4 space-y-1.5 transition ${
                        selectedEntity === ent.id ? "ring-2 ring-[#0d0e12] dark:ring-white" : ""
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <h3 className="font-semibold text-sm">{ent.name}</h3>
                        <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200 font-semibold">
                          {ent.active_pillars.length} pillars
                        </span>
                      </div>
                      <p className="text-xs text-slate-500 dark:text-slate-400">{ent.tagline}</p>
                    </div>
                  ))}
                </div>
                <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold text-sm">
                      Knowledge Base YAML (<code>config/entities/{selectedEntity}.yaml</code>)
                    </h3>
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
