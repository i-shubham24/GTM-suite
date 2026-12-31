"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, ClipboardList, FileText, Gavel, Plus, Search, Trophy, Upload } from "lucide-react";
import { Button, Card, EmptyState, ModalForm, StatusPill, TextField, cx, type StatusTone } from "@/components/ui";
import { copyToClipboard, errorText, Notice, ScorePill, SELECT_CLASS, TruthChips, type PushToast } from "@/components/jobs/shared";
import tendersApi, { deadlineText, inr, type Bid, type BidView, type PricingBucket, type RuleStatus, type VaultDocument } from "./tendersApi";

export interface TabProps {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  skipReasons?: string[];
}

const RULE_TONE: Record<RuleStatus, StatusTone> = { pass: "done", fail: "danger", unknown: "neutral" };
const RULE_TEXT: Record<RuleStatus, string> = { pass: "Pass", fail: "Fail", unknown: "Unknown" };
const STATUS_TEXT: Record<string, string> = {
  found: "Found",
  qualified: "Read",
  drafted: "Read",
  in_inbox: "Waiting for Bid or Skip",
  approved: "Bid: preparing",
  handed_off: "Bid: preparing",
  sent: "Submitted by hand",
  replied: "Submitted by hand",
  won: "Won",
  lost: "Lost",
  rejected: "Skipped by Ops",
  skipped: "Low score",
};

