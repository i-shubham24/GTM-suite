"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Mail, Radar, Search } from "lucide-react";
import {
  Button,
  PillTabs,
  StatusPill,
  ToastViewport,
  WorkflowBoard,
  useToasts,
  type AvatarData,
  type ConnectorLink,
  type Tile,
  type WorkflowStep,
} from "@/components/ui";
import FoundJobsTab from "./FoundJobsTab";
import jobsApi, { type JobsOverview } from "./jobsApi";
import MetricsTab from "./MetricsTab";
import ProfilesHealthTab from "./ProfilesHealthTab";
import ProposalsTab from "./ProposalsTab";
import { errorText, Notice } from "./shared";

export type JobsTabId = "jobs" | "proposals" | "metrics" | "profiles";

export interface JobsWorkspaceProps {
  /** Active client (entity) id, e.g. "humble_solutions". */
  clientId: string;
  /** Optional tab to open first: jobs | proposals | metrics | profiles. */
  initialTab?: JobsTabId;
}

const HELPERS: Record<string, AvatarData> = {
  finder: { name: "Job Scanner", initials: "JS" },
  checker: { name: "Lead Checker", initials: "LC" },
  writer: { name: "Bid Writer", initials: "BW" },
  team: { name: "You (submit by hand)", initials: "You" },
  tracker: { name: "Win Tracker", initials: "WT" },
};

const TILES: Tile[] = [
  { id: "jobs", label: "Found jobs" },
  { id: "proposals", label: "Proposals" },
  { id: "metrics", label: "Win rates" },
  { id: "profiles", label: "Profiles & health" },
];

