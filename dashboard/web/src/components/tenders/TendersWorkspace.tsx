"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Radar, Search, Settings2 } from "lucide-react";
import {
  Button,
  Card,
  PillTabs,
  StatusPill,
  TextField,
  ToastViewport,
  WorkflowBoard,
  useToasts,
  type AvatarData,
  type ConnectorLink,
  type Tile,
  type WorkflowStep,
} from "@/components/ui";
import { errorText, Notice } from "@/components/jobs/shared";
import { BidPacksTab, EligibilityTab, FoundBidsTab, ResultsTab } from "./TenderTabs";
import tendersApi, { type TendersBoard, type TendersOverview } from "./tendersApi";

export type TendersTabId = "found" | "eligibility" | "packs" | "results";

export interface TendersWorkspaceProps {
  /** Active client (entity) id, e.g. "assignxperts". */
  clientId: string;
  initialTab?: TendersTabId;
}

const HELPERS: Record<string, AvatarData> = {
  finder: { name: "Tender Finder", initials: "TF" },
  reader: { name: "Tender Reader", initials: "TR" },
  checker: { name: "Vault Checker", initials: "VC" },
  ops: { name: "Ops (Bid or Skip)", initials: "Ops" },
  packer: { name: "Bid Pack Builder", initials: "BP" },
  you: { name: "You (submit on GeM)", initials: "You" },
  tracker: { name: "Result Tracker", initials: "RT" },
};

const TILES: Tile[] = [
  { id: "found", label: "Found bids" },
  { id: "eligibility", label: "Eligibility" },
  { id: "packs", label: "Bid packs" },
  { id: "results", label: "Results" },
];

