"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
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
import CallsAndBriefsTab from "./CallsAndBriefsTab";
import InboundDeskTab from "./InboundDeskTab";
import { InboundMetricsBadge } from "./InboundMetricsBadge";
import InboundSettingsTab, { InboundSettingsPanel } from "./InboundSettingsTab";
import inboundApi, { type InboundLeadItem, type InboundMetrics } from "./inboundApi";
import { Notice, errorText, formatReplySpeed } from "./shared";

export type InboundTabId = "desk" | "calls" | "settings";

export interface InboundWorkspaceProps {
  /** Active client (entity) id, e.g. "humble_solutions". */
  clientId: string;
  /** Optional tab to open first: desk | calls | settings. */
  initialTab?: InboundTabId;
}

const HELPERS: Record<string, AvatarData> = {
  intake: { name: "Intake Channels", initials: "IC" },
  gates: { name: "3 Lead Gates", initials: "3G" },
  replier: { name: "Inbound Replier", initials: "IR" },
  team: { name: "Inbound Owner", initials: "IO" },
  timer: { name: "SLA Timer", initials: "SL" },
  calls: { name: "Call Prep & Notes", initials: "CP" },
};

const TILES: Tile[] = [
  { id: "desk", label: "Reply to leads" },
  { id: "calls", label: "Calls & briefs" },
  { id: "settings", label: "Form & timers" },
];

export { InboundMetricsBadge, InboundSettingsPanel };

export default function InboundWorkspace({ clientId, initialTab }: InboundWorkspaceProps) {
  const [tab, setTab] = useState<InboundTabId>(initialTab ?? "desk");
  const [leads, setLeads] = useState<InboundLeadItem[]>([]);
  const [metrics, setMetrics] = useState<InboundMetrics | null>(null);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadSummary = useCallback(async () => {
    try {
      const [boardRes, metricsRes] = await Promise.all([
        inboundApi.board(clientId),
        inboundApi.metrics(clientId, 30),
      ]);
      setLeads(boardRes.columns.flatMap((c) => c.items));
      setMetrics(metricsRes);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary, refreshKey]);

  useEffect(() => {
    if (initialTab) setTab(initialTab);
  }, [initialTab]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);

  const counts = useMemo(() => {
    const waiting = leads.filter((l) => !l.human_reply_at && (l.status === "new" || l.status === "waiting")).length;
    const tier1 = leads.filter((l) => l.tier === 1).length;
    const aiReplied = leads.filter((l) => l.first_reply_by === "ai").length;
    const booked = leads.filter((l) => l.status === "booked").length;
    const breaches = metrics?.sla_breaches ?? metrics?.breaches ?? 0;
    const escalations = metrics?.escalation_count ?? metrics?.escalations ?? 0;
    return { waiting, tier1, aiReplied, booked, breaches, escalations };
  }, [leads, metrics]);

  const steps: WorkflowStep[] = useMemo(
    () => [
      {
        id: "find",
        label: "Capture",
        tasks: [
          {
            id: "arrived",
            title: `${leads.length} leads captured`,
            owner: HELPERS.intake,
            status: leads.length > 0 ? "done" : "todo",
          },
        ],
      },
      {
        id: "check",
        label: "3 Gates",
        tasks: [
          {
            id: "tier1",
            title: `${counts.tier1} Tier 1 human-only`,
            owner: HELPERS.gates,
            status: counts.tier1 > 0 ? "waiting" : "done",
            emphasis: counts.tier1 > 0,
          },
        ],
      },
      {
        id: "write",
        label: "First Reply",
        tasks: [
          {
            id: "drafted",
            title: `${counts.aiReplied} fast AI replies`,
            owner: HELPERS.replier,
            status: counts.aiReplied > 0 ? "done" : "todo",
          },
        ],
      },
      {
        id: "approve",
        label: "Approve",
        tasks: [
          {
            id: "waiting",
            title: `${counts.waiting} waiting on a person`,
            owner: HELPERS.team,
            status: counts.waiting > 0 ? "waiting" : "done",
            emphasis: counts.waiting > 0,
          },
        ],
      },
      {
        id: "send",
        label: "SLA Timer",
        tasks: [
          {
            id: "breaches",
            title: `${counts.breaches} breaches, ${counts.escalations} escalated`,
            owner: HELPERS.timer,
            status: counts.breaches > 0 ? "waiting" : "done",
            emphasis: counts.breaches > 0,
          },
        ],
      },
      {
        id: "track",
        label: "Booked",
        tasks: [
          {
            id: "booked",
            title: `${counts.booked} calls booked`,
            owner: HELPERS.calls,
            status: counts.booked > 0 ? "done" : "scheduled",
          },
        ],
      },
      {
        id: "learn",
        label: "Follow-up",
        tasks: [
          {
            id: "speed",
            title: `Median reply: ${formatReplySpeed(metrics?.median_first_reply_minutes)}`,
            owner: HELPERS.calls,
            status: "done",
          },
        ],
      },
    ],
    [counts, leads.length, metrics?.median_first_reply_minutes],
  );

  const connectors: ConnectorLink[] = useMemo(
    () => [
      { from: "find:arrived", to: "check:tier1", tone: "done" },
      { from: "check:tier1", to: "write:drafted", tone: counts.tier1 > 0 ? "blocked" : "done" },
      { from: "write:drafted", to: "approve:waiting", tone: counts.waiting > 0 ? "blocked" : "done" },
      { from: "approve:waiting", to: "send:breaches", tone: counts.breaches > 0 ? "blocked" : "done" },
      { from: "send:breaches", to: "track:booked", tone: "done" },
      { from: "track:booked", to: "learn:speed", tone: "done" },
    ],
    [counts],
  );

  const openTask = (taskId: string) => {
    const key = taskId.split(":").pop() ?? taskId;
    if (key === "booked" || key === "speed") {
      setTab("calls");
    } else {
      setTab("desk");
    }
  };

  const tabs = [
    { id: "desk", label: "Inbound Desk", count: counts.waiting || undefined },
    { id: "calls", label: "Calls & Briefs", count: counts.booked || undefined },
    { id: "settings", label: "Settings & Public Form Embed" },
  ];

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="Inbound Desk & Calls"
        subtitle="Capture leads from website, Gmail, Cal.com, and WhatsApp. Run 3 gates, keep replies under 60 s, and prepare every call."
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as InboundTabId)}
        tilesLabel="Go to"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill tone={counts.breaches > 0 ? "danger" : "done"} size="sm">
              {counts.breaches > 0 ? `${counts.breaches} SLA breach(es)` : "All SLAs on track"}
            </StatusPill>
            <Button size="sm" variant="secondary" icon={RefreshCw} onClick={refresh}>
              Refresh
            </Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}

      <InboundMetricsBadge clientId={clientId} refreshKey={refreshKey} compact onOpenInbound={() => setTab("desk")} />

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Inbound Desk sections" idBase="inb" active={tab} onChange={(id) => setTab(id as InboundTabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`inb-panel-${tab}`} aria-labelledby={`inb-tab-${tab}`}>
        {tab === "desk" && <InboundDeskTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "calls" && <CallsAndBriefsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "settings" && <InboundSettingsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
