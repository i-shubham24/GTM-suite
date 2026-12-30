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
import outboundApi, { type OutboundOverview } from "./outboundApi";
import CallListTab from "./CallListTab";
import CampaignsTab from "./CampaignsTab";
import IcpAndLeadsTab from "./IcpAndLeadsTab";
import ReplySorterTab from "./ReplySorterTab";
import { errorText, Notice } from "./shared";

export interface OutboundWorkspaceProps {
  /** Active client (entity) id, e.g. "assignxperts". */
  clientId: string;
  /** Optional initial tab: icp | campaigns | replies | calls. */
  initialTab?: TabId;
}

type TabId = "icp" | "campaigns" | "replies" | "calls";

const HELPERS: Record<string, AvatarData> = {
  apollo: { name: "Lead Finder", initials: "LF" },
  verifier: { name: "Email Verifier", initials: "EV" },
  writer: { name: "Email Writer", initials: "EW" },
  human: { name: "You (L2 approve)", initials: "You" },
  instantly: { name: "Instantly v2", initials: "IN" },
  sorter: { name: "Reply Sorter", initials: "RS" },
};

const TILES: Tile[] = [
  { id: "icp", label: "ICP & Leads" },
  { id: "campaigns", label: "Campaigns" },
  { id: "replies", label: "Reply Sorter" },
  { id: "calls", label: "Call List" },
];

