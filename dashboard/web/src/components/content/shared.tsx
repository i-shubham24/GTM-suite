"use client";

import type { ReactNode } from "react";
import { Avatar, StatusPill, cx, type AvatarData, type Platform, type StatusTone } from "@/components/ui";
import type { ContentAiMode, ContentOrigin } from "./contentApi";

const BADGE_PLATFORMS: ReadonlySet<string> = new Set([
  "linkedin",
  "reddit",
  "facebook",
  "x",
  "youtube",
  "instagram",
  "tiktok",
]);

const PLATFORM_INITIALS: Record<string, string> = {
  youtube: "YT",
  tiktok: "TT",
  instagram: "IG",
  linkedin: "in",
  x: "X",
  facebook: "f",
  multi: "M",
};

export function platformAvatar(platform: string, label: string): AvatarData {
  return { name: label || platform, initials: PLATFORM_INITIALS[platform] ?? (label || platform).slice(0, 2) };
}

export function PlatformAvatar({
  platform,
  label,
  size = "md",
}: {
  platform: string;
  label: string;
  size?: "sm" | "md" | "lg";
}) {
  const badge = BADGE_PLATFORMS.has(platform) ? (platform as Platform) : undefined;
  return <Avatar {...platformAvatar(platform, label)} size={size} platformBadge={badge} />;
}

export function scoreTone(score: number | null | undefined): StatusTone {
  if (score == null) return "neutral";
  if (score >= 7) return "done";
  if (score <= 3) return "danger";
  return "neutral";
}

export function ScorePill({ score }: { score: number | null | undefined }) {
  return (
    <StatusPill tone={scoreTone(score)} size="sm">
      {score == null ? "Not scored" : `Score ${score}/10`}
    </StatusPill>
  );
}

const ORIGIN_TEXT: Record<ContentOrigin, string> = {
  live: "Live data",
  sample: "Practice sample",
  manual: "Added by hand",
};

const AI_TEXT: Record<ContentAiMode, string> = {
  real: "Real AI",
  practice: "Practice AI",
  none: "Rule check",
};

function Chip({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "waiting" | "done" }) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold",
        tone === "waiting" && "border-[var(--gtm-coral)] text-[var(--gtm-ink)]",
        tone === "done" && "border-[var(--gtm-periwinkle)] text-[var(--gtm-ink)]",
        tone === "neutral" && "border-[var(--gtm-hairline)] text-[var(--gtm-muted)]",
      )}
    >
      {children}
    </span>
  );
}

export function TruthChips({
  origin,
  aiMode,
  sendMode,
}: {
  origin?: ContentOrigin | string;
  aiMode?: ContentAiMode | string;
  sendMode?: string;
}) {
  const sendLabel: Record<string, string> = {
    api: "Posted by Postiz",
    manual: "Posted by hand",
    practice: "Practice handoff",
    not_sent: "Not posted",
  };
  return (
    <span className="flex flex-wrap items-center gap-1">
      {origin && (
        <Chip tone={origin === "sample" ? "waiting" : "neutral"}>
          {ORIGIN_TEXT[origin as ContentOrigin] ?? origin}
        </Chip>
      )}
      {aiMode && (
        <Chip tone={aiMode === "practice" ? "waiting" : "neutral"}>
          {AI_TEXT[aiMode as ContentAiMode] ?? aiMode}
        </Chip>
      )}
      {sendMode && (
        <Chip tone={sendMode === "api" ? "done" : "neutral"}>{sendLabel[sendMode] ?? sendMode}</Chip>
      )}
    </span>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warning"; children: ReactNode }) {
  return (
    <div
      role={tone === "warning" ? "alert" : "status"}
      className={cx(
        "rounded-2xl border px-4 py-3 text-sm text-[var(--gtm-ink)]",
        tone === "warning"
          ? "border-[var(--gtm-coral)] bg-[var(--gtm-coral)]/10"
          : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)]",
      )}
    >
      {children}
    </div>
  );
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

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export type PushToast = (t: { title: string; message?: string; tone?: "done" | "waiting" | "info" }) => void;

export const SELECT_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)]";

export function stripDashes(value: string): string {
  return value.replace(/\u2014/g, ", ").replace(/\u2013/g, "-").replace(/--/g, "-");
}
