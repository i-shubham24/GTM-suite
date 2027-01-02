"use client";

import { useEffect, useState } from "react";
import { ArrowUpRight, Play } from "lucide-react";
import type { DomainId } from "@/lib/navigation";
import type { ActivityRunItem, TodayTaskItem, WorkflowScheduleItem } from "@/lib/types";
import { Avatar, Button, EmptyState, HalfDonutGauge, Panel, PILLAR_TINT, StatusPill, TINT_BG } from "@/components/ui";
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
        subtitle="Nothing is sent without your approval."
        tone="blue"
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
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <Panel
            title="Action list"
            subtitle={`${tasks.length} waiting for you`}
            as="h3"
            className="xl:col-span-8"
            actions={
              <Button size="sm" onClick={() => onNavigate("inbox", "queue")}>
                Open inbox
              </Button>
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
                      <p className="line-clamp-2 break-words text-[13px] font-semibold leading-snug text-[var(--gtm-ink)]">{task.title}</p>
                      <p className="mt-1 flex min-w-0 items-center gap-2 text-xs text-[var(--gtm-muted)]">
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold text-[var(--gtm-ink)] ${TINT_BG[PILLAR_TINT[task.pillar] ?? "sand"]}`}
                        >
                          {PILLAR_LABEL[task.pillar] ?? task.pillar}
                        </span>
                        <span className="truncate">{task.origin}</span>
                      </p>
                    </div>
                    <StatusPill tone={task.score >= 7 ? "soft" : "waiting"} size="sm" className="hidden shrink-0 sm:inline-flex">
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

          <Panel title="At a glance" as="h3" className="xl:col-span-4" bodyClassName="grid grid-cols-2 gap-4 xl:grid-cols-1">
            <div className={`rounded-[24px] p-3 ${TINT_BG.mint}`}>
            <HalfDonutGauge
              value={finishedRuns}
              max={runs.length || undefined}
              label="Runs that worked"
              tone="periwinkle"
              caption={runs.length ? `${finishedRuns} of ${runs.length} recent runs` : "No runs yet"}
            />
            </div>
            <div className={`rounded-[24px] p-3 ${TINT_BG.peach}`}>
            <HalfDonutGauge
              value={tasks.length}
              max={tasks.length || undefined}
              label="Waiting for you"
              tone="coral"
              caption={`${strongFit} with a strong fit`}
            />
            </div>
          </Panel>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <ActivityFeed
          className="xl:col-span-7"
          clientId={activeClient}
          limit={isActivity ? 60 : 12}
          refreshKey={refreshKey}
          title={isActivity ? "What the helpers did" : "Recent activity"}
        />

        <Panel title="Workflow schedule" subtitle="When each helper runs on its own" as="h3" className="xl:col-span-5">
          {schedule.length === 0 ? (
            <p className="text-sm text-[var(--gtm-muted)]">No schedule loaded.</p>
          ) : (
            <ul className="space-y-2">
              {schedule.map((item) => (
                <li key={item.workflow} className="glass-card flex items-center gap-3 rounded-[22px] px-3.5 py-3">
                  <Avatar name={PILLAR_LABEL[item.pillar] ?? item.pillar} size="sm" decorative />
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-2 break-words text-[13px] font-semibold text-[var(--gtm-ink)]">{item.label}</p>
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
