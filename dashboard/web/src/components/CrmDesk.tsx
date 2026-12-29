"use client";

import { useEffect, useState } from "react";
import {
  Briefcase,
  Building2,
  Calendar,
  DollarSign,
  Globe,
  Handshake,
  Plus,
  Save,
} from "lucide-react";
import type { CRMDeal, PartnerSummary } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface CrmDeskProps {
  deals: CRMDeal[];
  partners: PartnerSummary[];
  busy: boolean;
  onCreateDeal: (payload: {
    entity_id: string;
    source_pillar: string;
    source_detail: string;
    region: string;
    revenue_model: string;
    deal_value: number;
    mrr: number;
    company_name: string;
    contact_name: string;
    contact_email: string;
    partner_code?: string;
  }) => Promise<void>;
  onUpdateDeal: (id: number, payload: { stage?: string; deal_value?: number; mrr?: number; notes?: string }) => Promise<void>;
  onCreatePartner: (payload: {
    agency_name: string;
    contact_name: string;
    contact_email: string;
    password: string;
    partner_code?: string;
  }) => Promise<void>;
  onCreateCommission: (
    partnerId: number,
    payload: { invoice_type: string; invoice_amount: number; status: string; notes: string }
  ) => Promise<void>;
  onDraftCaseStudy?: (dealId: number) => Promise<void>;
}

const STAGES = ["Lead", "Replied", "Call Booked", "Proposal", "Won", "Lost"];

const STAGE_PILLS: Record<string, string> = {
  Lead: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  Replied: "bg-sky-500/20 text-sky-800 dark:text-sky-200",
  "Call Booked": "bg-[#8ea9f8]/30 text-indigo-800 dark:text-indigo-200",
  Proposal: "bg-amber-400/25 text-amber-800 dark:text-amber-200",
  Won: "bg-emerald-500/20 text-emerald-800 dark:text-emerald-200",
  Lost: "bg-[#e17066]/20 text-rose-800 dark:text-rose-200",
};

