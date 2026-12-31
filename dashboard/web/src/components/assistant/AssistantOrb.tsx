"use client";

import { X } from "lucide-react";

interface AssistantOrbProps {
  open: boolean;
  /** Something waits for the person's Confirm. */
  attention?: boolean;
  /** The assistant is thinking or listening: the orb swirls faster. */
  active?: boolean;
  onClick: () => void;
}

/**
 * Launcher for the assistant: a glowing glass orb with blue, purple and pink light
 * slowly swirling inside. Pure CSS (see .gtm-orb rules in globals.css), no image assets.
 */
export default function AssistantOrb({ open, attention = false, active = false, onClick }: AssistantOrbProps) {
  const label = open ? "Close assistant" : "Open assistant";
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      aria-expanded={open}
      onClick={onClick}
      className={`gtm-orb ${active ? "gtm-orb--active" : ""} ${open ? "gtm-orb--open" : ""} relative h-14 w-14 shrink-0 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#7c6cff] focus-visible:ring-offset-2`}
    >
      <span aria-hidden="true" className="gtm-orb__glow" />
      <span aria-hidden="true" className="gtm-orb__body">
        <span className="gtm-orb__swirl gtm-orb__swirl--a" />
        <span className="gtm-orb__swirl gtm-orb__swirl--b" />
        <span className="gtm-orb__swirl gtm-orb__swirl--c" />
        <span className="gtm-orb__shine" />
      </span>
      {open && (
        <span aria-hidden="true" className="absolute inset-0 flex items-center justify-center text-white">
          <X className="h-5 w-5 drop-shadow" />
        </span>
      )}
      {attention && (
        <span
          aria-hidden="true"
          className="absolute right-0.5 top-0.5 h-3 w-3 rounded-full bg-[var(--gtm-coral)] ring-2 ring-white dark:ring-slate-900"
        />
      )}
    </button>
  );
}
