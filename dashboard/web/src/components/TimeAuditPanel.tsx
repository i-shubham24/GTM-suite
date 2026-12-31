"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Clock, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { TimeAuditEntry, TimeAuditSummary, TimeAuditTask } from "@/lib/types";
import {
  Avatar,
  Button,
  DataTable,
  EmptyState,
  FOCUS_RING,
  IconCircleButton,
  MOTION,
  Panel,
  StatusPill,
  TextField,
  FIELD_SURFACE,
} from "@/components/ui";

interface TimeAuditPanelProps {
  entityId: string;
  onNotify?: (kind: "ok" | "err", text: string) => void;
}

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
    <div className="space-y-6">
      <Panel
        title="Time audit"
        subtitle="Each teammate logs GTM work for 5 working days; this replaces the estimates."
        actions={
          <IconCircleButton
            icon={RefreshCw}
            label={loading ? "Refreshing time audit" : "Refresh time audit"}
            disabled={loading}
            onClick={() => void load()}
            className={loading ? "[&_svg]:animate-spin" : undefined}
          />
        }
      >
        {error && (
          <div
            role="alert"
            className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-coral)] bg-[var(--gtm-glass)] p-4 text-sm text-[var(--gtm-ink)]"
          >
            {error}
          </div>
        )}
      </Panel>

      <Panel title="Log time" subtitle="Record time spent on a task for this client.">
        <form onSubmit={submit} className="grid grid-cols-1 items-end gap-4 sm:grid-cols-2 xl:grid-cols-6">
          <TextField
            className="xl:col-span-1"
            required
            label="Teammate"
            value={teammate}
            onChange={(e) => setTeammate(e.target.value)}
            placeholder="Teammate name"
          />
          <label className="space-y-1.5 text-xs text-[var(--gtm-muted)] xl:col-span-2">
            <span className="block px-1 font-medium">Task</span>
            <select
              value={taskKey}
              onChange={(e) => setTaskKey(e.target.value)}
              aria-label="Task"
              className={`${FIELD_SURFACE} h-12 rounded-full px-5 ${MOTION} ${FOCUS_RING}`}
            >
              {taskOptions.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
          <TextField
            type="number"
            min={1}
            max={1440}
            label="Minutes"
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          />
          <TextField type="date" label="Date" value={date} onChange={(e) => setDate(e.target.value)} />
          <TextField
            label="Tool used"
            value={toolUsed}
            onChange={(e) => setToolUsed(e.target.value)}
            placeholder="e.g. Gmail, LinkedIn"
          />
          <TextField
            className="sm:col-span-2 xl:col-span-4"
            label="Note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Optional"
          />
          <Button type="submit" disabled={saving || !taskKey} icon={Clock} className="sm:col-span-2 xl:col-span-2">
            {saving ? "Saving..." : "Log time"}
          </Button>
        </form>
      </Panel>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Panel
          title="Hours per week by task"
          actions={
            summary ? (
              <StatusPill tone="neutral">
                {fmtHours(summary.total_hours_per_week)} h/week · {summary.entries} entries · {fmtHours(summary.weeks_covered)} weeks
              </StatusPill>
            ) : undefined
          }
        >
          {!summary || summary.by_task.length === 0 ? (
            <EmptyState
              icon={Clock}
              title="No time logged yet"
              description="Estimates are used until real entries come in."
            />
          ) : (
            <DataTable
              caption="Hours per week by task"
              rows={summary.by_task}
              getRowId={(row) => row.task_key}
              columns={[
                { key: "label", header: "Task" },
                {
                  key: "hours",
                  header: "Logged h/week",
                  className: "text-right font-semibold",
                  render: (row) => fmtHours(row.hours_per_week),
                },
                {
                  key: "estimate",
                  header: "Estimate",
                  className: "text-right",
                  render: (row) => fmtHours(row.estimate_hours_per_week),
                },
                { key: "entries", header: "Entries", className: "text-right" },
              ]}
            />
          )}
        </Panel>

        <Panel title="Hours per week by person">
          {!summary || summary.by_person.length === 0 ? (
            <EmptyState
              icon={Clock}
              title="Nobody has logged time yet"
              description="Time totals will appear after teammates add entries."
            />
          ) : (
            <div className="space-y-3">
              {summary.by_person.map((p) => (
                <div
                  key={p.teammate}
                  className="flex items-start justify-between gap-4 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4"
                >
                  <div className="flex min-w-0 items-start gap-3">
                    <Avatar name={p.teammate} size="md" />
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-[var(--gtm-ink)]">{p.teammate}</p>
                      <p className="mt-1 text-xs text-[var(--gtm-muted)]">
                        {p.top_tasks.length === 0
                          ? "No tasks yet"
                          : p.top_tasks
                              .map((t) => `${taskLabel[t.task_key] ?? t.task_key} (${fmtHours(t.hours_per_week)} h)`)
                              .join(", ")}
                      </p>
                    </div>
                  </div>
                  <StatusPill tone="neutral" size="sm">{fmtHours(p.hours_per_week)} h/week</StatusPill>
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <Panel title="Latest entries" subtitle="Showing the 50 most recent entries.">
        {entries.length === 0 ? (
          <EmptyState
            icon={Clock}
            title="No entries yet"
            description="New time logs will appear here."
          />
        ) : (
          <DataTable
            caption="Latest time audit entries"
            rows={entries.slice(0, 50)}
            getRowId={(row) => String(row.id)}
            columns={[
              { key: "date", header: "Date" },
              {
                key: "teammate",
                header: "Teammate",
                render: (row) => (
                  <span className="inline-flex items-center gap-2">
                    <Avatar name={row.teammate} size="sm" />
                    {row.teammate}
                  </span>
                ),
              },
              {
                key: "task",
                header: "Task",
                render: (row) => row.task_label || taskLabel[row.task_key] || row.task_key,
              },
              { key: "minutes", header: "Minutes", className: "text-right font-semibold" },
              { key: "tool", header: "Tool", render: (row) => row.tool_used || "-" },
              { key: "note", header: "Note", render: (row) => row.note || "-" },
            ]}
          />
        )}
      </Panel>
    </div>
  );
}
