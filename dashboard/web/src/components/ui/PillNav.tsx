"use client";

import { cx, FOCUS_RING, MOTION, OBSIDIAN_FILL } from "./utils";

export interface PillNavItem {
  id: string;
  label: string;
  /** Optional link. When set the item renders as an anchor. */
  href?: string;
}

export interface PillNavProps {
  items: PillNavItem[];
  active: string;
  onChange?: (id: string) => void;
  /** Accessible name for the nav landmark. */
  label?: string;
  className?: string;
}

/** Top navigation: plain text items, black pill on the active item. */
export default function PillNav({ items, active, onChange, label = "Main", className }: PillNavProps) {
  return (
    <nav aria-label={label} className={cx("min-w-0", className)}>
      <ul className="flex items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {items.map((item) => {
          const isActive = item.id === active;
          const cls = cx(
            "inline-flex h-11 items-center whitespace-nowrap rounded-full px-5 text-sm",
            isActive
              ? cx(OBSIDIAN_FILL, "font-semibold shadow-md")
              : "font-medium text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
            MOTION,
            FOCUS_RING,
          );
          return (
            <li key={item.id} className="shrink-0">
              {item.href ? (
                <a
                  href={item.href}
                  aria-current={isActive ? "page" : undefined}
                  className={cls}
                  onClick={(e) => {
                    if (onChange) {
                      e.preventDefault();
                      onChange(item.id);
                    }
                  }}
                >
                  {item.label}
                </a>
              ) : (
                <button
                  type="button"
                  aria-current={isActive ? "page" : undefined}
                  className={cls}
                  onClick={() => onChange?.(item.id)}
                >
                  {item.label}
                </button>
              )}
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
