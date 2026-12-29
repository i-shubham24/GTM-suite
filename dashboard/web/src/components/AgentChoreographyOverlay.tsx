"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play, Sparkles, X } from "lucide-react";

export interface SwarmEventItem {
  id: string;
  agent_name: string;
  agent_role: string;
  color_gradient: string;
  chip_label: string;
  action: "pick" | "drag" | "edit" | "drop";
  from_zone: string;
  to_zone: string;
  domain?: string;
  subOption?: string;
  duration_ms: number;
}

export interface AgentChoreographyOverlayProps {
  active: boolean;
  events: SwarmEventItem[];
  onDismiss?: () => void;
  onNavigateStep?: (domain: string, subOption: string) => void;
}

const DEFAULT_PREVIEW_EVENTS: SwarmEventItem[] = [
  {
    id: "preview-1",
    agent_name: "Gemini Triage",
    agent_role: "Intent Scanner",
    color_gradient: "from-sky-500 via-cyan-400 to-indigo-500",
    chip_label: "Signal >= 7",
    action: "pick",
    from_zone: "Live Radar",
    to_zone: "Q/A Streams",
    domain: "qa_websites",
    subOption: "radar",
    duration_ms: 1050,
  },
  {
    id: "preview-2",
    agent_name: "Topic Miner",
    agent_role: "Trend Ranker",
    color_gradient: "from-indigo-500 via-violet-500 to-purple-500",
    chip_label: "Ranked Topic",
    action: "drag",
    from_zone: "questions.db",
    to_zone: "trends.db",
    domain: "content",
    subOption: "miner",
    duration_ms: 1050,
  },
  {
    id: "preview-3",
    agent_name: "Hook & Clip Editor",
    agent_role: "Outlier Decoder",
    color_gradient: "from-fuchsia-500 via-pink-500 to-rose-500",
    chip_label: "3.5x Hook",
    action: "edit",
    from_zone: "Competitor Spy",
    to_zone: "Camera Studio",
    domain: "content",
    subOption: "competitors",
    duration_ms: 1050,
  },
  {
    id: "preview-4",
    agent_name: "Claude & Whisper",
    agent_role: "Script & SRT",
    color_gradient: "from-emerald-400 via-teal-500 to-cyan-500",
    chip_label: "Render Plan",
    action: "edit",
    from_zone: "Teleprompter",
    to_zone: "FFmpeg Job",
    domain: "content",
    subOption: "camera",
    duration_ms: 1050,
  },
  {
    id: "preview-5",
    agent_name: "Postiz Scheduler",
    agent_role: "Auto Dispatch",
    color_gradient: "from-amber-500 via-orange-500 to-rose-500",
    chip_label: "Scheduled",
    action: "drop",
    from_zone: "Render Queue",
    to_zone: "Calendar",
    domain: "content",
    subOption: "calendar",
    duration_ms: 1100,
  },
];

interface TargetCoords {
  x: number;
  y: number;
  boxTop: number;
  boxLeft: number;
  boxWidth: number;
  boxHeight: number;
}

function measureRealTargetCoords(seedIdx: number): TargetCoords {
  const candidates = Array.from(
    document.querySelectorAll<HTMLElement>(".glass-shell button, .glass-card, .glass-shell h2"),
  ).filter((el) => {
    const rect = el.getBoundingClientRect();
    return (
      rect.width >= 60 &&
      rect.height >= 28 &&
      rect.top >= 115 &&
      rect.left >= 82 &&
      rect.bottom <= window.innerHeight - 95 &&
      rect.right <= window.innerWidth - 20
    );
  });

  if (candidates.length === 0) {
    return {
      x: Math.round(window.innerWidth * 0.42),
      y: Math.round(window.innerHeight * 0.46),
      boxTop: Math.round(window.innerHeight * 0.36),
      boxLeft: Math.round(window.innerWidth * 0.25),
      boxWidth: 260,
      boxHeight: 120,
    };
  }

  const chosen = candidates[(seedIdx * 3) % candidates.length];
  const r = chosen.getBoundingClientRect();
  return {
    x: Math.round(r.left + Math.min(r.width * 0.65, 190)),
    y: Math.round(r.top + Math.min(r.height * 0.5, 48)),
    boxTop: Math.round(r.top - 3),
    boxLeft: Math.round(r.left - 3),
    boxWidth: Math.round(r.width + 6),
    boxHeight: Math.round(r.height + 6),
  };
}

