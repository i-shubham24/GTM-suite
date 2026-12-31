"use client";

import { DataTable, EmptyState, Panel, type DataColumn } from "@/components/ui";
import { LineChart } from "lucide-react";
import { PILLAR_LABELS, usd, type MoneyOverview, type PillarRow, type TrendMonth } from "./moneyApi";

/** Simple SVG bars: money in (periwinkle) against payouts + spend (coral), per month. No chart library. */
function CashFlowBars({ months }: { months: TrendMonth[] }) {
  const W = 640;
  const H = 200;
  const pad = 28;
  const max = Math.max(1, ...months.map((m) => Math.max(m.money_in_usd, m.partner_payouts_paid_usd + m.ai_spend_usd + m.tool_spend_usd)));
  const slot = (W - pad * 2) / Math.max(1, months.length);
  const barW = Math.max(6, slot / 3);
  const y = (v: number) => H - pad - (v / max) * (H - pad * 2);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Cash flow by month: money in against payouts and spend" className="h-auto w-full">
      <line x1={pad} x2={W - pad} y1={H - pad} y2={H - pad} stroke="var(--gtm-hairline)" />
      {months.map((m, i) => {
        const x = pad + i * slot + slot / 2;
        const out = m.partner_payouts_paid_usd + m.ai_spend_usd + m.tool_spend_usd;
        return (
          <g key={m.month}>
            <rect x={x - barW - 1} y={y(m.money_in_usd)} width={barW} height={H - pad - y(m.money_in_usd)} rx={4} fill="var(--gtm-periwinkle)">
              <title>{`${m.month}: money in ${usd(m.money_in_usd)}`}</title>
            </rect>
            <rect x={x + 1} y={y(out)} width={barW} height={H - pad - y(out)} rx={4} fill="var(--gtm-coral)">
              <title>{`${m.month}: payouts and spend ${usd(out, 2)}`}</title>
            </rect>
            <text x={x} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--gtm-muted)">
              {m.month.slice(5)}/{m.month.slice(2, 4)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export default function OverviewTab({ overview }: { overview: MoneyOverview | null }) {
  if (!overview) return <p className="text-sm text-[var(--gtm-muted)]">Loading the money view...</p>;
  const trend = overview.cash_flow_trend;
  const columns: DataColumn<PillarRow>[] = [
    { key: "pillar", header: "Pillar", render: (r) => PILLAR_LABELS[r.pillar] ?? r.pillar },
    { key: "won", header: "Won deals", render: (r) => String(r.won_deals) },
    { key: "rev", header: "Revenue", render: (r) => usd(r.revenue_usd) },
    { key: "leads", header: "Qualified leads", render: (r) => String(r.qualified_leads), hideOnMobile: true },
    { key: "rpl", header: "Revenue per lead", render: (r) => (r.revenue_per_lead_usd == null ? "No leads yet" : usd(r.revenue_per_lead_usd)), hideOnMobile: true },
    { key: "cpl", header: "AI cost per lead", render: (r) => (r.cost_per_lead_usd == null ? "No leads yet" : usd(r.cost_per_lead_usd, 4)) },
  ];
  const hasMoney = trend.some((m) => m.money_in_usd || m.ai_spend_usd || m.partner_payouts_paid_usd);
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-5">
      <Panel
        className="xl:col-span-3"
        as="h3"
        title="Cash-flow trend"
        subtitle={
          overview.cash_basis === "cash_collected"
            ? "Money in = payments marked received. Out = partner payouts paid + AI spend + tool costs you entered."
            : "No payments marked yet, so money in = one-time value won that month + active MRR."
        }
      >
        {hasMoney ? (
          <>
            <CashFlowBars months={trend} />
            <div className="mt-3 grid grid-cols-3 gap-2 text-xs text-[var(--gtm-muted)] sm:grid-cols-6">
              {trend.map((m) => (
                <div key={m.month}>
                  <p className="font-semibold text-[var(--gtm-ink)]">{m.month}</p>
                  <p>Net {usd(m.net_usd)}</p>
                </div>
              ))}
            </div>
          </>
        ) : (
          <EmptyState icon={LineChart} title="No money moved yet" description="Mark deals as won and payments as received, and the monthly bars appear here." />
        )}
      </Panel>
      <Panel className="xl:col-span-2" as="h3" title="Renewals and costs" subtitle="AMC renewals in the window and the tool costs you entered.">
        <ul className="space-y-2 text-sm">
          {overview.amc_renewals_due.slice(0, 6).map((r) => (
            <li key={r.deal_id} className="flex items-center justify-between gap-2">
              <span className="truncate">{r.company || `Deal ${r.deal_id}`}</span>
              <span className="text-xs text-[var(--gtm-muted)]">
                {r.days_left >= 0 ? `in ${r.days_left} days` : `${-r.days_left} days late`} · {usd(r.mrr_usd)}/mo
              </span>
            </li>
          ))}
          {overview.amc_renewals_due.length === 0 && <li className="text-[var(--gtm-muted)]">No AMC renewals due soon.</li>}
        </ul>
        <div className="mt-4 border-t border-[var(--gtm-hairline)] pt-3 text-sm">
          <p className="font-semibold">Tool costs per month</p>
          {Object.keys(overview.tool_costs_monthly_usd).length === 0 ? (
            <p className="text-xs text-[var(--gtm-muted)]">None entered yet (Follow-ups tab, rules).</p>
          ) : (
            Object.entries(overview.tool_costs_monthly_usd).map(([k, v]) => (
              <p key={k} className="flex justify-between text-xs">
                <span>{k}</span>
                <span>{usd(v)}</span>
              </p>
            ))
          )}
        </div>
      </Panel>
      <Panel className="xl:col-span-5" as="h3" title="Revenue and cost per lead, by pillar" subtitle="Won deals by source pillar; AI spend by the helper that did the work.">
        <DataTable columns={columns} rows={overview.per_pillar} getRowId={(r) => r.pillar} caption="Revenue and cost per lead by pillar" />
      </Panel>
    </div>
  );
}
