"use client";

import { useCallback, useEffect, useState, type RefObject } from "react";

export type ConnectorTone = "done" | "blocked";

export interface ConnectorLink {
  /** data-anchor id of the start element (e.g. "find:t1"). */
  from: string;
  /** data-anchor id of the end element (e.g. "check:t2"). */
  to: string;
  /** done = solid periwinkle, blocked = dashed coral. */
  tone: ConnectorTone;
}

export interface ConnectorLinesProps {
  /** Positioned (relative) element that contains every anchor and this SVG. */
  containerRef: RefObject<HTMLElement | null>;
  links: ConnectorLink[];
  /** Corner radius of the elbows. */
  radius?: number;
}

interface DrawnLink {
  key: string;
  d: string;
  tone: ConnectorTone;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

const STROKE: Record<ConnectorTone, string> = {
  done: "var(--gtm-periwinkle)",
  blocked: "var(--gtm-coral)",
};

function findAnchor(root: HTMLElement, id: string): HTMLElement | null {
  const safe = typeof CSS !== "undefined" && CSS.escape ? CSS.escape(id) : id.replace(/"/g, '\\"');
  return root.querySelector<HTMLElement>(`[data-anchor="${safe}"]`);
}

/** Elbow path: out horizontally, rounded turn, vertical run, rounded turn, in horizontally. */
export function elbowPath(x1: number, y1: number, x2: number, y2: number, radius = 8): string {
  const dy = y2 - y1;
  if (Math.abs(dy) < 1) return `M ${x1} ${y1} H ${x2}`;
  const mx = (x1 + x2) / 2;
  const r = Math.max(0, Math.min(radius, Math.abs(dy) / 2, Math.abs(x2 - x1) / 2));
  const dir = dy > 0 ? 1 : -1;
  return [
    `M ${x1} ${y1}`,
    `H ${mx - r}`,
    `Q ${mx} ${y1} ${mx} ${y1 + dir * r}`,
    `V ${y2 - dir * r}`,
    `Q ${mx} ${y2} ${mx + r} ${y2}`,
    `H ${x2}`,
  ].join(" ");
}

/**
 * Thin SVG connector lines between task rows in neighbouring columns.
 * Rows are matched by `data-anchor`; the x position uses the closest `[data-connector-edge]` card edge.
 */
export default function ConnectorLines({ containerRef, links, radius = 8 }: ConnectorLinesProps) {
  const [drawn, setDrawn] = useState<DrawnLink[]>([]);
  const [box, setBox] = useState({ w: 0, h: 0 });

  const measure = useCallback(() => {
    const root = containerRef.current;
    if (!root) return;
    const base = root.getBoundingClientRect();
    const next: DrawnLink[] = [];
    for (const link of links) {
      const a = findAnchor(root, link.from);
      const b = findAnchor(root, link.to);
      if (!a || !b) continue;
      const aEdge = (a.closest("[data-connector-edge]") as HTMLElement | null) ?? a;
      const bEdge = (b.closest("[data-connector-edge]") as HTMLElement | null) ?? b;
      const ar = a.getBoundingClientRect();
      const br = b.getBoundingClientRect();
      const x1 = aEdge.getBoundingClientRect().right - base.left;
      const x2 = bEdge.getBoundingClientRect().left - base.left;
      const y1 = ar.top + ar.height / 2 - base.top;
      const y2 = br.top + br.height / 2 - base.top;
      next.push({ key: `${link.from}->${link.to}`, d: elbowPath(x1, y1, x2, y2, radius), tone: link.tone, x1, y1, x2, y2 });
    }
    setBox({ w: root.scrollWidth, h: root.scrollHeight });
    setDrawn(next);
  }, [containerRef, links, radius]);

  useEffect(() => {
    measure();
    const root = containerRef.current;
    if (!root) return;
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => measure()) : null;
    ro?.observe(root);
    window.addEventListener("resize", measure);
    return () => {
      ro?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [containerRef, measure]);

  return (
    <svg
      aria-hidden="true"
      focusable="false"
      className="pointer-events-none absolute left-0 top-0 overflow-visible"
      width={box.w}
      height={box.h}
    >
      {drawn.map((l) => (
        <g key={l.key}>
          <path
            d={l.d}
            fill="none"
            style={{ stroke: STROKE[l.tone] }}
            strokeWidth={1.4}
            strokeLinecap="round"
            strokeDasharray={l.tone === "blocked" ? "4 4" : undefined}
          />
          <circle cx={l.x1} cy={l.y1} r={3.5} style={{ fill: STROKE[l.tone] }} />
          <circle cx={l.x2} cy={l.y2} r={3.5} style={{ fill: STROKE[l.tone] }} />
        </g>
      ))}
    </svg>
  );
}
