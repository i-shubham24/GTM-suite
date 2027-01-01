"use client";

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";
import { FIELD_SURFACE } from "./TextField";
import { cx, FOCUS_RING, MOTION } from "./utils";
import "./ui-kit.css";

export interface SelectOption {
  value: string;
  label: string;
  hint?: string;
  disabled?: boolean;
}

export interface SelectFieldProps {
  label?: string;
  hideLabel?: boolean;
  value: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  compact?: boolean;
  className?: string;
  id?: string;
}

/**
 * Custom styled dropdown matching the rounded glass theme (no native browser select popup).
 */
export default function SelectField({
  label,
  hideLabel,
  value,
  onChange,
  options,
  placeholder = "Choose...",
  disabled = false,
  compact = false,
  className,
  id,
}: SelectFieldProps) {
  const autoId = useId();
  const baseId = id ?? autoId;
  const labelId = `${baseId}-label`;
  const listId = `${baseId}-list`;
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const wrapRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const [listStyle, setListStyle] = useState<CSSProperties>({});

  // The list renders in a portal at a fixed position, so scrolling tables and modals
  // (overflow: auto/hidden) can never clip it. It opens upward when there is no room below.
  const place = useCallback(() => {
    const r = triggerRef.current?.getBoundingClientRect();
    if (!r) return;
    const maxH = 256;
    const gap = 6;
    const below = window.innerHeight - r.bottom - gap - 8;
    const openUp = below < Math.min(maxH, 160) && r.top > below;
    const height = Math.max(120, Math.min(maxH, openUp ? r.top - gap - 8 : below));
    setListStyle({
      position: "fixed",
      left: r.left,
      width: Math.max(r.width, 192),
      maxHeight: height,
      ...(openUp ? { bottom: window.innerHeight - r.top + gap } : { top: r.bottom + gap }),
    });
  }, []);

  const selectedIndex = options.findIndex((o) => o.value === value);
  const selected = selectedIndex >= 0 ? options[selectedIndex] : null;

  const openList = (index?: number) => {
    if (disabled || options.length === 0) return;
    setActiveIndex(index ?? (selectedIndex >= 0 ? selectedIndex : 0));
    setOpen(true);
  };

  const closeList = (refocus = true) => {
    setOpen(false);
    if (refocus) triggerRef.current?.focus();
  };

  const pick = (index: number) => {
    const opt = options[index];
    if (!opt || opt.disabled) return;
    onChange(opt.value);
    closeList();
  };

  useLayoutEffect(() => {
    if (open) place();
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    listRef.current?.focus();
    const onDoc = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!wrapRef.current?.contains(t) && !listRef.current?.contains(t)) setOpen(false);
    };
    // Follow the trigger when the page or a scroll container moves; ignore the list's own scrolling.
    const onMove = (e: Event) => {
      if (listRef.current && e.target instanceof Node && listRef.current.contains(e.target)) return;
      place();
    };
    document.addEventListener("mousedown", onDoc);
    window.addEventListener("scroll", onMove, true);
    window.addEventListener("resize", onMove);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      window.removeEventListener("scroll", onMove, true);
      window.removeEventListener("resize", onMove);
    };
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    const el = document.getElementById(`${listId}-${activeIndex}`);
    el?.scrollIntoView?.({ block: "nearest" });
  }, [activeIndex, open, listId]);

  const onTriggerKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      openList(e.key === "ArrowUp" ? Math.max(0, options.length - 1) : undefined);
    }
  };

  const onListKey = (e: KeyboardEvent<HTMLUListElement>) => {
    if (e.key === "Escape" || e.key === "Tab") {
      // preventDefault tells ModalForm the list handled Esc; Tab returns focus to the trigger.
      e.preventDefault();
      closeList();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((i) => Math.min(options.length - 1, i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((i) => Math.max(0, i - 1));
    } else if (e.key === "Home") {
      e.preventDefault();
      setActiveIndex(0);
    } else if (e.key === "End") {
      e.preventDefault();
      setActiveIndex(Math.max(0, options.length - 1));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      pick(activeIndex);
    }
  };

  return (
    <div ref={wrapRef} className={cx("relative space-y-1.5", className)}>
      {label && (
        <span
          id={labelId}
          className={cx("block px-1 text-xs font-medium text-[var(--gtm-muted)]", hideLabel && "sr-only")}
        >
          {label}
        </span>
      )}
      <button
        ref={triggerRef}
        id={baseId}
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-labelledby={label ? labelId : undefined}
        onClick={() => (open ? closeList(false) : openList())}
        onKeyDown={onTriggerKey}
        className={cx(
          FIELD_SURFACE,
          "flex items-center justify-between gap-2 rounded-full text-left font-medium",
          compact ? "h-10 px-4 text-sm" : "h-11 px-4 text-sm",
          disabled && "cursor-not-allowed opacity-60",
          MOTION,
          FOCUS_RING,
        )}
      >
        <span className={cx("min-w-0 flex-1 truncate", !selected && "text-[var(--gtm-muted)]")}>
          {selected ? selected.label : placeholder}
        </span>
        <ChevronDown
          aria-hidden="true"
          className={cx("h-4 w-4 shrink-0 text-[var(--gtm-muted)] transition-transform duration-200", open && "rotate-180")}
        />
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
        <ul
          ref={listRef}
          id={listId}
          role="listbox"
          tabIndex={-1}
          aria-labelledby={label ? labelId : undefined}
          onKeyDown={onListKey}
          style={listStyle}
          className="gtm-ui-drop-in gtm-ui-backdrop z-[90] overflow-y-auto rounded-[20px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-1.5 shadow-2xl focus:outline-none"
        >
          {options.map((opt, idx) => {
            const isSelected = opt.value === value;
            const isActive = idx === activeIndex;
            return (
              <li
                key={opt.value}
                id={`${listId}-${idx}`}
                role="option"
                aria-selected={isSelected}
                aria-disabled={opt.disabled}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => pick(idx)}
                className={cx(
                  "flex cursor-pointer items-center justify-between gap-2 rounded-2xl px-3.5 py-2 text-sm text-[var(--gtm-ink)]",
                  opt.disabled && "cursor-not-allowed opacity-50",
                  isActive && "bg-slate-900/5 dark:bg-white/10",
                  isSelected && "font-semibold",
                  MOTION,
                )}
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{opt.label}</span>
                  {opt.hint && <span className="block truncate text-[11px] text-[var(--gtm-muted)]">{opt.hint}</span>}
                </span>
                {isSelected && <Check aria-hidden="true" className="h-4 w-4 shrink-0 text-[var(--gtm-periwinkle)]" />}
              </li>
            );
          })}
        </ul>,
          document.body,
        )}
    </div>
  );
}
