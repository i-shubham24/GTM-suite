"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { MoreHorizontal } from "lucide-react";
import { cx, FOCUS_RING, MOTION } from "./utils";
import "./ui-kit.css";

export interface MenuItem {
  id: string;
  label: string;
  onSelect: () => void;
  /** Coral text for actions like "Remove". */
  danger?: boolean;
}

export interface OverflowMenuProps {
  items: MenuItem[];
  /** Accessible name for the trigger, e.g. "More options for Acme". */
  label: string;
  align?: "left" | "right";
  className?: string;
}

/** Round ••• button with a small keyboard friendly menu (arrows, Home, End, Esc). */
export default function OverflowMenu({ items, label, align = "right", className }: OverflowMenuProps) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const wrapRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    if (!open) return;
    itemRefs.current[0]?.focus();
    const onDoc = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) triggerRef.current?.focus();
  };

  const onMenuKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const idx = itemRefs.current.findIndex((el) => el === document.activeElement);
    let next = -1;
    if (e.key === "ArrowDown") next = (idx + 1) % items.length;
    else if (e.key === "ArrowUp") next = (idx - 1 + items.length) % items.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = items.length - 1;
    else if (e.key === "Escape") {
      e.preventDefault();
      close();
      return;
    } else if (e.key === "Tab") {
      close(false);
      return;
    }
    if (next >= 0) {
      e.preventDefault();
      itemRefs.current[next]?.focus();
    }
  };

  return (
    <div ref={wrapRef} className={cx("relative inline-flex", className)}>
      <button
        ref={triggerRef}
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((v) => !v)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setOpen(true);
          }
        }}
        className={cx(
          "inline-flex h-9 w-9 items-center justify-center rounded-full text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
          MOTION,
          FOCUS_RING,
        )}
      >
        <MoreHorizontal aria-hidden="true" className="h-[18px] w-[18px]" />
      </button>
      {open && (
        <div
          id={menuId}
          role="menu"
          aria-label={label}
          onKeyDown={onMenuKey}
          className={cx(
            "glass-shell gtm-ui-drop-in absolute top-full z-30 mt-1.5 min-w-[180px] rounded-[20px] p-1.5",
            align === "right" ? "right-0" : "left-0",
          )}
        >
          {items.map((item, i) => (
            <button
              key={item.id}
              ref={(el) => {
                itemRefs.current[i] = el;
              }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              onClick={() => {
                item.onSelect();
                close();
              }}
              className={cx(
                "flex w-full items-center rounded-full px-3.5 py-2 text-left text-sm font-medium hover:bg-[var(--gtm-glass-strong)] focus-visible:bg-[var(--gtm-glass-strong)]",
                item.danger ? "text-[var(--gtm-ink)] underline decoration-[var(--gtm-coral)] decoration-2 underline-offset-4" : "text-[var(--gtm-ink)]",
                FOCUS_RING,
              )}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
