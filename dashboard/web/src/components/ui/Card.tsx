import type { HTMLAttributes, ReactNode } from "react";
import { cx, TINT_BG, type Tint } from "./utils";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  children?: ReactNode;
  /** none | sm 12px | md 16px | lg 24px */
  padding?: "none" | "sm" | "md" | "lg";
  /** Black selected card. */
  selected?: boolean;
  /** Smaller 20px radius instead of 24px. */
  compact?: boolean;
  /** Soft background tint (default: frosted white). */
  tone?: Tint;
}

const PAD = { none: "", sm: "p-3", md: "p-4", lg: "p-6" } as const;

/** Frosted white inner card (20-24px radius, soft shadow, no visible border in light mode). */
export default function Card({
  children,
  padding = "md",
  selected = false,
  compact = false,
  tone,
  className,
  ...rest
}: CardProps) {
  return (
    <div
      className={cx(
        "min-w-0",
        compact ? "rounded-[20px]" : "rounded-[var(--gtm-radius-card,24px)]",
        selected ? "bg-[var(--gtm-obsidian)] text-white dark:text-slate-950 shadow-lg" : tone ? cx(TINT_BG[tone], "text-[var(--gtm-ink)]") : "glass-card text-[var(--gtm-ink)]",
        PAD[padding],
        className,
      )}
      {...rest}
    >
      {children}
    </div>
  );
}
