"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import BrandLogo from "./BrandLogo";

export interface GlassSelectOption {
  value: string;
  label: string;
  brand?: string;
}

interface GlassSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: GlassSelectOption[];
  className?: string;
  menuAlign?: "left" | "right";
  placement?: "down" | "up";
  rounded?: "full" | "xl";
  ariaLabel?: string;
}

export default function GlassSelect({
  value,
  onChange,
  options,
  className = "",
  menuAlign = "left",
  placement = "down",
  rounded = "xl",
  ariaLabel,
}: GlassSelectProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  const selected = options.find((o) => o.value === value) ?? options[0];

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const radiusClass = rounded === "full" ? "rounded-full" : "rounded-xl";

  return (
    <div ref={rootRef} className={`relative ${open ? "z-50" : "z-10"} ${className}`}>
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => setOpen((v) => !v)}
        className={`w-full h-9 sm:h-10 ${radiusClass} glass-card px-3 text-xs font-medium text-slate-900 dark:text-slate-100 flex items-center justify-between gap-2 hover:border-slate-300 dark:hover:border-slate-600 focus:outline-none focus:ring-2 focus:ring-[#8ea9f8]/60`}
      >
        <span className="inline-flex items-center gap-2 min-w-0 truncate">
          {selected?.brand && <BrandLogo brand={selected.brand} size={16} />}
          <span className="truncate">{selected?.label ?? value}</span>
        </span>
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 text-slate-400 transition-transform duration-300 ios-spring ${
            open ? "rotate-180 text-slate-700 dark:text-slate-200" : ""
          }`}
        />
      </button>

      {open && (
        <div
          role="listbox"
          className={`absolute ${
            placement === "up" ? "bottom-full mb-1.5" : "top-full mt-1.5"
          } ${
            menuAlign === "right" ? "right-0" : "left-0"
          } min-w-full w-max max-w-[260px] max-h-64 overflow-y-auto rounded-2xl border border-slate-200/80 dark:border-slate-700/80 bg-white/95 dark:bg-slate-900/95 backdrop-blur-xl p-1.5 shadow-2xl space-y-0.5 ios-sheet-enter`}
        >
          {options.map((opt) => {
            const active = opt.value === value;
            return (
              <button
                key={opt.value}
                type="button"
                role="option"
                aria-selected={active}
                onClick={() => {
                  onChange(opt.value);
                  setOpen(false);
                }}
                className={`w-full rounded-xl px-2.5 py-2 text-xs flex items-center justify-between gap-3 text-left transition ${
                  active
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 font-semibold shadow-xs"
                    : "text-slate-700 dark:text-slate-200 hover:bg-slate-100/90 dark:hover:bg-slate-800/80"
                }`}
              >
                <span className="inline-flex items-center gap-2 min-w-0">
                  {opt.brand && <BrandLogo brand={opt.brand} size={16} />}
                  <span className="truncate">{opt.label}</span>
                </span>
                {active && <Check className="h-3.5 w-3.5 shrink-0" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
