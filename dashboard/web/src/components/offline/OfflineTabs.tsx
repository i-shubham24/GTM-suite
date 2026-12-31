"use client";

import { useCallback, useEffect, useState } from "react";
import { Building2, Copy, Handshake, MapPin, MessageCircle, Navigation, Plus, QrCode, Search, Store } from "lucide-react";
import { Button, Card, EmptyState, ModalForm, StatusPill, TextField, cx, type StatusTone } from "@/components/ui";
import { copyToClipboard, errorText, Notice, ScorePill, SELECT_CLASS, TruthChips, type PushToast } from "@/components/jobs/shared";
import offlineApi, {
  rupees,
  type Agency,
  type QrCampaign,
  type ReferralCode,
  type ReferredLead,
  type Reward,
  type RewardStatus,
  type RoutePlan,
  type Shop,
  type Visit,
  type VisitStatus,
} from "./offlineApi";

export interface TabProps {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const load = useCallback(fn, deps);
  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setData(await load());
      setError("");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, [load]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, loading, reload };
}

const H = "text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]";

// ---------------------------------------------------------------- QR campaigns


export function QrTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { data, error, loading, reload } = useLoad(() => offlineApi.campaigns(clientId), [clientId, refreshKey]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", owner: "", landing_url: "", kind: "visiting_card" });

  const create = async () => {
    try {
      await offlineApi.createCampaign(clientId, form);
      toast({ title: "QR campaign created", message: "Download the QR image and print it.", tone: "done" });
      setOpen(false);
      setForm({ name: "", owner: "", landing_url: "", kind: "visiting_card" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not create the campaign", message: errorText(e), tone: "waiting" });
    }
  };

  const toggle = async (c: QrCampaign) => {
    try {
      await offlineApi.setCampaignActive(clientId, c.id, !c.active);
      await reload();
    } catch (e) {
      toast({ title: "Could not change the campaign", message: errorText(e), tone: "waiting" });
    }
  };

  const campaigns = data?.campaigns ?? [];
  return (
    <div className="space-y-4">
      <Button size="sm" icon={Plus} onClick={() => setOpen(true)}>New QR campaign</Button>
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && campaigns.length === 0 && (
        <EmptyState
          icon={QrCode}
          title="No QR campaigns yet"
          description="Each campaign gets a real QR image. Every scan is counted, then the person lands on your page with tracking tags."
          steps={["Create a campaign for visiting cards or flyers", "Download and print the QR image", "Watch scans and bookings here"]}
        />
      )}
      <ul className="grid gap-3 md:grid-cols-2">
        {campaigns.map((c) => (
          <li key={c.id}>
            <Card padding="md" className="space-y-3">
              <div className="flex items-start gap-3">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={offlineApi.qrPngUrl(clientId, c.id, 4)} alt={`QR code for ${c.name}`} className="h-24 w-24 shrink-0 rounded-xl bg-white p-1" />
                <div className="min-w-0 space-y-1">
                  <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">{c.name}</h3>
                  <p className="text-xs text-[var(--gtm-muted)]">{c.kind.replace(/_/g, " ")} | Owner {c.owner || "not set"}</p>
                  <p className="break-all text-xs text-[var(--gtm-muted)]">Campaign tag: {c.utm_campaign}</p>
                  <div className="flex flex-wrap gap-1">
                    <StatusPill tone={c.active ? "done" : "neutral"} size="sm">{c.active ? "Active" : "Paused"}</StatusPill>
                    <TruthChips origin={c.origin} />
                  </div>
                </div>
              </div>
              <div className="grid grid-cols-4 gap-2 text-center text-xs text-[var(--gtm-ink)]">
                {[
                  ["Scans", c.scans],
                  ["Unique", c.unique_scans],
                  ["Leads", c.leads],
                  ["Bookings", c.bookings],
                ].map(([label, value]) => (
                  <div key={String(label)} className="rounded-2xl border border-[var(--gtm-hairline)] py-2">
                    <div className="text-base font-semibold">{value}</div>
                    <div className="text-[var(--gtm-muted)]">{label}</div>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap gap-2">
                <a className="inline-flex items-center rounded-full border border-[var(--gtm-hairline)] px-3 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]" href={offlineApi.qrPngUrl(clientId, c.id, 20)} download={`qr-${c.utm_campaign}.png`}>
                  Download QR image
                </a>
                <Button size="sm" variant="secondary" icon={Copy} onClick={async () => toast({ title: (await copyToClipboard(c.scan_url)) ? "Scan link copied" : "Copy failed" })}>
                  Copy scan link
                </Button>
                <Button size="sm" variant="ghost" onClick={() => void toggle(c)}>{c.active ? "Pause" : "Turn on"}</Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      <ModalForm
        open={open}
        onClose={() => setOpen(false)}
        title="New QR campaign"
        description="The QR points at our scan link, which counts the scan and opens your landing page with tracking tags."
        submitLabel="Create campaign"
        submitDisabled={!form.name.trim()}
        onSubmit={() => void create()}
      >
        <div className="space-y-3">
          <TextField label="Campaign name" placeholder="Visiting cards Jan 2027" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <TextField label="Owner (person handing them out)" value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })} />
          <TextField label="Landing page (empty = the one in Settings)" placeholder="https://cal.com/..." value={form.landing_url} onChange={(e) => setForm({ ...form, landing_url: e.target.value })} />
          <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="qr-kind">Printed on</label>
          <select id="qr-kind" className={SELECT_CLASS} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            <option value="visiting_card">Visiting card</option>
            <option value="flyer">Flyer</option>
            <option value="shop_sticker">Shop sticker</option>
            <option value="event">Event stand</option>
          </select>
        </div>
      </ModalForm>
    </div>
  );
}

// ---------------------------------------------------------------- Local shops + route


export function ShopsTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { data, error, loading, reload } = useLoad(() => offlineApi.shops(clientId), [clientId, refreshKey]);
  const [area, setArea] = useState("");
  const [category, setCategory] = useState("grocery");
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [route, setRoute] = useState<RoutePlan | null>(null);
  const [pitch, setPitch] = useState<{ name: string; text: string } | null>(null);

  const find = async () => {
    setBusy(true);
    try {
      const res = await offlineApi.findShops(clientId, { area, category });
      toast({ title: "Shop search finished", message: res.warnings[0] ?? res.summary, tone: "done" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Shop search failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const ids = [...picked];
  const plan = async () => {
    try {
      setRoute(await offlineApi.route(clientId, { find_ids: ids }));
    } catch (e) {
      toast({ title: "Could not plan the route", message: errorText(e), tone: "waiting" });
    }
  };
  const addVisits = async () => {
    try {
      const res = await offlineApi.addToVisits(clientId, ids);
      toast({ title: `${res.visits.length} shop(s) on the visit list`, tone: "done" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not add visits", message: errorText(e), tone: "waiting" });
    }
  };
  const openPitch = async (s: Shop) => {
    try {
      setPitch(await offlineApi.pitch(clientId, s.find_id));
    } catch (e) {
      toast({ title: "Could not build the pitch", message: errorText(e), tone: "waiting" });
    }
  };

  const shops = data?.shops ?? [];
  return (
    <div className="space-y-4">
      <Card padding="md" className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
        <TextField label="Area" placeholder="Sector 17, Chandigarh" value={area} onChange={(e) => setArea(e.target.value)} />
        <TextField label="Category" placeholder="grocery, clinic, restaurant" value={category} onChange={(e) => setCategory(e.target.value)} />
        <Button icon={Search} disabled={busy || !area.trim() || !category.trim()} onClick={() => void find()}>{busy ? "Searching..." : "Find shops"}</Button>
      </Card>
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && shops.length === 0 && <EmptyState icon={Store} title="No shops yet" description="Search an area and category. Shops with no website, few reviews or no online ordering score highest." />}
      {shops.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-[var(--gtm-muted)]">{picked.size} picked</span>
          <Button size="sm" icon={Navigation} disabled={picked.size === 0} onClick={() => void plan()}>Plan visit route</Button>
          <Button size="sm" variant="secondary" icon={MapPin} disabled={picked.size === 0} onClick={() => void addVisits()}>Add to visit list</Button>
          <Button size="sm" variant="ghost" onClick={() => setPicked(new Set(shops.filter((s) => s.status === "qualified").map((s) => s.find_id)))}>Pick good fits</Button>
        </div>
      )}
      {route && (
        <Card padding="md" className="space-y-2 print:shadow-none">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">Visit route: {route.stops.length} stops, about {route.total_km} km</h3>
            <div className="flex gap-2">
              {route.maps_url && (
                <a className="text-xs font-semibold text-[var(--gtm-ink)] underline" href={route.maps_url} target="_blank" rel="noreferrer">Open in Google Maps</a>
              )}
              <Button size="sm" variant="ghost" onClick={() => window.print()}>Print</Button>
            </div>
          </div>
          <ol className="space-y-1 text-xs text-[var(--gtm-ink)]">
            {route.stops.map((s) => (
              <li key={s.find_id}>
                {s.stop}. <span className="font-semibold">{s.name}</span> | {s.address || s.area} {s.phone ? `| ${s.phone}` : ""} {s.leg_km != null ? `| ${s.leg_km} km` : ""}
              </li>
            ))}
          </ol>
          <p className="text-xs text-[var(--gtm-muted)]">{route.note}</p>
        </Card>
      )}
      <ul className="space-y-2">
        {shops.map((s) => (
          <li key={s.find_id}>
            <Card padding="md" className="flex items-start gap-3">
              <input
                type="checkbox"
                aria-label={`Pick ${s.name}`}
                className="mt-1 h-5 w-5 shrink-0"
                checked={picked.has(s.find_id)}
                onChange={(e) => {
                  const next = new Set(picked);
                  if (e.target.checked) next.add(s.find_id);
                  else next.delete(s.find_id);
                  setPicked(next);
                }}
              />
              <div className="min-w-0 flex-1 space-y-1">
                <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">{s.name}</h3>
                <p className="text-xs text-[var(--gtm-muted)]">{s.category} | {s.address || s.area} {s.phone ? `| ${s.phone}` : ""}</p>
                <div className="flex flex-wrap gap-1">
                  <ScorePill score={s.score} />
                  {s.visit_status && <StatusPill tone="neutral" size="sm">Visit: {s.visit_status.replace(/_/g, " ")}</StatusPill>}
                  <TruthChips origin={s.origin} aiMode={s.ai_mode} sendMode={s.send_mode} />
                </div>
                <p className="text-xs text-[var(--gtm-ink)]">{s.reasons.join(" ")}</p>
                <Button size="sm" variant="ghost" onClick={() => void openPitch(s)}>1-page pitch</Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      <ModalForm open={pitch !== null} onClose={() => setPitch(null)} title={pitch ? `Pitch: ${pitch.name}` : "Pitch"} submitLabel="Copy pitch" onSubmit={async () => {
        if (pitch) toast({ title: (await copyToClipboard(pitch.text)) ? "Pitch copied" : "Copy failed" });
      }}>
        <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap text-xs text-[var(--gtm-ink)]">{pitch?.text}</pre>
      </ModalForm>
    </div>
  );
}

// ---------------------------------------------------------------- Visit log


const VISIT_TONE: Record<VisitStatus, StatusTone> = {
  planned: "neutral",
  visited: "neutral",
  interested: "done",
  follow_up: "waiting",
  not_interested: "neutral",
  won: "done",
};

export function VisitsTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const [filter, setFilter] = useState("all");
  const { data, error, loading, reload } = useLoad(() => offlineApi.visits(clientId, filter), [clientId, filter, refreshKey]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ shop_name: "", area: "", phone: "", status: "visited" as VisitStatus, follow_up_date: "", notes: "" });
  const [wa, setWa] = useState<{ link: string; text: string } | null>(null);

  const save = async (fn: () => Promise<unknown>, title: string) => {
    try {
      await fn();
      toast({ title, tone: "done" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not save", message: errorText(e), tone: "waiting" });
    }
  };

  const buildWa = async (v: Visit) => {
    try {
      const res = await offlineApi.whatsappLink(clientId, v.id);
      setWa({ link: res.wa_link, text: res.text });
    } catch (e) {
      toast({ title: "No WhatsApp link", message: errorText(e), tone: "waiting" });
    }
  };

  const visits = data?.visits ?? [];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="visit-filter">Show</label>
        <select id="visit-filter" className={cx(SELECT_CLASS, "w-auto")} value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="all">All visits</option>
          <option value="due">Follow-up due</option>
          <option value="planned">Planned</option>
          <option value="interested">Interested</option>
          <option value="follow_up">Follow up</option>
        </select>
        <Button size="sm" icon={Plus} onClick={() => setOpen(true)}>Log a walk-in visit</Button>
      </div>
      {data?.counts && (
        <p className="text-xs text-[var(--gtm-muted)]">
          {data.counts.total ?? 0} visits | {data.counts.interested ?? 0} interested | {data.counts.follow_up_due ?? 0} follow-ups due | {data.counts.deals ?? 0} deals
        </p>
      )}
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && visits.length === 0 && <EmptyState icon={MapPin} title="No visits yet" description="Add shops from Local Shops, or log a walk-in visit from your phone." />}
      <ul className="space-y-2">
        {visits.map((v) => (
          <li key={v.id}>
            <Card padding="md" className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">{v.shop_name}</h3>
                <StatusPill tone={VISIT_TONE[v.status]} size="sm">{v.status_label}</StatusPill>
                {v.follow_up_due && <StatusPill tone="waiting" size="sm">Follow-up due</StatusPill>}
                {v.deal_id && <StatusPill tone="done" size="sm">Deal #{v.deal_id} {v.deal_stage ?? ""}</StatusPill>}
                <TruthChips origin={v.origin} sendMode={v.send_mode} />
              </div>
              <p className="text-xs text-[var(--gtm-muted)]">{v.area} {v.phone ? `| ${v.phone}` : "| no phone"} {v.follow_up_date ? `| follow up ${v.follow_up_date}` : ""}</p>
              <div className="grid gap-2 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor={`vs-${v.id}`}>Result</label>
                  <select
                    id={`vs-${v.id}`}
                    className={SELECT_CLASS}
                    value={v.status}
                    onChange={(e) => void save(() => offlineApi.updateVisit(clientId, v.id, { status: e.target.value as VisitStatus }), "Visit updated")}
                  >
                    {(data?.statuses ?? []).filter((s) => s !== "won" || v.deal_id).map((s) => (
                      <option key={s} value={s}>{s.replace(/_/g, " ")}</option>
                    ))}
                  </select>
                </div>
                <TextField
                  label="Follow-up date"
                  type="date"
                  defaultValue={v.follow_up_date}
                  onBlur={(e) => {
                    if (e.target.value !== v.follow_up_date) void save(() => offlineApi.updateVisit(clientId, v.id, { follow_up_date: e.target.value }), "Follow-up date saved");
                  }}
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" icon={MessageCircle} disabled={!v.phone} onClick={() => void buildWa(v)}>WhatsApp follow-up link</Button>
                {!v.deal_id && (v.status === "interested" || v.status === "follow_up" || v.status === "visited") && (
                  <Button size="sm" icon={Handshake} onClick={() => void save(() => offlineApi.visitToDeal(clientId, v.id), "Deal created in Deals")}>Turn into a deal</Button>
                )}
              </div>
              {v.notes && <details className="text-xs text-[var(--gtm-muted)]"><summary>Notes</summary><pre className="whitespace-pre-wrap">{v.notes}</pre></details>}
            </Card>
          </li>
        ))}
      </ul>
      <ModalForm
        open={open}
        onClose={() => setOpen(false)}
        title="Log a walk-in visit"
        submitLabel="Save visit"
        submitDisabled={!form.shop_name.trim()}
        onSubmit={() => {
          setOpen(false);
          void save(() => offlineApi.logVisit(clientId, form), "Visit logged");
          setForm({ shop_name: "", area: "", phone: "", status: "visited", follow_up_date: "", notes: "" });
        }}
      >
        <div className="space-y-3">
          <TextField label="Shop name" value={form.shop_name} onChange={(e) => setForm({ ...form, shop_name: e.target.value })} />
          <TextField label="Area" value={form.area} onChange={(e) => setForm({ ...form, area: e.target.value })} />
          <TextField label="Phone or WhatsApp" inputMode="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
          <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="new-visit-status">Result</label>
          <select id="new-visit-status" className={SELECT_CLASS} value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value as VisitStatus })}>
            <option value="visited">Visited</option>
            <option value="interested">Interested</option>
            <option value="follow_up">Follow up</option>
            <option value="not_interested">Not interested</option>
          </select>
          <TextField label="Follow-up date" type="date" value={form.follow_up_date} onChange={(e) => setForm({ ...form, follow_up_date: e.target.value })} />
          <TextField label="Notes" multiline rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
        </div>
      </ModalForm>
      <ModalForm open={wa !== null} onClose={() => setWa(null)} title="WhatsApp follow-up" description="Open the link on your phone and press send yourself. The tool never sends WhatsApp messages.">
        <div className="space-y-3">
          <p className="whitespace-pre-wrap rounded-2xl border border-[var(--gtm-hairline)] p-3 text-xs text-[var(--gtm-ink)]">{wa?.text}</p>
          {wa && (
            <a className="inline-flex items-center rounded-full bg-[var(--gtm-obsidian)] px-4 py-2 text-sm font-semibold text-white dark:text-slate-950" href={wa.link} target="_blank" rel="noreferrer">
              Open WhatsApp
            </a>
          )}
        </div>
      </ModalForm>
    </div>
  );
}

// ---------------------------------------------------------------- Referrals


const REWARD_TONE: Record<RewardStatus, StatusTone> = { pending: "waiting", approved: "neutral", paid: "done", rejected: "neutral" };

export function ReferralsTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { data, error, reload } = useLoad(() => offlineApi.referrals(clientId), [clientId, refreshKey]);
  const [codeForm, setCodeForm] = useState({ referrer_name: "", referrer_kind: "client", reward_inr: "" });
  const [leadForm, setLeadForm] = useState({ code: "", name: "", company: "", phone: "" });
  const [payFor, setPayFor] = useState<Reward | null>(null);
  const [payRef, setPayRef] = useState("");

  const run = async (fn: () => Promise<unknown>, title: string) => {
    try {
      await fn();
      toast({ title, tone: "done" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not save", message: errorText(e), tone: "waiting" });
    }
  };

  const codes: ReferralCode[] = data?.codes ?? [];
  const leads: ReferredLead[] = data?.leads ?? [];
  const rewards: Reward[] = data?.rewards ?? [];
  const t = data?.ledger_totals;
  return (
    <div className="space-y-4">
      {error && <Notice tone="warning">{error}</Notice>}
      <div className="grid gap-3 sm:grid-cols-4">
        {(["pending", "approved", "paid", "rejected"] as RewardStatus[]).map((s) => (
          <Card key={s} padding="md">
            <p className="text-xs capitalize text-[var(--gtm-muted)]">Rewards {s}</p>
            <p className="text-lg font-semibold text-[var(--gtm-ink)]">{rupees(t?.[s] ?? 0)}</p>
          </Card>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card padding="md" className="space-y-3">
          <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">New referral code</h3>
          <TextField label="Who is referring" value={codeForm.referrer_name} onChange={(e) => setCodeForm({ ...codeForm, referrer_name: e.target.value })} />
          <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="ref-kind">Type</label>
          <select id="ref-kind" className={SELECT_CLASS} value={codeForm.referrer_kind} onChange={(e) => setCodeForm({ ...codeForm, referrer_kind: e.target.value })}>
            <option value="client">Client</option>
            <option value="partner">Partner</option>
            <option value="friend">Friend</option>
            <option value="team">Team</option>
          </select>
          <TextField label="Reward in Rs (empty = default)" inputMode="numeric" value={codeForm.reward_inr} onChange={(e) => setCodeForm({ ...codeForm, reward_inr: e.target.value })} />
          <Button size="sm" icon={Plus} disabled={!codeForm.referrer_name.trim()} onClick={() => void run(() => offlineApi.createCode(clientId, { ...codeForm, reward_inr: codeForm.reward_inr ? Number(codeForm.reward_inr) : null }), "Referral code created")}>
            Create code
          </Button>
        </Card>
        <Card padding="md" className="space-y-3">
          <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">Register a referred lead</h3>
          <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="ref-code">Code</label>
          <select id="ref-code" className={SELECT_CLASS} value={leadForm.code} onChange={(e) => setLeadForm({ ...leadForm, code: e.target.value })}>
            <option value="">Pick a code</option>
            {codes.map((c) => (
              <option key={c.id} value={c.code}>{c.code} ({c.referrer_name})</option>
            ))}
          </select>
          <TextField label="Name" value={leadForm.name} onChange={(e) => setLeadForm({ ...leadForm, name: e.target.value })} />
          <TextField label="Company" value={leadForm.company} onChange={(e) => setLeadForm({ ...leadForm, company: e.target.value })} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" icon={Plus} disabled={!leadForm.code} onClick={() => void run(() => offlineApi.addReferredLead(clientId, leadForm), "Referred lead added")}>Add lead</Button>
            <Button size="sm" variant="secondary" onClick={() => void run(() => offlineApi.syncReferrals(clientId), "Inbound leads with a referral code linked")}>Link inbound leads</Button>
          </div>
        </Card>
      </div>
      <Card padding="md" className="space-y-2">
        <h3 className={H}>Codes</h3>
        {codes.length === 0 && <p className="text-xs text-[var(--gtm-muted)]">No codes yet.</p>}
        <ul className="space-y-2">
          {codes.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-2 text-xs text-[var(--gtm-ink)]">
              <span className="font-semibold">{c.code}</span>
              <span>{c.referrer_name} ({c.referrer_kind})</span>
              <span>{c.leads} leads, {c.won} won</span>
              <span>Reward {rupees(c.reward_inr)}</span>
              <Button size="sm" variant="ghost" icon={Copy} onClick={async () => toast({ title: (await copyToClipboard(c.link)) ? "Referral link copied" : "Copy failed" })}>Copy link</Button>
            </li>
          ))}
        </ul>
      </Card>
      <Card padding="md" className="space-y-2">
        <h3 className={H}>Referred leads</h3>
        {leads.length === 0 && <p className="text-xs text-[var(--gtm-muted)]">No referred leads yet.</p>}
        <ul className="space-y-2">
          {leads.map((l) => (
            <li key={l.id} className="flex flex-wrap items-center gap-2 text-xs text-[var(--gtm-ink)]">
              <span className="font-semibold">{l.name || l.company}</span>
              <span>{l.company}</span>
              <span>via {l.code} ({l.source})</span>
              <StatusPill tone={l.status === "won" ? "done" : "neutral"} size="sm">{l.status === "won" ? "Became a client" : "New"}</StatusPill>
              {l.status !== "won" && <Button size="sm" variant="secondary" onClick={() => void run(() => offlineApi.referralWon(clientId, l.id), "Reward added as pending")}>Became a client</Button>}
            </li>
          ))}
        </ul>
      </Card>
      <Card padding="md" className="space-y-2">
        <h3 className={H}>Reward ledger (a person approves and pays every reward)</h3>
        {rewards.length === 0 && <p className="text-xs text-[var(--gtm-muted)]">No rewards yet.</p>}
        <ul className="space-y-2">
          {rewards.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2 text-xs text-[var(--gtm-ink)]">
              <span className="font-semibold">{r.referrer_name}</span>
              <span>{rupees(r.amount_inr)}</span>
              <StatusPill tone={REWARD_TONE[r.status]} size="sm">{r.status}</StatusPill>
              {r.paid_reference && <span>Ref {r.paid_reference}</span>}
              {r.status === "pending" && (
                <>
                  <Button size="sm" onClick={() => void run(() => offlineApi.setRewardStatus(clientId, r.id, { status: "approved" }), "Reward approved")}>Approve</Button>
                  <Button size="sm" variant="ghost" onClick={() => void run(() => offlineApi.setRewardStatus(clientId, r.id, { status: "rejected" }), "Reward rejected")}>Reject</Button>
                </>
              )}
              {r.status === "approved" && <Button size="sm" onClick={() => setPayFor(r)}>Mark paid</Button>}
            </li>
          ))}
        </ul>
      </Card>
      <ModalForm
        open={payFor !== null}
        onClose={() => setPayFor(null)}
        title="Mark reward paid"
        description="Pay the reward outside the tool first (UPI or bank), then enter the payment reference."
        submitLabel="Mark paid"
        submitDisabled={!payRef.trim()}
        onSubmit={() => {
          const r = payFor;
          setPayFor(null);
          if (r) void run(() => offlineApi.setRewardStatus(clientId, r.id, { status: "paid", paid_reference: payRef }), "Reward marked paid");
          setPayRef("");
        }}
      >
        <TextField label="Payment reference" value={payRef} onChange={(e) => setPayRef(e.target.value)} />
      </ModalForm>
    </div>
  );
}

// ---------------------------------------------------------------- Agency partners


export function AgenciesTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { data, error, loading, reload } = useLoad(() => offlineApi.agencies(clientId), [clientId, refreshKey]);
  const [area, setArea] = useState("");
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<Set<number>>(new Set());

  const find = async () => {
    setBusy(true);
    try {
      const res = await offlineApi.findAgencies(clientId, area);
      toast({ title: "Partner search finished", message: res.warnings[0] ?? res.summary, tone: "done" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Partner search failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const toOutbound = async () => {
    try {
      const res = await offlineApi.agenciesToOutbound(clientId, [...picked]);
      toast({ title: `${res.created.length} added to Outbound`, message: res.note, tone: "done" });
      setPicked(new Set());
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not add to Outbound", message: errorText(e), tone: "waiting" });
    }
  };

  const agencies: Agency[] = data?.agencies ?? [];
  return (
    <div className="space-y-4">
      <Notice>Partner Finder lists marketing agencies whose clients often need a website or app partner (20% revenue share). Picked agencies go to Outbound as leads for review; nothing is sent.</Notice>
      <Card padding="md" className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
        <TextField label="Area" placeholder="Chandigarh" value={area} onChange={(e) => setArea(e.target.value)} />
        <Button icon={Search} disabled={busy || !area.trim()} onClick={() => void find()}>{busy ? "Searching..." : "Find agencies"}</Button>
      </Card>
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && agencies.length === 0 && <EmptyState icon={Building2} title="No agencies yet" description="Search an area to list marketing agencies that could refer website and app work." />}
      {agencies.length > 0 && (
        <Button size="sm" icon={Handshake} disabled={picked.size === 0} onClick={() => void toOutbound()}>Add {picked.size || ""} to Outbound</Button>
      )}
      <ul className="space-y-2">
        {agencies.map((a) => (
          <li key={a.find_id}>
            <Card padding="md" className="flex items-start gap-3">
              <input
                type="checkbox"
                aria-label={`Pick ${a.name}`}
                className="mt-1 h-5 w-5 shrink-0"
                disabled={Boolean(a.outbound_lead_id)}
                checked={picked.has(a.find_id)}
                onChange={(e) => {
                  const next = new Set(picked);
                  if (e.target.checked) next.add(a.find_id);
                  else next.delete(a.find_id);
                  setPicked(next);
                }}
              />
              <div className="min-w-0 flex-1 space-y-1">
                <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">{a.name}</h3>
                <p className="text-xs text-[var(--gtm-muted)]">{a.address || a.area} | {a.services.join(", ") || "services not listed"}</p>
                <div className="flex flex-wrap gap-1">
                  <ScorePill score={a.score} />
                  {a.outbound_lead_id && <StatusPill tone="done" size="sm">In Outbound ({a.outbound_status})</StatusPill>}
                  <TruthChips origin={a.origin} sendMode={a.send_mode} />
                </div>
                <p className="text-xs text-[var(--gtm-ink)]">{a.reasons.join(" ")}</p>
                {a.website && (
                  <a className="text-xs font-semibold text-[var(--gtm-ink)] underline" href={a.website} target="_blank" rel="noreferrer">Website</a>
                )}
              </div>
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}
