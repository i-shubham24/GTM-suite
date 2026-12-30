import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import Button from "./Button";
import { cx } from "./utils";

export interface EmptyStateProps {
  icon?: LucideIcon;
  /** What is missing, e.g. "No watchlists yet". */
  title: string;
  /** What to set up so this fills in. */
  description: string;
  /** Optional list of concrete setup steps. */
  steps?: string[];
  action?: { label: string; onClick: () => void };
  secondary?: ReactNode;
  className?: string;
}

/** Friendly empty state that says exactly what to set up next. */
export default function EmptyState({
  icon: Icon,
  title,
  description,
  steps,
  action,
  secondary,
  className,
}: EmptyStateProps) {
  return (
    <div
      className={cx(
        "flex flex-col items-center rounded-[var(--gtm-radius-card,24px)] border border-dashed border-slate-300/80 px-6 py-10 text-center dark:border-slate-700",
        className,
      )}
    >
      {Icon && (
        <span className="icon-orb mb-4 inline-flex h-14 w-14 items-center justify-center rounded-full text-[var(--gtm-ink)]">
          <Icon aria-hidden="true" className="h-6 w-6" />
        </span>
      )}
      <h3 className="text-base font-semibold text-[var(--gtm-ink)]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[var(--gtm-muted)]">{description}</p>
      {steps && steps.length > 0 && (
        <ol className="mt-4 space-y-1.5 text-left text-sm text-[var(--gtm-ink)]">
          {steps.map((s, i) => (
            <li key={s} className="flex items-start gap-2.5">
              <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--gtm-periwinkle)] text-[11px] font-bold text-slate-950">
                {i + 1}
              </span>
              {s}
            </li>
          ))}
        </ol>
      )}
      {(action || secondary) && (
        <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
          {action && <Button onClick={action.onClick}>{action.label}</Button>}
          {secondary}
        </div>
      )}
    </div>
  );
}
