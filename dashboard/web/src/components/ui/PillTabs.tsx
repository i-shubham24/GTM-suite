"use client";

import { useRef, type KeyboardEvent } from "react";
import { cx, FOCUS_RING, MOTION, OBSIDIAN_FILL, TAB_TINTS, TINT_BG } from "./utils";

export interface PillTab {
  id: string;
  label: string;
  /** Optional count shown after the label. */
  count?: number;
}

export interface PillTabsProps {
  tabs: PillTab[];
  active: string;
  onChange: (id: string) => void;
  /** Accessible name for the tab list. */
  label: string;
  /** id prefix used to link tabs and panels (tab: `${idBase}-tab-${id}`, panel: `${idBase}-panel-${id}`). */
  idBase?: string;
  size?: "sm" | "md";
  className?: string;
}

/** Sub-tabs as pills. Arrow keys, Home and End move between tabs. */
export default function PillTabs({
  tabs,
  active,
  onChange,
  label,
  idBase,
  size = "md",
  className,
}: PillTabsProps) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let next = -1;
    if (e.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (e.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    if (next >= 0) {
      e.preventDefault();
      refs.current[next]?.focus();
      onChange(tabs[next].id);
    }
  };

  return (
    <div
      role="tablist"
      aria-label={label}
      className={cx(
        "inline-flex items-center gap-1 rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-1",
        className,
      )}
    >
      {tabs.map((tab, i) => {
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="tab"
            id={idBase ? `${idBase}-tab-${tab.id}` : undefined}
            aria-controls={idBase ? `${idBase}-panel-${tab.id}` : undefined}
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(tab.id)}
            onKeyDown={(e) => onKeyDown(e, i)}
            className={cx(
              "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium",
              size === "sm" ? "h-8 px-3.5 text-xs" : "h-10 px-5 text-sm",
              selected
                ? cx(OBSIDIAN_FILL, "font-semibold shadow-sm")
                : cx(TINT_BG[TAB_TINTS[i % TAB_TINTS.length]], "text-[var(--gtm-ink)] hover:brightness-[0.97]"),
              MOTION,
              FOCUS_RING,
            )}
          >
            {tab.label}
            {typeof tab.count === "number" && (
              <span
                className={cx(
                  "rounded-full px-1.5 text-[11px] font-semibold",
                  selected ? "bg-white/20 dark:bg-slate-950/10" : "bg-slate-200/80 dark:bg-slate-800",
                )}
              >
                {tab.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
