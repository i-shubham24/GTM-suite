import type { ReactNode } from "react";
import { cx } from "./utils";

export type StatusTone = "done" | "waiting" | "neutral" | "danger" | "info" | "good" | "soft";

export interface StatusPillProps {
  tone: StatusTone;
  children: ReactNode;
  size?: "sm" | "md";
  className?: string;
}

// Solid periwinkle and coral use dark text so they pass WCAG AA in both modes.
const TONE: Record<StatusTone, string> = {
  done: "bg-[var(--gtm-periwinkle)] text-slate-950",
  waiting: "bg-[var(--gtm-coral)] text-slate-950",
  neutral: "bg-slate-100 text-[var(--gtm-ink)] dark:bg-slate-800 border border-[var(--gtm-hairline)]",
  danger: "bg-[var(--gtm-coral)]/15 text-[var(--gtm-ink)] border border-[var(--gtm-coral)]",
  // Soft tints for facts (not states): easy to tell apart, quiet to read.
  info: "bg-[var(--gtm-tint-blue)] text-[var(--gtm-ink)] border border-[var(--gtm-tint-blue-line)]",
  good: "bg-[var(--gtm-tint-mint)] text-[var(--gtm-ink)] border border-[var(--gtm-tint-mint-line)]",
  soft: "bg-[var(--gtm-tint-violet)] text-[var(--gtm-ink)] border border-[var(--gtm-tint-violet-line)]",
};

/** Small status pill: periwinkle "Sent / Done", coral "Scheduled / Waiting". */
export default function StatusPill({ tone, children, size = "md", className }: StatusPillProps) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold",
        size === "sm" ? "h-6 px-2.5 text-[11px]" : "h-7 px-3 text-xs",
        TONE[tone],
        className,
      )}
    >
      {tone === "danger" && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[var(--gtm-coral)]" />}
      {children}
    </span>
  );
}
