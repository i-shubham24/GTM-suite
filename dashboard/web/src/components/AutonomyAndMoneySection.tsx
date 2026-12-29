"use client";

import { CheckCircle2, DollarSign, ShieldCheck, Sparkles, XCircle } from "lucide-react";

export interface MoneyOverviewData {
  client_id: string;
  one_time_won_usd: number;
  active_mrr_usd: number;
  projected_annual_mrr_usd: number;
  pipeline_value_usd: number;
  partner_payouts_due_usd: number;
  partner_payouts_paid_usd: number;
  ai_spend_usd: number;
  qualified_leads_count: number;
  cost_per_qualified_lead_usd: number;
  revenue_by_pillar: Record<string, number>;
}

export interface AutoApproveRuleItem {
  id: number;
  workflow: string;
  enabled: boolean;
  eligible: boolean;
  min_approval_rate: number;
  min_sample_size: number;
  measured_approval_rate: number;
  sample_size: number;
  notes: string;
}

export interface LearningSuggestionItem {
  id: number;
  helper_name: string;
  source_kind: string;
  rationale: string;
  status: string;
}

export function MoneyCashflowPanel({ data }: { data: MoneyOverviewData }) {
  return (
    <div className="glass-shell rounded-[26px] p-5 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100 inline-flex items-center gap-1.5">
            <DollarSign className="h-4 w-4 text-emerald-600" /> Actual Cash Flow &amp; Pillar Economics
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Live DB totals across Won deals, active MRR, 20% partner payouts, and AI cost per qualified lead
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
        <div className="glass-card rounded-2xl p-3.5">
          <p className="text-[11px] text-slate-500">Active MRR</p>
          <p className="text-lg font-bold text-indigo-600 dark:text-indigo-400">${data.active_mrr_usd.toLocaleString()}/mo</p>
        </div>
        <div className="glass-card rounded-2xl p-3.5">
          <p className="text-[11px] text-slate-500">One-Time Won</p>
          <p className="text-lg font-bold">${data.one_time_won_usd.toLocaleString()}</p>
        </div>
        <div className="glass-card rounded-2xl p-3.5">
          <p className="text-[11px] text-slate-500">Open Pipeline</p>
          <p className="text-lg font-bold">${data.pipeline_value_usd.toLocaleString()}</p>
        </div>
        <div className="glass-card rounded-2xl p-3.5">
          <p className="text-[11px] text-slate-500">Partner Payouts Due</p>
          <p className="text-lg font-bold text-amber-600">${data.partner_payouts_due_usd.toLocaleString()}</p>
        </div>
        <div className="glass-card rounded-2xl p-3.5">
          <p className="text-[11px] text-slate-500">Total AI Spend</p>
          <p className="text-lg font-bold">${data.ai_spend_usd.toFixed(4)}</p>
        </div>
        <div className="glass-card rounded-2xl p-3.5">
          <p className="text-[11px] text-slate-500">Cost / Qualified Lead</p>
          <p className="text-lg font-bold text-emerald-600">${data.cost_per_qualified_lead_usd.toFixed(4)}</p>
        </div>
      </div>

      {Object.keys(data.revenue_by_pillar).length > 0 && (
        <div className="flex flex-wrap gap-2 text-xs">
          {Object.entries(data.revenue_by_pillar).map(([pillar, rev]) => (
            <span key={pillar} className="glass-card rounded-full px-3 py-1 font-semibold">
              {pillar}: ${rev.toLocaleString()}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export function AutonomyLearningPanel({
  rules,
  suggestions,
  busy,
  onToggleRule,
  onRunLearning,
  onDecideSuggestion,
}: {
  rules: AutoApproveRuleItem[];
  suggestions: LearningSuggestionItem[];
  busy: boolean;
  onToggleRule: (workflow: string, enabled: boolean) => Promise<void>;
  onRunLearning: () => Promise<void>;
  onDecideSuggestion: (id: number, approve: boolean) => Promise<void>;
}) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="font-semibold text-sm inline-flex items-center gap-1.5">
              <ShieldCheck className="h-4 w-4 text-emerald-600" /> Earned Auto-Approve Rules (&gt;= 90%)
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Workflows stay human-approved until first-try approval hits 90% over 20+ decisions
            </p>
          </div>
        </div>
        <div className="space-y-2">
          {rules.map((r) => (
            <div key={r.workflow} className="glass-card rounded-2xl p-3.5 text-xs flex items-center justify-between gap-3">
              <div>
                <p className="font-semibold">{r.workflow}</p>
                <p className="text-[11px] text-slate-500">
                  Measured: {Math.round(r.measured_approval_rate * 100)}% across {r.sample_size} item(s) · Target 90% / {r.min_sample_size}
                </p>
              </div>
              <button
                type="button"
                disabled={busy || (!r.enabled && !r.eligible)}
                onClick={() => void onToggleRule(r.workflow, !r.enabled)}
                className={`h-8 px-3.5 rounded-full text-[11px] font-semibold disabled:opacity-45 ${
                  r.enabled ? "bg-emerald-600 text-white" : "icon-orb"
                }`}
              >
                {r.enabled ? "Auto-Approve ON" : r.eligible ? "Enable Auto" : "Locked (< 90%)"}
              </button>
            </div>
          ))}
        </div>
      </div>

      <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-sm inline-flex items-center gap-1.5">
              <Sparkles className="h-4 w-4 text-indigo-500" /> Weekly Learning Loop (Human Reviewed)
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Turns rejections &amp; won deals into reviewed golden-set updates
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() => void onRunLearning()}
            className="h-8 px-3.5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold"
          >
            Compile Learning
          </button>
        </div>

        <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
          {suggestions.length === 0 ? (
            <p className="text-xs text-slate-500">No learning updates staged yet. Reject drafts or win deals, then click Compile Learning.</p>
          ) : (
            suggestions.map((s) => (
              <div key={s.id} className="glass-card rounded-2xl p-3 text-xs space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">{s.helper_name} ({s.source_kind})</span>
                  <span className="text-[11px] uppercase text-slate-400">{s.status}</span>
                </div>
                <p className="text-slate-600 dark:text-slate-300">{s.rationale}</p>
                {s.status === "pending" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDecideSuggestion(s.id, true)}
                      className="h-7 px-3 rounded-full bg-emerald-600 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <CheckCircle2 className="h-3 w-3" /> Add to Golden Set
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDecideSuggestion(s.id, false)}
                      className="h-7 px-3 rounded-full glass-card text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <XCircle className="h-3 w-3" /> Dismiss
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
