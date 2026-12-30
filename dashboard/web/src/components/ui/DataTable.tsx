"use client";

import type { ReactNode } from "react";
import { Star } from "lucide-react";
import { cx, FOCUS_RING, MOTION } from "./utils";

export interface DataColumn<T> {
  key: string;
  header: string;
  /** Cell renderer. Defaults to String(row[key]). */
  render?: (row: T) => ReactNode;
  className?: string;
  /** Hide this column on small screens. */
  hideOnMobile?: boolean;
}

export interface DataTableProps<T> {
  columns: DataColumn<T>[];
  rows: T[];
  getRowId: (row: T) => string;
  /** Screen reader caption. */
  caption: string;
  /** Row title used in star button labels. */
  getRowLabel?: (row: T) => string;
  /** Ids of starred rows. Passing this shows the star column. */
  starred?: ReadonlySet<string>;
  onToggleStar?: (id: string) => void;
  onRowClick?: (row: T) => void;
  emptyText?: string;
  className?: string;
}

/** Simple, airy table with an optional star column and pill cells. */
export default function DataTable<T>({
  columns,
  rows,
  getRowId,
  caption,
  getRowLabel,
  starred,
  onToggleStar,
  onRowClick,
  emptyText = "Nothing to show yet",
  className,
}: DataTableProps<T>) {
  const showStar = starred !== undefined;

  return (
    <div className={cx("overflow-x-auto", className)}>
      <table className="w-full border-separate border-spacing-0 text-sm text-[var(--gtm-ink)]">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {showStar && (
              <th scope="col" className="w-10 border-b border-[var(--gtm-hairline)] pb-3">
                <span className="sr-only">Starred</span>
              </th>
            )}
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                className={cx(
                  "whitespace-nowrap border-b border-[var(--gtm-hairline)] px-3 pb-3 text-left text-xs font-medium text-[var(--gtm-muted)]",
                  c.hideOnMobile && "hidden md:table-cell",
                  c.className,
                )}
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={columns.length + (showStar ? 1 : 0)} className="py-10 text-center text-sm text-[var(--gtm-muted)]">
                {emptyText}
              </td>
            </tr>
          )}
          {rows.map((row) => {
            const id = getRowId(row);
            const isStarred = starred?.has(id) ?? false;
            const rowLabel = getRowLabel ? getRowLabel(row) : id;
            return (
              <tr
                key={id}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={cx(onRowClick && "cursor-pointer", "hover:bg-[var(--gtm-glass-strong)]/60", MOTION)}
              >
                {showStar && (
                  <td className="py-3 pl-1">
                    <button
                      type="button"
                      aria-pressed={isStarred}
                      aria-label={isStarred ? `Unstar ${rowLabel}` : `Star ${rowLabel}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleStar?.(id);
                      }}
                      className={cx("inline-flex h-8 w-8 items-center justify-center rounded-full", FOCUS_RING)}
                    >
                      <Star
                        aria-hidden="true"
                        className={cx("h-4 w-4", isStarred ? "fill-[var(--gtm-ink)] text-[var(--gtm-ink)]" : "text-[var(--gtm-muted)]")}
                      />
                    </button>
                  </td>
                )}
                {columns.map((c) => (
                  <td
                    key={c.key}
                    className={cx("whitespace-nowrap px-3 py-3", c.hideOnMobile && "hidden md:table-cell", c.className)}
                  >
                    {c.render ? c.render(row) : String((row as Record<string, unknown>)[c.key] ?? "")}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
