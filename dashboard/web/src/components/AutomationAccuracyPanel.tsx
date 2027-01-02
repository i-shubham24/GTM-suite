"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  OctagonX,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  AccuracyDashboard,
  AlertItem,
  AutomationLevel,
  AutomationLevelItem,
  ControlsState,
  SpotCheckItem,
} from "@/lib/types";
import {
  Avatar,
  Button,
  DataTable,
  EmptyState,
  IconCircleButton,
  Panel,
  SelectField,
  StatusPill,
  TextField,
  FIELD_SURFACE,
} from "@/components/ui";

interface AutomationAccuracyPanelProps {
  entityId: string;
  onNotify?: (kind: "ok" | "err", text: string) => void;
}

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
    <div className="space-y-6">
      <Panel
        title="Automation & AI Accuracy"
        subtitle="What runs on its own, and how accurate it is."
        actions={
          <IconCircleButton
            icon={RefreshCw}
            label={loading ? "Refreshing automation data" : "Refresh automation data"}
            disabled={loading}
            onClick={() => void load()}
          />
        }
      >
        {error && <StatusPill tone="danger">{error}</StatusPill>}
      </Panel>

      <Panel
        title="Stop all sending"
        tone={stopped ? "peach" : "mint"}
        subtitle="Stops every message, post and email, for all clients."
        actions={<StatusPill tone={stopped ? "waiting" : "done"}>{stopped ? "Stopped" : "Running"}</StatusPill>}
      >
        {stopped && (
          <p className="mb-4 text-sm text-[var(--gtm-muted)]">
            Sending is stopped{controls?.stop_set_by ? ` by ${controls.stop_set_by}` : ""}
            {controls?.stop_reason ? `: ${controls.stop_reason}` : "."}
          </p>
        )}
        <div className="flex flex-wrap items-end gap-3">
          <TextField
            className="min-w-[220px] flex-1"
            label={stopped ? "Reason for resuming" : "Reason"}
            hint={stopped ? "Optional" : "e.g. wrong pricing in drafts"}
            value={stopReason}
            onChange={(e) => setStopReason(e.target.value)}
          />
          {stopped ? (
            <Button
              variant="primary"
              disabled={working}
              icon={Play}
              onClick={() =>
                void run(async () => {
                  await api.setStopAllSending(false, stopReason.trim());
                  setStopReason("");
                  onNotify?.("ok", "Sending resumed.");
                  await load();
                })
              }
            >
              Resume sending
            </Button>
          ) : (
            <Button
              variant="secondary"
              disabled={working}
              icon={OctagonX}
              onClick={() =>
                void run(async () => {
                  await api.setStopAllSending(true, stopReason.trim());
                  setStopReason("");
                  onNotify?.("ok", "All sending stopped.");
                  await load();
                })
              }
            >
              Stop all sending
            </Button>
          )}
        </div>

        <div className="mt-6 border-t border-[var(--gtm-hairline)] pt-5">
          <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
            Pause single workflows for this client
          </p>
          {!controls || controls.workflows.length === 0 ? (
            <EmptyState title="No workflows found" description="Workflow controls will appear when available." />
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {controls.workflows.map((wf) => {
                const isPaused = paused.has(wf);
                return (
                  <div
                    key={wf}
                    className="flex items-center justify-between gap-3 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4"
                  >
                    <span className="truncate text-sm font-medium text-[var(--gtm-ink)]" title={wf}>
                      {humanize(wf)}
                    </span>
                    <Button
                      size="sm"
                      variant={isPaused ? "primary" : "secondary"}
                      disabled={working}
                      icon={isPaused ? Play : Pause}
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
                    >
                      {isPaused ? "Resume" : "Pause"}
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </Panel>

      <Panel
        title="Automation level per task"
        subtitle="L1: you act. L2: one-tap approve. L3: runs alone, spot-checked."
      >
        {levels.length === 0 ? (
          <EmptyState title="No tasks found" description="Automation levels will appear when tasks are available." />
        ) : (
          <DataTable
            caption="Automation level and confidence target by task"
            rows={levels}
            getRowId={(row) => row.task_key}
            columns={[
              {
                key: "task",
                header: "Task",
                render: (row) => (
                  <span className="flex items-start gap-3">
                    <Avatar name={row.owner || row.label} size="sm" />
                    <span className="block min-w-[12rem] max-w-[20rem] whitespace-normal break-words">
                      <span className="block text-sm font-medium text-[var(--gtm-ink)]">{row.label}</span>
                      {row.note && <span className="mt-1 block text-xs text-[var(--gtm-muted)]">{row.note}</span>}
                    </span>
                  </span>
                ),
              },
              { key: "owner", header: "Owner" },
              {
                key: "level",
                header: "Level",
                render: (row) => {
                  const draft = drafts[row.task_key] ?? {
                    level: row.level,
                    threshold: String(row.confidence_threshold ?? ""),
                  };
                  return (
                    <SelectField
                      label={`Automation level for ${row.label}`}
                      hideLabel
                      value={draft.level}
                      onChange={(v) =>
                        setDrafts({ ...drafts, [row.task_key]: { ...draft, level: v as AutomationLevel } })
                      }
                      options={LEVEL_OPTIONS.map((option) => ({ value: option.value, label: option.label }))}
                      className="min-w-40"
                    />
                  );
                },
              },
              {
                key: "confidence",
                header: "Min. confidence",
                render: (row) => {
                  const draft = drafts[row.task_key] ?? {
                    level: row.level,
                    threshold: String(row.confidence_threshold ?? ""),
                  };
                  return (
                    <TextField
                      label={`Minimum confidence for ${row.label}`}
                      hideLabel
                      type="number"
                      min={0}
                      max={1}
                      step={0.05}
                      value={draft.threshold}
                      onChange={(e) =>
                        setDrafts({ ...drafts, [row.task_key]: { ...draft, threshold: e.target.value } })
                      }
                    />
                  );
                },
              },
              { key: "target", header: "Target", render: (row) => <StatusPill tone="info" size="sm">{row.target_level}</StatusPill> },
              {
                key: "save",
                header: "",
                className: "text-right",
                render: (row) => {
                  const draft = drafts[row.task_key] ?? {
                    level: row.level,
                    threshold: String(row.confidence_threshold ?? ""),
                  };
                  const changed =
                    draft.level !== row.level || draft.threshold !== String(row.confidence_threshold ?? "");
                  return (
                    <Button
                      size="sm"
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
                    >
                      Save
                    </Button>
                  );
                },
              },
            ]}
          />
        )}
      </Panel>

      <Panel
        title="AI Accuracy"
        subtitle="Scores for each helper."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <div className="rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-4 py-2 text-center">
              <span className="block text-[11px] text-[var(--gtm-muted)]">Hours saved this week</span>
              <span className="block text-lg font-semibold text-[var(--gtm-ink)]">
                {accuracy ? accuracy.hours_saved_this_week.toFixed(1) : "0.0"}
              </span>
            </div>
            <Button
              disabled={working}
              icon={ShieldCheck}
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
            >
              {working ? "Working..." : "Run accuracy check"}
            </Button>
          </div>
        }
      >
        {!accuracy || accuracy.helpers.length === 0 ? (
          <EmptyState
            icon={ShieldCheck}
            title="Nothing measured yet"
            description="Run the accuracy check to score each helper."
          />
        ) : (
          <DataTable
            caption="Accuracy and approval metrics by helper"
            rows={accuracy.helpers}
            getRowId={(row) => `${row.helper}-${row.task_key}`}
            columns={[
              {
                key: "task",
                header: "Task",
                render: (row) => (
                  <span className="flex items-start gap-3">
                    <Avatar name={humanize(row.helper)} size="sm" />
                    <span className="block min-w-[12rem] max-w-[20rem] whitespace-normal break-words">
                      <span className="block text-sm font-medium text-[var(--gtm-ink)]">{row.task_label || row.task_key}</span>
                      <span className="mt-1 block text-xs text-[var(--gtm-muted)]">{humanize(row.helper)}</span>
                    </span>
                  </span>
                ),
              },
              {
                key: "accuracy",
                header: "Test accuracy",
                className: "text-right",
                render: (row) => (
                  <span>
                    <StatusPill tone={row.holdout_accuracy === null ? "neutral" : row.holdout_count < 10 ? "waiting" : "done"} size="sm">
                      {pct(row.holdout_accuracy)}
                    </StatusPill>
                    {row.holdout_count > 0 && (
                      <span
                        className="ml-1 text-xs text-[var(--gtm-muted)]"
                        title={row.holdout_count < 10 ? "Fewer than 10 test rows: too few to trust. Label more real examples." : undefined}
                      >
                        ({row.holdout_count}{row.holdout_count < 10 ? ", too few" : ""})
                      </span>
                    )}
                  </span>
                ),
              },
              { key: "set", header: "Test set used", render: (row) => <span className="block min-w-[8rem] whitespace-normal break-words">{row.eval_set || "not measured yet"}</span> },
              {
                key: "approved",
                header: "Unedited",
                className: "text-right",
                render: (row) => (
                  <span>
                    {pct(row.approve_without_edit_rate)}
                    {row.decided_count > 0 && <span className="ml-1 text-xs text-[var(--gtm-muted)]">({row.decided_count})</span>}
                  </span>
                ),
              },
              {
                key: "mistakes",
                header: "Mistakes",
                className: "text-right",
                render: (row) => (
                  <span>
                    {pct(row.spot_check_error_rate)}
                    {row.spot_checks > 0 && <span className="ml-1 text-xs text-[var(--gtm-muted)]">({row.spot_checks})</span>}
                  </span>
                ),
              },
              { key: "level", header: "Level", render: (row) => <StatusPill tone="info" size="sm">{row.level}</StatusPill> },
              {
                key: "hours",
                header: "Hours saved",
                className: "text-right font-semibold",
                render: (row) => (row.hours_saved_this_week ?? 0).toFixed(1),
              },
            ]}
          />
        )}
      </Panel>

      <Panel
        title="Weekly spot-check"
        tone="violet"
        subtitle="Mark samples of automatic sends as correct or a mistake."
        actions={<StatusPill tone={spotChecks.length > 0 ? "waiting" : "done"}>{spotChecks.length} waiting</StatusPill>}
      >
        {demotedNotice && (
          <div className="mb-4 flex items-start gap-3 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-coral)] bg-[var(--gtm-glass)] p-4 text-sm text-[var(--gtm-ink)]">
            <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--gtm-coral)]" />
            <span>{demotedNotice}</span>
          </div>
        )}
        {spotChecks.length === 0 ? (
          <EmptyState title="Nothing to check right now" description="Pending spot-checks will appear here." />
        ) : (
          <div className="space-y-4">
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
                <div
                  key={sc.id}
                  className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-5"
                >
                  <div className="flex items-start gap-3">
                    <Avatar name={sc.task_label || sc.task_key} size="md" />
                    <div className="min-w-0 flex-1">
                      <p className="break-words text-sm font-semibold text-[var(--gtm-ink)]">{sc.title || sc.task_label}</p>
                      <p className="mt-1 text-xs text-[var(--gtm-muted)]">
                        {sc.task_label || sc.task_key}
                        {sc.week_label ? ` · ${sc.week_label}` : ""}
                      </p>
                    </div>
                  </div>
                  <p className="mt-4 max-h-48 overflow-y-auto whitespace-pre-wrap break-words text-sm text-[var(--gtm-ink)]">
                    {sc.text}
                  </p>
                  <div className="mt-4 flex flex-wrap items-end gap-3">
                    <TextField
                      className="min-w-[180px] flex-1"
                      label={`Review note for ${sc.title || sc.task_label}`}
                      hideLabel
                      value={spotNotes[sc.id] ?? ""}
                      onChange={(e) => setSpotNotes({ ...spotNotes, [sc.id]: e.target.value })}
                      placeholder="What was wrong? (optional)"
                    />
                    <Button variant="secondary" disabled={working} icon={CheckCircle2} onClick={() => decide("ok")}>
                      Correct
                    </Button>
                    <Button variant="secondary" disabled={working} icon={XCircle} onClick={() => decide("error")}>
                      Mistake
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Panel>

      <Panel title="Recent alerts" tone="sand">
        {alerts.length === 0 ? (
          <EmptyState title="No alerts" description="Service and workflow alerts will appear here." />
        ) : (
          <div className="space-y-3">
            {alerts.map((al) => {
              const sev = (al.severity || "").toLowerCase();
              const tone: "danger" | "waiting" | "info" = ["critical", "error", "high"].includes(sev)
                ? "danger"
                : ["warning", "warn", "medium"].includes(sev)
                  ? "waiting"
                  : "info";
              return (
                <div
                  key={al.id}
                  className="flex flex-wrap items-start justify-between gap-3 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4"
                >
                  <div className="flex min-w-0 flex-[1_1_16rem] items-start gap-3">
                    <StatusPill tone={tone}>{humanize(al.kind)}</StatusPill>
                    <div className="min-w-0">
                      <p className="break-words text-sm text-[var(--gtm-ink)]">{al.message}</p>
                      {al.delivered_via && <p className="mt-1 text-xs text-[var(--gtm-muted)]">Sent via {al.delivered_via}</p>}
                    </div>
                  </div>
                  <time className="shrink-0 text-xs text-[var(--gtm-muted)]">{fmtTime(al.created_at)}</time>
                </div>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}
