"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, OctagonX, Pause, Play, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type {
  AccuracyDashboard,
  AlertItem,
  AutomationLevel,
  AutomationLevelItem,
  ControlsState,
  SpotCheckItem,
} from "@/lib/types";
import GlassSelect from "./GlassSelect";

interface AutomationAccuracyPanelProps {
  entityId: string;
  onNotify?: (kind: "ok" | "err", text: string) => void;
}

const inputClass =
  "rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none";

const LEVEL_OPTIONS = [
  { value: "L1", label: "L1 Prepare only" },
  { value: "L2", label: "L2 One tap approve" },
  { value: "L3", label: "L3 Acts alone" },
];

function pct(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "not measured yet";
  return `${Math.round(n * 1000) / 10}%`;
}

function humanize(key: string): string {
  const s = key.replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function fmtTime(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

type LevelDraft = { level: AutomationLevel; threshold: string };

export default function AutomationAccuracyPanel({ entityId, onNotify }: AutomationAccuracyPanelProps) {
  const [controls, setControls] = useState<ControlsState | null>(null);
  const [levels, setLevels] = useState<AutomationLevelItem[]>([]);
  const [drafts, setDrafts] = useState<Record<string, LevelDraft>>({});
  const [accuracy, setAccuracy] = useState<AccuracyDashboard | null>(null);
  const [spotChecks, setSpotChecks] = useState<SpotCheckItem[]>([]);
  const [spotNotes, setSpotNotes] = useState<Record<number, string>>({});
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [stopReason, setStopReason] = useState("");
  const [loading, setLoading] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [demotedNotice, setDemotedNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const results = await Promise.allSettled([
      api.getControls(entityId),
      api.listAutomationLevels(entityId),
      api.getAccuracy(entityId),
      api.listSpotChecks(entityId, "pending"),
      api.listAlerts(entityId),
    ]);
    const [c, l, a, s, al] = results;
    if (c.status === "fulfilled") setControls(c.value);
    if (l.status === "fulfilled") {
      setLevels(l.value.items);
      const next: Record<string, LevelDraft> = {};
      l.value.items.forEach((it) => {
        next[it.task_key] = { level: it.level, threshold: String(it.confidence_threshold ?? "") };
      });
      setDrafts(next);
    }
    if (a.status === "fulfilled") setAccuracy(a.value);
    if (s.status === "fulfilled") setSpotChecks(s.value.items);
    if (al.status === "fulfilled") setAlerts(al.value.items);
    const failed = results.find((r) => r.status === "rejected") as PromiseRejectedResult | undefined;
    if (failed) {
      setError(failed.reason instanceof Error ? failed.reason.message : "Some sections could not load.");
    }
    setLoading(false);
  }, [entityId]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = async (fn: () => Promise<void>) => {
    setWorking(true);
    try {
      await fn();
    } catch (e) {
      onNotify?.("err", e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setWorking(false);
    }
  };

  const stopped = !!controls?.stop_all_sending;
  const paused = new Set(controls?.paused_workflows ?? []);

  return (
    <div className="space-y-5">
      <div className="glass-shell rounded-[26px] p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">Automation &amp; AI Accuracy</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Control what the tool may do on its own, and see how often it gets things right.
          </p>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void load()}
          className="h-8 px-3 rounded-full icon-orb text-[11px] font-semibold inline-flex items-center gap-1"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-2xl bg-rose-500/10 text-rose-700 dark:text-rose-300 text-xs px-4 py-3">{error}</div>
      )}

      {/* a) Kill switch */}
      <div
        className={`glass-shell rounded-[26px] p-5 space-y-4 ${
          stopped ? "ring-2 ring-rose-500/60" : ""
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Stop all sending</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              One switch that stops every message, post and email from going out, for all clients.
            </p>
            {stopped && (
              <p className="mt-2 text-xs font-semibold text-rose-700 dark:text-rose-300">
                Sending is stopped{controls?.stop_set_by ? ` by ${controls.stop_set_by}` : ""}
                {controls?.stop_reason ? `: ${controls.stop_reason}` : "."}
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={stopReason}
              onChange={(e) => setStopReason(e.target.value)}
              placeholder={stopped ? "Reason for resuming (optional)" : "Reason (e.g. wrong pricing in drafts)"}
              className={`w-64 ${inputClass}`}
            />
            {stopped ? (
              <button
                type="button"
                disabled={working}
                onClick={() =>
                  void run(async () => {
                    await api.setStopAllSending(false, stopReason.trim());
                    setStopReason("");
                    onNotify?.("ok", "Sending resumed.");
                    await load();
                  })
                }
                className="h-10 px-5 rounded-full bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
              >
                <Play className="h-4 w-4" /> Resume sending
              </button>
            ) : (
              <button
                type="button"
                disabled={working}
                onClick={() =>
                  void run(async () => {
                    await api.setStopAllSending(true, stopReason.trim());
                    setStopReason("");
                    onNotify?.("ok", "All sending stopped.");
                    await load();
                  })
                }
                className="h-10 px-5 rounded-full bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
              >
                <OctagonX className="h-4 w-4" /> Stop all sending
              </button>
            )}
          </div>
        </div>

        <div className="pt-3 border-t border-slate-200/60 dark:border-white/10 space-y-2">
          <p className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
            Pause single workflows for this client
          </p>
          {!controls || controls.workflows.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">No workflows found.</p>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
              {controls.workflows.map((wf) => {
                const isPaused = paused.has(wf);
                return (
                  <div key={wf} className="rounded-2xl glass-card px-3 py-2 flex items-center justify-between gap-2">
                    <span className="text-xs text-slate-800 dark:text-slate-200 truncate" title={wf}>
                      {humanize(wf)}
                    </span>
                    <button
                      type="button"
                      disabled={working}
                      onClick={() =>
                        void run(async () => {
                          await api.setWorkflowPaused({
                            entity_id: entityId,
                            workflow: wf,
                            paused: !isPaused,
                            reason: stopReason.trim(),
                          });
                          onNotify?.("ok", `${humanize(wf)}: ${isPaused ? "resumed" : "paused"}.`);
                          await load();
                        })
                      }
                      className={`h-7 px-3 rounded-full text-[11px] font-semibold inline-flex items-center gap-1 ${
                        isPaused
                          ? "bg-amber-500/20 text-amber-800 dark:text-amber-200"
                          : "icon-orb text-slate-700 dark:text-slate-200"
                      }`}
                    >
                      {isPaused ? (
                        <>
                          <Play className="h-3 w-3" /> Resume
                        </>
                      ) : (
                        <>
                          <Pause className="h-3 w-3" /> Pause
                        </>
                      )}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* b) Automation levels */}
      <div className="glass-shell rounded-[26px] p-5 space-y-3">
        <div>
          <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Automation level per task</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            L1: tool prepares, a person acts on the platform. L2: one tap approve. L3: tool acts alone, 10% weekly spot-check.
          </p>
        </div>
        {levels.length === 0 ? (
          <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
            No tasks found.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="py-2 pr-3 font-semibold">Task</th>
                  <th className="py-2 pr-3 font-semibold">Owner</th>
                  <th className="py-2 pr-3 font-semibold">Level</th>
                  <th className="py-2 pr-3 font-semibold">Min. confidence</th>
                  <th className="py-2 pr-3 font-semibold">Target</th>
                  <th className="py-2 font-semibold"></th>
                </tr>
              </thead>
              <tbody>
                {levels.map((row) => {
                  const draft = drafts[row.task_key] ?? {
                    level: row.level,
                    threshold: String(row.confidence_threshold ?? ""),
                  };
                  const changed =
                    draft.level !== row.level || draft.threshold !== String(row.confidence_threshold ?? "");
                  return (
                    <tr key={row.task_key} className="border-t border-slate-200/60 dark:border-white/10 align-middle">
                      <td className="py-2 pr-3">
                        <p className="text-slate-800 dark:text-slate-200">{row.label}</p>
                        {row.note && <p className="text-[11px] text-slate-400">{row.note}</p>}
                      </td>
                      <td className="py-2 pr-3 text-slate-500 dark:text-slate-400">{row.owner}</td>
                      <td className="py-2 pr-3 min-w-[170px]">
                        <GlassSelect
                          value={draft.level}
                          onChange={(v) =>
                            setDrafts({ ...drafts, [row.task_key]: { ...draft, level: v as AutomationLevel } })
                          }
                          options={LEVEL_OPTIONS}
                          ariaLabel={`Automation level for ${row.label}`}
                        />
                      </td>
                      <td className="py-2 pr-3">
                        <input
                          type="number"
                          min={0}
                          max={1}
                          step={0.05}
                          value={draft.threshold}
                          onChange={(e) =>
                            setDrafts({ ...drafts, [row.task_key]: { ...draft, threshold: e.target.value } })
                          }
                          aria-label={`Minimum confidence for ${row.label}`}
                          className={`w-20 ${inputClass}`}
                        />
                      </td>
                      <td className="py-2 pr-3 text-slate-500 dark:text-slate-400">{row.target_level}</td>
                      <td className="py-2 text-right">
                        <button
                          type="button"
                          disabled={working || !changed}
                          onClick={() =>
                            void run(async () => {
                              const t = parseFloat(draft.threshold);
                              await api.setAutomationLevel({
                                entity_id: entityId,
                                task_key: row.task_key,
                                level: draft.level,
                                confidence_threshold: Number.isFinite(t) ? Math.min(1, Math.max(0, t)) : undefined,
                              });
                              onNotify?.("ok", `${row.label}: saved as ${draft.level}.`);
                              await load();
                            })
                          }
                          className="h-8 px-4 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-[11px] font-semibold disabled:opacity-40"
                        >
                          Save
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* c) AI accuracy */}
      <div className="glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">AI Accuracy</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              How each helper scores on its test set, how often drafts are approved without edits, and spot-check mistakes.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <div className="rounded-2xl glass-card px-4 py-2 text-right">
              <p className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">Hours saved this week</p>
              <p className="text-lg font-semibold text-emerald-700 dark:text-emerald-300">
                {accuracy ? accuracy.hours_saved_this_week.toFixed(1) : "0.0"}
              </p>
            </div>
            <button
              type="button"
              disabled={working}
              onClick={() =>
                void run(async () => {
                  const res = await api.runAccuracyEval(entityId);
                  onNotify?.(
                    res.all_passed ? "ok" : "err",
                    res.all_passed
                      ? `Accuracy check done. ${res.stored} result(s) saved, all helpers passed.`
                      : `Accuracy check done. ${res.stored} result(s) saved, some helpers are below the bar.`
                  );
                  await load();
                })
              }
              className="h-10 px-4 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
            >
              <ShieldCheck className="h-4 w-4" /> {working ? "Working..." : "Run accuracy check"}
            </button>
          </div>
        </div>
        {!accuracy || accuracy.helpers.length === 0 ? (
          <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
            Nothing measured yet. Run the accuracy check to score each helper.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="py-2 pr-3 font-semibold">Task</th>
                  <th className="py-2 pr-3 font-semibold text-right">Test accuracy</th>
                  <th className="py-2 pr-3 font-semibold">Test set used</th>
                  <th className="py-2 pr-3 font-semibold text-right">Approved without edits</th>
                  <th className="py-2 pr-3 font-semibold text-right">Spot-check mistakes</th>
                  <th className="py-2 pr-3 font-semibold">Level</th>
                  <th className="py-2 font-semibold text-right">Hours saved</th>
                </tr>
              </thead>
              <tbody>
                {accuracy.helpers.map((h) => (
                  <tr key={`${h.helper}-${h.task_key}`} className="border-t border-slate-200/60 dark:border-white/10">
                    <td className="py-2 pr-3">
                      <p className="text-slate-800 dark:text-slate-200">{h.task_label || h.task_key}</p>
                      <p className="text-[11px] text-slate-400">{humanize(h.helper)}</p>
                    </td>
                    <td className="py-2 pr-3 text-right">
                      <span className={h.holdout_accuracy === null ? "text-slate-400" : "font-semibold text-slate-900 dark:text-slate-100"}>
                        {pct(h.holdout_accuracy)}
                      </span>
                      {h.holdout_count > 0 && <span className="text-[11px] text-slate-400"> ({h.holdout_count})</span>}
                    </td>
                    <td className="py-2 pr-3 text-slate-500 dark:text-slate-400">{h.eval_set || "not measured yet"}</td>
                    <td className="py-2 pr-3 text-right">
                      <span className={h.approve_without_edit_rate === null ? "text-slate-400" : "text-slate-900 dark:text-slate-100"}>
                        {pct(h.approve_without_edit_rate)}
                      </span>
                      {h.decided_count > 0 && <span className="text-[11px] text-slate-400"> ({h.decided_count})</span>}
                    </td>
                    <td className="py-2 pr-3 text-right">
                      <span className={h.spot_check_error_rate === null ? "text-slate-400" : "text-slate-900 dark:text-slate-100"}>
                        {pct(h.spot_check_error_rate)}
                      </span>
                      {h.spot_checks > 0 && <span className="text-[11px] text-slate-400"> ({h.spot_checks})</span>}
                    </td>
                    <td className="py-2 pr-3">
                      <span className="px-2 py-0.5 rounded-full icon-orb text-[11px] font-semibold text-slate-700 dark:text-slate-200">
                        {h.level}
                      </span>
                    </td>
                    <td className="py-2 text-right font-semibold text-slate-900 dark:text-slate-100">
                      {(h.hours_saved_this_week ?? 0).toFixed(1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* d) Weekly spot-check */}
      <div className="glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Weekly spot-check</h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              A sample of what the tool sent on its own. Mark each one as correct or a mistake.
            </p>
          </div>
          <span className="text-xs font-semibold px-3 py-1 rounded-full icon-orb text-slate-700 dark:text-slate-200">
            {spotChecks.length} waiting
          </span>
        </div>
        {demotedNotice && (
          <div className="rounded-2xl bg-amber-500/15 text-amber-800 dark:text-amber-200 text-xs px-4 py-3 flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{demotedNotice}</span>
          </div>
        )}
        {spotChecks.length === 0 ? (
          <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
            Nothing to check right now.
          </div>
        ) : (
          <div className="space-y-3">
            {spotChecks.map((sc) => {
              const decide = (result: "ok" | "error") =>
                void run(async () => {
                  const res = await api.recordSpotCheck(sc.id, {
                    entity_id: entityId,
                    result,
                    note: (spotNotes[sc.id] ?? "").trim(),
                  });
                  if (res.demoted) {
                    setDemotedNotice(
                      `${sc.task_label || sc.task_key} was moved back to L2 (one tap approve) because ${pct(
                        res.error_rate
                      )} of its last ${res.checked} spot-checks were mistakes.`
                    );
                  }
                  onNotify?.("ok", result === "ok" ? "Marked as correct." : "Marked as a mistake.");
                  await load();
                });
              return (
                <div key={sc.id} className="rounded-2xl glass-card p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                        {sc.title || sc.task_label}
                      </p>
                      <p className="text-[11px] text-slate-400">
                        {sc.task_label || sc.task_key}
                        {sc.week_label ? ` · ${sc.week_label}` : ""}
                      </p>
                    </div>
                  </div>
                  <p className="text-xs text-slate-700 dark:text-slate-300 whitespace-pre-wrap max-h-48 overflow-y-auto">
                    {sc.text}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <input
                      value={spotNotes[sc.id] ?? ""}
                      onChange={(e) => setSpotNotes({ ...spotNotes, [sc.id]: e.target.value })}
                      placeholder="What was wrong? (optional)"
                      className={`flex-1 min-w-[180px] ${inputClass}`}
                    />
                    <button
                      type="button"
                      disabled={working}
                      onClick={() => decide("ok")}
                      className="h-9 px-4 rounded-full bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Correct
                    </button>
                    <button
                      type="button"
                      disabled={working}
                      onClick={() => decide("error")}
                      className="h-9 px-4 rounded-full bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-60"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Mistake
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* e) Alerts */}
      <div className="glass-shell rounded-[26px] p-5 space-y-3">
        <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Recent alerts</h3>
        {alerts.length === 0 ? (
          <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
            No alerts.
          </div>
        ) : (
          <div className="space-y-2">
            {alerts.map((al) => {
              const sev = (al.severity || "").toLowerCase();
              const tone =
                sev === "critical" || sev === "error" || sev === "high"
                  ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                  : sev === "warning" || sev === "warn" || sev === "medium"
                    ? "bg-amber-500/15 text-amber-800 dark:text-amber-200"
                    : "icon-orb text-slate-700 dark:text-slate-200";
              return (
                <div key={al.id} className="rounded-2xl glass-card p-3 flex items-start justify-between gap-3">
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${tone}`}>
                        {humanize(al.kind)}
                      </span>
                      {al.delivered_via && (
                        <span className="text-[10px] text-slate-400">sent via {al.delivered_via}</span>
                      )}
                    </div>
                    <p className="text-xs text-slate-800 dark:text-slate-200">{al.message}</p>
                  </div>
                  <span className="shrink-0 text-[11px] text-slate-400 whitespace-nowrap">{fmtTime(al.created_at)}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
