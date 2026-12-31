"use client";

import { useEffect, useState } from "react";
import { ArrowUpRight, Inbox, Play } from "lucide-react";
import type { DomainId } from "@/lib/navigation";
import type { ActivityRunItem, TodayTaskItem, WorkflowScheduleItem } from "@/lib/types";
import { Avatar, Button, EmptyState, HalfDonutGauge, IconCircleButton, Panel, StatusPill } from "@/components/ui";
import ActivityFeed from "./assistant/ActivityFeed";
import { storedClientId } from "./assistant/agentApi";

interface TodayAndActivityViewProps {
  subView: "overview" | "activity";
  tasks: TodayTaskItem[];
  runs: ActivityRunItem[];
  schedule: WorkflowScheduleItem[];
  busy: boolean;
  onTriggerWorkflow: (workflow: string) => Promise<void>;
  onNavigate: (domain: DomainId, subOption?: string) => void;
  /** Active client. When not passed, the client saved by the page shell is used. */
  clientId?: string;
}

const QUICK_WORKFLOW_BUTTONS: Array<{ workflow: string; label: string }> = [
  { workflow: "jobs_find_check", label: "Find jobs" },
  { workflow: "communities_find_check", label: "Find community buyers" },
  { workflow: "content_competitor_watch", label: "Watch competitors" },
  { workflow: "outbound_lead_find", label: "Find leads" },
  { workflow: "tenders_find_read", label: "Find tenders" },
  { workflow: "offline_shop_scan", label: "Find local shops" },
];

const PILLAR_LABEL: Record<string, string> = {
  jobs: "Jobs",
  communities: "Communities",
  content: "Content",
  outbound: "Outbound",
  tenders: "Tenders",
  offline: "Offline",
  inbound: "Inbound",
};

export default function TodayAndActivityView({
  subView,
  tasks,
  runs,
  schedule,
  busy,
  onTriggerWorkflow,
  onNavigate,
  clientId,
}: TodayAndActivityViewProps) {
  const [activeClient, setActiveClient] = useState<string>(clientId || "humble_solutions");

  // Follow the client the page shell has selected (it saves it to localStorage).
  useEffect(() => {
    setActiveClient(clientId || storedClientId());
  }, [clientId, runs, tasks]);

  const isActivity = subView === "activity";
  // Reload the feed whenever the run list changes (a workflow was run, or the client switched).
  const refreshKey = `${activeClient}:${runs.length}:${runs[0]?.id ?? 0}`;
  const finishedRuns = runs.filter((r) => !/fail|error/i.test(r.status)).length;
  const strongFit = tasks.filter((t) => t.score >= 7).length;

  return (
    <div className="space-y-5">
      <Panel
        title={isActivity ? "Activity log" : "Today"}
        subtitle="Run any workflow now. Each run finds, checks and drafts; nothing is sent without approval."
      >
        <div className="flex flex-wrap gap-2">
          {QUICK_WORKFLOW_BUTTONS.map((btn) => (
            <Button
              key={btn.workflow}
              variant="secondary"
              size="sm"
              icon={Play}
              disabled={busy}
              onClick={() => void onTriggerWorkflow(btn.workflow)}
            >
              {btn.label}
            </Button>
          ))}
        </div>
      </Panel>

      {!isActivity && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <Panel
            title="Action list"
            subtitle={`${tasks.length} waiting for you`}
            as="h3"
            className="lg:col-span-8"
            actions={
              <>
                <IconCircleButton icon={Inbox} label="Open inbox" onClick={() => onNavigate("inbox", "queue")} />
                <Button size="sm" className="hidden sm:inline-flex" onClick={() => onNavigate("inbox", "queue")}>
                  Open inbox
                </Button>
              </>
            }
          >
            {tasks.length === 0 ? (
              <EmptyState title="All clear" description="Nothing is waiting for you right now." />
            ) : (
              <ul className="space-y-2.5">
                {tasks.map((task) => (
                  <li key={task.id} className="glass-card flex items-center gap-3 rounded-[22px] px-3.5 py-3">
                    <Avatar name={PILLAR_LABEL[task.pillar] ?? task.pillar} size="md" decorative />
                    <div className="min-w-0 flex-1">
                      <p className="line-clamp-2 text-[13px] font-semibold leading-snug text-[var(--gtm-ink)]">{task.title}</p>
                      <p className="mt-0.5 truncate text-xs text-[var(--gtm-muted)]">
                        {PILLAR_LABEL[task.pillar] ?? task.pillar} - {task.origin}
                      </p>
                    </div>
                    <StatusPill tone={task.score >= 7 ? "done" : "waiting"} size="sm" className="hidden shrink-0 sm:inline-flex">
                      Fit {task.score}/10
                    </StatusPill>
                    <Button
                      variant="secondary"
                      size="sm"
                      className="shrink-0"
                      onClick={() => onNavigate(task.target_tab as DomainId)}
                      aria-label={`${task.action_label}: ${task.title}`}
                    >
                      <span className="hidden md:inline">{task.action_label}</span>
                      <ArrowUpRight aria-hidden="true" className="h-4 w-4" />
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel title="At a glance" as="h3" className="lg:col-span-4" bodyClassName="grid grid-cols-2 gap-4 lg:grid-cols-1">
            <HalfDonutGauge
              value={finishedRuns}
              max={runs.length || undefined}
              label="Runs that worked"
              tone="periwinkle"
              caption={runs.length ? `${finishedRuns} of ${runs.length} recent runs` : "No runs yet"}
            />
            <HalfDonutGauge
              value={tasks.length}
              max={tasks.length || undefined}
              label="Waiting for you"
              tone="coral"
              caption={`${strongFit} with a strong fit`}
            />
          </Panel>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <ActivityFeed
          className="lg:col-span-7"
          clientId={activeClient}
          limit={isActivity ? 60 : 12}
          refreshKey={refreshKey}
          title={isActivity ? "What the helpers did" : "Recent activity"}
        />

        <Panel title="Workflow schedule" subtitle="When each helper runs on its own" as="h3" className="lg:col-span-5">
          {schedule.length === 0 ? (
            <p className="text-sm text-[var(--gtm-muted)]">No schedule loaded.</p>
          ) : (
            <ul className="space-y-2">
              {schedule.map((item) => (
                <li key={item.workflow} className="glass-card flex items-center gap-3 rounded-[22px] px-3.5 py-3">
                  <Avatar name={PILLAR_LABEL[item.pillar] ?? item.pillar} size="sm" decorative />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[13px] font-semibold text-[var(--gtm-ink)]">{item.label}</p>
                    <p className="text-[11px] text-[var(--gtm-muted)]">{item.schedule}</p>
                  </div>
                  <Button variant="secondary" size="sm" disabled={busy} onClick={() => void onTriggerWorkflow(item.workflow)}>
                    Run
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
