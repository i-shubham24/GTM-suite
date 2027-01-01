"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Radar, Search } from "lucide-react";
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
import communitiesApi, { type Overview } from "@/lib/communitiesApi";
import ManualRoundTab from "./ManualRoundTab";
import RepliesTab from "./RepliesTab";
import { errorText, Notice } from "./shared";
import ThreadsTab from "./ThreadsTab";
import TrackingTab from "./TrackingTab";
import WatchlistsTab from "./WatchlistsTab";

export interface CommunitiesWorkspaceProps {
  /** Active client (entity) id, e.g. "humble_solutions". */
  clientId: string;
  /** Optional tab to open first: watchlists | threads | replies | tracking | manual. */
  initialTab?: TabId;
}

type TabId = "watchlists" | "threads" | "replies" | "tracking" | "manual";

const HELPERS: Record<string, AvatarData> = {
  finder: { name: "Buyer Finder", initials: "BF" },
  checker: { name: "Lead Checker", initials: "LC" },
  writer: { name: "Reply Writer", initials: "RW" },
  team: { name: "You (post by hand)", initials: "You" },
  tracker: { name: "Reply Tracker", initials: "RT" },
};

const TILES: Tile[] = [
  { id: "replies", label: "Post replies" },
  { id: "threads", label: "Review threads" },
  { id: "manual", label: "Manual round" },
  { id: "tracking", label: "Check replies" },
  { id: "watchlists", label: "Edit watchlists" },
];

