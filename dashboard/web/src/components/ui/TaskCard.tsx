import { CalendarDays, CheckCheck, MoreHorizontal, Plus } from "lucide-react";
import Avatar, { type AvatarData } from "./Avatar";
import { cx, FOCUS_RING, MOTION } from "./utils";

export type TaskStatus = "done" | "scheduled" | "waiting" | "todo";

export interface TaskItem {
  id: string;
  title: string;
  /** Owner: teammate, AI helper or platform account. Omitted for "todo" rows. */
  owner?: AvatarData;
  status: TaskStatus;
  /** Bold title for the item that needs attention now. */
  emphasis?: boolean;
  /** Show the round calendar button next to the done ticks (reference look). */
  showCalendar?: boolean;
}

export interface TaskCardProps extends TaskItem {
  /** Anchor id used by ConnectorLines. */
  anchorId?: string;
  onOpen?: (id: string) => void;
  onCalendar?: (id: string) => void;
  onMore?: (id: string) => void;
  onAdd?: (id: string) => void;
}

const STATUS_TEXT: Record<TaskStatus, string> = {
  done: "Done",
  scheduled: "Scheduled",
  waiting: "Waiting for a person",
  todo: "Not started",
};

/** Avatar-first row: avatar, 2-line title, status icon on the right. */
export default function TaskCard({
  id,
  title,
  owner,
  status,
  emphasis = false,
  showCalendar = false,
  anchorId,
  onOpen,
  onCalendar,
  onMore,
  onAdd,
}: TaskCardProps) {
  const isTodo = status === "todo";

  return (
    <div data-anchor={anchorId} className="flex min-h-[56px] items-center gap-3 py-1.5">
      {isTodo ? (
        <button
          type="button"
          aria-label={`Start: ${title}`}
          onClick={() => onAdd?.(id)}
          className={cx(
            "inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)] hover:border-slate-300 dark:hover:border-slate-600",
            MOTION,
            FOCUS_RING,
          )}
        >
          <Plus aria-hidden="true" className="h-4 w-4" />
        </button>
      ) : (
        <Avatar {...(owner ?? { name: "Unassigned" })} size="lg" />
      )}

      <button
        type="button"
        onClick={() => onOpen?.(id)}
        className={cx(
          "min-w-0 flex-1 rounded-lg text-left text-[12px] leading-[1.35]",
          emphasis ? "font-bold text-[var(--gtm-ink)]" : "font-medium",
          isTodo ? "text-[var(--gtm-muted)]" : "text-[var(--gtm-ink)]",
          FOCUS_RING,
        )}
      >
        <span className="line-clamp-2">{title}</span>
        <span className="sr-only">, {STATUS_TEXT[status]}</span>
      </button>

      <div className="flex shrink-0 items-center gap-1.5">
        {status === "done" && <CheckCheck aria-hidden="true" className="h-[18px] w-[18px] text-[var(--gtm-ink)]" />}
        {(status === "scheduled" || (status === "done" && showCalendar)) && (
          <button
            type="button"
            aria-label={`Schedule: ${title}`}
            onClick={() => onCalendar?.(id)}
            className={cx(
              "inline-flex h-11 w-11 items-center justify-center rounded-full border border-slate-300/80 text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)] dark:border-slate-700",
              MOTION,
              FOCUS_RING,
            )}
          >
            <CalendarDays aria-hidden="true" className="h-[18px] w-[18px]" />
          </button>
        )}
        {status === "waiting" && (
          <button
            type="button"
            aria-label={`More options: ${title}`}
            onClick={() => onMore?.(id)}
            className={cx(
              "inline-flex h-9 w-9 items-center justify-center rounded-full text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
              MOTION,
              FOCUS_RING,
            )}
          >
            <MoreHorizontal aria-hidden="true" className="h-[18px] w-[18px]" />
          </button>
        )}
      </div>
    </div>
  );
}
