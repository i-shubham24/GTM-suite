"use client";

import { useEffect, useRef, useState } from "react";
import { Briefcase, Calendar, DollarSign, Globe, Handshake, Plus, Save } from "lucide-react";
import type { CRMDeal, PartnerSummary } from "@/lib/types";
import {
  Avatar,
  Button,
  EmptyState,
  FIELD_SURFACE,
  FOCUS_RING,
  IconCircleButton,
  KanbanColumn,
  MOTION,
  Panel,
  PillTabs,
  RowCard,
  StatusPill,
  cx,
  type MenuItem,
  type StatusTone,
} from "@/components/ui";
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

const STAGE_TONE: Record<string, StatusTone> = {
  Lead: "neutral",
  Replied: "neutral",
  "Call Booked": "waiting",
  Proposal: "waiting",
  Won: "done",
  Lost: "danger",
};

/** Pill input surface shared by the deal and partner forms. */
const INPUT = cx(FIELD_SURFACE, "h-11 rounded-full px-4 text-sm", MOTION, FOCUS_RING);

/** Plain "in stage 3 days" line from the stage-change time (falls back to last update for older deals). */
function inStageLine(deal: CRMDeal): string {
  const stamp = Date.parse(deal.stage_changed_at || deal.updated_at || deal.created_at || "");
  if (Number.isNaN(stamp)) return `In ${deal.stage}`;
  const days = Math.max(0, Math.floor((Date.now() - stamp) / 86_400_000));
  if (days === 0) return "In stage since today";
  return `In stage ${days} ${days === 1 ? "day" : "days"}`;
}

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

  const inspectorRef = useRef<HTMLDivElement>(null);
  const openDeal = (id: number) => {
    setSelectedDealId(id);
    setRightMode("inspector");
    inspectorRef.current?.scrollIntoView({ block: "nearest" });
  };
  const visibleStages = stageFilter === "all" ? STAGES : STAGES.filter((st) => st === stageFilter);

  return (
    <div className="space-y-6">
      <Panel
        title="Deals pipeline"
        subtitle={`${filteredDeals.length} deals shown. Open a card to update its stage, value and notes.`}
        actions={
          <>
            <IconCircleButton icon={Handshake} label="Open 20% partners" onClick={() => setRightMode("partners")} />
            <IconCircleButton icon={Plus} label="Add a new deal" variant="solid" onClick={() => setRightMode("new_deal")} />
          </>
        }
      >
        {/* KPI strip */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {[
            { label: "Pipeline value", value: `$${totalPipelineValue.toLocaleString()}` },
            { label: "Monthly MRR", value: `$${totalMrr.toLocaleString()}/mo` },
            { label: "Calls booked", value: String(bookedCount) },
          ].map((kpi) => (
            <div key={kpi.label} className="glass-card rounded-[22px] px-4 py-3">
              <p className="text-xs font-medium text-[var(--gtm-muted)]">{kpi.label}</p>
              <p className="mt-0.5 text-xl font-bold tabular-nums text-[var(--gtm-ink)]">{kpi.value}</p>
            </div>
          ))}
        </div>

        {/* Filters */}
        <div className="mt-5 flex flex-col gap-3">
          <div className="overflow-x-auto pb-1">
            <PillTabs
              label="Filter deals by company"
              active={entityFilter}
              onChange={setEntityFilter}
              tabs={[
                { id: "all", label: "All companies", count: deals.length },
                {
                  id: "humble_solutions",
                  label: "Humble Solutions",
                  count: deals.filter((d) => d.entity_id === "humble_solutions").length,
                },
                {
                  id: "assignxperts",
                  label: "AssignXperts",
                  count: deals.filter((d) => d.entity_id === "assignxperts").length,
                },
              ]}
            />
          </div>
          <div className="flex flex-wrap gap-3">
            <div className="overflow-x-auto pb-1">
              <PillTabs
                size="sm"
                label="Filter deals by source"
                active={pillarFilter}
                onChange={setPillarFilter}
                tabs={["all", "Pillar 3", "Pillar 2", "Pillar 4", "Pillar 1", "Offline"].map((p) => ({
                  id: p,
                  label: p === "all" ? "All sources" : p,
                  count: p === "all" ? deals.length : deals.filter((d) => d.source_pillar === p).length,
                }))}
              />
            </div>
            <div className="overflow-x-auto pb-1">
              <PillTabs
                size="sm"
                label="Filter deals by stage"
                active={stageFilter}
                onChange={setStageFilter}
                tabs={["all", ...STAGES].map((st) => ({ id: st, label: st === "all" ? "All stages" : st }))}
              />
            </div>
          </div>
        </div>

        {/* Kanban board */}
        {filteredDeals.length === 0 ? (
          <EmptyState
            className="mt-5"
            icon={Briefcase}
            title="No deals match this filter"
            description="Add a new deal, or move a good lead from the inbox into deals."
            action={{ label: "Add a new deal", onClick: () => setRightMode("new_deal") }}
          />
        ) : (
          <div
            role="region"
            aria-label="Deal stages, scroll sideways for more"
            tabIndex={0}
            className={cx("-mx-2 mt-5 overflow-x-auto rounded-[24px] px-2 pb-2", FOCUS_RING)}
          >
            <div className="flex w-max gap-4">
              {visibleStages.map((st) => {
                const inStage = filteredDeals.filter((d) => d.stage === st);
                return (
                  <KanbanColumn key={st} title={st} count={inStage.length} emptyText="No deals here" className="w-[280px] flex-none">
                    {inStage.map((d) => {
                      const selected = activeDeal?.id === d.id && rightMode === "inspector";
                      const items: MenuItem[] = [{ id: "open", label: "Open details", onSelect: () => openDeal(d.id) }];
                      if (onDraftCaseStudy) {
                        items.push({ id: "case", label: "Draft case study", onSelect: () => void onDraftCaseStudy(d.id) });
                      }
                      return (
                        <RowCard
                          key={d.id}
                          id={String(d.id)}
                          title={d.company_name || d.contact_name || `Deal ${d.id}`}
                          subLine={`${inStageLine(d)} - $${d.deal_value.toLocaleString()}${d.partner_id ? " - 20% partner" : ""}`}
                          avatar={{ name: d.company_name || d.contact_name || d.company_entity }}
                          menuItems={items}
                          onOpen={() => openDeal(d.id)}
                          className={selected ? "ring-2 ring-[var(--gtm-obsidian)]" : undefined}
                        />
                      );
                    })}
                  </KanbanColumn>
                );
              })}
            </div>
          </div>
        )}
      </Panel>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div ref={inspectorRef} className="lg:col-span-8">
        <Panel
          title={rightMode === "inspector" ? "Deal details" : rightMode === "partners" ? "20% partners" : "New deal"}
          as="h3"
          actions={
            <div className="overflow-x-auto">
              <PillTabs
                size="sm"
                label="Deal panel"
                active={rightMode}
                onChange={(id) => setRightMode(id as typeof rightMode)}
                tabs={[
                  { id: "inspector", label: "Details" },
                  { id: "partners", label: "Partners" },
                  { id: "new_deal", label: "New deal" },
                ]}
              />
            </div>
          }
        >
          {rightMode === "new_deal" ? (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                await onCreateDeal(dealForm);
                setDealForm({ ...dealForm, company_name: "", contact_name: "", contact_email: "" });
                setRightMode("inspector");
              }}
              className="space-y-3 text-sm"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
                placeholder="Company or client name"
                aria-label="Company or client name"
                className={INPUT}
              />
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <input
                  value={dealForm.contact_name}
                  onChange={(e) => setDealForm({ ...dealForm, contact_name: e.target.value })}
                  placeholder="Contact name"
                  aria-label="Contact name"
                  className={INPUT}
                />
                <input
                  value={dealForm.contact_email}
                  onChange={(e) => setDealForm({ ...dealForm, contact_email: e.target.value })}
                  placeholder="Contact email"
                  aria-label="Contact email"
                  className={INPUT}
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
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
                  aria-label="Deal value in dollars"
                  className={INPUT}
                />
                <input
                  type="number"
                  value={dealForm.mrr}
                  onChange={(e) => setDealForm({ ...dealForm, mrr: Number(e.target.value) })}
                  placeholder="MRR $"
                  aria-label="Monthly MRR in dollars"
                  className={INPUT}
                />
              </div>
              <input
                value={dealForm.partner_code}
                onChange={(e) => setDealForm({ ...dealForm, partner_code: e.target.value })}
                placeholder="Partner code (optional, for example AGENCYX)"
                aria-label="Partner code, optional"
                className={INPUT}
              />
              <div className="pt-1 flex justify-end">
                <Button disabled={busy} type="submit">
                  Create deal
                </Button>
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
                className="glass-card space-y-3 rounded-[24px] p-4 text-sm"
              >
                <h4 className="flex items-center gap-2 font-semibold text-[var(--gtm-ink)]">
                  <Handshake aria-hidden="true" className="h-4 w-4" /> Add a partner (20% share)
                </h4>
                <input
                  required
                  value={partnerForm.agency_name}
                  onChange={(e) => setPartnerForm({ ...partnerForm, agency_name: e.target.value })}
                  placeholder="Marketing agency name"
                  aria-label="Marketing agency name"
                  className={INPUT}
                />
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <input
                    value={partnerForm.contact_name}
                    onChange={(e) => setPartnerForm({ ...partnerForm, contact_name: e.target.value })}
                    placeholder="Contact"
                  aria-label="Partner contact name"
                    className={INPUT}
                  />
                  <input
                    value={partnerForm.partner_code}
                    onChange={(e) => setPartnerForm({ ...partnerForm, partner_code: e.target.value })}
                    placeholder="Code"
                  aria-label="Partner code"
                    className={INPUT}
                  />
                </div>
                <input
                  required
                  type="email"
                  value={partnerForm.contact_email}
                  onChange={(e) => setPartnerForm({ ...partnerForm, contact_email: e.target.value })}
                  placeholder="Login email"
                  aria-label="Partner login email"
                  className={INPUT}
                />
                <input
                  required
                  type="password"
                  value={partnerForm.password}
                  onChange={(e) => setPartnerForm({ ...partnerForm, password: e.target.value })}
                  placeholder="Portal password"
                  aria-label="Partner portal password"
                  className={INPUT}
                />
                <div className="pt-1 flex justify-end">
                  <Button disabled={busy} type="submit">
                    Create partner and link
                  </Button>
                </div>
              </form>

              <ul className="max-h-[300px] space-y-2.5 overflow-y-auto">
                {partners.map((p) => (
                  <li key={p.id} className="glass-card flex items-center gap-3 rounded-[22px] p-3">
                    <Avatar name={p.agency_name} size="md" decorative />
                    <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-center justify-between gap-2 text-sm font-semibold text-[var(--gtm-ink)]">
                      <span className="truncate">{p.agency_name} ({p.partner_code})</span>
                      <StatusPill tone="done" size="sm">${p.total_commission_usd.toFixed(2)}</StatusPill>
                    </div>
                    <p className="truncate text-xs text-[var(--gtm-muted)]">{p.tracking_link}</p>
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
                      className={cx("rounded-full text-xs font-semibold text-[var(--gtm-ink)] underline-offset-2 hover:underline", FOCUS_RING)}
                    >
                      + Log $1,000 AMC ($200 ready to pay out)
                    </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ) : !activeDeal ? (
            <p className="py-8 text-center text-sm text-[var(--gtm-muted)]">Pick a deal card above to see and update it.</p>
          ) : (
            <div className="space-y-4 text-sm">
              <div className="flex items-center gap-3">
                <Avatar name={activeDeal.company_name || activeDeal.contact_name || activeDeal.company_entity} size="lg" decorative />
                <div className="min-w-0">
                <p className="text-xs font-medium text-[var(--gtm-muted)]">
                  {activeDeal.company_entity} - {activeDeal.source_pillar} - {activeDeal.region} - {activeDeal.revenue_model}
                </p>
                <h4 className="truncate text-lg font-bold text-[var(--gtm-ink)]">{activeDeal.company_name || activeDeal.contact_name}</h4>
                <p className="mt-0.5 inline-flex items-center gap-2 text-xs text-[var(--gtm-muted)]">
                  <Globe aria-hidden="true" className="h-3.5 w-3.5" /> {activeDeal.domain || activeDeal.contact_email || "No domain"}
                </p>
                </div>
                <StatusPill tone={STAGE_TONE[activeDeal.stage] ?? "neutral"} size="sm" className="ml-auto shrink-0">
                  {activeDeal.stage}
                </StatusPill>
              </div>

              {/* Stage Selector Pills */}
              <div role="group" aria-label="Move deal to stage" className="flex flex-wrap gap-1.5">
                {STAGES.map((st) => (
                  <button
                    key={st}
                    type="button"
                    disabled={busy}
                    aria-pressed={activeDeal.stage === st}
                    onClick={() => onUpdateDeal(activeDeal.id, { stage: st })}
                    className={cx(
                      "h-9 rounded-full px-4 text-xs font-semibold disabled:opacity-50",
                      activeDeal.stage === st
                        ? "bg-[var(--gtm-obsidian)] text-white shadow-sm dark:text-slate-950"
                        : "border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)]",
                      MOTION,
                      FOCUS_RING,
                    )}
                  >
                    {st}
                  </button>
                ))}
              </div>

              {/* Value & MRR Editor */}
              <div className="grid grid-cols-2 gap-3">
                <label className="glass-card space-y-1 rounded-[22px] px-4 py-3">
                  <span className="inline-flex items-center gap-1 text-xs text-[var(--gtm-muted)]">
                    <DollarSign aria-hidden="true" className="h-3.5 w-3.5" /> Deal value
                  </span>
                  <input
                    type="number"
                    value={editValue}
                    onChange={(e) => setEditValue(Number(e.target.value))}
                    className="w-full bg-transparent text-base font-bold text-[var(--gtm-ink)] focus:outline-none"
                  />
                </label>
                <label className="glass-card space-y-1 rounded-[22px] px-4 py-3">
                  <span className="inline-flex items-center gap-1 text-xs text-[var(--gtm-muted)]">
                    <Calendar aria-hidden="true" className="h-3.5 w-3.5" /> Monthly MRR
                  </span>
                  <input
                    type="number"
                    value={editMrr}
                    onChange={(e) => setEditMrr(Number(e.target.value))}
                    className="w-full bg-transparent text-base font-bold text-[var(--gtm-ink)] focus:outline-none"
                  />
                </label>
              </div>

              {/* Pre-Call Brief from Cal.com + Gemini */}
              {activeDeal.pre_call_brief && (
                <div className="glass-card space-y-1.5 rounded-[22px] border border-[var(--gtm-periwinkle)] p-4">
                  <p className="inline-flex items-center gap-1.5 font-semibold text-[var(--gtm-ink)]">
                    <BrandLogo brand="gemini" size={14} bare /> Pre-call brief (5 points)
                  </p>
                  <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-[var(--gtm-ink)]">
                    {activeDeal.pre_call_brief}
                  </pre>
                </div>
              )}

              <textarea
                rows={3}
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                placeholder="Deal notes"
                aria-label="Deal notes"
                className={cx(FIELD_SURFACE, "rounded-[24px] px-5 py-4 leading-relaxed", MOTION, FOCUS_RING)}
              />

              <div className="flex flex-wrap gap-2">
                <Button
                  icon={Save}
                  disabled={busy}
                  onClick={() =>
                    onUpdateDeal(activeDeal.id, { deal_value: editValue, mrr: editMrr, notes: editNotes })
                  }
                >
                  Save deal
                </Button>
                {onDraftCaseStudy && (
                  <Button variant="secondary" disabled={busy} onClick={() => void onDraftCaseStudy(activeDeal.id)}>
                    Draft case study
                  </Button>
                )}
                {activeDeal.partner_id && (
                  <Button
                    variant="secondary"
                    icon={Briefcase}
                    disabled={busy}
                    onClick={() =>
                      onCreateCommission(activeDeal.partner_id!, {
                        invoice_type: activeDeal.revenue_model === "One-Time" ? "One-Time" : "Monthly AMC",
                        invoice_amount: activeDeal.mrr || activeDeal.deal_value || 1000,
                        status: "Ready for Payout",
                        notes: `Deal #${activeDeal.id} (${activeDeal.company_name})`,
                      })
                    }
                  >
                    Log 20% invoice
                  </Button>
                )}
              </div>
            </div>
          )}
        </Panel>
        </div>

        <Panel
          title="Agency partners"
          subtitle={`${partners.length} partners share 20%`}
          as="h3"
          className="lg:col-span-4"
          actions={<IconCircleButton icon={Plus} label="Add a partner" onClick={() => setRightMode("partners")} />}
        >
          {partners.length === 0 ? (
            <p className="text-sm text-[var(--gtm-muted)]">No partners yet.</p>
          ) : (
            <ul className="space-y-2.5">
              {partners.slice(0, 4).map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => setRightMode("partners")}
                    className={cx("glass-card flex w-full items-center gap-3 rounded-full py-2 pl-2 pr-4 text-left", MOTION, FOCUS_RING)}
                  >
                    <Avatar name={p.agency_name} size="md" decorative />
                    <span className="min-w-0 flex-1 truncate text-sm font-semibold text-[var(--gtm-ink)]">{p.agency_name}</span>
                    <StatusPill tone="done" size="sm">${p.total_commission_usd.toFixed(0)}</StatusPill>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
