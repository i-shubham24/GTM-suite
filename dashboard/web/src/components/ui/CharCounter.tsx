import { AlertCircle, CheckCircle2 } from "lucide-react";
import { PLATFORM_LABELS, PLATFORM_LIMITS, PlatformGlyph, type Platform } from "./platforms";
import { cx } from "./utils";

export interface CharCounterProps {
  platform: Platform;
  count: number;
  /** Override the platform limit. */
  limit?: number;
  className?: string;
}

/** Count characters the way people see them (emoji count as one). */
export function countChars(text: string): number {
  return Array.from(text).length;
}

/** "522/3000" chip for one platform. Turns coral when over the limit. */
export default function CharCounter({ platform, count, limit, className }: CharCounterProps) {
  const max = limit ?? PLATFORM_LIMITS[platform];
  if (!max) return null;
  const over = count > max;
  const name = PLATFORM_LABELS[platform];

  return (
    <span
      className={cx(
        "inline-flex h-8 items-center gap-1.5 rounded-full border px-2.5 text-xs font-semibold tabular-nums",
        over
          ? "border-[var(--gtm-coral)] bg-[var(--gtm-coral)]/15 text-[var(--gtm-ink)]"
          : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)]",
        className,
      )}
    >
      <span className="sr-only">
        {over ? `${name}: ${count} of ${max} characters, ${count - max} over the limit` : `${name}: ${count} of ${max} characters`}
      </span>
      <PlatformGlyph platform={platform} size={11} />
      {over ? (
        <AlertCircle aria-hidden="true" className="h-3.5 w-3.5 text-[var(--gtm-coral)]" />
      ) : (
        <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5 text-[var(--gtm-periwinkle)]" />
      )}
      <span aria-hidden="true">
        {count}/{max}
      </span>
    </span>
  );
}
