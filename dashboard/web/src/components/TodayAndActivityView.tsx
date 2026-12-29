"use client";

import { ArrowUpRight, CheckCircle2, Clock3, Play } from "lucide-react";
import type { DomainId } from "@/lib/navigation";
import type { ActivityRunItem, TodayTaskItem, WorkflowScheduleItem } from "@/lib/types";

interface TodayAndActivityViewProps {
  subView: "overview" | "activity";
  tasks: TodayTaskItem[];
  runs: ActivityRunItem[];
  schedule: WorkflowScheduleItem[];
  busy: boolean;
  onTriggerWorkflow: (workflow: string) => Promise<void>;
  onNavigate: (domain: DomainId, subOption?: string) => void;
}

const QUICK_WORKFLOW_BUTTONS: Array<{ workflow: string; label: string }> = [
  { workflow: "jobs_find_check", label: "Find Jobs" },
  { workflow: "communities_find_check", label: "Find Community Buyers" },
  { workflow: "content_competitor_watch", label: "Watch Competitors" },
  { workflow: "outbound_reply_sorter", label: "Find Leads" },
  { workflow: "tenders_find_read", label: "Find Tenders" },
  { workflow: "offline_shop_scan", label: "Find Local Shops" },
];

export default function TodayAndActivityView({
  subView,
  tasks,
  runs,
  schedule,
  busy,
  onTriggerWorkflow,
  onNavigate,
}: TodayAndActivityViewProps) {
  return (
    <div className="space-y-5">
      {/* Quick Run Bar */}
      <div className="glass-shell rounded-[26px] p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
            {subView === "activity" ? "Activity Log & Schedules" : "Today's Priority Tasks (max 15)"}
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Run any workflow in one click. Every step uses Find -&gt; Check -&gt; Write -&gt; Approve.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {QUICK_WORKFLOW_BUTTONS.map((btn) => (
            <button
              key={btn.workflow}
              type="button"
              disabled={busy}
              onClick={() => void onTriggerWorkflow(btn.workflow)}
              className="h-8 px-3.5 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1.5 hover:brightness-105 disabled:opacity-50"
            >
              <Play className="h-3 w-3 text-emerald-600" />
              {btn.label}
            </button>
          ))}
        </div>
      </div>

      {subView !== "activity" && (
        <div className="glass-shell rounded-[26px] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">
              Action List ({tasks.length})
            </h3>
            <button
              type="button"
              onClick={() => onNavigate("inbox", "queue")}
              className="h-8 px-3.5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold"
            >
              Open Full Inbox
            </button>
          </div>
          <div className="space-y-2">
            {tasks.map((task) => (
              <div
                key={task.id}
                className="glass-card rounded-2xl px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs"
              >
                <div className="space-y-0.5 min-w-0">
                  <p className="font-semibold text-slate-900 dark:text-slate-100">{task.title}</p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    {task.pillar} · Source: {task.origin} · Fit {task.score}/10
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate(task.target_tab as DomainId)}
                  className="h-8 px-3.5 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1 shrink-0"
                >
                  {task.action_label}
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Activity Log + Recurring Schedules */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
          <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">
            Recent Activity ({runs.length})
          </h3>
          {runs.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-slate-400">
              No workflow runs yet for this client. Click any workflow button above to start.
            </p>
          ) : (
            <div className="space-y-2">
              {runs.map((run) => (
                <div key={run.id} className="glass-card rounded-2xl px-4 py-3 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900 dark:text-slate-100 inline-flex items-center gap-1.5">
                      <CheckCircle2
                        className={`h-3.5 w-3.5 ${
                          run.status === "completed" ? "text-emerald-500" : "text-rose-500"
                        }`}
                      />
                      {run.summary || run.workflow}
                    </span>
                    <span className="text-[11px] text-slate-400">{run.duration_ms}ms</span>
                  </div>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Trigger: {run.trigger} · Status: {run.status}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-3">
          <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100 inline-flex items-center gap-1.5">
            <Clock3 className="h-4 w-4 text-indigo-500" />
            Default Workflow Schedule
          </h3>
          <div className="space-y-2">
            {schedule.map((item) => (
              <div
                key={item.workflow}
                className="glass-card rounded-2xl px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs"
              >
                <div>
                  <p className="font-semibold text-slate-900 dark:text-slate-100">{item.label}</p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">{item.schedule}</p>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void onTriggerWorkflow(item.workflow)}
                  className="h-7 px-3 rounded-full icon-orb text-[11px] font-semibold"
                >
                  Run
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
