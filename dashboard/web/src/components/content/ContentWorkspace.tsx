"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Sparkles } from "lucide-react";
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
import CompetitorsTab from "./CompetitorsTab";
import ComposerTab, { type ComposerSeed } from "./ComposerTab";
import contentApi, { type ContentOverview } from "./contentApi";
import ScheduleResultsTab from "./ScheduleResultsTab";
import ScriptsVideoTab from "./ScriptsVideoTab";
import { errorText, Notice } from "./shared";
import TopicsTab from "./TopicsTab";
import WeeklyPlanTab from "./WeeklyPlanTab";

export type ContentTabId = "plan" | "topics" | "competitors" | "studio" | "composer" | "results";

export interface ContentWorkspaceProps {
  clientId: string;
  initialTab?: ContentTabId;
}

const HELPERS: Record<string, AvatarData> = {
  topics: { name: "Topic Ranker", initials: "TR" },
  watch: { name: "Competitor Watch", initials: "CW" },
  writer: { name: "Script & Post Writer", initials: "SW" },
  video: { name: "Camera & Remotion", initials: "VD" },
  approve: { name: "You (One-Tap Approve)", initials: "You" },
  postiz: { name: "Postiz Publisher", initials: "PZ" },
  results: { name: "Results Reader", initials: "RR" },
};

const TILES: Tile[] = [
  { id: "plan", label: "Weekly Plan & Prompts" },
  { id: "topics", label: "Topics & Questions" },
  { id: "competitors", label: "Watch Competitors" },
  { id: "studio", label: "Scripts & Video" },
  { id: "composer", label: "Multi-Post Composer" },
  { id: "results", label: "Schedule & Results" },
];

