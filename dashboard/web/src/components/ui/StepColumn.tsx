import { useId } from "react";
import TaskCard, { type TaskCardProps, type TaskItem } from "./TaskCard";
import { cx } from "./utils";

export interface StepColumnProps {
  id: string;
  /** Label printed under the card, e.g. "Find". */
  label: string;
  tasks: TaskItem[];
  /** Make anchors for ConnectorLines: `${id}:${task.id}`. */
  anchorPrefix?: string;
  onOpenTask?: TaskCardProps["onOpen"];
  onCalendar?: TaskCardProps["onCalendar"];
  onMore?: TaskCardProps["onMore"];
  onAdd?: TaskCardProps["onAdd"];
  className?: string;
}

/** One workflow step: a white rounded card of stacked task rows with the step name below. */
export default function StepColumn({
  id,
  label,
  tasks,
  anchorPrefix,
  onOpenTask,
  onCalendar,
  onMore,
  onAdd,
  className,
}: StepColumnProps) {
  const labelId = useId();
  const prefix = anchorPrefix ?? id;

  return (
    <div className={cx("flex w-[296px] shrink-0 flex-col items-stretch gap-4", className)}>
      <div
        data-connector-edge=""
        role="list"
        aria-labelledby={labelId}
        className="glass-card flex-1 rounded-[28px] px-4 py-3"
      >
        {tasks.length === 0 ? (
          <p className="flex min-h-[120px] items-center justify-center px-2 text-center text-xs text-[var(--gtm-muted)]">
            Nothing here yet
          </p>
        ) : (
          tasks.map((t) => (
            <div role="listitem" key={t.id}>
              <TaskCard
                {...t}
                anchorId={`${prefix}:${t.id}`}
                onOpen={onOpenTask}
                onCalendar={onCalendar}
                onMore={onMore}
                onAdd={onAdd}
              />
            </div>
          ))
        )}
      </div>
      <p id={labelId} className="text-center text-sm font-medium text-[var(--gtm-ink)]">
        {label}
      </p>
    </div>
  );
}
