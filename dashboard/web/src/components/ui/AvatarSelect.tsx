"use client";

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Check, ChevronDown } from "lucide-react";
import Avatar, { type AvatarData } from "./Avatar";
import AvatarStack from "./AvatarStack";
import { cx, FOCUS_RING, MOTION } from "./utils";
import "./ui-kit.css";

export interface PersonOption {
  kind: "person";
  id: string;
  name: string;
  role: string;
  src?: string;
  initials?: string;
}

export interface TeamOption {
  kind: "team";
  id: string;
  name: string;
  subtitle: string;
  members: AvatarData[];
}

export type AvatarSelectOption = PersonOption | TeamOption;

export interface AvatarSelectProps {
  label: string;
  options: AvatarSelectOption[];
  value: string | null;
  onChange: (id: string) => void;
  placeholder?: string;
  hint?: string;
  className?: string;
}

function OptionBody({ option }: { option: AvatarSelectOption }) {
  return (
    <span className="flex min-w-0 flex-1 items-center gap-3">
      {option.kind === "person" ? (
        <Avatar name={option.name} src={option.src} initials={option.initials} size="md" decorative />
      ) : (
        <AvatarStack people={option.members} max={3} size="md" />
      )}
      <span className="min-w-0 text-left">
        <span className="block truncate text-sm font-semibold text-[var(--gtm-ink)]">{option.name}</span>
        <span className="block truncate text-[11px] text-[var(--gtm-muted)]">
          {option.kind === "person" ? option.role : option.subtitle}
        </span>
      </span>
    </span>
  );
}

/**
 * Dropdown that shows a person (avatar, name, role) or a team (avatar stack, team name).
 * Keyboard: Arrow keys open and move, Home and End jump, Enter or Space picks, Esc closes.
 */
export default function AvatarSelect({
  label,
  options,
  value,
  onChange,
  placeholder = "Choose",
  hint,
  className,
}: AvatarSelectProps) {
  const baseId = useId();
  const labelId = `${baseId}-label`;
  const listId = `${baseId}-list`;
  const hintId = hint ? `${baseId}-hint` : undefined;
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const wrapRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const selectedIndex = options.findIndex((o) => o.id === value);
  const selected = selectedIndex >= 0 ? options[selectedIndex] : null;

  const openList = (index?: number) => {
    setActiveIndex(index ?? (selectedIndex >= 0 ? selectedIndex : 0));
    setOpen(true);
  };
  const closeList = (refocus = true) => {
    setOpen(false);
    if (refocus) triggerRef.current?.focus();
  };
  const pick = (index: number) => {
    const opt = options[index];
    if (opt) onChange(opt.id);
    closeList();
  };

  useEffect(() => {
    if (!open) return;
    listRef.current?.focus();
    const onDoc = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const el = document.getElementById(`${listId}-${activeIndex}`);
    el?.scrollIntoView?.({ block: "nearest" });
  }, [activeIndex, open, listId]);

  const onTriggerKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      openList(e.key === "ArrowUp" ? options.length - 1 : undefined);
    }
  };

  const onListKey = (e: KeyboardEvent<HTMLUListElement>) => {
    switch (e.key) {
      case "ArrowDown":
        e.preventDefault();
        setActiveIndex((i) => Math.min(options.length - 1, i + 1));
        break;
      case "ArrowUp":
        e.preventDefault();
        setActiveIndex((i) => Math.max(0, i - 1));
        break;
      case "Home":
        e.preventDefault();
        setActiveIndex(0);
        break;
      case "End":
        e.preventDefault();
        setActiveIndex(options.length - 1);
        break;
      case "Enter":
      case " ":
        e.preventDefault();
        pick(activeIndex);
        break;
      case "Escape":
        // preventDefault tells an enclosing ModalForm not to close as well.
        e.preventDefault();
        closeList();
        break;
      case "Tab":
        closeList(false);
        break;
      default:
        break;
    }
  };

  return (
    <div ref={wrapRef} className={cx("relative space-y-1.5", className)}>
      <span id={labelId} className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">
        {label}
      </span>
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-labelledby={`${labelId} ${baseId}-value`}
        aria-describedby={hintId}
        onClick={() => (open ? closeList() : openList())}
        onKeyDown={onTriggerKey}
        className={cx(
          "flex min-h-14 w-full items-center gap-3 rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] py-2 pl-2 pr-5 hover:border-slate-300 dark:hover:border-slate-600",
          MOTION,
          FOCUS_RING,
        )}
      >
        <span id={`${baseId}-value`} className="flex min-w-0 flex-1">
          {selected ? (
            <OptionBody option={selected} />
          ) : (
            <span className="px-3 text-sm text-[var(--gtm-muted)]">{placeholder}</span>
          )}
        </span>
        <ChevronDown
          aria-hidden="true"
          className={cx("h-4 w-4 shrink-0 text-[var(--gtm-ink)]", MOTION, open && "rotate-180")}
        />
      </button>

      {open && (
        <ul
          ref={listRef}
          id={listId}
          role="listbox"
          tabIndex={-1}
          aria-labelledby={labelId}
          aria-activedescendant={`${listId}-${activeIndex}`}
          onKeyDown={onListKey}
          className="glass-shell gtm-ui-drop-in absolute inset-x-0 top-full z-40 mt-2 max-h-72 overflow-y-auto rounded-[24px] !bg-[var(--gtm-glass-strong)] p-1.5 outline-none"
        >
          {options.map((opt, i) => {
            const isSelected = opt.id === value;
            const isActive = i === activeIndex;
            return (
              <li
                key={opt.id}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={isSelected}
                onMouseEnter={() => setActiveIndex(i)}
                onClick={() => pick(i)}
                className={cx(
                  "flex cursor-pointer items-center gap-3 rounded-full py-1.5 pl-1.5 pr-4",
                  isActive && "bg-slate-100 outline-solid outline-2 outline-[color:var(--gtm-ink)] -outline-offset-2 dark:bg-slate-800",
                )}
              >
                <OptionBody option={opt} />
                {isSelected && <Check aria-hidden="true" className="h-4 w-4 shrink-0 text-[var(--gtm-ink)]" />}
              </li>
            );
          })}
        </ul>
      )}

      {hint && (
        <p id={hintId} className="px-1 text-xs text-[var(--gtm-muted)]">
          {hint}
        </p>
      )}
    </div>
  );
}