export default function CrmDesk({
  deals,
  partners,
  busy,
  onCreateDeal,
  onUpdateDeal,
  onCreatePartner,
  onCreateCommission,
  onDraftCaseStudy,
}: CrmDeskProps) {
  const [entityFilter, setEntityFilter] = useState<string>("all");
  const [pillarFilter, setPillarFilter] = useState<string>("all");
  const [stageFilter, setStageFilter] = useState<string>("all");
  const [selectedDealId, setSelectedDealId] = useState<number | null>(null);
  const [rightMode, setRightMode] = useState<"inspector" | "partners" | "new_deal">("inspector");

  const [editValue, setEditValue] = useState<number>(0);
  const [editMrr, setEditMrr] = useState<number>(0);
  const [editNotes, setEditNotes] = useState<string>("");

  const [dealForm, setDealForm] = useState({
    entity_id: "humble_solutions",
    source_pillar: "Pillar 3",
    source_detail: "Manual Entry",
    region: "US",
    revenue_model: "MRR / AMC",
    deal_value: 3000,
    mrr: 1200,
    company_name: "",
    contact_name: "",
    contact_email: "",
    partner_code: "",
  });

  const [partnerForm, setPartnerForm] = useState({
    agency_name: "",
    contact_name: "",
    contact_email: "",
    password: "",
    partner_code: "",
  });

  const filteredDeals = deals.filter((d) => {
    if (entityFilter !== "all" && d.entity_id !== entityFilter) return false;
    if (pillarFilter !== "all" && d.source_pillar !== pillarFilter) return false;
    if (stageFilter !== "all" && d.stage !== stageFilter) return false;
    return true;
  });

  const activeDeal = filteredDeals.find((d) => d.id === selectedDealId) ?? filteredDeals[0] ?? null;

  useEffect(() => {
    if (activeDeal) {
      setEditValue(activeDeal.deal_value);
      setEditMrr(activeDeal.mrr);
      setEditNotes(activeDeal.notes);
    }
  }, [activeDeal?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const totalPipelineValue = filteredDeals.reduce((s, d) => s + (d.deal_value || 0), 0);
  const totalMrr = filteredDeals.reduce((s, d) => s + (d.mrr || 0), 0);
  const bookedCount = filteredDeals.filter((d) => d.stage === "Call Booked").length;

  return (
    <section className="glass-shell rounded-[28px] overflow-hidden">
      <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[620px]">
        {/* Left Rail: Entities, Source Pillars & Active Partners (Channels-style sidebar) */}
        <div className="lg:col-span-3 border-b lg:border-b-0 lg:border-r border-slate-200/70 dark:border-slate-800 p-4 space-y-5 bg-white/65 dark:bg-slate-900/65">
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setRightMode("new_deal")}
              className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap"
            >
              <Plus className="h-3.5 w-3.5" /> New Deal
            </button>
            <button
              onClick={() => setRightMode("partners")}
              className="h-9 rounded-full glass-card px-3.5 text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <Handshake className="h-3.5 w-3.5 text-emerald-600" /> 20%
            </button>
          </div>

          <div className="space-y-1.5">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 px-1">Entities</p>
            {[
              { id: "all", label: "All Entities", count: deals.length },
              {
                id: "humble_solutions",
                label: "Humble Solutions",
                count: deals.filter((d) => d.entity_id === "humble_solutions").length,
              },
              {
                id: "assignxperts",
                label: "AssignXperts (AssignX)",
                count: deals.filter((d) => d.entity_id === "assignxperts").length,
              },
            ].map((e) => (
              <button
                key={e.id}
                onClick={() => setEntityFilter(e.id)}
                className={`w-full flex items-center justify-between rounded-2xl px-3 py-2 text-xs font-medium transition ${
                  entityFilter === e.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                    : "text-slate-700 dark:text-slate-200 hover:bg-white hover:text-slate-950 dark:hover:bg-slate-800"
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  <Building2 className="h-3.5 w-3.5" /> {e.label}
                </span>
                <span className="text-[11px] opacity-80">{e.count}</span>
              </button>
            ))}
          </div>

          <div className="space-y-1.5">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 px-1">Source Pillar</p>
            {["all", "Pillar 3", "Pillar 2", "Pillar 4", "Pillar 1", "Offline"].map((p) => (
              <button
                key={p}
                onClick={() => setPillarFilter(p)}
                className={`w-full flex items-center justify-between rounded-xl px-3 py-1.5 text-xs transition ${
                  pillarFilter === p
                    ? "bg-[#8ea9f8]/35 text-indigo-950 dark:text-indigo-100 font-semibold"
                    : "text-slate-700 dark:text-slate-300 hover:bg-white hover:text-slate-950 dark:hover:bg-slate-800"
                }`}
              >
                <span>{p === "all" ? "All Sources" : p}</span>
                <span className="text-[11px] opacity-70">
                  {p === "all" ? deals.length : deals.filter((d) => d.source_pillar === p).length}
                </span>
              </button>
            ))}
          </div>

          <div className="space-y-1.5 pt-2 border-t border-slate-200/60 dark:border-slate-800">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 px-1">
              Agency Partners ({partners.length})
            </p>
            {partners.slice(0, 4).map((p) => (
              <div
                key={p.id}
                onClick={() => setRightMode("partners")}
                className="cursor-pointer glass-card rounded-xl px-3 py-2 text-xs flex items-center justify-between"
              >
                <span className="font-medium truncate">{p.agency_name}</span>
                <span className="text-emerald-600 font-semibold">${p.total_commission_usd.toFixed(0)}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Center Column: Pipeline & Deal Cards */}
        <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-slate-200/70 dark:border-slate-800 p-5 space-y-4">
          {/* KPI Mini Strip */}
          <div className="grid grid-cols-3 gap-2.5">
            <div className="glass-card rounded-2xl p-3">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Pipeline Value</p>
              <p className="text-base font-bold mt-0.5 tabular-nums">${totalPipelineValue.toLocaleString()}</p>
            </div>
            <div className="glass-card rounded-2xl p-3">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Monthly MRR</p>
              <p className="text-base font-bold text-indigo-600 dark:text-indigo-400 mt-0.5 tabular-nums">${totalMrr.toLocaleString()}/mo</p>
            </div>
            <div className="glass-card rounded-2xl p-3">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Calls Booked</p>
              <p className="text-base font-bold text-emerald-600 dark:text-emerald-400 mt-0.5 tabular-nums">{bookedCount}</p>
            </div>
          </div>

          {/* Stage Filter Pills */}
          <div className="flex flex-wrap gap-1.5">
            {["all", ...STAGES].map((st) => (
              <button
                key={st}
                onClick={() => setStageFilter(st)}
                className={`px-2.5 py-1 rounded-full text-[11px] font-semibold transition whitespace-nowrap ${
                  stageFilter === st
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                    : "glass-card text-slate-600 dark:text-slate-300"
                }`}
              >
                {st === "all" ? "All Stages" : st}
              </button>
            ))}
          </div>

          {/* Deal Cards */}
          <div className="space-y-2.5 max-h-[460px] overflow-y-auto pr-1">
            {filteredDeals.length === 0 ? (
              <div className="glass-card rounded-2xl p-8 text-center text-xs text-slate-500">
                No deals match this filter. Click <strong>+ New Deal</strong> or convert a Pillar 3 lead.
              </div>
            ) : (
              filteredDeals.map((d) => {
                const selected = activeDeal?.id === d.id && rightMode === "inspector";
                return (
                  <div
                    key={d.id}
                    onClick={() => {
                      setSelectedDealId(d.id);
                      setRightMode("inspector");
                    }}
                    className={`cursor-pointer glass-card rounded-2xl p-3.5 space-y-2 transition ${
                      selected ? "ring-2 ring-[#0d0e12] dark:ring-white shadow-md" : "hover:scale-[1.01]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-sm truncate">
                        {d.company_name || d.contact_name}
                      </span>
                      <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${STAGE_PILLS[d.stage] ?? "bg-slate-200"}`}>
                        {d.stage}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                      <span className="font-medium text-slate-700 dark:text-slate-300">{d.company_entity}</span>
                      <span>· {d.source_pillar}</span>
                      <span>· {d.region}</span>
                      <span>· {d.revenue_model}</span>
                      {d.partner_id && (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 font-semibold">
                          20% Partner
                        </span>
                      )}
                    </div>
                    <div className="flex items-center justify-between text-xs pt-0.5">
                      <span className="text-slate-400 truncate max-w-[200px]">{d.source_detail}</span>
                      <span className="font-semibold">${d.deal_value} · ${d.mrr}/mo</span>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Column: Live Deal Inspector + Pre-Call Brief / Partners / New Deal */}
        <div className="lg:col-span-4 p-5 space-y-4 bg-white/55 dark:bg-slate-900/55">
          <div className="flex items-center gap-1.5 border-b border-slate-200/70 dark:border-slate-800 pb-3">
            {[
              { id: "inspector" as const, label: "Deal Inspector" },
              { id: "partners" as const, label: "20% Partners" },
              { id: "new_deal" as const, label: "+ New Deal" },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setRightMode(t.id)}
                className={`px-3 py-1.5 rounded-full text-xs font-semibold transition ${
                  rightMode === t.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                    : "text-slate-600 dark:text-slate-300 hover:bg-white hover:text-slate-950 dark:hover:bg-slate-800"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {rightMode === "new_deal" ? (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                await onCreateDeal(dealForm);
                setDealForm({ ...dealForm, company_name: "", contact_name: "", contact_email: "" });
                setRightMode("inspector");
              }}
              className="space-y-3 text-xs"
            >
              <div className="grid grid-cols-2 gap-2">
                <GlassSelect
                  value={dealForm.entity_id}
                  onChange={(v) => setDealForm({ ...dealForm, entity_id: v })}
                  ariaLabel="Deal entity"
                  options={[
                    { value: "humble_solutions", label: "Humble Solutions" },
                    { value: "assignxperts", label: "AssignXperts (AssignX)" },
                  ]}
                />
                <GlassSelect
                  value={dealForm.source_pillar}
                  onChange={(v) => setDealForm({ ...dealForm, source_pillar: v })}
                  ariaLabel="Source pillar"
                  options={[
                    { value: "Pillar 3", label: "Pillar 3" },
                    { value: "Pillar 2", label: "Pillar 2" },
                    { value: "Pillar 4", label: "Pillar 4" },
                    { value: "Pillar 1", label: "Pillar 1" },
                    { value: "Offline", label: "Offline" },
                  ]}
                />
              </div>
              <input
                required
                value={dealForm.company_name}
                onChange={(e) => setDealForm({ ...dealForm, company_name: e.target.value })}
                placeholder="Company / Client name"
                className="w-full rounded-xl glass-card px-3 py-2"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={dealForm.contact_name}
                  onChange={(e) => setDealForm({ ...dealForm, contact_name: e.target.value })}
                  placeholder="Contact name"
                  className="rounded-xl glass-card px-3 py-2"
                />
                <input
                  value={dealForm.contact_email}
                  onChange={(e) => setDealForm({ ...dealForm, contact_email: e.target.value })}
                  placeholder="Contact email"
                  className="rounded-xl glass-card px-3 py-2"
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <GlassSelect
                  value={dealForm.region}
                  onChange={(v) => setDealForm({ ...dealForm, region: v })}
                  ariaLabel="Deal region"
                  options={[
                    { value: "US", label: "US" },
                    { value: "CA", label: "CA" },
                    { value: "UK", label: "UK" },
                    { value: "EU", label: "EU" },
                    { value: "AU", label: "AU" },
                    { value: "IN", label: "IN" },
                  ]}
                />
                <input
                  type="number"
                  value={dealForm.deal_value}
                  onChange={(e) => setDealForm({ ...dealForm, deal_value: Number(e.target.value) })}
                  placeholder="Value $"
                  className="rounded-xl glass-card px-2.5 py-2"
                />
                <input
                  type="number"
                  value={dealForm.mrr}
                  onChange={(e) => setDealForm({ ...dealForm, mrr: Number(e.target.value) })}
                  placeholder="MRR $"
                  className="rounded-xl glass-card px-2.5 py-2"
                />
              </div>
              <input
                value={dealForm.partner_code}
                onChange={(e) => setDealForm({ ...dealForm, partner_code: e.target.value })}
                placeholder="Partner code (optional, e.g. AGENCYX)"
                className="w-full rounded-xl glass-card px-3 py-2"
              />
              <div className="pt-1 flex justify-end">
                <button
                  disabled={busy}
                  type="submit"
                  className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-6 text-xs font-semibold inline-flex items-center justify-center whitespace-nowrap"
                >
                  Create Deal
                </button>
              </div>
            </form>
          ) : rightMode === "partners" ? (
            <div className="space-y-4">
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  await onCreatePartner(partnerForm);
                  setPartnerForm({ agency_name: "", contact_name: "", contact_email: "", password: "", partner_code: "" });
                }}
                className="glass-card rounded-2xl p-4 space-y-2.5 text-xs"
              >
                <h3 className="font-semibold flex items-center gap-1.5">
                  <Handshake className="h-3.5 w-3.5 text-emerald-600" /> Onboard Partner (20%)
                </h3>
                <input
                  required
                  value={partnerForm.agency_name}
                  onChange={(e) => setPartnerForm({ ...partnerForm, agency_name: e.target.value })}
                  placeholder="Marketing agency name"
                  className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 py-1.5"
                />
                <div className="grid grid-cols-2 gap-2">
                  <input
                    value={partnerForm.contact_name}
                    onChange={(e) => setPartnerForm({ ...partnerForm, contact_name: e.target.value })}
                    placeholder="Contact"
                    className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5 py-1.5"
                  />
                  <input
                    value={partnerForm.partner_code}
                    onChange={(e) => setPartnerForm({ ...partnerForm, partner_code: e.target.value })}
                    placeholder="Code"
                    className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5 py-1.5"
                  />
                </div>
                <input
                  required
                  type="email"
                  value={partnerForm.contact_email}
                  onChange={(e) => setPartnerForm({ ...partnerForm, contact_email: e.target.value })}
                  placeholder="Login email"
                  className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 py-1.5"
                />
                <input
                  required
                  type="password"
                  value={partnerForm.password}
                  onChange={(e) => setPartnerForm({ ...partnerForm, password: e.target.value })}
                  placeholder="Portal password"
                  className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 py-1.5"
                />
                <div className="pt-1 flex justify-end">
                  <button
                    disabled={busy}
                    type="submit"
                    className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center justify-center whitespace-nowrap"
                  >
                    Create Partner & Link
                  </button>
                </div>
              </form>

              <div className="space-y-2 max-h-[260px] overflow-y-auto">
                {partners.map((p) => (
                  <div key={p.id} className="glass-card rounded-2xl p-3 text-xs space-y-1">
                    <div className="flex justify-between font-semibold">
                      <span>{p.agency_name} ({p.partner_code})</span>
                      <span className="text-emerald-600">${p.total_commission_usd.toFixed(2)}</span>
                    </div>
                    <p className="text-[11px] text-slate-500 truncate">{p.tracking_link}</p>
                    <button
                      disabled={busy}
                      onClick={() =>
                        onCreateCommission(p.id, {
                          invoice_type: "Monthly AMC",
                          invoice_amount: 1000,
                          status: "Ready for Payout",
                          notes: "Cleared monthly AMC invoice",
                        })
                      }
                      className="text-[11px] font-semibold text-indigo-600 hover:underline"
                    >
                      + Log $1,000 AMC ($200 Ready Payout)
                    </button>
                  </div>
                ))}
              </div>
            </div>
          ) : !activeDeal ? (
            <p className="text-xs text-slate-500 py-8 text-center">Select a deal to inspect or update.</p>
          ) : (
            <div className="space-y-3.5 text-xs">
              <div>
                <p className="text-[11px] font-semibold text-indigo-600 uppercase tracking-wider">
                  {activeDeal.company_entity} · {activeDeal.source_pillar}
                </p>
                <h3 className="text-base font-bold">{activeDeal.company_name || activeDeal.contact_name}</h3>
                <p className="text-slate-500 inline-flex items-center gap-2 mt-0.5">
                  <Globe className="h-3.5 w-3.5" /> {activeDeal.domain || activeDeal.contact_email || "No domain"}
                </p>
              </div>

              {/* Stage Selector Pills */}
              <div className="flex flex-wrap gap-1">
                {STAGES.map((st) => (
                  <button
                    key={st}
                    disabled={busy}
                    onClick={() => onUpdateDeal(activeDeal.id, { stage: st })}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold transition ${
                      activeDeal.stage === st
                        ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                        : "glass-card text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>

              {/* Value & MRR Editor */}
              <div className="grid grid-cols-2 gap-2">
                <label className="glass-card rounded-xl p-2.5 space-y-1">
                  <span className="text-[10px] text-slate-400 inline-flex items-center gap-1">
                    <DollarSign className="h-3 w-3" /> Deal Value
                  </span>
                  <input
                    type="number"
                    value={editValue}
                    onChange={(e) => setEditValue(Number(e.target.value))}
                    className="w-full bg-transparent font-bold text-sm focus:outline-none"
                  />
                </label>
                <label className="glass-card rounded-xl p-2.5 space-y-1">
                  <span className="text-[10px] text-slate-400 inline-flex items-center gap-1">
                    <Calendar className="h-3 w-3" /> Monthly MRR
                  </span>
                  <input
                    type="number"
                    value={editMrr}
                    onChange={(e) => setEditMrr(Number(e.target.value))}
                    className="w-full bg-transparent font-bold text-sm focus:outline-none"
                  />
                </label>
              </div>

              {/* Pre-Call Brief from Cal.com + Gemini */}
              {activeDeal.pre_call_brief && (
                <div className="rounded-2xl bg-indigo-50 text-slate-800 dark:bg-indigo-950/50 dark:text-indigo-100 border border-indigo-200/80 dark:border-indigo-800/60 p-3.5 space-y-1.5">
                  <p className="font-semibold text-indigo-800 dark:text-indigo-200 inline-flex items-center gap-1.5">
                    <BrandLogo brand="gemini" size={14} bare /> 5-Bullet Gemini Pre-Call Brief
                  </p>
                  <pre className="text-[11px] text-slate-700 dark:text-indigo-100 whitespace-pre-wrap leading-relaxed font-sans">
                    {activeDeal.pre_call_brief}
                  </pre>
                </div>
              )}

              <textarea
                rows={3}
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                placeholder="Deal notes..."
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 p-2.5 text-xs focus:outline-none"
              />

              <div className="flex flex-wrap gap-2">
                <button
                  disabled={busy}
                  onClick={() =>
                    onUpdateDeal(activeDeal.id, { deal_value: editValue, mrr: editMrr, notes: editNotes })
                  }
                  className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold whitespace-nowrap"
                >
                  <Save className="h-3.5 w-3.5" /> Save Deal
                </button>
                {onDraftCaseStudy && (
                  <button
                    disabled={busy}
                    onClick={() => void onDraftCaseStudy(activeDeal.id)}
                    className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full glass-card px-4 text-xs font-semibold whitespace-nowrap"
                  >
                    Draft Case Study
                  </button>
                )}
                {activeDeal.partner_id && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      onCreateCommission(activeDeal.partner_id!, {
                        invoice_type: activeDeal.revenue_model === "One-Time" ? "One-Time" : "Monthly AMC",
                        invoice_amount: activeDeal.mrr || activeDeal.deal_value || 1000,
                        status: "Ready for Payout",
                        notes: `Deal #${activeDeal.id} (${activeDeal.company_name})`,
                      })
                    }
                    className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full bg-emerald-500/20 text-emerald-800 dark:text-emerald-200 px-4 text-xs font-semibold whitespace-nowrap"
                  >
                    <Briefcase className="h-3.5 w-3.5" /> Log 20% Invoice
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
