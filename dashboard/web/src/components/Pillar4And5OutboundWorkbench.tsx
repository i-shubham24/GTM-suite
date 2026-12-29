"use client";

import { useState } from "react";
import { CheckCircle2, ClipboardCopy, Globe, Landmark, Mail, PhoneCall, Rss, Send, Sparkles, Upload } from "lucide-react";
import type { GeMTenderSavedItem, OutboundLeadItem, OutboundPackResponse } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface Pillar4And5OutboundWorkbenchProps {
  domain: "outbound" | "gem_portal";
  subOption: string;
  leads: OutboundLeadItem[];
  gemTenders: GeMTenderSavedItem[];
  busy: boolean;
  onNotify: (kind: "ok" | "err", text: string) => void;
  onNavigateSub: (sub: string) => void;
  onEnrichProspects: (
    prospects: Array<Record<string, string>>,
    fetchLiveSites: boolean
  ) => Promise<{
    qualified_count: number;
    prospects: Array<Record<string, unknown>>;
  }>;
  onEnrichCsv: (payload: {
    track: string;
    csv_text: string;
    fetch_live_sites: boolean;
  }) => Promise<{ imported_rows: number; qualified_count: number; prospects: Array<Record<string, unknown>> }>;
  onGeneratePack: (prospect: Record<string, unknown>) => Promise<OutboundPackResponse>;
  onPatchLead: (leadId: number, payload: { status?: string; promote_to_crm?: boolean }) => Promise<void>;
  onEvaluateGem: (
    tenders: Array<{ tender_id: string; title: string; department: string; deadline: string; scope?: string }>
  ) => Promise<void>;
  onDiscoverDomain?: (payload: { url: string; track: string; region: string; notes: string }) => Promise<void>;
  onSendEmail?: (payload: {
    recipient_email: string;
    subject: string;
    body_text: string;
  }) => Promise<{ sent_live: boolean; detail: string; mailto_url: string }>;
  onDiscoverGem?: (query: string) => Promise<void>;
}

