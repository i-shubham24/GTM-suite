"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Settings2 } from "lucide-react";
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
import { AgenciesTab, QrTab, ReferralsTab, ShopsTab, VisitsTab } from "./OfflineTabs";
import offlineApi, { type OfflineOverview } from "./offlineApi";

export type OfflineTabId = "qr" | "shops" | "visits" | "referrals" | "agencies";

export interface OfflineWorkspaceProps {
  /** Active client (entity) id, e.g. "humble_solutions". */
  clientId: string;
  initialTab?: OfflineTabId;
}

const HELPERS: Record<string, AvatarData> = {
  finder: { name: "Shop Finder", initials: "SF" },
  scorer: { name: "Shop Scorer", initials: "SS" },
  field: { name: "You (in the field)", initials: "You" },
  qr: { name: "QR Tracker", initials: "QR" },
  partner: { name: "Partner Finder", initials: "PF" },
  deals: { name: "Deals", initials: "D" },
};

const TILES: Tile[] = [
  { id: "qr", label: "QR campaigns" },
  { id: "shops", label: "Local shops" },
  { id: "visits", label: "Visit log" },
  { id: "referrals", label: "Referrals" },
  { id: "agencies", label: "Agency partners" },
];

function SettingsCard({ overview, clientId, onSaved, toast }: { overview: OfflineOverview; clientId: string; onSaved: () => void; toast: ReturnType<typeof useToasts>["push"] }) {
  const s = overview.settings;
  const [form, setForm] = useState({
    landing_url: s.landing_url ?? "",
    home_lat: s.home_lat == null ? "" : String(s.home_lat),
    home_lng: s.home_lng == null ? "" : String(s.home_lng),
    reward_inr: String(s.reward_inr ?? ""),
    whatsapp_template: s.whatsapp_template ?? "",
  });
  const save = async () => {
    try {
      await offlineApi.updateSettings(clientId, {
        landing_url: form.landing_url,
        home_lat: form.home_lat.trim() ? Number(form.home_lat) : null,
        home_lng: form.home_lng.trim() ? Number(form.home_lng) : null,
        reward_inr: Number(form.reward_inr || 0),
        whatsapp_template: form.whatsapp_template,
      });
      toast({ title: "Offline settings saved", tone: "done" });
      onSaved();
    } catch (e) {
      toast({ title: "Could not save settings", message: errorText(e), tone: "waiting" });
    }
  };
  return (
    <Card padding="md" className="space-y-3">
      <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">Offline settings</h3>
      <div className="grid gap-3 md:grid-cols-2">
        <TextField label="Landing page for QR and referral links" placeholder="https://cal.com/..." value={form.landing_url} onChange={(e) => setForm({ ...form, landing_url: e.target.value })} />
        <TextField label="Default referral reward (Rs)" inputMode="numeric" value={form.reward_inr} onChange={(e) => setForm({ ...form, reward_inr: e.target.value })} />
        <TextField label="Route start latitude (optional)" inputMode="decimal" value={form.home_lat} onChange={(e) => setForm({ ...form, home_lat: e.target.value })} />
        <TextField label="Route start longitude (optional)" inputMode="decimal" value={form.home_lng} onChange={(e) => setForm({ ...form, home_lng: e.target.value })} />
      </div>
      <TextField
        label="WhatsApp follow-up template"
        hint="Use {name}, {sender}, {company}, {shop} and {offer}."
        multiline
        rows={3}
        value={form.whatsapp_template}
        onChange={(e) => setForm({ ...form, whatsapp_template: e.target.value })}
      />
      <Button size="sm" onClick={() => void save()}>Save settings</Button>
    </Card>
  );
}

