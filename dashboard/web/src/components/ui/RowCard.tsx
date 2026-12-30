"use client";

import Avatar, { type AvatarData } from "./Avatar";
import OverflowMenu, { type MenuItem } from "./OverflowMenu";
import { cx, FOCUS_RING } from "./utils";

export interface RowCardProps {
  id: string;
  title: string;
  /** Small grey line, e.g. "waiting 22 min". */
  subLine?: string;
  avatar: AvatarData;
  menuItems?: MenuItem[];
  onOpen?: (id: string) => void;
  /** Mark the sub-line in coral (overdue). */
  overdue?: boolean;
  className?: string;
}

/** Pill shaped kanban card: avatar, title, sub-line and a ••• menu. Render inside KanbanColumn. */
export default function RowCard({ id, title, subLine, avatar, menuItems, onOpen, overdue = false, className }: RowCardProps) {
  return (
    <li className={cx("glass-card flex items-center gap-3 rounded-full py-2 pl-2 pr-2.5", className)}>
      <Avatar {...avatar} size="md" />
      <button
        type="button"
        onClick={() => onOpen?.(id)}
        className={cx("min-w-0 flex-1 rounded-lg text-left", FOCUS_RING)}
      >
        <span className="block truncate text-sm font-semibold text-[var(--gtm-ink)]">{title}</span>
        {subLine && (
          <span className="mt-0.5 flex items-center gap-1.5 truncate text-[11px] text-[var(--gtm-muted)]">
            {overdue && <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--gtm-coral)]" />}
            {subLine}
            {overdue && <span className="sr-only">, overdue</span>}
          </span>
        )}
      </button>
      {menuItems && menuItems.length > 0 && <OverflowMenu items={menuItems} label={`More options for ${title}`} />}
    </li>
  );
}