export default function CommunitiesWorkspace({ clientId, initialTab }: CommunitiesWorkspaceProps) {
  const [tab, setTab] = useState<TabId>(initialTab ?? "replies");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [threadsTotal, setThreadsTotal] = useState<number | null>(null);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await communitiesApi.overview(clientId));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    setThreadsTotal(null);
  }, [clientId]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview, refreshKey]);

  useEffect(() => {
    if (initialTab) setTab(initialTab);
  }, [initialTab]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);

  const runFinder = async () => {
    setRunning(true);
    try {
      const res = await communitiesApi.runFinder(clientId);
      push({
        title: res.status === "completed" ? "Finder finished" : "Finder did not run",
        message: res.status === "completed" ? res.summary : res.warnings[0] ?? res.summary,
        tone: res.status === "completed" ? "done" : "waiting",
      });
      refresh();
      if (res.status === "completed") {
        if (Number(res.counts.drafted ?? 0) > 0) setTab("replies");
        else if (Number(res.counts.new_finds ?? 0) > 0 || Number(res.counts.results ?? 0) > 0) setTab("threads");
      }
    } catch (e) {
      push({ title: "Finder failed", message: errorText(e), tone: "waiting" });
    } finally {
      setRunning(false);
    }
  };

  const b = overview?.board;
  const steps: WorkflowStep[] = useMemo(() => {
    const n = (v: number | undefined) => v ?? 0;
    const budget = overview?.budget;
    return [
      {
        id: "find",
        label: "Find",
        tasks: [
          { id: "found", title: `${n(b?.find.count)} threads found today`, owner: HELPERS.finder, status: n(b?.find.count) ? "done" : "todo" },
          { id: "budget", title: budget ? `Searches today ${budget.used}/${budget.cap}` : "Search budget", owner: HELPERS.finder, status: budget?.reached ? "waiting" : "scheduled" },
        ],
      },
      {
        id: "check",
        label: "Check",
        tasks: [
          { id: "qualified", title: `${n(b?.check.count)} worth answering, no draft yet`, owner: HELPERS.checker, status: n(b?.check.count) ? "waiting" : "done", emphasis: n(b?.check.count) > 0 },
          { id: "skipped", title: `${n(b?.check.skipped as number | undefined)} skipped with a reason`, owner: HELPERS.checker, status: "done" },
        ],
      },
      {
        id: "write",
        label: "Write",
        tasks: [{ id: "drafts", title: `${n(b?.approve.count)} replies drafted`, owner: HELPERS.writer, status: n(b?.approve.count) ? "done" : "todo" }],
      },
      {
        id: "approve",
        label: "Approve",
        tasks: [{ id: "review", title: `${n(b?.approve.count)} replies to review`, owner: HELPERS.team, status: n(b?.approve.count) ? "waiting" : "done", emphasis: n(b?.approve.count) > 0 }],
      },
      {
        id: "send",
        label: "Post",
        tasks: [{ id: "posted", title: `${n(b?.send.count)} posted by hand`, owner: HELPERS.team, status: n(b?.send.count) ? "done" : "todo" }],
      },
      {
        id: "track",
        label: "Track",
        tasks: [
          { id: "waiting", title: `${n(b?.track.count)} waiting for 24h/72h check`, owner: HELPERS.tracker, status: n(b?.track.count) ? "scheduled" : "done" },
          { id: "replies", title: `${n(b?.track.new_replies as number | undefined)} new replies to answer`, owner: HELPERS.tracker, status: n(b?.track.new_replies as number | undefined) ? "waiting" : "done", emphasis: n(b?.track.new_replies as number | undefined) > 0 },
        ],
      },
      {
        id: "learn",
        label: "Learn",
        tasks: [{ id: "edits", title: `${n(b?.learn.count)} redrafted with a note`, owner: HELPERS.writer, status: "done" }],
      },
    ];
  }, [b, overview?.budget]);

  const connectors: ConnectorLink[] = useMemo(() => {
    const tone = (blocked: boolean) => (blocked ? "blocked" : "done") as ConnectorLink["tone"];
    return [
      { from: "find:found", to: "check:qualified", tone: "done" },
      { from: "check:qualified", to: "write:drafts", tone: tone((b?.check.count ?? 0) > 0) },
      { from: "write:drafts", to: "approve:review", tone: "done" },
      { from: "approve:review", to: "send:posted", tone: tone((b?.approve.count ?? 0) > 0) },
      { from: "send:posted", to: "track:waiting", tone: "done" },
      { from: "track:replies", to: "learn:edits", tone: tone(Number(b?.track.new_replies ?? 0) > 0) },
    ];
  }, [b]);

  const stopped = Boolean(overview?.controls.stop_all_sending || overview?.controls.paused);
  const openTask = (taskId: string) => {
    const map: Record<string, TabId> = { found: "threads", budget: "watchlists", qualified: "threads", skipped: "threads", drafts: "replies", review: "replies", posted: "tracking", waiting: "tracking", replies: "tracking", edits: "replies" };
    const target = map[taskId.split(":").pop() ?? taskId];
    if (target) setTab(target);
  };

  const tabs = [
    { id: "watchlists", label: "Watchlists & Sources", count: overview?.watchlists },
    { id: "threads", label: "Found Threads", count: threadsTotal ?? (b?.find as { total?: number } | undefined)?.total ?? b?.find.count },
    { id: "replies", label: "Replies", count: b?.approve.count },
    { id: "tracking", label: "Tracking", count: Number(b?.track.new_replies ?? 0) || undefined },
    { id: "manual", label: "Manual Round" },
  ];

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="3. Communities"
        subtitle={
          overview
            ? `Find buyer questions, answer helpfully, post by hand. Search: ${overview.search_mode === "real" ? "live" : "practice samples"}.`
            : "Find buyer questions, answer helpfully, post by hand."
        }
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as TabId)}
        tilesLabel="Go to"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {overview?.search_mode === "practice" && <StatusPill tone="waiting" size="sm">Practice search</StatusPill>}
            <StatusPill tone="neutral" size="sm">Posting: by hand only</StatusPill>
            <Button icon={running ? Radar : Search} disabled={running || overview?.controls.paused} onClick={() => void runFinder()}>
              {running ? "Searching…" : "Find threads now"}
            </Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}
      {overview?.search_mode === "practice" && (
        <Notice>
          Practice mode: threads come from recorded samples, so links may not open real posts. Connect the Search API (Brave or Tavily) in Connections to find live threads. {overview.search_detail}
        </Notice>
      )}
      {overview?.budget.reached && (
        <Notice tone="warning">Today&apos;s search budget is used ({overview.budget.used}/{overview.budget.cap}). The Finder starts again tomorrow, or raise the budget in Watchlists.</Notice>
      )}

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Communities sections" idBase="cq" active={tab} onChange={(id) => setTab(id as TabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`cq-panel-${tab}`} aria-labelledby={`cq-tab-${tab}`}>
        {tab === "watchlists" && <WatchlistsTab clientId={clientId} toast={push} onChanged={refresh} onRunFinder={() => void runFinder()} runningFinder={running} />}
        {tab === "threads" && <ThreadsTab clientId={clientId} toast={push} refreshKey={refreshKey} onTotalChange={setThreadsTotal} onDrafted={() => { refresh(); setTab("replies"); }} onSetup={() => setTab("watchlists")} />}
        {tab === "replies" && <RepliesTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} onFindThreads={() => setTab("threads")} sendingStopped={stopped} />}
        {tab === "tracking" && <TrackingTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "manual" && <ManualRoundTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} onSetup={() => setTab("watchlists")} />}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
