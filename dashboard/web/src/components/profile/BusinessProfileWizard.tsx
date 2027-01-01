"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Plus, Save, Trash2 } from "lucide-react";
import { Button, Card, Panel, StatusPill, TextField, ToastViewport, useToasts } from "@/components/ui";
import {
  profileApi,
  type BusinessProfile,
  type BuyerQuestion,
  type CaseStudy,
  type Icp,
  type ProfileSections,
  type SectionId,
  type ServiceLine,
} from "./profileApi";

const STEPS: Array<{ id: SectionId; hint: string }> = [
  { id: "basics", hint: "Who we are, where we sell, and how buyers book a call." },
  { id: "services", hint: "What we sell and a price guide. Prices stay internal unless you allow sharing." },
  { id: "who", hint: "Who buys from us: their pains, our offer, and what they say when ready to buy." },
  { id: "proof", hint: "Real results with numbers. Only cases marked public are used in replies." },
  { id: "questions", hint: "The 10 questions buyers ask most, with the answer we approve." },
  { id: "rules", hint: "What the AI must never offer or say." },
];

const lines = (v: string[]) => v.join("\n");
const toList = (v: string) => v.split(/\n|,/).map((x) => x.trim()).filter(Boolean);

export default function BusinessProfileWizard({ clientId }: { clientId: string }) {
  const [profile, setProfile] = useState<BusinessProfile | null>(null);
  const [draft, setDraft] = useState<ProfileSections | null>(null);
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { toasts, push, dismiss } = useToasts(4000);

  const load = useCallback(async () => {
    setError("");
    try {
      const p = await profileApi.get(clientId);
      setProfile(p);
      setDraft(p.sections);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the profile.");
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load]);

  const current = STEPS[step];
  const serviceOptions = useMemo(() => (draft?.services.service_lines ?? []).map((s) => ({ id: s.id, name: s.name })), [draft]);

  function patch<K extends SectionId>(section: K, value: ProfileSections[K]) {
    setDraft((d) => (d ? { ...d, [section]: value } : d));
  }

  async function save(andNext = false) {
    if (!draft) return;
    setBusy(true);
    try {
      const p = await profileApi.save(clientId, current.id, draft[current.id]);
      setProfile(p);
      setDraft(p.sections);
      push({ title: "Saved", message: `${p.labels[current.id]} saved. Profile ${p.percent_complete}% complete.`, tone: "done" });
      if (andNext && step < STEPS.length - 1) setStep(step + 1);
    } catch (e) {
      push({ title: "Not saved", message: e instanceof Error ? e.message : "Save failed.", tone: "waiting" });
    } finally {
      setBusy(false);
    }
  }

  if (error) {
    return (
      <Panel title="Business Profile">
        <p className="text-sm text-[var(--gtm-muted)]">{error}</p>
        <Button className="mt-3" size="sm" onClick={() => void load()}>Try again</Button>
      </Panel>
    );
  }
  if (!profile || !draft) {
    return <Panel title="Business Profile"><p className="text-sm text-[var(--gtm-muted)]">Loading…</p></Panel>;
  }

  const missing = profile.missing[current.id] ?? [];

  return (
    <div className="space-y-5">
      <Panel
        title="Business Profile"
        subtitle="Everything the AI knows about this client. Every reply, proposal and email uses it, so fill it in carefully."
        actions={<StatusPill tone={profile.percent_complete === 100 ? "done" : "waiting"}>{profile.percent_complete}% complete</StatusPill>}
      >
        <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--gtm-hairline)]">
          <div className="h-full rounded-full bg-[var(--gtm-ink)] transition-all" style={{ width: `${profile.percent_complete}%` }} />
        </div>
        <ol className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
          {STEPS.map((s, i) => (
            <li key={s.id}>
              <button
                type="button"
                onClick={() => setStep(i)}
                className={`flex w-full items-center gap-2 rounded-2xl border px-3 py-2 text-left text-xs font-semibold transition ${
                  i === step ? "border-[var(--gtm-ink)] bg-[var(--gtm-glass-strong)]" : "border-[var(--gtm-hairline)] hover:border-slate-300"
                }`}
              >
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[10px] ${
                    profile.status[s.id] === "done" ? "bg-emerald-500 text-white" : "bg-[var(--gtm-hairline)] text-[var(--gtm-ink)]"
                  }`}
                >
                  {profile.status[s.id] === "done" ? <Check className="h-3 w-3" /> : i + 1}
                </span>
                <span className="min-w-0 truncate">{profile.labels[s.id]}</span>
              </button>
            </li>
          ))}
        </ol>
      </Panel>

      <Panel title={`${step + 1}. ${profile.labels[current.id]}`} subtitle={current.hint}>
        {missing.length > 0 && (
          <div className="mb-5 rounded-2xl border border-amber-300/60 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
            <p className="font-semibold">Still missing</p>
            <ul className="mt-1 list-disc pl-5">
              {missing.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </div>
        )}

        {current.id === "basics" && <BasicsStep value={draft.basics} onChange={(v) => patch("basics", v)} />}
        {current.id === "services" && <ServicesStep value={draft.services.service_lines} onChange={(v) => patch("services", { service_lines: v })} />}
        {current.id === "who" && <WhoStep value={draft.who.icps} onChange={(v) => patch("who", { icps: v })} />}
        {current.id === "proof" && (
          <ProofStep value={draft.proof.case_studies} services={serviceOptions} onChange={(v) => patch("proof", { case_studies: v })} />
        )}
        {current.id === "questions" && (
          <QuestionsStep value={draft.questions.buyer_questions} onChange={(v) => patch("questions", { buyer_questions: v })} />
        )}
        {current.id === "rules" && <RulesStep value={draft.rules} onChange={(v) => patch("rules", v)} />}

        <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--gtm-hairline)] pt-4">
          <Button variant="ghost" size="sm" icon={ArrowLeft} disabled={step === 0 || busy} onClick={() => setStep(step - 1)}>
            Back
          </Button>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" icon={Save} disabled={busy} onClick={() => void save(false)}>
              Save
            </Button>
            {step < STEPS.length - 1 && (
              <Button size="sm" icon={ArrowRight} disabled={busy} onClick={() => void save(true)}>
                Save and next
              </Button>
            )}
          </div>
        </div>
      </Panel>
      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}

// ----------------------------------------------------------------------------- steps

function BasicsStep({ value, onChange }: { value: ProfileSections["basics"]; onChange: (v: ProfileSections["basics"]) => void }) {
  const set = (k: keyof ProfileSections["basics"], v: string | string[]) => onChange({ ...value, [k]: v });
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <TextField label="Business name" value={value.name} onChange={(e) => set("name", e.target.value)} />
      <TextField label="What we sell, in a few words" value={value.product_name} onChange={(e) => set("product_name", e.target.value)} />
      <div className="md:col-span-2">
        <TextField label="One-line tagline" value={value.tagline} onChange={(e) => set("tagline", e.target.value)} />
      </div>
      <TextField label="Website" placeholder="https://" value={value.website_url} onChange={(e) => set("website_url", e.target.value)} />
      <TextField label="Portfolio" placeholder="https://" value={value.portfolio_url} onChange={(e) => set("portfolio_url", e.target.value)} />
      <TextField
        label="Booking link (Cal.com / Calendly)"
        hint="Replies only offer a call when this is set. The AI never invents a link."
        placeholder="https://cal.com/..."
        value={value.calendar_url}
        onChange={(e) => set("calendar_url", e.target.value)}
      />
      <TextField
        multiline
        rows={3}
        label="Sender names (one per line)"
        hint="Names replies may be signed with."
        value={lines(value.sender_names)}
        onChange={(e) => set("sender_names", toList(e.target.value))}
      />
      <div className="md:col-span-2">
        <TextField
          multiline
          rows={2}
          label="Target regions (comma or one per line)"
          value={lines(value.target_regions)}
          onChange={(e) => set("target_regions", toList(e.target.value))}
        />
      </div>
    </div>
  );
}

function ServicesStep({ value, onChange }: { value: ServiceLine[]; onChange: (v: ServiceLine[]) => void }) {
  const set = (i: number, p: Partial<ServiceLine>) => onChange(value.map((s, j) => (j === i ? { ...s, ...p } : s)));
  return (
    <div className="space-y-4">
      {value.map((s, i) => (
        <Card key={s.id || i} padding="md">
          <div className="grid gap-3 md:grid-cols-2">
            <TextField label="Service name" value={s.name} onChange={(e) => set(i, { name: e.target.value })} />
            <TextField label="How it is billed" placeholder="Monthly retainer / one-time project" value={s.billing_model} onChange={(e) => set(i, { billing_model: e.target.value })} />
            <div className="md:col-span-2">
              <TextField multiline rows={2} label="What the buyer gets" value={s.description} onChange={(e) => set(i, { description: e.target.value })} />
            </div>
            <TextField
              label="Price guide"
              placeholder="e.g. from $300/month, projects from $2,000"
              value={s.price_guide}
              onChange={(e) => set(i, { price_guide: e.target.value })}
            />
            <TextField label="Words buyers use (comma separated)" value={s.keywords.join(", ")} onChange={(e) => set(i, { keywords: toList(e.target.value) })} />
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={s.share_price} onChange={(e) => set(i, { share_price: e.target.checked })} />
              The AI may share this price guide when a buyer asks
            </label>
            <Button variant="ghost" size="sm" icon={Trash2} onClick={() => onChange(value.filter((_, j) => j !== i))}>
              Remove
            </Button>
          </div>
        </Card>
      ))}
      <Button
        variant="secondary"
        size="sm"
        icon={Plus}
        onClick={() => onChange([...value, { id: "", name: "", billing_model: "", description: "", keywords: [], price_guide: "", share_price: false }])}
      >
        Add service
      </Button>
    </div>
  );
}

function WhoStep({ value, onChange }: { value: Icp[]; onChange: (v: Icp[]) => void }) {
  const set = (i: number, p: Partial<Icp>) => onChange(value.map((s, j) => (j === i ? { ...s, ...p } : s)));
  return (
    <div className="space-y-4">
      {value.map((c, i) => (
        <Card key={c.id || i} padding="md">
          <div className="grid gap-3 md:grid-cols-2">
            <TextField label="Who they are" placeholder="e.g. Marketing agencies with 5-20 people" value={c.name} onChange={(e) => set(i, { name: e.target.value })} />
            <TextField label="Regions (comma separated)" value={c.regions.join(", ")} onChange={(e) => set(i, { regions: toList(e.target.value) })} />
            <TextField multiline rows={3} label="Their pains (one per line)" value={lines(c.pain_points)} onChange={(e) => set(i, { pain_points: toList(e.target.value) })} />
            <TextField
              multiline
              rows={3}
              label="What they say when ready to buy (one per line)"
              value={lines(c.buying_signals)}
              onChange={(e) => set(i, { buying_signals: toList(e.target.value) })}
            />
            <div className="md:col-span-2">
              <TextField label="Our offer to them" value={c.offer} onChange={(e) => set(i, { offer: e.target.value })} />
            </div>
          </div>
          <div className="mt-3 flex justify-end">
            <Button variant="ghost" size="sm" icon={Trash2} onClick={() => onChange(value.filter((_, j) => j !== i))}>
              Remove
            </Button>
          </div>
        </Card>
      ))}
      <Button
        variant="secondary"
        size="sm"
        icon={Plus}
        onClick={() => onChange([...value, { id: "", name: "", regions: [], pain_points: [], offer: "", buying_signals: [] }])}
      >
        Add customer type
      </Button>
    </div>
  );
}

function ProofStep({ value, services, onChange }: { value: CaseStudy[]; services: Array<{ id: string; name: string }>; onChange: (v: CaseStudy[]) => void }) {
  const set = (i: number, p: Partial<CaseStudy>) => onChange(value.map((s, j) => (j === i ? { ...s, ...p } : s)));
  return (
    <div className="space-y-4">
      {value.map((c, i) => (
        <Card key={c.id || i} padding="md">
          <div className="grid gap-3 md:grid-cols-2">
            <TextField label="Title" value={c.title} onChange={(e) => set(i, { title: e.target.value })} />
            <label className="space-y-1.5">
              <span className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Service</span>
              <select
                className="h-11 w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 text-sm"
                value={c.service_line}
                onChange={(e) => set(i, { service_line: e.target.value })}
              >
                <option value="">Pick a service</option>
                {services.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <TextField label="Client type" placeholder="e.g. UK e-commerce brand" value={c.client_archetype} onChange={(e) => set(i, { client_archetype: e.target.value })} />
            <TextField label="Result with a number" placeholder="e.g. load time 4.5s to 1.8s" value={c.outcome_metric} onChange={(e) => set(i, { outcome_metric: e.target.value })} />
            <TextField multiline rows={2} label="Problem" value={c.problem} onChange={(e) => set(i, { problem: e.target.value })} />
            <TextField multiline rows={2} label="What we did" value={c.solution} onChange={(e) => set(i, { solution: e.target.value })} />
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={c.approved_for_public} onChange={(e) => set(i, { approved_for_public: e.target.checked })} />
              Approved to mention in public replies
            </label>
            <Button variant="ghost" size="sm" icon={Trash2} onClick={() => onChange(value.filter((_, j) => j !== i))}>
              Remove
            </Button>
          </div>
        </Card>
      ))}
      <Button
        variant="secondary"
        size="sm"
        icon={Plus}
        onClick={() =>
          onChange([
            ...value,
            { id: "", title: "", service_line: services[0]?.id ?? "", client_archetype: "", problem: "", solution: "", outcome_metric: "", tags: [], approved_for_public: false },
          ])
        }
      >
        Add case study
      </Button>
    </div>
  );
}

function QuestionsStep({ value, onChange }: { value: BuyerQuestion[]; onChange: (v: BuyerQuestion[]) => void }) {
  const set = (i: number, p: Partial<BuyerQuestion>) => onChange(value.map((s, j) => (j === i ? { ...s, ...p } : s)));
  return (
    <div className="space-y-3">
      {value.map((q, i) => (
        <div key={i} className="grid gap-3 rounded-2xl border border-[var(--gtm-hairline)] p-3 md:grid-cols-[1fr_1.4fr_auto] md:items-start">
          <TextField label={`Question ${i + 1}`} value={q.question} onChange={(e) => set(i, { question: e.target.value })} />
          <TextField multiline rows={2} label="Approved answer" value={q.answer} onChange={(e) => set(i, { answer: e.target.value })} />
          <Button variant="ghost" size="sm" icon={Trash2} className="md:mt-6" onClick={() => onChange(value.filter((_, j) => j !== i))}>
            Remove
          </Button>
        </div>
      ))}
      {value.length < 30 && (
        <Button variant="secondary" size="sm" icon={Plus} onClick={() => onChange([...value, { question: "", answer: "" }])}>
          Add question
        </Button>
      )}
    </div>
  );
}

function RulesStep({ value, onChange }: { value: ProfileSections["rules"]; onChange: (v: ProfileSections["rules"]) => void }) {
  const set = (k: keyof ProfileSections["rules"], v: string | string[]) => onChange({ ...value, [k]: v });
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <TextField
        multiline
        rows={5}
        label="Never offer (one per line)"
        hint="Services, promises or deals the AI must never offer."
        value={lines(value.do_not_offer)}
        onChange={(e) => set("do_not_offer", toList(e.target.value))}
      />
      <TextField
        multiline
        rows={5}
        label="Banned phrases (one per line)"
        value={lines(value.banned_phrases)}
        onChange={(e) => set("banned_phrases", e.target.value.split("\n").map((x) => x.trim()).filter(Boolean))}
      />
      <div className="md:col-span-2">
        <TextField
          multiline
          rows={4}
          label="How we write (one rule per line)"
          value={lines(value.tone_rules)}
          onChange={(e) => set("tone_rules", e.target.value.split("\n").map((x) => x.trim()).filter(Boolean))}
        />
      </div>
      <label className="space-y-1.5">
        <span className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Links in replies</span>
        <select
          className="h-11 w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 text-sm"
          value={value.link_policy}
          onChange={(e) => set("link_policy", e.target.value)}
        >
          <option value="no_unsolicited_links">Only when the buyer asks</option>
          <option value="allowed">Allowed when helpful</option>
        </select>
      </label>
      <TextField label="How replies end (call to action)" value={value.cta_style} onChange={(e) => set("cta_style", e.target.value)} />
    </div>
  );
}