export default function ContentWorkspace({ clientId, initialTab }: ContentWorkspaceProps) {
  const [tab, setTab] = useState<ContentTabId>(initialTab ?? "plan");
  const [overview, setOverview] = useState<ContentOverview | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [selectedTopicId, setSelectedTopicId] = useState<number | null>(null);
  const [composerSeed, setComposerSeed] = useState<ComposerSeed | null>(null);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await contentApi.overview(clientId));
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

  const rankNow = async () => {
    setRunning(true);
    try {
      const res = await contentApi.rankTopics(clientId, 10);
      push({ title: "Weekly topics ranked", message: res.summary, tone: "done" });
      refresh();
      setTab("topics");
    } catch (e) {
      push({ title: "Ranking failed", message: errorText(e), tone: "waiting" });
    } finally {
      setRunning(false);
    }
  };

  const b = overview?.board;
  const steps: WorkflowStep[] = useMemo(() => {
    const n = (v: number | string | boolean | undefined) => Number(v ?? 0);
    return [
      {
        id: "find",
        label: "Topics",
        tasks: [
          { id: "topics", title: `${n(b?.find.count)} topics ranked`, owner: HELPERS.topics, status: n(b?.find.count) ? "done" : "todo" },
          { id: "picked", title: `${n(b?.find.picked)} picked this week`, owner: HELPERS.topics, status: n(b?.find.picked) ? "done" : "waiting" },
        ],
      },
      {
        id: "watch",
        label: "Watch",
        tasks: [
          { id: "outliers", title: `${n(b?.watch.count)} outlier videos (2.5x+)`, owner: HELPERS.watch, status: n(b?.watch.count) ? "done" : "todo" },
        ],
      },
      {
        id: "write",
        label: "Write",
        tasks: [
          { id: "scripts", title: `${n(b?.write.count)} drafts ready`, owner: HELPERS.writer, status: n(b?.write.count) ? "done" : "todo" },
          { id: "blocked", title: `${n(b?.write.blocked)} blocked by fact check`, owner: HELPERS.writer, status: n(b?.write.blocked) ? "waiting" : "done", emphasis: n(b?.write.blocked) > 0 },
        ],
      },
      {
        id: "video",
        label: "Video",
        tasks: [
          { id: "renders", title: `${n(b?.video.count)} builds (${n(b?.video.publishable)} ready)`, owner: HELPERS.video, status: n(b?.video.publishable) ? "done" : n(b?.video.count) ? "scheduled" : "todo" },
        ],
      },
      {
        id: "approve",
        label: "Approve",
        tasks: [
          { id: "waiting", title: `${n(b?.approve.count)} waiting for one-tap`, owner: HELPERS.approve, status: n(b?.approve.count) ? "waiting" : "done", emphasis: n(b?.approve.count) > 0 },
        ],
      },
      {
        id: "post",
        label: "Post",
        tasks: [
          { id: "sent", title: `${n(b?.post.count)} sent with live URL`, owner: HELPERS.postiz, status: n(b?.post.count) ? "done" : "todo" },
        ],
      },
      {
        id: "learn",
        label: "Learn",
        tasks: [
          { id: "measured", title: `${n(b?.learn.count)} measured (48h/7d)`, owner: HELPERS.results, status: n(b?.learn.count) ? "done" : "scheduled" },
          { id: "alerts", title: `${n(b?.learn.alerts)} alerts to review`, owner: HELPERS.results, status: n(b?.learn.alerts) ? "waiting" : "done", emphasis: n(b?.learn.alerts) > 0 },
        ],
      },
    ];
  }, [b]);

  const connectors: ConnectorLink[] = useMemo(() => {
    const tone = (blocked: boolean) => (blocked ? "blocked" : "done") as ConnectorLink["tone"];
    return [
      { from: "find:topics", to: "watch:outliers", tone: "done" },
      { from: "watch:outliers", to: "write:scripts", tone: "done" },
      { from: "write:scripts", to: "video:renders", tone: tone(Number(b?.write.blocked ?? 0) > 0) },
      { from: "video:renders", to: "approve:waiting", tone: tone(Number(b?.approve.count ?? 0) > 0) },
      { from: "approve:waiting", to: "post:sent", tone: tone(Number(b?.approve.count ?? 0) > 0) },
      { from: "post:sent", to: "learn:measured", tone: "done" },
    ];
  }, [b]);

  const openTask = (taskId: string) => {
    const map: Record<string, ContentTabId> = {
      topics: "topics",
      picked: "topics",
      outliers: "competitors",
      scripts: "studio",
      blocked: "studio",
      renders: "studio",
      waiting: "results",
      sent: "results",
      measured: "results",
      alerts: "results",
    };
    const key = taskId.split(":").pop() ?? taskId;
    if (map[key]) setTab(map[key]);
  };

  const tabs = [
    { id: "plan", label: "Weekly Plan & Prompts" },
    { id: "topics", label: "Topics & Questions", count: Number(b?.find.count ?? 0) || undefined },
    { id: "competitors", label: "Competitors", count: Number(b?.watch.count ?? 0) || undefined },
    { id: "studio", label: "Scripts & Video", count: Number(b?.video.count ?? 0) || undefined },
    { id: "composer", label: "Composer", count: Number(b?.approve.drafts ?? 0) || undefined },
    {
      id: "results",
      label: "Schedule & Results",
      count: Number(b?.approve.count ?? 0) + Number(overview?.pause_rules_status?.counts.pending_operator_reviews ?? 0) || undefined,
    },
  ];

  const isPaused = Boolean(overview?.controls.paused || overview?.controls.stop_all_sending);

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="2. Content Machine"
        subtitle={
          overview
            ? `Topics, camera-first video, multi-platform composer, and 48h/7d results. Postiz: ${overview.modes.postiz}, Telegram: ${overview.modes.telegram}.`
            : "Topics, camera-first video, multi-platform composer, and 48h/7d results."
        }
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as ContentTabId)}
        tilesLabel="Open step"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill tone={isPaused ? "danger" : "neutral"} size="sm">
              {isPaused ? "Paused for review" : "Approval required"}
            </StatusPill>
            <Button icon={Sparkles} disabled={running} onClick={() => void rankNow()}>
              {running ? "Ranking..." : "Rank topics now"}
            </Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}
      {isPaused && (
        <Notice tone="warning">
          {overview?.controls.stop_all_sending
            ? "Global Stop All Sending is active. Content publishing is held until it is turned off."
            : `Content posting is paused by a guardrail rule (${overview?.controls.pause_reason || "review needed"}). Open Schedule & Results to review and resume.`}
        </Notice>
      )}

      <div className="overflow-x-auto pb-1">
        <PillTabs
          label="Content machine sections"
          idBase="ct"
          active={tab}
          onChange={(id) => setTab(id as ContentTabId)}
          tabs={tabs}
        />
      </div>

      <div role="tabpanel" id={`ct-panel-${tab}`} aria-labelledby={`ct-tab-${tab}`}>
        {tab === "plan" && (
          <WeeklyPlanTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            onChanged={refresh}
            onSendToComposer={(item) => {
              setComposerSeed({
                planItem: {
                  day: item.day,
                  platform: item.platform,
                  topic: item.topic,
                  caption: item.caption,
                },
              });
              setTab("composer");
            }}
          />
        )}
        {tab === "topics" && (
          <TopicsTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            onChanged={refresh}
            onWriteScript={(t) => {
              setSelectedTopicId(t.id);
              setTab("studio");
            }}
            onWritePost={(t) => {
              setComposerSeed({ topic: t });
              setTab("composer");
            }}
          />
        )}
        {tab === "competitors" && (
          <CompetitorsTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            onChanged={refresh}
            onUseOutlierTopic={async (title, channel, note) => {
              try {
                const created = await contentApi.addTopic(clientId, { title, channel, note, score: 8.0 });
                setSelectedTopicId(created.id);
                refresh();
                setTab("studio");
                push({ title: "Outlier added to Topics", message: "Ready to write a script.", tone: "done" });
              } catch (e) {
                push({ title: "Could not create topic", message: errorText(e), tone: "waiting" });
              }
            }}
          />
        )}
        {tab === "studio" && (
          <ScriptsVideoTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            selectedTopicId={selectedTopicId}
            onChanged={refresh}
            onSendToComposer={(seed) => {
              setComposerSeed({ script: seed.script, video: seed.video ?? null });
              setTab("composer");
            }}
          />
        )}
        {tab === "composer" && (
          <ComposerTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            seed={composerSeed}
            onChanged={refresh}
            onScheduled={() => {
              refresh();
              setTab("results");
            }}
          />
        )}
        {tab === "results" && (
          <ScheduleResultsTab
            clientId={clientId}
            toast={push}
            refreshKey={refreshKey}
            onChanged={refresh}
            onEditInComposer={(item) => {
              setComposerSeed({ schedule: item });
              setTab("composer");
            }}
          />
        )}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
