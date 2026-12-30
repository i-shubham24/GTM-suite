"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Clock, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { TimeAuditEntry, TimeAuditSummary, TimeAuditTask } from "@/lib/types";
import GlassSelect from "./GlassSelect";

interface TimeAuditPanelProps {
  entityId: string;
  onNotify?: (kind: "ok" | "err", text: string) => void;
}

const inputClass =
  "rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none";

function todayIso(): string {
  const d = new Date();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${mm}-${dd}`;
}

function fmtHours(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "0";
  return n.toFixed(1);
}

export default function TimeAuditPanel({ entityId, onNotify }: TimeAuditPanelProps) {
  const [tasks, setTasks] = useState<TimeAuditTask[]>([]);
  const [entries, setEntries] = useState<TimeAuditEntry[]>([]);
  const [summary, setSummary] = useState<TimeAuditSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [teammate, setTeammate] = useState("");
  const [taskKey, setTaskKey] = useState("");
  const [minutes, setMinutes] = useState("30");
  const [toolUsed, setToolUsed] = useState("");
  const [date, setDate] = useState(todayIso());
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [t, logs, sum] = await Promise.all([
        api.getTimeAuditTasks(),
        api.listTimeLogs(entityId),
        api.getTimeAuditSummary(entityId),
      ]);
      setTasks(t.tasks);
      setEntries(logs.items);
      setSummary(sum);
      setTaskKey((prev) => prev || t.tasks[0]?.key || "");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the time audit.");
    } finally {
      setLoading(false);
    }
  }, [entityId]);

  useEffect(() => {
    void load();
  }, [load]);

  const taskOptions = useMemo(() => tasks.map((t) => ({ value: t.key, label: t.label })), [tasks]);
  const taskLabel = useMemo(() => {
    const map: Record<string, string> = {};
    tasks.forEach((t) => {
      map[t.key] = t.label;
    });
    return map;
  }, [tasks]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const mins = parseInt(minutes, 10);
    if (!teammate.trim() || !taskKey || !Number.isFinite(mins) || mins < 1) {
      onNotify?.("err", "Add a name, pick a task and enter the minutes spent.");
      return;
    }
    setSaving(true);
    try {
      await api.logTime({
        entity_id: entityId,
        teammate: teammate.trim(),
        task_key: taskKey,
        minutes: mins,
        tool_used: toolUsed.trim(),
        date: date || undefined,
        note: note.trim(),
      });
      onNotify?.("ok", `Logged ${mins} min for ${teammate.trim()}.`);
      setNote("");
      await load();
    } catch (err) {
      onNotify?.("err", err instanceof Error ? err.message : "Could not log time.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="glass-shell rounded-[26px] p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">Time Audit</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Each teammate logs GTM work for 5 working days; this replaces the estimates.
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

      <form onSubmit={submit} className="glass-shell rounded-[26px] p-5 space-y-3">
        <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Log time</h3>
        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-center">
          <input
            required
            value={teammate}
            onChange={(e) => setTeammate(e.target.value)}
            placeholder="Teammate name"
            className={`sm:col-span-3 ${inputClass}`}
          />
          <div className="sm:col-span-4">
            <GlassSelect value={taskKey} onChange={setTaskKey} options={taskOptions} ariaLabel="Task" />
          </div>
          <input
            type="number"
            min={1}
            max={1440}
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
            placeholder="Minutes"
            aria-label="Minutes"
            className={`sm:col-span-2 ${inputClass}`}
          />
          <input
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
            aria-label="Date"
            className={`sm:col-span-3 ${inputClass}`}
          />
          <input
            value={toolUsed}
            onChange={(e) => setToolUsed(e.target.value)}
            placeholder="Tool used (e.g. Gmail, LinkedIn)"
            className={`sm:col-span-4 ${inputClass}`}
          />
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Note (optional)"
            className={`sm:col-span-6 ${inputClass}`}
          />
          <button
            type="submit"
            disabled={saving || !taskKey}
            className="sm:col-span-2 h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold inline-flex items-center justify-center gap-1.5 px-3 disabled:opacity-60"
          >
            <Clock className="h-3.5 w-3.5" /> {saving ? "Saving..." : "Log time"}
          </button>
        </div>
      </form>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <div className="glass-shell rounded-[26px] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Hours per week by task</h3>
            {summary && (
              <span className="text-[11px] font-semibold px-3 py-1 rounded-full icon-orb text-slate-700 dark:text-slate-200">
                {fmtHours(summary.total_hours_per_week)} h/week · {summary.entries} entries · {fmtHours(summary.weeks_covered)} weeks
              </span>
            )}
          </div>
          {!summary || summary.by_task.length === 0 ? (
            <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
              No time logged yet. Estimates are used until real entries come in.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-[11px] uppercase tracking-wider text-slate-400">
                    <th className="py-2 pr-3 font-semibold">Task</th>
                    <th className="py-2 pr-3 font-semibold text-right">Logged h/week</th>
                    <th className="py-2 pr-3 font-semibold text-right">Estimate</th>
                    <th className="py-2 font-semibold text-right">Entries</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_task.map((row) => (
                    <tr key={row.task_key} className="border-t border-slate-200/60 dark:border-white/10">
                      <td className="py-2 pr-3 text-slate-800 dark:text-slate-200">{row.label}</td>
                      <td className="py-2 pr-3 text-right font-semibold text-slate-900 dark:text-slate-100">
                        {fmtHours(row.hours_per_week)}
                      </td>
                      <td className="py-2 pr-3 text-right text-slate-500 dark:text-slate-400">
                        {fmtHours(row.estimate_hours_per_week)}
                      </td>
                      <td className="py-2 text-right text-slate-500 dark:text-slate-400">{row.entries}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="glass-shell rounded-[26px] p-5 space-y-3">
          <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Hours per week by person</h3>
          {!summary || summary.by_person.length === 0 ? (
            <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
              Nobody has logged time yet.
            </div>
          ) : (
            <div className="space-y-2">
              {summary.by_person.map((p) => (
                <div key={p.teammate} className="rounded-2xl glass-card p-3 flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">{p.teammate}</p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      {p.top_tasks.length === 0
                        ? "No tasks yet"
                        : p.top_tasks
                            .map((t) => `${taskLabel[t.task_key] ?? t.task_key} (${fmtHours(t.hours_per_week)} h)`)
                            .join(", ")}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs font-semibold text-slate-900 dark:text-slate-100">
                    {fmtHours(p.hours_per_week)} h/week
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="glass-shell rounded-[26px] p-5 space-y-3">
        <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">Latest entries</h3>
        {entries.length === 0 ? (
          <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
            No entries yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-left text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="py-2 pr-3 font-semibold">Date</th>
                  <th className="py-2 pr-3 font-semibold">Teammate</th>
                  <th className="py-2 pr-3 font-semibold">Task</th>
                  <th className="py-2 pr-3 font-semibold text-right">Minutes</th>
                  <th className="py-2 pr-3 font-semibold">Tool</th>
                  <th className="py-2 font-semibold">Note</th>
                </tr>
              </thead>
              <tbody>
                {entries.slice(0, 50).map((row) => (
                  <tr key={row.id} className="border-t border-slate-200/60 dark:border-white/10">
                    <td className="py-2 pr-3 text-slate-500 dark:text-slate-400 whitespace-nowrap">{row.date}</td>
                    <td className="py-2 pr-3 text-slate-800 dark:text-slate-200">{row.teammate}</td>
                    <td className="py-2 pr-3 text-slate-800 dark:text-slate-200">
                      {row.task_label || taskLabel[row.task_key] || row.task_key}
                    </td>
                    <td className="py-2 pr-3 text-right font-semibold text-slate-900 dark:text-slate-100">{row.minutes}</td>
                    <td className="py-2 pr-3 text-slate-500 dark:text-slate-400">{row.tool_used || "-"}</td>
                    <td className="py-2 text-slate-500 dark:text-slate-400">{row.note || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
