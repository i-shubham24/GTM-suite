"use client";

import { Activity, Cpu, Database, DollarSign, ShieldCheck, Zap, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import type { AnalyticsOverview } from "@/lib/types";
import { Avatar, EmptyState, HalfDonutGauge, Panel, StatusPill } from "@/components/ui";
import BrandLogo from "./BrandLogo";

interface AnalyticsDeskProps {
  analytics: AnalyticsOverview;
}

export default function AnalyticsDesk({ analytics }: AnalyticsDeskProps) {
  const totalCalls = analytics.llm_breakdown.reduce((s, r) => s + r.calls, 0);
  const totalInTokens = analytics.llm_breakdown.reduce((s, r) => s + r.input_tokens, 0);
  const totalOutTokens = analytics.llm_breakdown.reduce((s, r) => s + r.output_tokens, 0);
  const totalTokens = totalInTokens + totalOutTokens;

  const geminiRows = analytics.llm_breakdown.filter((r) => r.task_tier === "triage_fast");
  const claudeRows = analytics.llm_breakdown.filter((r) => r.task_tier === "craft_nuance");
  const geminiCalls = geminiRows.reduce((s, r) => s + r.calls, 0);
  const claudeCalls = claudeRows.reduce((s, r) => s + r.calls, 0);
  const geminiTokens = geminiRows.reduce((s, r) => s + r.input_tokens + r.output_tokens, 0);
  const claudeTokens = claudeRows.reduce((s, r) => s + r.input_tokens + r.output_tokens, 0);

  const savings = analytics.savings_summary ?? {
    actual_cost_usd: 0,
    projected_hybrid_cost_usd: 0,
    projected_all_claude_cost_usd: 0,
    savings_usd: 0,
    savings_pct: 0,
  };

  // Aggregate per-pillar totals for visual bar comparison
  const pillarMap = new Map<
    string,
    { pillar: string; geminiTokens: number; claudeTokens: number; calls: number; projUsd: number }
  >();
  for (const row of analytics.llm_by_pillar ?? []) {
    const existing = pillarMap.get(row.pillar) ?? {
      pillar: row.pillar,
      geminiTokens: 0,
      claudeTokens: 0,
      calls: 0,
      projUsd: 0,
    };
    const tok = row.input_tokens + row.output_tokens;
    if (row.task_tier === "triage_fast") {
      existing.geminiTokens += tok;
    } else {
      existing.claudeTokens += tok;
    }
    existing.calls += row.calls;
    existing.projUsd += row.projected_cost_usd;
    pillarMap.set(row.pillar, existing);
  }
  const pillarStats = Array.from(pillarMap.values());
  const maxPillarTokens = Math.max(1, ...pillarStats.map((p) => p.geminiTokens + p.claudeTokens));

  const kpis: Array<{ label: string; value: string; icon: LucideIcon; note: ReactNode }> = [
    {
      label: "AI calls",
      value: String(totalCalls),
      icon: Cpu,
      note: (
        <span className="inline-flex flex-wrap items-center gap-1.5">
          <BrandLogo brand="gemini" size={12} bare /> Gemini <strong>{geminiCalls}</strong>
          <span aria-hidden="true">,</span>
          <BrandLogo brand="claude" size={12} bare /> Claude <strong>{claudeCalls}</strong>
        </span>
      ),
    },
    {
      label: "Tokens used",
      value: totalTokens.toLocaleString(),
      icon: Activity,
      note: `In ${totalInTokens.toLocaleString()}, out ${totalOutTokens.toLocaleString()}`,
    },
    {
      label: "Spend so far",
      value: `$${savings.actual_cost_usd.toFixed(4)}`,
      icon: DollarSign,
      note: `Estimate $${savings.projected_hybrid_cost_usd.toFixed(4)} vs $${savings.projected_all_claude_cost_usd.toFixed(4)} if Claude did everything`,
    },
    {
      label: "Saved by routing",
      value: `${savings.savings_pct.toFixed(1)}%`,
      icon: Zap,
      note: `About $${savings.savings_usd.toFixed(4)} saved because Gemini filters first`,
    },
  ];

  const TH = "py-2.5 pr-3 font-medium";
  const ROW = "border-b border-[var(--gtm-hairline)] last:border-0";

  return (
    <div className="space-y-6">
      {/* KPI cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((k) => (
          <div key={k.label} className="glass-shell space-y-2 rounded-[28px] p-5">
            <div className="flex items-center justify-between text-sm font-medium text-[var(--gtm-muted)]">
              <span>{k.label}</span>
              <span className="icon-orb inline-flex h-10 w-10 items-center justify-center rounded-full text-[var(--gtm-ink)]">
                <k.icon aria-hidden="true" className="h-4 w-4" />
              </span>
            </div>
            <p className="text-3xl font-bold tracking-tight text-[var(--gtm-ink)]">{k.value}</p>
            <p className="text-xs text-[var(--gtm-muted)]">{k.note}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Usage by pillar */}
        <Panel
          className="lg:col-span-7"
          as="h3"
          title={
            <span className="inline-flex items-center gap-2">
              <Database aria-hidden="true" className="h-4 w-4" /> Gemini and Claude use by pillar
            </span>
          }
          subtitle="Gemini filters out noise first; Claude writes copy only for good fits"
          actions={
            <div className="flex flex-wrap items-center gap-3 text-xs font-semibold text-[var(--gtm-ink)]">
              <span className="inline-flex items-center gap-1.5">
                <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-[var(--gtm-periwinkle)]" />
                Gemini ({geminiTokens.toLocaleString()} tokens)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-[var(--gtm-coral)]" />
                Claude ({claudeTokens.toLocaleString()} tokens)
              </span>
            </div>
          }
        >
          {pillarStats.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No usage yet"
              description="Run a communities scan, the content researcher or the outbound lead finder to fill these charts."
            />
          ) : (
            <ul className="space-y-3">
              {pillarStats.map((p) => {
                const gemPct = (p.geminiTokens / maxPillarTokens) * 100;
                const claudePct = (p.claudeTokens / maxPillarTokens) * 100;
                const name = p.pillar.replace("_", " ");
                return (
                  <li key={p.pillar} className="glass-card flex items-center gap-3 rounded-[22px] p-3.5">
                    <Avatar name={name} size="md" decorative />
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5 text-xs">
                        <span className="text-sm font-semibold capitalize text-[var(--gtm-ink)]">{name}</span>
                        <span className="text-[var(--gtm-muted)]">
                          {p.calls} calls, {(p.geminiTokens + p.claudeTokens).toLocaleString()} tokens, about ${p.projUsd.toFixed(4)}
                        </span>
                      </div>
                      <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-200/70 dark:bg-slate-800">
                        {gemPct > 0 && (
                          <div
                            style={{ width: `${Math.max(4, gemPct)}%` }}
                            className="h-full bg-[var(--gtm-periwinkle)] transition-all motion-reduce:transition-none"
                            title={`Gemini: ${p.geminiTokens} tokens`}
                          />
                        )}
                        {claudePct > 0 && (
                          <div
                            style={{ width: `${Math.max(4, claudePct)}%` }}
                            className="h-full bg-[var(--gtm-coral)] transition-all motion-reduce:transition-none"
                            title={`Claude: ${p.claudeTokens} tokens`}
                          />
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <div className="mt-5 overflow-x-auto">
            <table className="w-full text-left text-xs text-[var(--gtm-ink)]">
              <thead className="border-b border-[var(--gtm-hairline)] text-[var(--gtm-muted)]">
                <tr>
                  <th className={TH}>Provider</th>
                  <th className={TH}>Tier</th>
                  <th className={TH}>Calls</th>
                  <th className={TH}>Tokens in / out</th>
                  <th className={TH}>Cost (USD)</th>
                </tr>
              </thead>
              <tbody>
                {analytics.llm_breakdown.map((row, idx) => (
                  <tr key={idx} className={ROW}>
                    <td className="py-2.5 pr-3 font-semibold capitalize">
                      <span className="inline-flex items-center gap-2">
                        <BrandLogo brand={row.provider} size={20} />
                        <span>{row.provider}</span>
                      </span>
                    </td>
                    <td className="pr-3">
                      <StatusPill tone={row.task_tier === "triage_fast" ? "done" : "waiting"} size="sm">
                        {row.task_tier}
                      </StatusPill>
                    </td>
                    <td className="pr-3">{row.calls}</td>
                    <td className="pr-3">
                      {row.input_tokens.toLocaleString()} / {row.output_tokens.toLocaleString()}
                    </td>
                    <td className="pr-3">${row.cost_usd.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <div className="space-y-5 lg:col-span-5">
          <Panel title="Saved by routing" as="h3" dense>
            <HalfDonutGauge
              value={Math.round(savings.savings_pct)}
              max={100}
              label="Percent saved by routing"
              tone="periwinkle"
              caption={`$${savings.savings_usd.toFixed(4)} saved`}
            />
          </Panel>

          <Panel
            title={
              <span className="inline-flex items-center gap-2">
                <ShieldCheck aria-hidden="true" className="h-4 w-4" /> Connections and hosting
              </span>
            }
            as="h3"
            dense
          >
            <ul className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {[
                ["gemini", "Gemini scoring", analytics.provider_status.gemini.configured, analytics.provider_status.gemini.model],
                ["claude", "Claude writing", analytics.provider_status.claude.configured, analytics.provider_status.claude.model],
                [
                  "worker",
                  "Background worker",
                  analytics.provider_status.worker.enabled,
                  `Every ${analytics.provider_status.worker.poll_interval_minutes} min`,
                ],
                [
                  "hubspot",
                  "Twenty / HubSpot",
                  analytics.provider_status.twenty_crm.configured || analytics.provider_status.hubspot.configured,
                  "CRM sync",
                ],
                [
                  "calcom",
                  "Cal.com / n8n",
                  analytics.provider_status.calcom_webhook.configured || analytics.provider_status.n8n.configured,
                  "/api/webhooks/calcom",
                ],
                ["cloudflare", "Sign-in protection", analytics.provider_status.hosting.auth_enabled, analytics.provider_status.hosting.app_domain],
              ].map(([brand, name, ok, detail]) => (
                <li key={String(name)} className="glass-card flex items-center gap-3 rounded-[22px] p-3">
                  <BrandLogo brand={String(brand)} size={32} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[13px] font-semibold text-[var(--gtm-ink)]">{String(name)}</p>
                    <p className="truncate text-[11px] text-[var(--gtm-muted)]">{String(detail)}</p>
                  </div>
                  <StatusPill tone={ok ? "done" : "waiting"} size="sm" className="shrink-0">
                    {ok ? "Set up" : "Practice"}
                  </StatusPill>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel title="Recent scans" as="h3" dense>
            {analytics.recent_pipeline_runs.length === 0 ? (
              <p className="text-sm text-[var(--gtm-muted)]">No scans run yet.</p>
            ) : (
              <ul className="max-h-[260px] space-y-2.5 overflow-y-auto">
                {analytics.recent_pipeline_runs.map((run) => (
                  <li key={run.id} className="glass-card flex items-center gap-3 rounded-[22px] p-3">
                    <Avatar name={run.pillar} size="sm" decorative />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13px] font-semibold text-[var(--gtm-ink)]">
                        {run.pillar} ({run.trigger})
                      </p>
                      <p className="line-clamp-2 text-[11px] text-[var(--gtm-muted)]">{run.summary}</p>
                    </div>
                    <StatusPill tone="done" size="sm" className="shrink-0">
                      {run.drafted_count} drafted
                    </StatusPill>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>

      {/* AI call log */}
      <Panel
        title="AI call log"
        as="h3"
        actions={<StatusPill tone="neutral" size="sm">Last {analytics.recent_llm_runs?.length ?? 0} calls</StatusPill>}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-[var(--gtm-ink)]">
            <thead className="border-b border-[var(--gtm-hairline)] text-[var(--gtm-muted)]">
              <tr>
                <th className={TH}>Pillar</th>
                <th className={TH}>Task</th>
                <th className={TH}>Tier</th>
                <th className={TH}>Provider / model</th>
                <th className={TH}>Tokens in / out</th>
                <th className={TH}>Time</th>
                <th className={TH}>Status</th>
              </tr>
            </thead>
            <tbody>
              {(analytics.recent_llm_runs ?? []).length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-[var(--gtm-muted)]">
                    No AI calls recorded yet.
                  </td>
                </tr>
              ) : (
                analytics.recent_llm_runs.map((call) => (
                  <tr key={call.id} className={ROW}>
                    <td className="py-2.5 pr-3 font-medium">{call.pillar}</td>
                    <td className="py-2.5 pr-3">{call.task_name}</td>
                    <td className="py-2.5 pr-3">
                      <StatusPill tone={call.task_tier === "triage_fast" ? "done" : "waiting"} size="sm">
                        {call.task_tier}
                      </StatusPill>
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[11px]">
                      <span className="inline-flex items-center gap-1.5">
                        <BrandLogo brand={call.provider} size={16} />
                        <span>
                          {call.provider} - {call.model}
                        </span>
                      </span>
                    </td>
                    <td className="py-2.5 pr-3">
                      {call.input_tokens}/{call.output_tokens}
                    </td>
                    <td className="py-2.5 pr-3 text-[var(--gtm-muted)]">{call.latency_ms} ms</td>
                    <td className="py-2.5 pr-3">
                      <StatusPill tone={/fail|error/i.test(call.status) ? "danger" : "neutral"} size="sm">
                        {call.status}
                      </StatusPill>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
