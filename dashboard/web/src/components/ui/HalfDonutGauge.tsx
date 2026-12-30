"use client";

import { useEffect, useState } from "react";
import { cx } from "./utils";

export type GaugeTone = "periwinkle" | "coral";

export interface HalfDonutGaugeProps {
  value: number;
  /** Scale maximum. When omitted the arc is drawn full. */
  max?: number;
  label: string;
  tone?: GaugeTone;
  /** Small line under the label, e.g. "of 12 today". */
  caption?: string;
  className?: string;
}

const COLOR: Record<GaugeTone, string> = {
  periwinkle: "var(--gtm-periwinkle)",
  coral: "var(--gtm-coral)",
};

// Geometry in a 220 x 124 viewBox: centre (110, 114), radius 82, band 44.
const CX = 110;
const CY = 114;
const R = 82;
const BAND = 44;
const ARC = `M ${CX - R} ${CY} A ${R} ${R} 0 0 1 ${CX + R} ${CY}`;

/** Big half-donut gauge with the number in a small round badge. */
export default function HalfDonutGauge({
  value,
  max,
  label,
  tone = "periwinkle",
  caption,
  className,
}: HalfDonutGaugeProps) {
  const ratio = max && max > 0 ? Math.max(0, Math.min(1, value / max)) : 1;
  const [shown, setShown] = useState(0);
  const [animate, setAnimate] = useState(true);
  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    setAnimate(!reduce);
    const id = requestAnimationFrame(() => setShown(ratio));
    return () => cancelAnimationFrame(id);
  }, [ratio]);

  const a11y = max ? `${label}: ${value} of ${max}` : `${label}: ${value}`;

  return (
    <figure role="img" aria-label={a11y} className={cx("relative mx-auto w-full max-w-[280px]", className)}>
      <svg viewBox="0 0 220 124" className="block w-full" aria-hidden="true" focusable="false">
        <path
          d={ARC}
          fill="none"
          strokeWidth={BAND}
          className="stroke-slate-200 dark:stroke-slate-800"
          strokeLinecap="butt"
        />
        <path
          d={ARC}
          fill="none"
          pathLength={100}
          strokeWidth={BAND}
          strokeLinecap="butt"
          strokeDasharray={`${shown * 100} 100`}
          style={{
            stroke: COLOR[tone],
            transition: animate ? "stroke-dasharray 280ms cubic-bezier(0.22,1,0.36,1)" : "none",
          }}
        />
      </svg>

      <span
        aria-hidden="true"
        className="icon-orb absolute left-[6%] top-[2%] inline-flex h-11 w-11 items-center justify-center rounded-full text-base font-bold text-[var(--gtm-ink)]"
      >
        {value}
      </span>

      <figcaption aria-hidden="true" className="absolute inset-x-0 bottom-0 text-center">
        <span className="block text-sm font-semibold text-[var(--gtm-ink)]">{label}</span>
        {caption && <span className="block text-xs text-[var(--gtm-muted)]">{caption}</span>}
      </figcaption>
    </figure>
  );
}