function ruleLabel(rule: string): string {
  return rule.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function useBids(clientId: string, view: BidView, refreshKey: number) {
  const [bids, setBids] = useState<Bid[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    try {
      setBids((await tendersApi.bids(clientId, view)).bids);
      setError("");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, [clientId, view]);
  useEffect(() => {
    void load();
  }, [load, refreshKey]);
  return { bids, loading, error, reload: load };
}

function DeadlinePill({ bid }: { bid: Bid }) {
  const tone: StatusTone = bid.overdue ? "danger" : bid.closed ? "neutral" : bid.days_left != null && bid.days_left <= 3 ? "waiting" : "neutral";
  return (
    <StatusPill tone={tone} size="sm">
      {bid.overdue ? "Overdue: " : ""}
      {deadlineText(bid)}
    </StatusPill>
  );
}

function BidHeader({ bid }: { bid: Bid }) {
  return (
    <div className="min-w-0 space-y-1">
      <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--gtm-muted)]">
        <span className="font-semibold text-[var(--gtm-ink)]">{bid.bid_number}</span>
        <span>{bid.platform_label}</span>
        {bid.state && <span>{bid.state}</span>}
      </div>
      <h3 className="text-sm font-semibold leading-snug text-[var(--gtm-ink)]">{bid.title}</h3>
      <p className="text-xs text-[var(--gtm-muted)]">
        {bid.organisation || bid.ministry || "Buyer not given"} | Value {inr(bid.estimated_value_inr)} | EMD {inr(bid.emd_inr)}
      </p>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <DeadlinePill bid={bid} />
        <ScorePill score={bid.score} />
        {bid.suggestion_label && (
          <StatusPill tone={bid.suggestion === "bid" ? "done" : bid.suggestion === "no_bid" ? "danger" : "neutral"} size="sm">
            Suggestion: {bid.suggestion_label}
          </StatusPill>
        )}
        <StatusPill tone="neutral" size="sm">{STATUS_TEXT[bid.status] ?? bid.status}</StatusPill>
        <TruthChips origin={bid.origin} aiMode={bid.ai_mode} sendMode={bid.send_mode} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Found Bids


export function FoundBidsTab({ clientId, toast, refreshKey, onChanged, skipReasons = [] }: TabProps) {
  const [view, setView] = useState<BidView>("open");
  const { bids, loading, error, reload } = useBids(clientId, view, refreshKey);
  const [busy, setBusy] = useState<number | null>(null);
  const [skipFor, setSkipFor] = useState<Bid | null>(null);
  const [skipReason, setSkipReason] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState({ bid_number: "", title: "", deadline: "", text: "" });

  const act = async (bid: Bid, fn: () => Promise<{ bid: Bid }>, title: string) => {
    setBusy(bid.find_id);
    try {
      await fn();
      toast({ title, tone: "done" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not save", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(null);
    }
  };

  const addBid = async () => {
    try {
      const res = await tendersApi.addBid(clientId, form);
      toast({ title: "Bid added", message: res.warnings[0] ?? "Read and checked against the vault.", tone: "done" });
      setAddOpen(false);
      setForm({ bid_number: "", title: "", deadline: "", text: "" });
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not add the bid", message: errorText(e), tone: "waiting" });
    }
  };

  const views: { id: BidView; label: string }[] = [
    { id: "open", label: "Open" },
    { id: "decide", label: "Bid or Skip" },
    { id: "skipped", label: "Skipped" },
    { id: "all", label: "All" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="tender-view">Show</label>
        <select id="tender-view" className={cx(SELECT_CLASS, "w-auto")} value={view} onChange={(e) => setView(e.target.value as BidView)}>
          {views.map((v) => (
            <option key={v.id} value={v.id}>{v.label}</option>
          ))}
        </select>
        <Button size="sm" variant="secondary" icon={Plus} onClick={() => setAddOpen(true)}>Add a bid by hand</Button>
      </div>
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && bids.length === 0 && (
        <EmptyState
          icon={Search}
          title="No bids here yet"
          description="Pull GeM and CPPP to list bids that match your keywords, states and value range."
          steps={["Set keywords and value range in Settings below", "Press Pull bids now", "Decide Bid or Skip for each bid"]}
        />
      )}
      <ul className="space-y-3">
        {bids.map((bid) => (
          <li key={bid.find_id}>
            <Card padding="md" className="space-y-3">
              <BidHeader bid={bid} />
              {bid.reasons.length > 0 && (
                <ul className="list-disc space-y-0.5 pl-5 text-xs text-[var(--gtm-ink)]">
                  {bid.reasons.slice(0, 6).map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              )}
              <div className="flex flex-wrap gap-2">
                {bid.status === "in_inbox" && (
                  <>
                    <Button size="sm" icon={Gavel} disabled={busy === bid.find_id} onClick={() => void act(bid, () => tendersApi.decideBid(clientId, bid.find_id), "Bid chosen: bid pack ready")}>
                      Bid
                    </Button>
                    <Button size="sm" variant="secondary" disabled={busy === bid.find_id} onClick={() => { setSkipFor(bid); setSkipReason(skipReasons[0] ?? ""); }}>
                      Skip
                    </Button>
                  </>
                )}
                {bid.status === "skipped" && (
                  <Button size="sm" variant="secondary" disabled={busy === bid.find_id} onClick={() => void act(bid, () => tendersApi.bidAnyway(clientId, bid.find_id), "Queued for Bid or Skip")}>
                    Look at it anyway
                  </Button>
                )}
                {bid.url && (
                  <a className="inline-flex items-center rounded-full px-3 py-1.5 text-xs font-semibold text-[var(--gtm-ink)] underline" href={bid.url} target="_blank" rel="noreferrer">
                    Open on {bid.platform_label}
                  </a>
                )}
              </div>
              {bid.skip_reason && <p className="text-xs text-[var(--gtm-muted)]">Skipped: {bid.skip_reason}</p>}
            </Card>
          </li>
        ))}
      </ul>

      <ModalForm
        open={skipFor !== null}
        onClose={() => setSkipFor(null)}
        title="Skip this bid"
        description="The reason trains the bid score. Nothing is sent to GeM."
        submitLabel="Skip bid"
        submitDisabled={!skipReason}
        onSubmit={() => {
          const bid = skipFor;
          setSkipFor(null);
          if (bid) void act(bid, () => tendersApi.skipBid(clientId, bid.find_id, skipReason), "Bid skipped");
        }}
      >
        <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="skip-reason">Reason</label>
        <select id="skip-reason" className={SELECT_CLASS} value={skipReason} onChange={(e) => setSkipReason(e.target.value)}>
          {skipReasons.map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>
      </ModalForm>

      <ModalForm
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add a bid by hand"
        description="For a bid you found yourself. Paste the bid text to read it now, or attach the PDF later."
        submitLabel="Add bid"
        submitDisabled={!form.bid_number.trim()}
        onSubmit={() => void addBid()}
      >
        <div className="space-y-3">
          <TextField label="Bid number" placeholder="GEM/2026/B/1234567" value={form.bid_number} onChange={(e) => setForm({ ...form, bid_number: e.target.value })} />
          <TextField label="Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <TextField label="End date (IST)" placeholder="2027-01-20 15:00" value={form.deadline} onChange={(e) => setForm({ ...form, deadline: e.target.value })} />
          <TextField label="Bid text (optional)" multiline rows={5} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} />
        </div>
      </ModalForm>
    </div>
  );
}

// ---------------------------------------------------------------- Eligibility & Checklist


function readFileBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
}

export function EligibilityTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { bids, loading, error, reload } = useBids(clientId, "open", refreshKey);
  const [selected, setSelected] = useState<number | null>(null);
  const [pasted, setPasted] = useState("");
  const [busy, setBusy] = useState(false);
  const [docs, setDocs] = useState<VaultDocument[]>([]);
  const [doc, setDoc] = useState({ doc_type: "turnover", label: "", turnover_inr: "", years_experience: "" });

  const loadVault = useCallback(async () => {
    try {
      setDocs((await tendersApi.vault(clientId)).documents);
    } catch {
      setDocs([]);
    }
  }, [clientId]);
  useEffect(() => {
    void loadVault();
  }, [loadVault, refreshKey]);

  const bid = useMemo(() => bids.find((b) => b.find_id === selected) ?? bids[0] ?? null, [bids, selected]);

  const attach = async (body: { text?: string; pdf_base64?: string }) => {
    if (!bid) return;
    setBusy(true);
    try {
      const res = await tendersApi.attach(clientId, bid.find_id, body);
      toast({ title: "Bid read again", message: res.warnings[0] ?? "Fields and vault check updated.", tone: "done" });
      setPasted("");
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not read the bid", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const addDoc = async () => {
    try {
      const res = await tendersApi.addVault(clientId, {
        doc_type: doc.doc_type,
        label: doc.label,
        turnover_inr: doc.turnover_inr ? Number(doc.turnover_inr) : null,
        years_experience: doc.years_experience ? Number(doc.years_experience) : null,
      });
      toast({ title: "Document added to the vault", message: `${res.rechecked_bids} open bid(s) checked again.`, tone: "done" });
      setDoc({ doc_type: doc.doc_type, label: "", turnover_inr: "", years_experience: "" });
      await loadVault();
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not add the document", message: errorText(e), tone: "waiting" });
    }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
      <div className="space-y-3">
        {error && <Notice tone="warning">{error}</Notice>}
        {!loading && bids.length === 0 && <EmptyState icon={ClipboardList} title="No open bids" description="Pull bids first; every new bid is read and checked straight away." />}
        <ul className="space-y-2" aria-label="Open bids">
          {bids.map((b) => (
            <li key={b.find_id}>
              <button
                type="button"
                onClick={() => setSelected(b.find_id)}
                className={cx(
                  "w-full rounded-2xl border px-4 py-3 text-left text-sm",
                  bid?.find_id === b.find_id ? "border-[var(--gtm-ink)] bg-[var(--gtm-glass-strong)]" : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)]",
                )}
              >
                <span className="block text-xs font-semibold text-[var(--gtm-ink)]">{b.bid_number}</span>
                <span className="line-clamp-2 block text-[var(--gtm-ink)]">{b.title}</span>
                <span className="mt-1 flex flex-wrap gap-1">
                  {b.vault_overall && <StatusPill tone={RULE_TONE[b.vault_overall]} size="sm">Overall: {RULE_TEXT[b.vault_overall]}</StatusPill>}
                  <DeadlinePill bid={b} />
                </span>
              </button>
            </li>
          ))}
        </ul>
        <Card padding="md" className="space-y-3">
          <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">Document vault</h3>
          <p className="text-xs text-[var(--gtm-muted)]">Rules show Unknown until the vault says otherwise. The tool never guesses.</p>
          <ul className="space-y-1 text-xs text-[var(--gtm-ink)]">
            {docs.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">{d.label}</span>
                <span className="text-[var(--gtm-muted)]">{d.doc_type}</span>
                {d.turnover_inr > 0 && <span>{inr(d.turnover_inr)}</span>}
                {d.years_experience > 0 && <span>{d.years_experience} years</span>}
                {!d.verified && <StatusPill tone="neutral" size="sm">Not verified</StatusPill>}
              </li>
            ))}
            {docs.length === 0 && <li className="text-[var(--gtm-muted)]">No documents yet.</li>}
          </ul>
          <div className="grid gap-2 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="vault-type">Type</label>
              <select id="vault-type" className={SELECT_CLASS} value={doc.doc_type} onChange={(e) => setDoc({ ...doc, doc_type: e.target.value })}>
                {["turnover", "experience", "work_order", "msme", "startup_india", "gst", "pan", "iso", "oem", "other"].map((t) => (
                  <option key={t} value={t}>{t.replace(/_/g, " ")}</option>
                ))}
              </select>
            </div>
            <TextField label="Name" placeholder="CA turnover certificate FY24" value={doc.label} onChange={(e) => setDoc({ ...doc, label: e.target.value })} />
            <TextField label="Turnover (Rs, optional)" inputMode="numeric" value={doc.turnover_inr} onChange={(e) => setDoc({ ...doc, turnover_inr: e.target.value })} />
            <TextField label="Years of experience (optional)" inputMode="numeric" value={doc.years_experience} onChange={(e) => setDoc({ ...doc, years_experience: e.target.value })} />
          </div>
          <Button size="sm" icon={Plus} disabled={!doc.label.trim()} onClick={() => void addDoc()}>Add to vault</Button>
        </Card>
      </div>

      {bid ? (
        <Card padding="md" className="space-y-4">
          <BidHeader bid={bid} />
          {bid.read_warnings.length > 0 && <Notice tone="warning">{bid.read_warnings.join(" ")}</Notice>}
          <section aria-label="Eligibility rules" className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Eligibility check</h4>
            <ul className="space-y-1.5">
              {bid.rules.map((r) => (
                <li key={r.rule} className="flex flex-wrap items-start gap-2 text-xs text-[var(--gtm-ink)]">
                  <StatusPill tone={RULE_TONE[r.status]} size="sm">{RULE_TEXT[r.status]}</StatusPill>
                  <span className="font-semibold">{ruleLabel(r.rule)}</span>
                  <span className="text-[var(--gtm-muted)]">
                    {r.required ? `Needs ${r.required}` : ""}
                    {r.have ? `; we have ${r.have}` : ""}
                    {r.reason ? ` (${r.reason})` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </section>
          <section aria-label="Fields read from the bid" className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Read from the bid (with page quotes)</h4>
            <ul className="space-y-2">
              {bid.fields.map((f) => (
                <li key={f.name} className="rounded-2xl border border-[var(--gtm-hairline)] px-3 py-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[var(--gtm-ink)]">{f.label}</span>
                    <span className="text-[var(--gtm-ink)]">{Array.isArray(f.value) ? f.value.join(", ") : String(f.value)}</span>
                    <StatusPill tone="neutral" size="sm">
                      {f.source === "regex" ? "Read by rule" : f.source === "ai" ? "Filled by AI (quoted)" : "From the bid list"}
                    </StatusPill>
                    {f.page != null && <span className="text-[var(--gtm-muted)]">Page {f.page}</span>}
                  </div>
                  {f.snippet && <blockquote className="mt-1 border-l-2 border-[var(--gtm-hairline)] pl-2 text-[var(--gtm-muted)]">{f.snippet}</blockquote>}
                </li>
              ))}
            </ul>
            {bid.missing_fields.length > 0 && <p className="text-xs text-[var(--gtm-muted)]">Not found in the bid: {bid.missing_fields.join(", ")}.</p>}
          </section>
          <section aria-label="Attach the bid document" className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Attach the bid PDF or paste the text</h4>
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-[var(--gtm-hairline)] px-4 py-2 text-xs font-semibold text-[var(--gtm-ink)]">
              <Upload className="h-4 w-4" aria-hidden />
              Choose PDF
              <input
                type="file"
                accept="application/pdf"
                className="sr-only"
                disabled={busy}
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (!file) return;
                  try {
                    await attach({ pdf_base64: await readFileBase64(file) });
                  } catch (err) {
                    toast({ title: "Could not read the file", message: errorText(err), tone: "waiting" });
                  }
                }}
              />
            </label>
            <TextField label="Bid text" multiline rows={4} value={pasted} onChange={(e) => setPasted(e.target.value)} placeholder="Paste the bid document text" />
            <Button size="sm" variant="secondary" icon={FileText} disabled={busy || !pasted.trim()} onClick={() => void attach({ text: pasted })}>
              {busy ? "Reading..." : "Read pasted text"}
            </Button>
          </section>
        </Card>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------- Bid Packs & Deadlines


export function BidPacksTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { bids, loading, error, reload } = useBids(clientId, "preparing", refreshKey);
  const [refFor, setRefFor] = useState<Bid | null>(null);
  const [ref, setRef] = useState("");
  const [price, setPrice] = useState("");
  const [remBusy, setRemBusy] = useState(false);

  const submit = async () => {
    const bid = refFor;
    if (!bid) return;
    setRefFor(null);
    try {
      await tendersApi.markSubmitted(clientId, bid.find_id, ref, price ? Number(price) : null);
      toast({ title: "Logged as submitted by hand", message: `Reference ${ref}`, tone: "done" });
      setRef("");
      setPrice("");
      onChanged();
      await reload();
    } catch (e) {
      toast({ title: "Could not log the submission", message: errorText(e), tone: "waiting" });
    }
  };

  const copyPack = async (bid: Bid) => {
    try {
      const res = await tendersApi.pack(clientId, bid.find_id);
      const ok = await copyToClipboard(res.text);
      toast({ title: ok ? "Bid pack copied" : "Copy failed", tone: ok ? "done" : "waiting" });
    } catch (e) {
      toast({ title: "Could not load the bid pack", message: errorText(e), tone: "waiting" });
    }
  };

  const runReminders = async () => {
    setRemBusy(true);
    try {
      const res = await tendersApi.runReminders(clientId);
      toast({ title: `${res.sent} reminder(s) sent`, message: res.overdue.length ? `Overdue: ${res.overdue.join(", ")}` : "No overdue bids.", tone: "done" });
      onChanged();
    } catch (e) {
      toast({ title: "Reminders failed", message: errorText(e), tone: "waiting" });
    } finally {
      setRemBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Notice>Submitting is always done by a person on GeM with a DSC. After you submit, paste the bid reference here. Reminders go to Telegram at 7, 3 and 1 day before the end date.</Notice>
      <Button size="sm" variant="secondary" disabled={remBusy} onClick={() => void runReminders()}>
        {remBusy ? "Checking..." : "Check deadline reminders now"}
      </Button>
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && bids.length === 0 && <EmptyState icon={Gavel} title="No bids being prepared" description="Choose Bid on a found bid to build its bid pack here." />}
      <ul className="space-y-3">
        {bids.map((bid) => (
          <li key={bid.find_id}>
            <Card padding="md" className="space-y-3">
              <BidHeader bid={bid} />
              {bid.reminders_sent.length > 0 && <p className="text-xs text-[var(--gtm-muted)]">Reminders logged: {bid.reminders_sent.join(", ")}</p>}
              {bid.bid_pack && (
                <div className="grid gap-3 md:grid-cols-2">
                  <section aria-label="Checklist">
                    <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Checklist</h4>
                    <ul className="space-y-1 text-xs text-[var(--gtm-ink)]">
                      {bid.bid_pack.checklist.map((c, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <StatusPill tone={c.status === "have" ? "done" : c.status === "missing" ? "danger" : "neutral"} size="sm">
                            {c.status === "have" ? "Have" : c.status === "missing" ? "Missing" : c.status === "check" ? "Check" : "To do"}
                          </StatusPill>
                          <span>{c.item}</span>
                        </li>
                      ))}
                    </ul>
                  </section>
                  <section aria-label="Technical outline and price sheet" className="space-y-2 text-xs text-[var(--gtm-ink)]">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Technical outline</h4>
                    <ol className="space-y-0.5">
                      {bid.bid_pack.technical_outline.map((l, i) => (
                        <li key={i}>{l}</li>
                      ))}
                    </ol>
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Price sheet (fill by hand)</h4>
                    <ul>
                      {bid.bid_pack.price_sheet.map((r, i) => (
                        <li key={i}>{r.line} | Qty {r.qty} | GST {r.gst_pct}% | Price: blank</li>
                      ))}
                    </ul>
                    <p className="text-[var(--gtm-muted)]">{bid.bid_pack.price_note}</p>
                    {bid.bid_pack.missing_documents.length > 0 && (
                      <p className="font-semibold">Missing documents: {bid.bid_pack.missing_documents.join(", ")}</p>
                    )}
                  </section>
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" icon={ClipboardList} onClick={() => void copyPack(bid)}>Copy bid pack</Button>
                <Button size="sm" icon={CheckCircle2} onClick={() => setRefFor(bid)}>I submitted on GeM</Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      <ModalForm
        open={refFor !== null}
        onClose={() => setRefFor(null)}
        title="Log the submission"
        description="Paste the reference GeM showed after you submitted. This records a manual send; nothing is sent by the tool."
        submitLabel="Log as submitted"
        submitDisabled={ref.trim().length < 3}
        onSubmit={() => void submit()}
      >
        <div className="space-y-3">
          <TextField label="Bid reference" value={ref} onChange={(e) => setRef(e.target.value)} />
          <TextField label="Our quoted price in Rs (optional)" inputMode="numeric" value={price} onChange={(e) => setPrice(e.target.value)} />
        </div>
      </ModalForm>
    </div>
  );
}

// ---------------------------------------------------------------- Results


export function ResultsTab({ clientId, toast, refreshKey, onChanged }: TabProps) {
  const { bids, loading, error, reload } = useBids(clientId, "submitted", refreshKey);
  const [pricing, setPricing] = useState<{ by_category: PricingBucket[]; total: PricingBucket } | null>(null);
  const [resFor, setResFor] = useState<Bid | null>(null);
  const [form, setForm] = useState({ result: "lost", l1_price_inr: "", winner: "", our_price_inr: "", our_rank: "" });

  const loadPricing = useCallback(async () => {
    try {
      setPricing(await tendersApi.pricing(clientId));
    } catch {
      setPricing(null);
    }
  }, [clientId]);
  useEffect(() => {
    void loadPricing();
  }, [loadPricing, refreshKey]);

  const save = async () => {
    const bid = resFor;
    if (!bid) return;
    setResFor(null);
    const num = (v: string) => (v.trim() ? Number(v) : null);
    try {
      await tendersApi.recordResult(clientId, bid.find_id, {
        result: form.result as "won" | "lost" | "cancelled",
        l1_price_inr: num(form.l1_price_inr),
        winner: form.winner,
        our_price_inr: num(form.our_price_inr),
        our_rank: num(form.our_rank),
      });
      toast({ title: "Result saved", tone: "done" });
      onChanged();
      await Promise.all([reload(), loadPricing()]);
    } catch (e) {
      toast({ title: "Could not save the result", message: errorText(e), tone: "waiting" });
    }
  };

  const t = pricing?.total;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-4">
        {[
          { label: "Results", value: t?.results ?? 0 },
          { label: "Won", value: t?.won ?? 0 },
          { label: "Win rate", value: t?.win_rate_pct != null ? `${t.win_rate_pct}%` : "Not enough data" },
          { label: "Average gap vs L1", value: t?.avg_gap_pct != null ? `${t.avg_gap_pct}%` : "Not enough data" },
        ].map((s) => (
          <Card key={s.label} padding="md">
            <p className="text-xs text-[var(--gtm-muted)]">{s.label}</p>
            <p className="text-lg font-semibold text-[var(--gtm-ink)]">{s.value}</p>
          </Card>
        ))}
      </div>
      {pricing && pricing.by_category.length > 0 && (
        <Card padding="md">
          <h3 className="mb-2 text-sm font-semibold text-[var(--gtm-ink)]">Price gap vs L1 by category (positive means we were more expensive)</h3>
          <ul className="space-y-1 text-xs text-[var(--gtm-ink)]">
            {pricing.by_category.map((c) => (
              <li key={c.category} className="flex flex-wrap gap-2">
                <span className="font-semibold">{c.category}</span>
                <span>{c.results} result(s)</span>
                <span>Won {c.won}</span>
                <span>Gap {c.avg_gap_pct != null ? `${c.avg_gap_pct}%` : "not priced"}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {error && <Notice tone="warning">{error}</Notice>}
      {!loading && bids.length === 0 && <EmptyState icon={Trophy} title="No submitted bids yet" description="Bids you log as submitted show here so you can enter the L1 price, winner and our rank." />}
      <ul className="space-y-3">
        {bids.map((bid) => (
          <li key={bid.find_id}>
            <Card padding="md" className="space-y-2">
              <BidHeader bid={bid} />
              <p className="text-xs text-[var(--gtm-muted)]">Reference: {bid.bid_reference || "not logged"}</p>
              {bid.result ? (
                <p className="text-xs text-[var(--gtm-ink)]">
                  {bid.result.result.toUpperCase()} | L1 {inr(bid.result.l1_price_inr)} | Winner {bid.result.winner || "not given"} | Our rank{" "}
                  {bid.result.our_rank ?? "not given"} | Gap {bid.result.gap_pct != null ? `${bid.result.gap_pct}%` : "not priced"}
                </p>
              ) : null}
              <Button size="sm" variant="secondary" onClick={() => { setResFor(bid); setForm({ result: bid.result?.result ?? "lost", l1_price_inr: "", winner: "", our_price_inr: "", our_rank: "" }); }}>
                {bid.result ? "Update result" : "Enter result"}
              </Button>
            </Card>
          </li>
        ))}
      </ul>
      <ModalForm open={resFor !== null} onClose={() => setResFor(null)} title="Bid result" submitLabel="Save result" onSubmit={() => void save()}>
        <div className="space-y-3">
          <label className="block text-xs font-semibold text-[var(--gtm-ink)]" htmlFor="result-kind">Result</label>
          <select id="result-kind" className={SELECT_CLASS} value={form.result} onChange={(e) => setForm({ ...form, result: e.target.value })}>
            <option value="won">Won</option>
            <option value="lost">Lost</option>
            <option value="cancelled">Cancelled</option>
          </select>
          <TextField label="L1 price (Rs)" inputMode="numeric" value={form.l1_price_inr} onChange={(e) => setForm({ ...form, l1_price_inr: e.target.value })} />
          <TextField label="Winner" value={form.winner} onChange={(e) => setForm({ ...form, winner: e.target.value })} />
          <TextField label="Our price (Rs)" inputMode="numeric" value={form.our_price_inr} onChange={(e) => setForm({ ...form, our_price_inr: e.target.value })} />
          <TextField label="Our rank (1 = L1)" inputMode="numeric" value={form.our_rank} onChange={(e) => setForm({ ...form, our_rank: e.target.value })} />
        </div>
      </ModalForm>
    </div>
  );
}