export default function OutboundWorkspace({ clientId, initialTab }: OutboundWorkspaceProps) {
  const [tab, setTab] = useState<TabId>(initialTab ?? "icp");
  const [overview, setOverview] = useState<OutboundOverview | null>(null);
  const [error, setError] = useState("");
  const [pulling, setPulling] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await outboundApi.overview(clientId));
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

  const pullLeads = async () => {
    setPulling(true);
    try {
      const res = await outboundApi.discoverLeads(clientId, { limit: 25 });
      push({
        title: "Lead pull complete",
        message: res.summary,
        tone: "done",
      });
      refresh();
    } catch (e) {
      push({ title: "Lead pull failed", message: errorText(e), tone: "waiting" });
    } finally {
      setPulling(false);
    }
  };

  const b = overview?.board;
  const m = overview?.metrics;

  const steps: WorkflowStep[] = useMemo(() => {
    const n = (v: number | undefined) => v ?? 0;
    return [
      {
        id: "find",
        label: "Find",
        tasks: [
          { id: "icps", title: `${n(overview?.icp_count)} ICP target(s) saved`, owner: HELPERS.apollo, status: n(overview?.icp_count) ? "done" : "todo" },
          { id: "pulled", title: `${n(b?.find.count)} leads checked today`, owner: HELPERS.apollo, status: n(b?.find.count) ? "done" : "todo" },
        ],
      },
      {
        id: "check",
        label: "Check",
        tasks: [
          { id: "verified", title: `${n(b?.check.count)} verified ICP fits`, owner: HELPERS.verifier, status: n(b?.check.count) ? "done" : "todo", emphasis: n(b?.check.count) > 0 },
          { id: "dropped", title: `${n(m?.dropped_unverified)} unverified dropped`, owner: HELPERS.verifier, status: "done" },
        ],
      },
      {
        id: "write",
        label: "Write",
        tasks: [{ id: "sequences", title: `${n(b?.write.count)} sequences drafted`, owner: HELPERS.writer, status: n(b?.write.count) ? "done" : "todo" }],
      },
      {
        id: "approve",
        label: "Approve",
        tasks: [{ id: "pending", title: `${n(b?.approve.count)} waiting L2 approval`, owner: HELPERS.human, status: n(b?.approve.count) ? "waiting" : "done", emphasis: n(b?.approve.count) > 0 }],
      },
      {
        id: "send",
        label: "Send",
        tasks: [{ id: "sent", title: `${n(b?.send.count)} pushed to Instantly`, owner: HELPERS.instantly, status: n(b?.send.count) ? "done" : "todo" }],
      },
      {
        id: "track",
        label: "Track",
        tasks: [
          { id: "replies", title: `${n(m?.replies_logged)} replies sorted`, owner: HELPERS.sorter, status: n(m?.replies_logged) ? "done" : "todo" },
          { id: "calls", title: `${n(m?.calls_booked)} calls booked`, owner: HELPERS.human, status: n(m?.calls_booked) ? "done" : "todo" },
        ],
      },
      {
        id: "learn",
        label: "Learn",
        tasks: [{ id: "suppressed", title: `${n(m?.suppressed_count)} suppressed (100% stop)`, owner: HELPERS.sorter, status: "done" }],
      },
    ];
  }, [b, m, overview?.icp_count]);

  const connectors: ConnectorLink[] = useMemo(() => {
    const tone = (blocked: boolean) => (blocked ? "blocked" : "done") as ConnectorLink["tone"];
    return [
      { from: "find:pulled", to: "check:verified", tone: "done" },
      { from: "check:verified", to: "write:sequences", tone: tone((b?.check.count ?? 0) > 0) },
      { from: "write:sequences", to: "approve:pending", tone: "done" },
      { from: "approve:pending", to: "send:sent", tone: tone((b?.approve.count ?? 0) > 0) },
      { from: "send:sent", to: "track:replies", tone: "done" },
      { from: "track:replies", to: "learn:suppressed", tone: "done" },
    ];
  }, [b]);

  const stopped = Boolean(overview?.controls.stop_all_sending || overview?.controls.paused);

  const openTask = (taskId: string) => {
    const map: Record<string, TabId> = {
      icps: "icp",
      pulled: "icp",
      verified: "icp",
      dropped: "icp",
      sequences: "campaigns",
      pending: "campaigns",
      sent: "campaigns",
      replies: "replies",
      calls: "calls",
      suppressed: "replies",
    };
    const target = map[taskId.split(":").pop() ?? taskId];
    if (target) setTab(target);
  };

  const tabs = [
    { id: "icp", label: "ICP & Lead Discovery", count: b?.check.count },
    { id: "campaigns", label: "Campaigns & Sequences", count: b?.approve.count },
    { id: "replies", label: "Reply Sorter", count: m?.suppressed_count || undefined },
    { id: "calls", label: "Call List", count: m?.calls_booked || undefined },
  ];

  const isPractice = overview?.connectors.apollo === "practice" || overview?.connectors.instantly === "practice";

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="4. Outbound"
        subtitle={
          overview
            ? `ICP search, Email Verifier (0 unverified), L2 20-sample pilot gate, Instantly v2 delivery, Reply Sorter, and Cold Call List. Raw SMTP: disabled.`
            : "ICP search, verification, sequences, reply sorting, and call prep."
        }
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as TabId)}
        tilesLabel="Open section"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {isPractice && <StatusPill tone="waiting" size="sm">Practice mode</StatusPill>}
            <StatusPill tone="neutral" size="sm">Step 1: L2 | Follow-ups: L3</StatusPill>
            <Button icon={pulling ? Radar : Search} disabled={pulling || overview?.controls.paused} onClick={() => void pullLeads()}>
              {pulling ? "Pulling..." : "Pull & verify leads"}
            </Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}
      {stopped && (
        <Notice tone="warning">
          Sending is currently stopped or paused by governance controls. Approvals can still be edited, but sending is blocked until resumed.
        </Notice>
      )}
      {isPractice && (
        <Notice>
          Practice mode: Apollo, Email Verifier, and Instantly v2 use recorded fixtures and log sends locally without emailing external contacts. Connect real keys in Settings to go live.
        </Notice>
      )}

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Outbound sections" idBase="ob" active={tab} onChange={(id) => setTab(id as TabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`ob-panel-${tab}`} aria-labelledby={`ob-tab-${tab}`}>
        {tab === "icp" && <IcpAndLeadsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "campaigns" && (
          <CampaignsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} sendingStopped={stopped} />
        )}
        {tab === "replies" && (
          <ReplySorterTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} sendingStopped={stopped} />
        )}
        {tab === "calls" && <CallListTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
