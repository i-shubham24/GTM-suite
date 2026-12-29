"use client";

import { Calendar, Plus, Upload } from "lucide-react";

interface FunnelDonutCardProps {
  executedCount: number;
  activeCount: number;
  geminiCalls: number;
  claudeCalls: number;
  totalUsd: number;
  onGenerateDigest: () => void;
}

export default function FunnelDonutCard({
  executedCount,
  activeCount,
  geminiCalls,
  claudeCalls,
  totalUsd,
  onGenerateDigest,
}: FunnelDonutCardProps) {
  const total = Math.max(1, executedCount + activeCount);
  const radius = 58;
  const circumference = 2 * Math.PI * radius;
  const executedRatio = executedCount / total;
  const executedDash = Math.max(0, executedRatio * circumference - 10);
  const activeDash = Math.max(0, (1 - executedRatio) * circumference - 10);

  return (
    <div className="glass-shell rounded-[26px] p-5 flex flex-col justify-between gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-semibold text-base">Queue &amp; Router Journey</h3>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-0.5">
            Gemini ({geminiCalls} calls) · Claude ({claudeCalls} calls) · ${totalUsd.toFixed(4)}
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            title="Compile Substack Digest"
            onClick={onGenerateDigest}
            className="h-9 w-9 rounded-full icon-orb flex items-center justify-center hover:scale-105 transition"
          >
            <Plus className="h-4 w-4" />
          </button>
          <span className="h-9 w-9 rounded-full icon-orb flex items-center justify-center text-slate-500">
            <Upload className="h-4 w-4" />
          </span>
          <span className="h-9 w-9 rounded-full icon-orb flex items-center justify-center text-slate-500">
            <Calendar className="h-4 w-4" />
          </span>
        </div>
      </div>

      <div className="relative max-w-md w-full mx-auto flex flex-col sm:flex-row items-center justify-center gap-5 py-2">
        <div className="hidden sm:flex flex-col items-center gap-1 px-4 py-2.5 rounded-2xl glass-card min-w-[96px]">
          <span className="text-lg font-bold text-slate-900 dark:text-white">{executedCount}</span>
          <span className="text-xs font-medium text-indigo-600 dark:text-indigo-300">Executed</span>
        </div>

        <div className="relative flex items-center justify-center shrink-0">
          <svg width="176" height="176" viewBox="0 0 176 176" className="-rotate-90">
            {/* Background track */}
            <circle
              cx="88"
              cy="88"
              r={radius}
              fill="none"
              stroke="rgba(148,163,184,0.18)"
              strokeWidth="22"
            />
            {/* Executed Arc (Periwinkle Blue) */}
            {executedCount > 0 && (
              <circle
                cx="88"
                cy="88"
                r={radius}
                fill="none"
                stroke="#8ea9f8"
                strokeWidth="22"
                strokeLinecap="round"
                strokeDasharray={`${executedDash} ${circumference}`}
                strokeDashoffset="0"
              />
            )}
            {/* Active Pending Arc (Coral) */}
            {activeCount > 0 && (
              <circle
                cx="88"
                cy="88"
                r={radius}
                fill="none"
                stroke="#e17066"
                strokeWidth="22"
                strokeLinecap="round"
                strokeDasharray={`${activeDash} ${circumference}`}
                strokeDashoffset={-(executedCount > 0 ? executedDash + 12 : 0)}
              />
            )}
          </svg>

          <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
            <span className="text-xs font-semibold text-indigo-500 dark:text-indigo-300">Executed</span>
            <span className="text-xl font-bold leading-tight">{executedCount + activeCount}</span>
            <span className="text-xs font-semibold text-[#e17066]">Active</span>
          </div>
        </div>

        <div className="hidden sm:flex flex-col items-center gap-1 px-4 py-2.5 rounded-2xl glass-card min-w-[96px]">
          <span className="text-lg font-bold text-slate-900 dark:text-white">{activeCount}</span>
          <span className="text-xs font-medium text-[#e17066]">Pending</span>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-6 text-sm font-medium">
        <span className="inline-flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-[#8ea9f8]" />
          Copy-Ready / Posted ({executedCount})
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-[#e17066]" />
          Pending Review ({activeCount})
        </span>
      </div>
    </div>
  );
}
