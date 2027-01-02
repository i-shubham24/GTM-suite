"use client";

import { useRef, useState, type ReactNode } from "react";
import Avatar, { type AvatarData, type BadgeTone } from "./Avatar";
import ConnectorLines, { type ConnectorLink } from "./ConnectorLines";
import Panel from "./Panel";
import StepColumn, { type StepColumnProps } from "./StepColumn";
import type { TaskItem } from "./TaskCard";
import TileGrid, { type Tile } from "./TileGrid";
import { cx, FOCUS_RING, type Tint } from "./utils";

/** The seven steps every pillar runs through. */
export const WORKFLOW_STEPS = ["Find", "Check", "Write", "Approve", "Send", "Track", "Learn"] as const;

export interface WorkflowStep {
  id: string;
  label: string;
  tasks: TaskItem[];
}

export interface TeamMember extends AvatarData {
  /** Pending items for this person. */
  count?: number | string;
  /** periwinkle = normal, coral = overdue, neutral = nothing pending. */
  tone?: BadgeTone;
}

export interface WorkflowBoardProps {
  title: ReactNode;
  subtitle?: ReactNode;
  steps: WorkflowStep[];
  team?: TeamMember[];
  connectors?: ConnectorLink[];
  tiles?: Tile[];
  selectedTile?: string;
  onSelectTile?: (id: string) => void;
  /** Label under the tile grid. */
  tilesLabel?: string;
  /** Right side panel buttons (+, share, calendar). */
  actions?: ReactNode;
  onOpenTask?: StepColumnProps["onOpenTask"];
  onCalendar?: StepColumnProps["onCalendar"];
  onMore?: StepColumnProps["onMore"];
  onAdd?: StepColumnProps["onAdd"];
  className?: string;
  /** The pillar's soft colour for the header panel. */
  tone?: Tint;
}

/** Team avatars with small count badges, in a rounded pill container. */
export function TeamStrip({ team, className }: { team: TeamMember[]; className?: string }) {
  return (
    <ul
      aria-label="Team"
      className={cx(
        "flex items-center gap-2 overflow-x-auto rounded-full border border-[var(--gtm-border)] bg-[var(--gtm-glass)] px-3 pb-4 pt-2.5 backdrop-blur-md [scrollbar-width:none]",
        className,
      )}
    >
      {team.map((m, i) => (
        <li key={`${m.name}-${i}`} className="shrink-0">
          <Avatar
            name={m.name}
            src={m.src}
            initials={m.initials}
            size="lg"
            countBadge={m.count ?? "+"}
            countTone={m.count === undefined ? "neutral" : m.tone ?? "periwinkle"}
          />
        </li>
      ))}
    </ul>
  );
}

/**
 * Pillar workflow board: 7 step columns (Find to Learn) joined by connector lines,
 * team strip on top and a final tile grid with the selected tile in black.
 */
export default function WorkflowBoard({
  title,
  subtitle,
  steps,
  team,
  connectors = [],
  tiles,
  selectedTile,
  onSelectTile,
  tilesLabel = "Next up",
  actions,
  onOpenTask,
  onCalendar,
  onMore,
  onAdd,
  className,
  tone,
}: WorkflowBoardProps) {
  const trackRef = useRef<HTMLDivElement>(null);
  // The step board is reference, not the work itself: collapsed by default so the tabs and the
  // work below come first. One click shows it.
  const [showSteps, setShowSteps] = useState(false);
  const toggle = (
    <button
      type="button"
      onClick={() => setShowSteps((v) => !v)}
      aria-expanded={showSteps}
      className={cx("rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]", FOCUS_RING)}
    >
      {showSteps ? "Hide steps" : "Show steps"}
    </button>
  );

  return (
    <Panel
      title={title}
      subtitle={subtitle}
      actions={
        <>
          {actions}
          {toggle}
        </>
      }
      center={showSteps && team && team.length > 0 ? <TeamStrip team={team} className="sm:-mt-14" /> : undefined}
      className={className}
      tone={tone}
    >
      {showSteps && (
      <div
        role="region"
        aria-label="Workflow steps, scroll sideways for more"
        tabIndex={0}
        className={cx("-mx-2 overflow-x-auto rounded-[24px] px-2 pb-2 pt-1", FOCUS_RING)}
      >
        <div ref={trackRef} className="relative flex w-max items-stretch gap-5 xl:gap-7">
          <ConnectorLines containerRef={trackRef} links={connectors} />
          {steps.map((s, i) => (
            <StepColumn
              key={s.id}
              id={s.id}
              label={`${i + 1}. ${s.label}`}
              tasks={s.tasks}
              onOpenTask={onOpenTask}
              onCalendar={onCalendar}
              onMore={onMore}
              onAdd={onAdd}
            />
          ))}
          {tiles && tiles.length > 0 && (
            <div className="flex w-[248px] shrink-0 flex-col gap-4">
              <TileGrid
                tiles={tiles}
                selected={selectedTile}
                onSelect={onSelectTile}
                label={tilesLabel}
                className="flex-1 content-start"
              />
              <p className="text-center text-sm font-medium text-[var(--gtm-ink)]">{tilesLabel}</p>
            </div>
          )}
        </div>
      </div>
      )}
    </Panel>
  );
}
