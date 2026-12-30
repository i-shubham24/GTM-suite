import { useId, type ReactNode } from "react";
import { cx } from "./utils";

export interface KanbanColumnProps {
  title: string;
  /** Number of cards; printed next to the title. */
  count?: number;
  children?: ReactNode;
  /** Text shown when the column has no cards. */
  emptyText?: string;
  className?: string;
}

/** Kanban column: outline pill header and a stack of RowCards. */
export default function KanbanColumn({ title, count, children, emptyText = "No items", className }: KanbanColumnProps) {
  const headingId = useId();
  const hasChildren = Array.isArray(children) ? children.length > 0 : Boolean(children);

  return (
    <section aria-labelledby={headingId} className={cx("flex min-w-[260px] flex-1 flex-col gap-3", className)}>
      <h3
        id={headingId}
        className="flex h-11 items-center justify-center gap-2 rounded-full border border-slate-300/80 text-sm font-medium text-[var(--gtm-ink)] dark:border-slate-700"
      >
        {title}
        {typeof count === "number" && (
          <span className="rounded-full bg-slate-200/80 px-2 text-[11px] font-semibold dark:bg-slate-800">{count}</span>
        )}
      </h3>
      <ul className="flex flex-col gap-2.5">
        {hasChildren ? (
          children
        ) : (
          <li className="rounded-[24px] border border-dashed border-[var(--gtm-hairline)] px-4 py-6 text-center text-xs text-[var(--gtm-muted)]">
            {emptyText}
          </li>
        )}
      </ul>
    </section>
  );
}
