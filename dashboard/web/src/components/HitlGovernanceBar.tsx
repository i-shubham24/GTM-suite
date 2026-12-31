"use client";

import { useState } from "react";
import { Play, RefreshCw } from "lucide-react";
import { Avatar, Button, cx, FOCUS_RING, MOTION, OBSIDIAN_FILL, Panel, StatusPill } from "@/components/ui";

interface HitlGovernanceBarProps {
  busy: boolean;
  onRunDemoScan: () => void;
  onRunLiveScan: () => void;
  onOpenCapture: () => void;
}

const AUTONOMY_LEVELS = [
  { id: "suggest", label: "Suggest only", bars: 1, note: "Gemini scores 1 to 10; no Claude drafts yet." },
  { id: "queue", label: "Draft & queue", bars: 2, note: "Gemini 7 or more: Claude drafts into the approval desk." },
  {
    id: "confirm",
    label: "Approve with safety cap",
    bars: 3,
    note: "Recommended: a person approves in one click, 5 a day at most, 30 minutes apart.",
  },
  { id: "auto", label: "Auto-post API-safe", bars: 4, note: "Reserved for opted-in Discord/webhooks within caps." },
];

const PLAN_STEPS = [
  { num: 1, title: "Poll & capture community threads", sub: "Reddit JSON, Discord API, Substack RSS, Quora/LI/FB safe capture." },
  { num: 2, title: "Gemini Flash triage (1 to 10 score)", sub: "Discard noise < 7; match active client service and target region." },
  { num: 3, title: "Claude Sonnet 90/10 reply craft", sub: "Weave approved case study proof with zero unsolicited links." },
  { num: 4, title: "Human 1-click approve & weekly digest", sub: "Copy-post safely or dispatch via OAuth; compile Friday Substack." },
];

export default function HitlGovernanceBar({
  busy,
  onRunDemoScan,
  onRunLiveScan,
  onOpenCapture,
}: HitlGovernanceBarProps) {
  const [autonomy, setAutonomy] = useState<string>("confirm");
  const activeLevel = AUTONOMY_LEVELS.find((a) => a.id === autonomy) ?? AUTONOMY_LEVELS[2];

  return (
    <div className="grid grid-cols-1 items-stretch gap-5 xl:grid-cols-12">
      {/* 01 Set the limits (AutonomySetting) */}
      <Panel
        className="xl:col-span-6"
        as="h3"
        title={
          <span className="inline-flex items-center gap-2.5">
            <span className={`inline-flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold ${OBSIDIAN_FILL}`}>01</span>
            Set the limits
          </span>
        }
        actions={<StatusPill tone="neutral" size="sm">Safety controls</StatusPill>}
      >
        <div role="radiogroup" aria-label="How much the helpers may do on their own" className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          {AUTONOMY_LEVELS.map((lvl) => {
            const selected = autonomy === lvl.id;
            return (
              <button
                key={lvl.id}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setAutonomy(lvl.id)}
                className={cx(
                  "flex min-h-[92px] flex-col justify-between gap-2.5 rounded-[22px] p-3.5 text-left",
                  selected ? cx(OBSIDIAN_FILL, "shadow-md") : "glass-card text-[var(--gtm-ink)] hover:brightness-[1.02]",
                  MOTION,
                  FOCUS_RING,
                )}
              >
                <span aria-hidden="true" className="flex h-3.5 items-end gap-0.5">
                  {[1, 2, 3, 4].map((b) => (
                    <span
                      key={b}
                      style={{ height: `${b * 3 + 2}px` }}
                      className={cx(
                        "w-1 rounded-full",
                        b <= lvl.bars
                          ? selected
                            ? "bg-[var(--gtm-periwinkle)]"
                            : "bg-[var(--gtm-obsidian)]"
                          : "bg-slate-300 dark:bg-slate-700",
                      )}
                    />
                  ))}
                </span>
                <span className="text-[13px] font-semibold leading-snug">{lvl.label}</span>
              </button>
            );
          })}
        </div>

        <p className="mt-4 text-sm text-[var(--gtm-muted)]">{activeLevel.note}</p>
      </Panel>

      {/* 02 Review the plan (PlanView) */}
      <Panel
        className="xl:col-span-6"
        as="h3"
        title={
          <span className="inline-flex items-center gap-2.5">
            <span className={`inline-flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold ${OBSIDIAN_FILL}`}>02</span>
            Review the plan
          </span>
        }
        actions={<StatusPill tone="neutral" size="sm">4 steps</StatusPill>}
      >
        <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {PLAN_STEPS.map((st) => (
            <li key={st.num} className="glass-card flex items-start gap-3 rounded-[22px] p-3.5">
              <Avatar name={`Step ${st.num}`} initials={String(st.num)} size="sm" decorative />
              <div className="min-w-0">
                <p className="text-[13px] font-semibold leading-snug text-[var(--gtm-ink)]">{st.title}</p>
                <p className="mt-1 text-xs leading-relaxed text-[var(--gtm-muted)]">{st.sub}</p>
              </div>
            </li>
          ))}
        </ol>

        <div className="mt-5 flex flex-wrap items-center gap-2.5">
          <Button
            icon={RefreshCw}
            disabled={busy}
            onClick={onRunLiveScan}
            className={busy ? "[&>svg]:animate-spin" : undefined}
          >
            Go ahead (live scan)
          </Button>
          <Button variant="secondary" icon={Play} disabled={busy} onClick={onRunDemoScan}>
            Run with sample data
          </Button>
          <Button variant="ghost" onClick={onOpenCapture}>
            Capture a thread by hand
          </Button>
        </div>
      </Panel>
    </div>
  );
}
