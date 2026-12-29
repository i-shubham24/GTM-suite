"use client";

import { Activity, Cpu, Database, DollarSign, ShieldCheck, Zap } from "lucide-react";
import type { AnalyticsOverview } from "@/lib/types";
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

  return (
    <div className="space-y-5">
      {/* Top 4 Executive AI Cost & Token KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="glass-shell rounded-[24px] p-5 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Total AI Calls</span>
            <Cpu className="h-4 w-4 text-indigo-500" />
          </div>
          <p className="text-2xl font-bold">{totalCalls}</p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
              <BrandLogo brand="gemini" size={12} bare /> Gemini: <strong>{geminiCalls}</strong> ·{" "}
              <BrandLogo brand="claude" size={12} bare /> Claude: <strong>{claudeCalls}</strong>
            </p>
        </div>

        <div className="glass-shell rounded-[24px] p-5 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Total Tokens Processed</span>
            <Activity className="h-4 w-4 text-sky-500" />
          </div>
          <p className="text-2xl font-bold">{totalTokens.toLocaleString()}</p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            In: {totalInTokens.toLocaleString()} · Out: {totalOutTokens.toLocaleString()}
          </p>
        </div>

        <div className="glass-shell rounded-[24px] p-5 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Hybrid Spend (Actual / Est.)</span>
            <DollarSign className="h-4 w-4 text-emerald-500" />
          </div>
          <p className="text-2xl font-bold">${savings.actual_cost_usd.toFixed(4)}</p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Live rate est.: ${savings.projected_hybrid_cost_usd.toFixed(4)} vs ${savings.projected_all_claude_cost_usd.toFixed(4)} all-Claude
          </p>
        </div>

        <div className="glass-shell rounded-[24px] p-5 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Router Cost Savings</span>
            <Zap className="h-4 w-4 text-[#e17066]" />
          </div>
          <p className="text-2xl font-bold text-indigo-600 dark:text-indigo-400">{savings.savings_pct.toFixed(1)}%</p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Saved ~${savings.savings_usd.toFixed(4)} via Stage-1 Gemini filtering
          </p>
        </div>
      </div>

      {/* Middle 2-Column Visual Charts & Infra Matrix */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Token & Cost Breakdown by Pillar + Model Split */}
        <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-semibold text-base flex items-center gap-2">
                <Database className="h-4 w-4 text-indigo-500" /> Gemini vs. Claude Usage by Pillar
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Stage-1 Gemini Flash filters noise; Stage-2 Claude Sonnet writes qualified copy
              </p>
            </div>
            <div className="flex items-center gap-3 text-[11px] font-semibold">
              <span className="inline-flex items-center gap-1.5">
                <BrandLogo brand="gemini" size={14} bare />
                Gemini ({geminiTokens.toLocaleString()} tok)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <BrandLogo brand="claude" size={14} bare />
                Claude ({claudeTokens.toLocaleString()} tok)
              </span>
            </div>
          </div>

          {pillarStats.length === 0 ? (
            <div className="glass-card rounded-2xl p-8 text-center text-xs text-slate-500">
              Run a Pillar 3 scan, Content Researcher, or Outbound enricher to populate token charts.
            </div>
          ) : (
            <div className="space-y-3.5">
              {pillarStats.map((p) => {
                const gemPct = (p.geminiTokens / maxPillarTokens) * 100;
                const claudePct = (p.claudeTokens / maxPillarTokens) * 100;
                return (
                  <div key={p.pillar} className="glass-card rounded-2xl p-3.5 space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold capitalize">{p.pillar.replace("_", " ")}</span>
                      <span className="text-slate-500 dark:text-slate-400">
                        {p.calls} calls · {(p.geminiTokens + p.claudeTokens).toLocaleString()} tok · Est. $
                        {p.projUsd.toFixed(4)}
                      </span>
                    </div>
                    <div className="h-3 w-full rounded-full bg-slate-200/70 dark:bg-slate-800 overflow-hidden flex">
                      {gemPct > 0 && (
                        <div
                          style={{ width: `${Math.max(4, gemPct)}%` }}
                          className="bg-[#8ea9f8] h-full transition-all"
                          title={`Gemini: ${p.geminiTokens} tokens`}
                        />
                      )}
                      {claudePct > 0 && (
                        <div
                          style={{ width: `${Math.max(4, claudePct)}%` }}
                          className="bg-[#e17066] h-full transition-all"
                          title={`Claude: ${p.claudeTokens} tokens`}
                        />
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Tier Summary Table */}
          <div className="overflow-x-auto pt-1">
            <table className="w-full text-xs text-left">
              <thead className="text-slate-400 border-b border-slate-200/70 dark:border-slate-800">
                <tr>
                  <th className="py-2 font-medium">Provider</th>
                  <th className="py-2 font-medium">Tier</th>
                  <th className="py-2 font-medium">Calls</th>
                  <th className="py-2 font-medium">In / Out Tokens</th>
                  <th className="py-2 font-medium">Actual USD</th>
                </tr>
              </thead>
              <tbody>
                {analytics.llm_breakdown.map((row, idx) => (
                  <tr key={idx} className="border-b border-slate-200/40 dark:border-slate-800/40">
                    <td className="py-2 font-semibold capitalize">
                      <span className="inline-flex items-center gap-2">
                        <BrandLogo brand={row.provider} size={18} />
                        <span>{row.provider}</span>
                      </span>
                    </td>
                    <td>{row.task_tier}</td>
                    <td>{row.calls}</td>
                    <td>
                      {row.input_tokens.toLocaleString()} / {row.output_tokens.toLocaleString()}
                    </td>
                    <td>${row.cost_usd.toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Right: Connectors, Oracle/Cloudflare Status & Pipeline Runs */}
        <div className="lg:col-span-5 space-y-5">
          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h3 className="font-semibold text-sm flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-500" /> Connectors & Oracle/Cloudflare Topology
            </h3>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              {[
                ["gemini", "Gemini Triage", analytics.provider_status.gemini.configured, analytics.provider_status.gemini.model],
                ["claude", "Claude Craft", analytics.provider_status.claude.configured, analytics.provider_status.claude.model],
                [
                  "worker",
                  "15m Worker",
                  analytics.provider_status.worker.enabled,
                  `Every ${analytics.provider_status.worker.poll_interval_minutes}m`,
                ],
                [
                  "hubspot",
                  "Twenty / HubSpot",
                  analytics.provider_status.twenty_crm.configured || analytics.provider_status.hubspot.configured,
                  "Central CRM Sync",
                ],
                [
                  "calcom",
                  "Cal.com / n8n",
                  analytics.provider_status.calcom_webhook.configured || analytics.provider_status.n8n.configured,
                  "/api/webhooks/calcom",
                ],
                ["cloudflare", "Subdomain Auth", analytics.provider_status.hosting.auth_enabled, analytics.provider_status.hosting.app_domain],
              ].map(([brand, name, ok, detail]) => (
                <div key={String(name)} className="glass-card rounded-2xl p-3 space-y-1">
                  <div className="flex items-center gap-2">
                    <BrandLogo brand={String(brand)} size={20} />
                    <p className="font-semibold truncate">{String(name)}</p>
                  </div>
                  <p className={ok ? "text-emerald-600 dark:text-emerald-400 font-semibold" : "text-amber-600 dark:text-amber-400 font-semibold"}>
                    {ok ? "Configured" : "Local / Mock Standby"}
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">{String(detail)}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h3 className="font-semibold text-sm">Recent Worker & Scan Runs</h3>
            <div className="space-y-2 max-h-[240px] overflow-y-auto">
              {analytics.recent_pipeline_runs.length === 0 ? (
                <p className="text-xs text-slate-500">No scans executed yet.</p>
              ) : (
                analytics.recent_pipeline_runs.map((run) => (
                  <div key={run.id} className="glass-card rounded-2xl p-3 text-xs space-y-1">
                    <div className="flex justify-between font-semibold">
                      <span>{run.pillar} ({run.trigger})</span>
                      <span className="text-emerald-600 dark:text-emerald-400">{run.drafted_count} drafted</span>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">{run.summary}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Bottom: Individual AI Call Trace Ledger */}
      <div className="glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold text-sm">Live AI Call Trace Ledger (llm_runs)</h3>
          <span className="text-[11px] text-slate-500 dark:text-slate-400">Last {analytics.recent_llm_runs?.length ?? 0} calls</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-200/70 dark:border-slate-800">
              <tr>
                <th className="py-2 font-medium">Pillar</th>
                <th className="py-2 font-medium">Task</th>
                <th className="py-2 font-medium">Tier</th>
                <th className="py-2 font-medium">Provider / Model</th>
                <th className="py-2 font-medium">Tokens (In/Out)</th>
                <th className="py-2 font-medium">Latency</th>
                <th className="py-2 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {(analytics.recent_llm_runs ?? []).length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-slate-500">
                    No AI calls recorded yet.
                  </td>
                </tr>
              ) : (
                analytics.recent_llm_runs.map((call) => (
                  <tr key={call.id} className="border-b border-slate-200/40 dark:border-slate-800/40">
                    <td className="py-2 font-medium">{call.pillar}</td>
                    <td className="py-2">{call.task_name}</td>
                    <td className="py-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                          call.task_tier === "triage_fast"
                            ? "bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200"
                            : "bg-[#e17066]/20 text-rose-800 dark:text-rose-200"
                        }`}
                      >
                        {call.task_tier}
                      </span>
                    </td>
                    <td className="py-2 font-mono text-[11px]">
                      <span className="inline-flex items-center gap-1.5">
                        <BrandLogo brand={call.provider} size={16} />
                        <span>{call.provider} · {call.model}</span>
                      </span>
                    </td>
                    <td className="py-2">
                      {call.input_tokens}/{call.output_tokens}
                    </td>
                    <td className="py-2 text-slate-500 dark:text-slate-400">{call.latency_ms}ms</td>
                    <td className="py-2 font-semibold text-emerald-600 dark:text-emerald-400">{call.status}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
