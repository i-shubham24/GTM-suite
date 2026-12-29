"use client";

import { useState } from "react";
import { Play, RefreshCw } from "lucide-react";

interface HitlGovernanceBarProps {
  busy: boolean;
  onRunDemoScan: () => void;
  onRunLiveScan: () => void;
  onOpenCapture: () => void;
}

const AUTONOMY_LEVELS = [
  { id: "suggest", label: "Suggest only", bars: 1, note: "Gemini scores 1–10; no Claude drafts yet." },
  { id: "queue", label: "Draft & queue", bars: 2, note: "Gemini >= 7 -> Claude drafts into Approval Desk." },
  {
    id: "confirm",
    label: "Approve with safety cap",
    bars: 3,
    note: "Recommended: human 1-click approve, 5/day max & 30m cooldown.",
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
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-stretch">
      {/* 01 Set the limits (AutonomySetting) */}
      <div className="xl:col-span-6 glass-shell rounded-[26px] p-5 flex flex-col justify-between gap-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-md bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-bold">
              01
            </span>
            <h3 className="font-semibold text-base">Set the limits</h3>
          </div>
          <span className="text-xs font-medium text-slate-500 dark:text-slate-400">Safety Controls</span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
          {AUTONOMY_LEVELS.map((lvl) => {
            const selected = autonomy === lvl.id;
            return (
              <button
                key={lvl.id}
                onClick={() => setAutonomy(lvl.id)}
                className={`min-h-[86px] rounded-2xl p-3 text-left transition-all flex flex-col justify-between gap-2.5 ${
                  selected
                    ? "bg-white dark:bg-slate-900 ring-2 ring-[#0d0e12] dark:ring-white shadow-sm"
                    : "glass-card opacity-85 hover:opacity-100"
                }`}
              >
                <div className="flex items-end gap-0.5 h-3.5">
                  {[1, 2, 3, 4].map((b) => (
                    <span
                      key={b}
                      style={{ height: `${b * 3 + 2}px` }}
                      className={`w-1 rounded-full ${
                        b <= lvl.bars ? "bg-[#0d0e12] dark:bg-white" : "bg-slate-300 dark:bg-slate-700"
                      }`}
                    />
                  ))}
                </div>
                <span className="text-[13px] font-semibold leading-snug">{lvl.label}</span>
              </button>
            );
          })}
        </div>

        <p className="text-sm text-slate-600 dark:text-slate-300">{activeLevel.note}</p>
      </div>

      {/* 02 Review the plan (PlanView) */}
      <div className="xl:col-span-6 glass-shell rounded-[26px] p-5 flex flex-col justify-between gap-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="px-2.5 py-0.5 rounded-md bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-bold">
              02
            </span>
            <h3 className="font-semibold text-base">Review the pipeline plan</h3>
          </div>
          <span className="text-xs font-medium text-slate-500 dark:text-slate-400">4 steps</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {PLAN_STEPS.map((st) => (
            <div key={st.num} className="glass-card rounded-2xl p-3.5 flex items-start gap-2.5">
              <span className="h-6 w-6 rounded-full bg-slate-100 dark:bg-slate-800 text-xs font-bold flex items-center justify-center shrink-0">
                {st.num}
              </span>
              <div className="min-w-0">
                <p className="text-[13px] font-semibold leading-snug">{st.title}</p>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1 leading-relaxed">{st.sub}</p>
              </div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2.5 pt-1">
          <button
            disabled={busy}
            onClick={onRunLiveScan}
            className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold hover:opacity-90 whitespace-nowrap"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
            Proceed (Live Scan)
          </button>
          <button
            disabled={busy}
            onClick={onRunDemoScan}
            className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full glass-card px-4 text-xs font-semibold whitespace-nowrap hover:opacity-90"
          >
            <Play className="h-3.5 w-3.5 text-emerald-600" />
            Run Demo Seed
          </button>
          <button
            type="button"
            onClick={onOpenCapture}
            className="h-10 inline-flex items-center justify-center rounded-full glass-card px-4 text-xs font-semibold text-slate-700 dark:text-slate-200 whitespace-nowrap hover:opacity-90"
          >
            Capture thread manually
          </button>
        </div>
      </div>
    </div>
  );
}