export default function Pillar4And5OutboundWorkbench({
  domain,
  subOption,
  leads,
  gemTenders,
  busy,
  onNotify,
  onNavigateSub,
  onEnrichProspects,
  onEnrichCsv,
  onGeneratePack,
  onPatchLead,
  onEvaluateGem,
  onDiscoverDomain,
  onSendEmail,
  onDiscoverGem,
}: Pillar4And5OutboundWorkbenchProps) {
  const [gemDiscoverQuery, setGemDiscoverQuery] = useState("web portal software maintenance amc");
  // Single Prospect & CSV Importer state
  const [prospect, setProspect] = useState({
    company_name: "VertexOps UK",
    website: "https://vertexops.example",
    contact_name: "Maya Patel",
    contact_role: "Head of Operations",
    contact_email: "maya@vertexops.example",
    region: "UK",
    track: "cold_email",
    notes: "Hiring 3 operations coordinators; manual workflow handoffs across spreadsheets",
  });
  const [fetchLiveSites, setFetchLiveSites] = useState(false);
  const [csvText, setCsvText] = useState(
    "company_name,website,contact_email,region,notes\nNorthStar Freight,https://northstar.example,ops@northstar.example,US,Hiring ops analysts; slow SOP reporting\nApex Dental Group,https://apexdental.example,admin@apexdental.example,AU,Multi-clinic scheduling overload"
  );

  // Generated Email Sequence & Call Brief pack
  const [activeLead, setActiveLead] = useState<OutboundLeadItem | null>(null);
  const [activePack, setActivePack] = useState<OutboundPackResponse | null>(null);
  const [objectionTab, setObjectionTab] = useState("Already have a vendor");

  // GeM Tender form & calculator
  const [gemForm, setGemForm] = useState({
    tender_id: "GEM/2027/B/90412",
    title: "Web Portal Redesign & 3-Year Tech AMC Maintenance",
    department: "Digital Public Infrastructure Dept",
    deadline: "2027-02-15",
    scope: "Full stack citizen portal + WCAG compliance + 36-month AMC SLA",
  });
  const [bidValueInr, setBidValueInr] = useState(2400000);
  const [msmeExempt, setMsmeExempt] = useState(true);
  const [deliveryCostInr, setDeliveryCostInr] = useState(1450000);

  const generateFromLead = async (lead: OutboundLeadItem) => {
    setActiveLead(lead);
    const pack = await onGeneratePack({
      entity_id: lead.entity_id || "assignxperts",
      track: lead.track || "cold_email",
      company_name: lead.company_name,
      region: lead.region || "US",
      contact_name: "Operations Team",
      contact_role: "Head of Operations",
      contact_email: lead.contact_email || "",
      trigger_signals: [lead.audit_summary || "Manual workflow bottlenecks"],
      icp_score: lead.icp_score || 8,
    });
    setActivePack(pack);
    onNotify("ok", `Generated Claude email sequence + cold call brief for ${lead.company_name}.`);
  };

  if (domain === "outbound") {
    if (subOption === "scraping") {
      return (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100 inline-flex items-center gap-2">
                  <BrandLogo brand="email" size={22} />
                  Data Scraping -&gt; ICP with AI (AssignX)
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Gemini scores target accounts (1 to 10) using AssignXperts triggers or Agency 20% fit
                </p>
              </div>
              <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200">
                <Sparkles className="h-3.5 w-3.5" /> Gemini Audit
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <input
                value={prospect.company_name}
                onChange={(e) => setProspect({ ...prospect, company_name: e.target.value })}
                placeholder="Target Company"
                className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
              <input
                value={prospect.contact_email}
                onChange={(e) => setProspect({ ...prospect, contact_email: e.target.value })}
                placeholder="Contact Email"
                className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
              <GlassSelect
                value={prospect.track}
                onChange={(v) => setProspect({ ...prospect, track: v })}
                options={[
                  { value: "cold_email", label: "AssignX Outbound Email", brand: "email" },
                  { value: "cold_call", label: "AssignX Cold Call Track" },
                  { value: "offline_agency", label: "Agency 20% Partner", brand: "linkedin" },
                ]}
              />
              <GlassSelect
                value={prospect.region}
                onChange={(v) => setProspect({ ...prospect, region: v })}
                options={[
                  { value: "America", label: "America" },
                  { value: "UK", label: "UK" },
                  { value: "Canada", label: "Canada" },
                  { value: "Europe", label: "Europe" },
                  { value: "Australia", label: "Australia" },
                ]}
              />
            </div>

            <input
              value={prospect.website}
              onChange={(e) => setProspect({ ...prospect, website: e.target.value })}
              placeholder="Company Website (https://...)"
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs"
            />
            <textarea
              rows={2}
              value={prospect.notes}
              onChange={(e) => setProspect({ ...prospect, notes: e.target.value })}
              placeholder="Trigger signals / hiring cues"
              className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-3 text-xs"
            />

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <button
                type="button"
                onClick={() => setFetchLiveSites((v) => !v)}
                className="h-9 rounded-full glass-card px-3.5 text-xs font-semibold"
              >
                Chromium Live Site Audit: {fetchLiveSites ? "ON" : "Fast Mode"}
              </button>
              <div className="flex flex-wrap items-center gap-2">
                {onDiscoverDomain && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      onDiscoverDomain({
                        url: prospect.website,
                        track: prospect.track,
                        region: prospect.region,
                        notes: prospect.notes,
                      })
                    }
                    className="h-9 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                  >
                    <Globe className="h-3.5 w-3.5" /> Crawl Email &amp; Stack
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    const res = await onEnrichProspects([prospect], fetchLiveSites);
                    if (res.prospects.length > 0) {
                      const pack = await onGeneratePack(res.prospects[0]);
                      setActivePack(pack);
                      onNotify("ok", "Prospect qualified -> Email sequence & Call brief queued.");
                    } else {
                      onNotify("ok", "Prospect filtered out below 7/10 ICP threshold.");
                    }
                  }}
                  className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
                >
                  Enrich &amp; Queue Pack
                </button>
              </div>
            </div>

            {/* Bulk CSV Importer */}
            <div className="pt-2 border-t border-slate-200/70 dark:border-slate-700/70 space-y-2 text-xs">
              <p className="font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5">
                <Upload className="h-3.5 w-3.5" /> Batch CSV / Domain Importer
              </p>
              <textarea
                rows={4}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-2.5 text-[11px] font-mono"
              />
              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  const res = await onEnrichCsv({
                    track: prospect.track,
                    csv_text: csvText,
                    fetch_live_sites: fetchLiveSites,
                  });
                  onNotify("ok", `Processed ${res.imported_rows} CSV row(s) -> ${res.qualified_count} qualified.`);
                }}
                className="h-9 rounded-full glass-card px-4 text-xs font-semibold"
              >
                Run Batch ICP Enrichment
              </button>
            </div>
          </div>

          <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Enriched AssignX &amp; Partner ICP Leads ({leads.length})
            </h2>
            <div className="space-y-2.5 max-h-[600px] overflow-y-auto pr-1">
              {leads.map((l) => (
                <div key={l.id} className="glass-card rounded-2xl p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-sm text-slate-900 dark:text-slate-100">
                      {l.company_name} ({l.region || "Global"})
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="rounded-full px-2.5 py-0.5 font-semibold bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200">
                        ICP {l.icp_score}/10
                      </span>
                      <span className="rounded-full px-2.5 py-0.5 font-semibold bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                        {l.status}
                      </span>
                    </div>
                  </div>
                  <p className="text-slate-600 dark:text-slate-300">{l.audit_summary}</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={async () => {
                        await generateFromLead(l);
                        onNavigateSub("email");
                      }}
                      className="h-8 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-3.5 text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <Mail className="h-3 w-3" /> Email Studio
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={async () => {
                        await generateFromLead(l);
                        onNavigateSub("calls");
                      }}
                      className="h-8 rounded-full glass-card px-3.5 text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <PhoneCall className="h-3 w-3" /> Cold Call Cockpit
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      );
    }

    if (subOption === "email") {
      const selected = activeLead ?? leads[0] ?? null;
      return (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Email Marketing Sequences (AssignX)
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Select an enriched prospect to compile a personalized 4-step Day 1/3/7/14 sequence (&lt; 110 words/step)
            </p>
            <div className="space-y-2 max-h-[480px] overflow-y-auto pr-1">
              {leads.map((l) => (
                <div
                  key={l.id}
                  onClick={() => generateFromLead(l)}
                  className={`cursor-pointer glass-card rounded-2xl p-3.5 text-xs space-y-1 ${
                    selected?.id === l.id ? "ring-2 ring-[#0d0e12] dark:ring-white" : ""
                  }`}
                >
                  <div className="flex justify-between font-semibold">
                    <span>{l.company_name}</span>
                    <span>ICP {l.icp_score}/10</span>
                  </div>
                  <p className="text-slate-500 dark:text-slate-400 truncate">{l.contact_email || "No email"}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Personalized Sequence Output
              </h2>
              {selected && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => generateFromLead(selected)}
                  className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold"
                >
                  Regenerate Sequence (Claude)
                </button>
              )}
            </div>

            {activePack ? (
              <div className="space-y-3 text-xs">
                <div className="glass-card rounded-2xl p-3.5 space-y-1">
                  <p className="font-semibold text-indigo-700 dark:text-indigo-300">Subject Line A/B Variants</p>
                  {activePack.sequence.subject_lines.map((s, idx) => (
                    <p key={idx} className="text-slate-800 dark:text-slate-100">
                      #{idx + 1}: {s}
                    </p>
                  ))}
                </div>
                {activePack.sequence.steps.map((step, idx) => (
                  <div key={idx} className="glass-card rounded-2xl p-4 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                      <span>Touchpoint #{idx + 1}</span>
                      <div className="flex items-center gap-1.5">
                        {onSendEmail && idx === 0 && selected?.contact_email && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={async () => {
                              const res = await onSendEmail({
                                recipient_email: selected.contact_email,
                                subject: activePack.sequence.subject_lines[0] || `Quick question for ${selected.company_name}`,
                                body_text: step,
                              });
                              onNotify("ok", res.detail);
                              if (!res.sent_live && res.mailto_url) {
                                window.open(res.mailto_url, "_blank");
                              }
                            }}
                            className="h-7 rounded-full bg-indigo-600 text-white px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                          >
                            <Send className="h-3 w-3" /> Dispatch Email
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            navigator.clipboard?.writeText(step).catch(() => undefined);
                            onNotify("ok", `Copied Email Step #${idx + 1}.`);
                          }}
                          className="h-7 rounded-full glass-card px-2.5 text-[11px] inline-flex items-center gap-1"
                        >
                          <ClipboardCopy className="h-3 w-3" /> Copy
                        </button>
                      </div>
                    </div>
                    <p className="whitespace-pre-wrap text-slate-700 dark:text-slate-200 leading-relaxed">{step}</p>
                  </div>
                ))}
              </div>
            ) : (
              <div className="glass-card rounded-2xl p-8 text-center text-xs text-slate-500 dark:text-slate-400">
                Click any prospect on the left to build their personalized multi-step cold email sequence.
              </div>
            )}
          </div>
        </div>
      );
    }

    // subOption === "calls"
    const callTarget = activeLead ?? leads[0] ?? null;
    const defaultObjections: Record<string, string> = activePack?.call_brief?.likely_objections ?? {
      "Already have a vendor":
        "Makes total sense. We usually plug in only for isolated overflow workflows or automation bottlenecks without replacing your primary team.",
      "Too busy right now":
        "Understood, let me send a 90-second Loom showing how AssignX cuts manual coordination by half so you can check it async.",
      "Send pricing email":
        "Happy to. One quick context question so pricing fits: are ops coordinators spending more time in spreadsheets or ticket routing?",
    };

    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-3">
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
            Cold Call Queue ({leads.length})
          </h2>
          {leads.map((l) => (
            <div
              key={l.id}
              onClick={() => generateFromLead(l)}
              className={`cursor-pointer glass-card rounded-2xl p-3.5 text-xs space-y-1.5 ${
                callTarget?.id === l.id ? "ring-2 ring-[#0d0e12] dark:ring-white" : ""
              }`}
            >
              <div className="flex justify-between font-semibold">
                <span>{l.company_name}</span>
                <span>{l.status}</span>
              </div>
              <p className="text-slate-500 dark:text-slate-400">{l.audit_summary}</p>
            </div>
          ))}
        </div>

        <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-4">
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
            Live 60-Second Cold Call Cockpit {callTarget ? `: ${callTarget.company_name}` : ""}
          </h2>
          {callTarget ? (
            <div className="space-y-4 text-xs">
              <div className="glass-card rounded-2xl p-4 space-y-2">
                <p className="font-semibold text-indigo-700 dark:text-indigo-300">60-Second Opener</p>
                <p className="text-sm text-slate-900 dark:text-slate-100 leading-relaxed">
                  {activePack?.call_brief.opener ??
                    `Hi, calling from AssignXperts. Noticed ${callTarget.company_name} is scaling ops (${callTarget.audit_summary}). Mind if I take 30 seconds to share why similar ops teams automated handoffs with AssignX?`}
                </p>
              </div>

              <div className="glass-card rounded-2xl p-4 space-y-2">
                <p className="font-semibold text-slate-900 dark:text-slate-100">Diagnostic Questions</p>
                <ul className="space-y-1.5 text-slate-700 dark:text-slate-200">
                  {(
                    activePack?.call_brief.diagnostic_questions ?? [
                      "Where do manual approvals slow down client onboarding right now?",
                      "How many hours/week are spent copying status across CRM and spreadsheets?",
                      "If we pilot an AssignX workflow next week, who signs off on ops KPIs?",
                    ]
                  ).map((q, idx) => (
                    <li key={idx}>• {q}</li>
                  ))}
                </ul>
              </div>

              <div className="glass-card rounded-2xl p-4 space-y-2.5">
                <p className="font-semibold text-slate-900 dark:text-slate-100">Objection Playbook</p>
                <div className="flex flex-wrap gap-1.5">
                  {Object.keys(defaultObjections).map((k) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setObjectionTab(k)}
                      className={`h-8 rounded-full px-3 text-[11px] font-semibold ${
                        objectionTab === k
                          ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                          : "glass-card text-slate-700 dark:text-slate-200"
                      }`}
                    >
                      {k}
                    </button>
                  ))}
                </div>
                <p className="text-slate-700 dark:text-slate-200 leading-relaxed">
                  {defaultObjections[objectionTab] ?? Object.values(defaultObjections)[0]}
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    await onPatchLead(callTarget.id, { status: "booked", promote_to_crm: true });
                    onNotify("ok", `Marked ${callTarget.company_name} Call Booked and added to Central CRM.`);
                  }}
                  className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" /> Call Booked -&gt; CRM
                </button>
                {[
                  { id: "callback_later", label: "Callback Later" },
                  { id: "requested_deck", label: "Requested Deck" },
                  { id: "no_answer", label: "No Answer" },
                  { id: "dnc", label: "DNC" },
                ].map((disp) => (
                  <button
                    key={disp.id}
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      await onPatchLead(callTarget.id, { status: disp.id });
                      onNotify("ok", `Logged call disposition: ${disp.label}`);
                    }}
                    className="h-9 rounded-full glass-card px-3.5 text-xs font-semibold"
                  >
                    {disp.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500 dark:text-slate-400">Add or enrich a lead first.</p>
          )}
        </div>
      </div>
    );
  }

  // domain === "gem_portal"
  const marginInr = bidValueInr - deliveryCostInr;
  const marginPct = bidValueInr > 0 ? Math.round((marginInr / bidValueInr) * 100) : 0;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-4">
        <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100 inline-flex items-center gap-2">
          <BrandLogo brand="gem_portal" size={22} />
          5. Gem Portal / Govt. Contracts
        </h2>
        <div className="space-y-2.5 text-xs">
          <input
            value={gemForm.tender_id}
            onChange={(e) => setGemForm({ ...gemForm, tender_id: e.target.value })}
            placeholder="GeM Tender / Bid Number"
            className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
          />
          <input
            value={gemForm.title}
            onChange={(e) => setGemForm({ ...gemForm, title: e.target.value })}
            placeholder="Tender Title"
            className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              value={gemForm.department}
              onChange={(e) => setGemForm({ ...gemForm, department: e.target.value })}
              placeholder="Ministry / Department"
              className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
            <input
              value={gemForm.deadline}
              onChange={(e) => setGemForm({ ...gemForm, deadline: e.target.value })}
              placeholder="Cutoff Date"
              className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
          </div>
          <textarea
            rows={2}
            value={gemForm.scope}
            onChange={(e) => setGemForm({ ...gemForm, scope: e.target.value })}
            placeholder="Scope / AMC SLA summary"
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-2.5"
          />
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => onEvaluateGem([gemForm])}
              className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Landmark className="h-3.5 w-3.5" /> Score GeM Tender &amp; Queue Checklist
            </button>
          </div>
          {onDiscoverGem && (
            <div className="glass-card rounded-2xl p-3 space-y-2">
              <p className="font-semibold text-slate-800 dark:text-slate-200 inline-flex items-center gap-1.5">
                <Rss className="h-3.5 w-3.5 text-emerald-500" /> News About Tenders (Not Official GeM)
              </p>
              <div className="flex flex-wrap gap-2">
                <input
                  value={gemDiscoverQuery}
                  onChange={(e) => setGemDiscoverQuery(e.target.value)}
                  placeholder="Tender keywords"
                  className="flex-1 min-w-[160px] h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
                />
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onDiscoverGem(gemDiscoverQuery)}
                  className="h-9 rounded-full bg-emerald-600 text-white px-4 text-xs font-semibold"
                >
                  Search Tender News
                </button>
              </div>
            </div>
          )}
        </div>

        {/* MSME / EMD & BOQ Margin Calculator */}
        <div className="glass-card rounded-2xl p-4 space-y-2.5 text-xs">
          <div className="flex items-center justify-between">
            <p className="font-semibold text-slate-900 dark:text-slate-100">MSME / EMD &amp; AMC Margin Calculator</p>
            <button
              type="button"
              onClick={() => setMsmeExempt((v) => !v)}
              className="h-7 rounded-full glass-card px-2.5 text-[11px] font-semibold"
            >
              MSE/Startup EMD Exempt: {msmeExempt ? "Yes (INR 0)" : "Required"}
            </button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <label className="space-y-1">
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Contract Bid (INR)</span>
              <input
                type="number"
                value={bidValueInr}
                onChange={(e) => setBidValueInr(Number(e.target.value) || 0)}
                className="w-full h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Est. Delivery + AMC Cost</span>
              <input
                type="number"
                value={deliveryCostInr}
                onChange={(e) => setDeliveryCostInr(Number(e.target.value) || 0)}
                className="w-full h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5"
              />
            </label>
          </div>
          <div className="flex justify-between font-semibold pt-1">
            <span>Net Margin: INR {marginInr.toLocaleString()} ({marginPct}%)</span>
            <span>EMD: {msmeExempt ? "Exempt" : `INR ${Math.round(bidValueInr * 0.02).toLocaleString()}`}</span>
          </div>
        </div>
      </div>

      <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
        <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
          Qualifying GeM Tenders &amp; Bid Checklists ({gemTenders.length})
        </h2>
        <div className="space-y-3 max-h-[580px] overflow-y-auto pr-1">
          {gemTenders.length === 0 ? (
            <div className="glass-card rounded-2xl p-6 text-center text-xs text-slate-500 dark:text-slate-400">
              No GeM bids evaluated yet. Run &quot;Score GeM Tender &amp; Queue Checklist&quot; on the left.
            </div>
          ) : (
            gemTenders.map((g) => (
              <div key={g.id} className="glass-card rounded-2xl p-4 text-xs space-y-2">
                <div className="flex justify-between font-semibold text-sm">
                  <span>{g.department}</span>
                  <span className="rounded-full px-2.5 py-0.5 text-xs bg-emerald-500/20 text-emerald-700 dark:text-emerald-300">
                    Fit {g.fit_score}/10
                  </span>
                </div>
                <p className="text-slate-600 dark:text-slate-300">{g.audit_summary}</p>
                {g.checklist_text && (
                  <pre className="whitespace-pre-wrap rounded-xl bg-white/60 dark:bg-slate-900/70 p-3 text-[11px] font-mono">
                    {g.checklist_text}
                  </pre>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