function SettingsCard({ overview, clientId, onSaved, toast }: { overview: TendersOverview; clientId: string; onSaved: () => void; toast: ReturnType<typeof useToasts>["push"] }) {
  const s = overview.settings;
  const [form, setForm] = useState({
    keywords: s.keywords.join(", "),
    states: s.states.join(", "),
    min_value_inr: String(s.min_value_inr || ""),
    max_value_inr: String(s.max_value_inr || ""),
    max_emd_inr: s.max_emd_inr == null ? "" : String(s.max_emd_inr),
  });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await tendersApi.updateSettings(clientId, {
        keywords: form.keywords,
        states: form.states,
        min_value_inr: Number(form.min_value_inr || 0),
        max_value_inr: Number(form.max_value_inr || 0),
        max_emd_inr: form.max_emd_inr.trim() ? Number(form.max_emd_inr) : null,
      });
      toast({ title: "Tender settings saved", tone: "done" });
      onSaved();
    } catch (e) {
      toast({ title: "Could not save settings", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card padding="md" className="space-y-3">
      <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">What to look for</h3>
      <div className="grid gap-3 md:grid-cols-2">
        <TextField label="Keywords (comma separated)" value={form.keywords} onChange={(e) => setForm({ ...form, keywords: e.target.value })} />
        <TextField label="States (empty = all of India)" value={form.states} onChange={(e) => setForm({ ...form, states: e.target.value })} />
        <TextField label="Minimum value (Rs)" inputMode="numeric" value={form.min_value_inr} onChange={(e) => setForm({ ...form, min_value_inr: e.target.value })} />
        <TextField label="Maximum value (Rs, empty = no limit)" inputMode="numeric" value={form.max_value_inr} onChange={(e) => setForm({ ...form, max_value_inr: e.target.value })} />
        <TextField label="Most EMD we can pay (Rs, empty = unknown)" inputMode="numeric" value={form.max_emd_inr} onChange={(e) => setForm({ ...form, max_emd_inr: e.target.value })} />
      </div>
      <p className="text-xs text-[var(--gtm-muted)]">Bids are pulled at {s.pull_hours_ist.map((h) => `${String(h).padStart(2, "0")}:00`).join(" and ")} IST.</p>
      <Button size="sm" disabled={busy} onClick={() => void save()}>{busy ? "Saving..." : "Save settings"}</Button>
    </Card>
  );
}

export default function TendersWorkspace({ clientId, initialTab }: TendersWorkspaceProps) {
  const [tab, setTab] = useState<TendersTabId>(initialTab ?? "found");
  const [overview, setOverview] = useState<TendersOverview | null>(null);
  const [error, setError] = useState("");
  const [pulling, setPulling] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await tendersApi.overview(clientId));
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

  const pull = async () => {
    setPulling(true);
    try {
      const res = await tendersApi.pull(clientId);
      push({ title: res.status === "completed" ? "Bids pulled" : "Pull did not run", message: res.summary, tone: res.status === "completed" ? "done" : "waiting" });
      refresh();
    } catch (e) {
      push({ title: "Pull failed", message: errorText(e), tone: "waiting" });
    } finally {
      setPulling(false);
    }
  };

  const b = (overview?.board ?? {}) as Partial<TendersBoard>;
  const steps: WorkflowStep[] = useMemo(() => {
    const n = (v: number | undefined) => v ?? 0;
    return [
      { id: "find", label: "Find", tasks: [{ id: "found", title: `${n(b.find)} bids listed (${n(b.found_today)} today)`, owner: HELPERS.finder, status: n(b.find) ? "done" : "todo" }] },
      { id: "read", label: "Read", tasks: [{ id: "read", title: `${n(b.read)} bid documents read`, owner: HELPERS.reader, status: n(b.read) ? "done" : "todo" }] },
      {
        id: "check",
        label: "Check",
        tasks: [{ id: "check", title: `${n(b.check)} with a fail or unknown rule`, owner: HELPERS.checker, status: n(b.check) ? "waiting" : "done", emphasis: n(b.check) > 0 }],
      },
      {
        id: "decide",
        label: "Decide",
        tasks: [{ id: "decide", title: `${n(b.decide)} waiting for Bid or Skip`, owner: HELPERS.ops, status: n(b.decide) ? "waiting" : "done", emphasis: n(b.decide) > 0 }],
      },
      {
        id: "prepare",
        label: "Prepare",
        tasks: [
          { id: "prepare", title: `${n(b.prepare)} bid packs in progress`, owner: HELPERS.packer, status: n(b.prepare) ? "scheduled" : "done" },
          { id: "due", title: `${n(b.due_soon)} due in 3 days, ${n(b.overdue)} overdue`, owner: HELPERS.packer, status: n(b.overdue) ? "waiting" : "done", emphasis: n(b.overdue) > 0 },
        ],
      },
      { id: "submit", label: "Submit", tasks: [{ id: "submit", title: `${n(b.submit)} submitted by hand`, owner: HELPERS.you, status: n(b.submit) ? "done" : "todo" }] },
      { id: "track", label: "Track", tasks: [{ id: "track", title: `${n(b.track_won)} won, ${n(b.track_lost)} lost`, owner: HELPERS.tracker, status: "done" }] },
    ];
  }, [b]);

  const connectors: ConnectorLink[] = useMemo(
    () => [
      { from: "find:found", to: "read:read", tone: "done" },
      { from: "read:read", to: "check:check", tone: "done" },
      { from: "check:check", to: "decide:decide", tone: (b.decide ?? 0) > 0 ? "blocked" : "done" },
      { from: "decide:decide", to: "prepare:prepare", tone: "done" },
      { from: "prepare:prepare", to: "submit:submit", tone: (b.overdue ?? 0) > 0 ? "blocked" : "done" },
      { from: "submit:submit", to: "track:track", tone: "done" },
    ],
    [b],
  );

  const openTask = (taskId: string) => {
    const map: Record<string, TendersTabId> = { found: "found", read: "eligibility", check: "eligibility", decide: "found", prepare: "packs", due: "packs", submit: "results", track: "results" };
    const target = map[taskId.split(":").pop() ?? taskId];
    if (target) setTab(target);
  };

  const tabs = [
    { id: "found", label: "Found Bids", count: b.decide || undefined },
    { id: "eligibility", label: "Eligibility & Checklist", count: b.check || undefined },
    { id: "packs", label: "Bid Packs & Deadlines", count: b.prepare || undefined },
    { id: "results", label: "Results", count: b.submit || undefined },
  ];

  const gemPractice = overview?.sources.gem.mode === "practice";

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="5. Govt Tenders"
        subtitle="GeM and CPPP bids: read the bid, check it against our documents, decide Bid or Skip, prepare the pack, submit on GeM by hand, track the result."
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as TendersTabId)}
        tilesLabel="Go to"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {gemPractice && <StatusPill tone="waiting" size="sm">Practice GeM bids</StatusPill>}
            <StatusPill tone="neutral" size="sm">Submitting: by hand on GeM</StatusPill>
            <Button size="sm" variant="secondary" icon={Settings2} onClick={() => setShowSettings((v) => !v)}>
              Settings
            </Button>
            <Button icon={pulling ? Radar : Search} disabled={pulling || overview?.active === false} onClick={() => void pull()}>
              {pulling ? "Pulling..." : "Pull bids now"}
            </Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}
      {overview && !overview.active && <Notice tone="warning">{overview.inactive_reason}</Notice>}
      {gemPractice && (
        <Notice>
          Practice mode: {overview?.sources.gem.detail} CPPP is always practice for now. Sample bids use real bid number formats but are not live tenders.
        </Notice>
      )}
      {showSettings && overview && <SettingsCard overview={overview} clientId={clientId} toast={push} onSaved={refresh} />}

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Govt tenders sections" idBase="tenders" active={tab} onChange={(id) => setTab(id as TendersTabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`tenders-panel-${tab}`} aria-labelledby={`tenders-tab-${tab}`}>
        {tab === "found" && <FoundBidsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} skipReasons={overview?.skip_reasons ?? []} />}
        {tab === "eligibility" && <EligibilityTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "packs" && <BidPacksTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "results" && <ResultsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
