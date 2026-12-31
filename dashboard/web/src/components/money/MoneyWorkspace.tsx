"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button, Card, HalfDonutGauge, PillTabs, StatusPill, ToastViewport, useToasts } from "@/components/ui";
import { errorText, Notice } from "../jobs/shared";
import CaseStudiesTab from "./CaseStudiesTab";
import CommissionsTab from "./CommissionsTab";
import FollowUpsTab from "./FollowUpsTab";
import moneyApi, { usd, type MoneyOverview } from "./moneyApi";
import OverviewTab from "./OverviewTab";
import ReportsTab from "./ReportsTab";

export type MoneyTabId = "overview" | "followups" | "commissions" | "reports" | "case_studies";

export interface MoneyWorkspaceProps {
  /** Active client (entity) id, e.g. "humble_solutions". */
  clientId: string;
  /** Optional tab to open first. */
  initialTab?: MoneyTabId;
}

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card padding="md" className="min-w-0">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">{label}</p>
      <p className="mt-1 truncate text-2xl font-bold tracking-tight text-[var(--gtm-ink)]">{value}</p>
      {hint && <p className="mt-0.5 truncate text-xs text-[var(--gtm-muted)]">{hint}</p>}
    </Card>
  );
}

/** Money view: cash flow, follow-ups, partner commissions, the Monday report and case studies. */
export default function MoneyWorkspace({ clientId, initialTab }: MoneyWorkspaceProps) {
  const [tab, setTab] = useState<MoneyTabId>(initialTab ?? "overview");
  const [overview, setOverview] = useState<MoneyOverview | null>(null);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const { toasts, push, dismiss } = useToasts(5000);

  const load = useCallback(async () => {
    try {
      setOverview(await moneyApi.overview(clientId));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  useEffect(() => {
    if (initialTab) setTab(initialTab);
  }, [initialTab]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);
  const o = overview;
  const payouts = o?.partner_payouts;
  const payoutTotal = (payouts?.due_usd ?? 0) + (payouts?.paid_usd ?? 0);

  const tabs = [
    { id: "overview", label: "Overview" },
    { id: "followups", label: "Follow-ups", count: o?.amc_renewals_due_count || undefined },
    { id: "commissions", label: "Commissions" },
    { id: "reports", label: "Monday report" },
    { id: "case_studies", label: "Case studies" },
  ];

  return (
    <div className="space-y-6">
      <section className="glass-shell rounded-[var(--gtm-radius-panel,30px)] p-5 sm:p-7 text-[var(--gtm-ink)]">
        <header className="mb-5 flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold tracking-tight">Cash flow and money</h2>
            <p className="mt-0.5 text-sm text-[var(--gtm-muted)]">
              Every number comes from your deals, payments and AI logs. Practice samples are never counted.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {o?.sample_only && (
              <StatusPill tone="waiting" size="sm">
                Practice sample
              </StatusPill>
            )}
            <StatusPill tone="neutral" size="sm">
              {o?.cash_basis === "cash_collected" ? "Cash in: payments marked received" : "Cash in: won value (no payments marked yet)"}
            </StatusPill>
            <Button size="sm" variant="secondary" icon={RefreshCw} onClick={refresh}>
              Refresh
            </Button>
          </div>
        </header>

        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi label="Monthly revenue (MRR)" value={usd(o?.mrr_usd)} hint={o ? `${usd(o.projected_annual_mrr_usd)} a year` : undefined} />
          <Kpi label="One-time won" value={usd(o?.one_time_won_usd)} hint={o ? `${o.won_deals_count} won deal(s)` : undefined} />
          <Kpi
            label="AMC renewals due"
            value={String(o?.amc_renewals_due_count ?? 0)}
            hint={o ? `${usd(o.amc_renewals_mrr_at_stake_usd)}/mo at stake, next ${o.rules.renewal_window_days} days` : undefined}
          />
          <Kpi
            label="AI + tool spend this month"
            value={usd((o?.ai_spend_this_month_usd ?? 0) + (o?.tool_spend_monthly_usd ?? 0), 2)}
            hint={o ? `AI ${usd(o.ai_spend_this_month_usd, 2)} + tools ${usd(o.tool_spend_monthly_usd)}` : undefined}
          />
        </div>

        <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Card padding="md" className="flex items-center justify-center">
            <HalfDonutGauge
              value={payouts?.due_usd ?? 0}
              max={payoutTotal || 1}
              label="Partner payouts due"
              tone="coral"
              caption={payouts ? `${usd(payouts.ready_usd)} ready to pay, ${usd(payouts.pending_usd)} waiting for client cash` : ""}
            />
          </Card>
          <Card padding="md" className="flex items-center justify-center">
            <HalfDonutGauge
              value={payouts?.paid_usd ?? 0}
              max={payoutTotal || 1}
              label="Partner payouts paid"
              tone="periwinkle"
              caption={o ? `${o.open_deals_count} open deal(s), pipeline ${usd(o.pipeline_value_usd)}` : ""}
            />
          </Card>
        </div>
      </section>

      {error && <Notice tone="warning">{error}</Notice>}
      {o?.practice_note && <Notice>{o.practice_note}</Notice>}

      <div className="overflow-x-auto pb-1">
        <PillTabs label="Money sections" idBase="money" active={tab} onChange={(id) => setTab(id as MoneyTabId)} tabs={tabs} />
      </div>

      <div role="tabpanel" id={`money-panel-${tab}`} aria-labelledby={`money-tab-${tab}`}>
        {tab === "overview" && <OverviewTab overview={o} />}
        {tab === "followups" && <FollowUpsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "commissions" && <CommissionsTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
        {tab === "reports" && <ReportsTab clientId={clientId} toast={push} refreshKey={refreshKey} />}
        {tab === "case_studies" && <CaseStudiesTab clientId={clientId} toast={push} refreshKey={refreshKey} onChanged={refresh} />}
      </div>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
