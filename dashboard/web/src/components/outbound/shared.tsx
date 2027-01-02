"use client";

import type { ReactNode } from "react";
import { StatusPill, cx, type StatusTone, TINT_BG } from "@/components/ui";
import type { AiMode, Origin, SendMode } from "./outboundApi";

export type PushToast = (t: { title: string; message?: string; tone?: "done" | "waiting" | "info" }) => void;

export const SELECT_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)]";

export function scoreTone(score: number | null | undefined): StatusTone {
  if (score == null) return "neutral";
  if (score <= 3) return "danger";
  return "soft";
}

export function ScorePill({ score }: { score: number | null | undefined }) {
  return (
    <StatusPill tone={scoreTone(score)} size="sm">
      {score == null ? "Not scored" : `Score ${score}/10`}
    </StatusPill>
  );
}

const ORIGIN_TEXT: Record<Origin, string> = {
  live: "Live",
  sample: "Practice sample",
  manual: "Added by hand",
  import: "Imported",
};
const AI_TEXT: Record<AiMode, string> = {
  real: "Real AI",
  practice: "Practice AI",
  none: "Rule check",
};
const SEND_TEXT: Record<SendMode, string> = {
  api: "Sent by Instantly",
  manual: "Handed off",
  practice: "Practice send",
  not_sent: "Not sent",
};

function Chip({ children, tone = "neutral", tint = "blue" }: { children: ReactNode; tone?: "neutral" | "waiting" | "done"; tint?: "blue" | "violet" | "sand" }) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold",
        tone === "waiting" && "border-[var(--gtm-coral)] text-[var(--gtm-ink)]",
        tone === "done" && "border-[var(--gtm-periwinkle)] text-[var(--gtm-ink)]",
        tone === "neutral" && cx(TINT_BG[tint], "text-[var(--gtm-ink)]"),
      )}
    >
      {children}
    </span>
  );
}

export function TruthChips({ origin, aiMode, sendMode }: { origin?: Origin; aiMode?: AiMode; sendMode?: SendMode }) {
  return (
    <span className="flex flex-wrap items-center gap-1">
      {origin && <Chip tone={origin === "sample" ? "waiting" : "neutral"}>{ORIGIN_TEXT[origin] ?? origin}</Chip>}
      {aiMode && <Chip tint="violet" tone={aiMode === "practice" ? "waiting" : "neutral"}>{AI_TEXT[aiMode] ?? aiMode}</Chip>}
      {sendMode && <Chip tint="sand" tone={sendMode === "api" ? "done" : "neutral"}>{SEND_TEXT[sendMode] ?? sendMode}</Chip>}
    </span>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warning"; children: ReactNode }) {
  return (
    <div
      role={tone === "warning" ? "alert" : "status"}
      className={cx(
        "rounded-2xl px-4 py-3 text-sm text-[var(--gtm-ink)]",
        tone === "warning" ? TINT_BG.rose : TINT_BG.blue,
      )}
    >
      {children}
    </div>
  );
}

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const mins = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}