export default function JobsWorkspace({ clientId, initialTab }: JobsWorkspaceProps) {
  const [tab, setTab] = useState<JobsTabId>(initialTab ?? "jobs");
  const [overview, setOverview] = useState<JobsOverview | null>(null);
  const [error, setError] = useState("");
  const [scanning, setScanning] = useState(false);
  const [practiceBusy, setPracticeBusy] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await jobsApi.overview(clientId));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview, refreshKey]);

  useEffect(() => {
    if (initialTab) setTab(initialTab);
  }, [initialTab]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);

  const runScan = async () => {
    setScanning(true);
    try {
      const res = await jobsApi.scan(clientId);
      push({
        title: res.status === "completed" ? "Job scan finished" : "Job scan did not run",
        message: res.status === "completed" ? res.summary : res.warnings[0] ?? res.summary,
        tone: res.status === "completed" ? "done" : "waiting",
      });
      refresh();
      if (res.status === "completed" && Number(res.counts.drafted ?? 0) > 0) setTab("proposals");
    } catch (e) {
      push({ title: "Job scan failed", message: errorText(e), tone: "waiting" });
    } finally {
      setScanning(false);
    }
  };

  const runPracticeAlerts = async () => {
    setPracticeBusy(true);
    try {
      const res = await jobsApi.practiceAlerts(clientId);
      push({
        title: "Practice alert emails checked",
        message: res.summary,
        tone: res.status === "completed" ? "done" : "waiting",
      });
      refresh();
    } catch (e) {
      push({ title: "Practice alerts failed", message: errorText(e), tone: "waiting" });
    } finally {
      setPracticeBusy(false);
    }
  };

  const b = overview?.board;
  const steps: WorkflowStep[] = useMemo(() => {
    const n = (v: number | undefined) => v ?? 0;
    return [
      {
        id: "find",
        label: "Find",
        tasks: [
          { id: "found", title: `${n(b?.find.count)} jobs found today`, owner: HELPERS.finder, status: n(b?.find.count) ? "done" : "todo" },
        ],
      },
      {
        id: "check",
        label: "Check",
        tasks: [
          {
            id: "qualified",
            title: `${n(b?.check.count)} good fits waiting for a draft`,
            owner: HELPERS.checker,
            status: n(b?.check.count) ? "waiting" : "done",
            emphasis: n(b?.check.count) > 0,
          },
          { id: "traps", title: `${n(b?.check.traps as number | undefined)} traps filtered`, owner: HELPERS.checker, status: "done" },
        ],
      },
      {
        id: "write",
        label: "Write",
        tasks: [
          { id: "drafts", title: `${n(b?.write.count)} proposals drafted`, owner: HELPERS.writer, status: n(b?.write.count) ? "done" : "todo" },
        ],
      },
      {
        id: "approve",
        label: "Approve",
        tasks: [
          {
            id: "review",
            title: `${n(b?.approve.count)} proposals to review`,
            owner: HELPERS.team,
            status: n(b?.approve.count) ? "waiting" : "done",
            emphasis: n(b?.approve.count) > 0,
          },
        ],
      },
      {
        id: "send",
        label: "Submit",
        tasks: [
          { id: "submitted", title: `${n(b?.send.count)} submitted by hand`, owner: HELPERS.team, status: n(b?.send.count) ? "done" : "todo" },
        ],
      },
      {
        id: "track",
        label: "Track",
        tasks: [
          {
            id: "waiting",
            title: `${n(b?.track.count)} waiting for client`,
            owner: HELPERS.tracker,
            status: n(b?.track.count) ? "scheduled" : "done",
          },
          {
            id: "hired",
            title: `${n(b?.track.hired as number | undefined)} hired`,
            owner: HELPERS.tracker,
            status: n(b?.track.hired as number | undefined) ? "done" : "todo",
          },
        ],
      },
      {
        id: "learn",
        label: "Learn",
        tasks: [
          { id: "edits", title: `${n(b?.learn.count)} edited by a person`, owner: HELPERS.writer, status: "done" },
        ],
      },
    ];
  }, [b]);

  const connectors: ConnectorLink[] = useMemo(() => {
    const tone = (blocked: boolean) => (blocked ? "blocked" : "done") as ConnectorLink["tone"];
    return [
      { from: "find:found", to: "check:qualified", tone: "done" },
      { from: "check:qualified", to: "write:drafts", tone: tone((b?.check.count ?? 0) > 0) },
      { from: "write:drafts", to: "approve:review", tone: "done" },
      { from: "approve:review", to: "send:submitted", tone: tone((b?.approve.count ?? 0) > 0) },
      { from: "send:submitted", to: "track:waiting", tone: "done" },
      { from: "track:hired", to: "learn:edits", tone: "done" },
    ];
  }, [b]);

  const openTask = (taskId: string) => {
    const map: Record<string, JobsTabId> = {
      found: "jobs",
      qualified: "jobs",
      traps: "jobs",
      drafts: "proposals",
      review: "proposals",
      submitted: "metrics",
      waiting: "metrics",
      hired: "metrics",
      edits: "proposals",
    };
    const target = map[taskId.split(":").pop() ?? taskId];
    if (target) setTab(target);
  };

  const stopped = Boolean(overview?.controls.stop_all_sending || overview?.controls.paused);

  // Same definition as the "Good fits" filter in FoundJobsTab: score 7+ jobs that are not skipped or finished.
  const goodFits = ["qualified", "drafted", "in_inbox", "approved", "handed_off"].reduce(
    (sum, s) => sum + Number(b?.statuses?.[s] ?? 0),
    0,
  );

  const tabs = [
    { id: "jobs", label: "Found Jobs & Scores", count: goodFits },
    { id: "proposals", label: "Proposals & Manual Submit", count: b?.approve.count },
    { id: "metrics", label: "Metrics & Win Rates", count: Number(b?.send.count ?? 0) || undefined },
    { id: "profiles", label: "Platform Profiles & Monthly Health", count: overview?.open_tasks || undefined },
  ];

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="1. Freelance platforms"
        subtitle={
          overview
            ? `Find buyer jobs, filter traps, draft L2 proposals with AMC upsell, and submit by hand. Freelancer.com: ${overview.sources.freelancer.mode === "real" ? "live API" : "practice samples"}.`
            : "Find buyer jobs, filter traps, draft L2 proposals with AMC upsell, and submit by hand."
        }
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as JobsTabId)}
        tilesLabel="Go to"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {overview?.sources.freelancer.mode === "practice" && (
              <StatusPill tone="waiting" size="sm">Practice Freelancer feed</StatusPill>
            )}
            <StatusPill tone="neutral" size="sm">Submitting: by hand only</StatusPill>
            <Button size="sm" variant="secondary" icon={Mail} disabled={practiceBusy || overview?.controls.paused} onClick={() => void runPracticeAlerts()}>
              {practiceBusy ? "Loading alerts..." : "Practice alert emails"}
            </Button>
            <Button icon={scanning ? Radar : Search} disabled={scanning || overview?.controls.paused} onClick={() => void runScan()}>
              {scanning ? "Scanning..." : "Scan jobs now"}
            </Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}
      {overview?.sources.freelancer.mode === "practice" && (
        <Notice>
          Practice mode: Freelancer.com and job boards are using recorded sample jobs. Connect Freelancer.com in Settings to pull live projects, or forward Upwork and Fiverr alert emails to Gmail.
        </Notice>
      )}

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Freelance jobs sections" idBase="jobs" active={tab} onChange={(id) => setTab(id as JobsTabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`jobs-panel-${tab}`} aria-labelledby={`jobs-tab-${tab}`}>
        {tab === "jobs" && (
          <FoundJobsTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            onDrafted={() => {
              refresh();
              setTab("proposals");
            }}
            onChanged={refresh}
          />
        )}
        {tab === "proposals" && (
          <ProposalsTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            onChanged={refresh}
            onFindJobs={() => setTab("jobs")}
            sendingStopped={stopped}
          />
        )}
        {tab === "metrics" && (
          <MetricsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />
        )}
        {tab === "profiles" && (
          <ProfilesHealthTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />
        )}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