export default function OfflineWorkspace({ clientId, initialTab }: OfflineWorkspaceProps) {
  const [tab, setTab] = useState<OfflineTabId>(initialTab ?? "shops");
  const [overview, setOverview] = useState<OfflineOverview | null>(null);
  const [error, setError] = useState("");
  const [showSettings, setShowSettings] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const { toasts, push, dismiss } = useToasts(5000);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await offlineApi.overview(clientId));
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
  const num = overview?.numbers;
  const v = num?.visits ?? {};

  const steps: WorkflowStep[] = useMemo(() => {
    const n = (x: number | undefined) => x ?? 0;
    return [
      {
        id: "find",
        label: "Find",
        tasks: [
          { id: "shops", title: `${n(num?.shops)} local shops listed`, owner: HELPERS.finder, status: n(num?.shops) ? "done" : "todo" },
          { id: "agencies", title: `${n(num?.agencies)} agencies listed`, owner: HELPERS.partner, status: n(num?.agencies) ? "done" : "todo" },
        ],
      },
      { id: "check", label: "Check", tasks: [{ id: "fits", title: `${n(num?.good_fit_shops)} good-fit shops`, owner: HELPERS.scorer, status: "done" }] },
      {
        id: "visit",
        label: "Visit",
        tasks: [
          { id: "planned", title: `${n(v.planned)} visits planned`, owner: HELPERS.field, status: n(v.planned) ? "scheduled" : "done" },
          { id: "visited", title: `${n(v.visited) + n(v.interested) + n(v.follow_up)} shops visited`, owner: HELPERS.field, status: "done" },
        ],
      },
      {
        id: "follow",
        label: "Follow up",
        tasks: [{ id: "due", title: `${n(v.follow_up_due)} follow-ups due`, owner: HELPERS.field, status: n(v.follow_up_due) ? "waiting" : "done", emphasis: n(v.follow_up_due) > 0 }],
      },
      { id: "convert", label: "Convert", tasks: [{ id: "deals", title: `${n(v.deals)} visits turned into deals`, owner: HELPERS.deals, status: n(v.deals) ? "done" : "todo" }] },
      {
        id: "track",
        label: "Track",
        tasks: [
          { id: "scans", title: `${n(num?.scans)} QR scans, ${n(num?.bookings)} bookings`, owner: HELPERS.qr, status: "done" },
          { id: "referrals", title: `${n(num?.referred_leads)} referred leads`, owner: HELPERS.qr, status: "done" },
        ],
      },
    ];
  }, [num, v]);

  const connectors: ConnectorLink[] = useMemo(
    () => [
      { from: "find:shops", to: "check:fits", tone: "done" },
      { from: "check:fits", to: "visit:planned", tone: "done" },
      { from: "visit:visited", to: "follow:due", tone: "done" },
      { from: "follow:due", to: "convert:deals", tone: (v.follow_up_due ?? 0) > 0 ? "blocked" : "done" },
      { from: "convert:deals", to: "track:scans", tone: "done" },
    ],
    [v],
  );

  const openTask = (taskId: string) => {
    const map: Record<string, OfflineTabId> = {
      shops: "shops",
      fits: "shops",
      agencies: "agencies",
      planned: "visits",
      visited: "visits",
      due: "visits",
      deals: "visits",
      scans: "qr",
      referrals: "referrals",
    };
    const target = map[taskId.split(":").pop() ?? taskId];
    if (target) setTab(target);
  };

  const tabs = [
    { id: "qr", label: "QR Campaigns", count: num?.campaigns || undefined },
    { id: "shops", label: "Local Shops & Route", count: num?.good_fit_shops || undefined },
    { id: "visits", label: "Visit Log", count: v.follow_up_due || undefined },
    { id: "referrals", label: "Referrals", count: num?.referred_leads || undefined },
    { id: "agencies", label: "Agency Partners", count: num?.agencies || undefined },
  ];

  const practice = overview?.sources.places.mode === "practice";

  return (
    <div className="space-y-6">
      <WorkflowBoard
        title="6. Offline & Partners"
        subtitle="Visiting cards with tracked QR codes, local shop visits with a route and follow-ups, referrals with a reward ledger, and agency partners."
        steps={steps}
        connectors={connectors}
        tiles={TILES}
        selectedTile={tab}
        onSelectTile={(id) => setTab(id as OfflineTabId)}
        tilesLabel="Go to"
        onOpenTask={openTask}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {practice && <StatusPill tone="waiting" size="sm">Practice shop data</StatusPill>}
            <StatusPill tone="neutral" size="sm">WhatsApp: link only, you send</StatusPill>
            <Button size="sm" variant="secondary" icon={Settings2} onClick={() => setShowSettings((x) => !x)}>Settings</Button>
          </div>
        }
      />

      {error && <Notice tone="warning">{error}</Notice>}
      {overview && !overview.active && <Notice tone="warning">{overview.inactive_reason}</Notice>}
      {practice && <Notice>Practice mode: {overview?.sources.places.detail} Sample shops and agencies are made up for practice.</Notice>}
      {showSettings && overview && <SettingsCard overview={overview} clientId={clientId} toast={push} onSaved={refresh} />}

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Offline sections" idBase="offline" active={tab} onChange={(id) => setTab(id as OfflineTabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`offline-panel-${tab}`} aria-labelledby={`offline-tab-${tab}`}>
        {tab === "qr" && <QrTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "shops" && <ShopsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "visits" && <VisitsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "referrals" && <ReferralsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "agencies" && <AgenciesTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