export default function AgentChoreographyOverlay({
  active,
  events,
  onDismiss,
  onNavigateStep,
}: AgentChoreographyOverlayProps) {
  const [paused, setPaused] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [fadingOut, setFadingOut] = useState(false);
  const [coords, setCoords] = useState<TargetCoords | null>(null);
  const onDismissRef = useRef(onDismiss);
  const onNavigateStepRef = useRef(onNavigateStep);
  onDismissRef.current = onDismiss;
  onNavigateStepRef.current = onNavigateStep;

  const items = useMemo(
    () => (events && events.length > 0 ? events.slice(0, 8) : DEFAULT_PREVIEW_EVENTS),
    [events],
  );

  // Step timer & real page navigation per step
  useEffect(() => {
    if (!active) {
      setPaused(false);
      setActiveIndex(0);
      setFadingOut(false);
      setCoords(null);
      return;
    }

    if (paused) return;

    const current = items[activeIndex % items.length];
    if (current?.domain && current?.subOption) {
      onNavigateStepRef.current?.(current.domain, current.subOption);
    }

    const measureTimer = window.setTimeout(() => {
      setCoords(measureRealTargetCoords(activeIndex));
    }, 160);

    const isLast = activeIndex >= items.length - 1;
    let dismissTimer: number | undefined;
    const stepTimer = window.setTimeout(() => {
      if (!isLast) {
        setActiveIndex((prev) => prev + 1);
      } else {
        setFadingOut(true);
        dismissTimer = window.setTimeout(() => onDismissRef.current?.(), 450);
      }
    }, current?.duration_ms ?? 1050);

    return () => {
      window.clearTimeout(measureTimer);
      window.clearTimeout(stepTimer);
      if (dismissTimer !== undefined) window.clearTimeout(dismissTimer);
    };
  }, [active, paused, activeIndex, items]);

  if (!active) return null;

  const activeItem = items[activeIndex % items.length];

  return (
    <>
      <style>{`
        @keyframes gtmSwarmPulseRing {
          0% { transform: scale(0.8); opacity: 0.9; }
          100% { transform: scale(1.85); opacity: 0; }
        }
        @keyframes gtmSwarmBarSweep {
          0% { transform: translateX(-100%); }
          100% { transform: translateX(260%); }
        }
      `}</style>

      <div
        aria-live="polite"
        className={`fixed inset-0 z-40 pointer-events-none transition-opacity duration-400 ${
          fadingOut ? "opacity-0" : "opacity-100"
        }`}
      >
        {/* Spotlight outline snapped directly onto the active real DOM card/button */}
        {coords && (
          <div
            className="fixed rounded-2xl border-2 border-cyan-400/75 shadow-[0_0_24px_rgba(34,211,238,0.28)] transition-all duration-400 ease-out pointer-events-none"
            style={{
              top: `${coords.boxTop}px`,
              left: `${coords.boxLeft}px`,
              width: `${coords.boxWidth}px`,
              height: `${coords.boxHeight}px`,
            }}
          />
        )}

        {/* Real DOM-anchored colorful AI cursor + picked chip (no random viewport drift) */}
        {coords && (
          <div
            className="fixed top-0 left-0 pointer-events-none select-none transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]"
            style={{
              transform: `translate3d(${coords.x}px, ${coords.y}px, 0)`,
            }}
          >
            <div className="relative flex items-center gap-2">
              <span
                className="absolute -inset-2 rounded-full border-2 border-cyan-400/75"
                style={{ animation: paused ? "none" : "gtmSwarmPulseRing 1.1s ease-out infinite" }}
              />
              <div
                className={`h-6 w-6 rounded-full rounded-tl-sm bg-gradient-to-br ${activeItem.color_gradient} shadow-lg ring-2 ring-white/90 dark:ring-slate-900/90 flex items-center justify-center`}
              >
                <Sparkles className="h-3 w-3 text-white" />
              </div>

              <div className="rounded-2xl bg-white/94 dark:bg-slate-900/94 backdrop-blur-xl border border-white/80 dark:border-slate-700/80 shadow-xl px-2.5 py-1 flex items-center gap-1.5">
                <span className={`h-2 w-2 rounded-full bg-gradient-to-r ${activeItem.color_gradient}`} />
                <span className="text-[11px] font-bold text-slate-900 dark:text-slate-100 whitespace-nowrap">
                  {activeItem.agent_name}
                </span>
                <span
                  className={`rounded-full bg-gradient-to-r ${activeItem.color_gradient} text-white px-2 py-0.5 text-[10px] font-semibold whitespace-nowrap`}
                >
                  {activeItem.action.toUpperCase()}: {activeItem.chip_label}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Bottom-centered Live AI Swarm bar (never covers top header tabs or bottom-right Siri orb) */}
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 pointer-events-auto max-w-[calc(100vw-180px)]">
          <div className="relative overflow-hidden rounded-full border border-white/70 dark:border-slate-700/80 bg-white/90 dark:bg-slate-950/90 backdrop-blur-2xl shadow-[0_18px_50px_-14px_rgba(56,189,248,0.4)] px-3 py-1.5 flex items-center gap-2">
            <div
              className="pointer-events-none absolute inset-y-0 left-0 w-1/3 bg-gradient-to-r from-transparent via-cyan-400/20 to-transparent"
              style={{ animation: paused ? "none" : "gtmSwarmBarSweep 1.8s linear infinite" }}
            />

            <span className="relative inline-flex items-center gap-1.5 rounded-full bg-gradient-to-r from-cyan-500 via-indigo-500 to-fuchsia-500 text-white px-2.5 py-1 text-[11px] font-bold shrink-0">
              <span className="h-1.5 w-1.5 rounded-full bg-white animate-ping" />
              <span>AI Swarm ({activeIndex + 1}/{items.length})</span>
            </span>

            <div className="hidden lg:flex items-center gap-1 overflow-x-auto [&::-webkit-scrollbar]:hidden">
              {items.map((ev, idx) => {
                const isCurrent = idx === activeIndex % items.length;
                return (
                  <button
                    key={ev.id}
                    type="button"
                    onClick={() => {
                      setActiveIndex(idx);
                      if (ev.domain && ev.subOption) onNavigateStep?.(ev.domain, ev.subOption);
                    }}
                    className={`rounded-full px-2.5 py-1 text-[10px] font-semibold transition-all shrink-0 cursor-pointer ${
                      isCurrent
                        ? `bg-gradient-to-r ${ev.color_gradient} text-white shadow-sm scale-[1.03]`
                        : "bg-slate-100/90 dark:bg-slate-800/85 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {ev.agent_name} · {ev.chip_label}
                  </button>
                );
              })}
            </div>

            <div className="flex lg:hidden items-center text-[11px] font-semibold text-slate-800 dark:text-slate-100 truncate">
              {activeItem.agent_name}: {activeItem.from_zone} &rarr; {activeItem.to_zone}
            </div>

            <div className="flex items-center gap-1 pl-1 border-l border-slate-200/80 dark:border-slate-700/80 shrink-0">
              <button
                type="button"
                aria-label={paused ? "Resume swarm choreography" : "Pause swarm choreography"}
                onClick={() => setPaused((p) => !p)}
                className="h-7 w-7 rounded-full inline-flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 cursor-pointer"
              >
                {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
              </button>
              <button
                type="button"
                aria-label="Dismiss swarm overlay"
                onClick={() => onDismiss?.()}
                className="h-7 w-7 rounded-full inline-flex items-center justify-center text-slate-600 dark:text-slate-300 hover:bg-rose-500/15 hover:text-rose-500 cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
