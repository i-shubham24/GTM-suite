import { useId, type ReactNode } from "react";
import { cx, TINT_BG, type Tint } from "./utils";

export interface PanelProps {
  title?: ReactNode;
  /** Small line under the title. */
  subtitle?: ReactNode;
  /** Right side slot, usually round IconCircleButtons (+, share, calendar). */
  actions?: ReactNode;
  /** Centre slot in the header row, e.g. the team avatar strip. */
  center?: ReactNode;
  children?: ReactNode;
  /** Heading level for the title. */
  as?: "h2" | "h3";
  /** Tighter padding for small panels. */
  dense?: boolean;
  className?: string;
  bodyClassName?: string;
  /** Soft background tint to set this section apart (default: frosted white). */
  tone?: Tint;
}

/** Large frosted rounded panel (28-32px radius) with a title row and right-side actions. */
export default function Panel({
  title,
  subtitle,
  actions,
  center,
  children,
  as: Heading = "h2",
  dense = false,
  tone,
  className,
  bodyClassName,
}: PanelProps) {
  const headingId = useId();
  const hasHeader = Boolean(title || actions || center);

  return (
    <section
      aria-labelledby={title ? headingId : undefined}
      className={cx(
        tone ? cx(TINT_BG[tone], "relative min-w-0 max-w-full rounded-[var(--gtm-radius-panel,30px)] text-[var(--gtm-ink)] shadow-sm") : "glass-shell relative min-w-0 max-w-full rounded-[var(--gtm-radius-panel,30px)] text-[var(--gtm-ink)]",
        dense ? "p-5" : "p-5 sm:p-7",
        className,
      )}
    >
      {hasHeader && (
        <header className="mb-5 flex flex-wrap items-start justify-between gap-3 sm:mb-6 sm:gap-4">
          <div className={cx("min-w-0", dense ? "flex-[1_1_10rem]" : "flex-[1_1_16rem]")}>
            {title && (
              <Heading id={headingId} className="text-lg font-semibold tracking-tight">
                {title}
              </Heading>
            )}
            {subtitle && <p className="mt-0.5 text-sm text-[var(--gtm-muted)]">{subtitle}</p>}
          </div>
          {center && <div className="order-last w-full min-w-0 max-w-full overflow-x-auto lg:order-none lg:w-auto">{center}</div>}
          {actions && <div className="flex min-w-0 flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}
