"use client";

import { useState } from "react";
import { Calendar, Check, MoreHorizontal, Plus, Upload } from "lucide-react";
import type { DomainId } from "@/lib/navigation";
import BrandLogo from "./BrandLogo";

interface JourneyBoardProps {
  totalIngested: number;
  filteredOut: number;
  qualifiedCount: number;
  pendingCount: number;
  executedCount: number;
  dealsCount: number;
  partnersCount: number;
  busy: boolean;
  onRunDemoScan: () => void;
  onRunLiveScan: () => void;
  onOpenCapture: () => void;
  onNavigate: (domain: DomainId, subOption?: string) => void;
}

const AGENT_NODES = [
  { id: "gemini", label: "GE", title: "Gemini 1–10 Triage", bg: "bg-[#8ea9f8]", countKey: "totalIngested" as const },
  { id: "claude", label: "CL", title: "Claude Brand Voice", bg: "bg-[#e17066]", countKey: "qualifiedCount" as const },
  { id: "reddit", label: "P3", title: "Pillar 3 Q/A (Reddit / Discord / Substack)", bg: "bg-amber-400", countKey: "pendingCount" as const },
  { id: "instagram", label: "P2", title: "Pillar 2 Content (YouTube / Instagram / TikTok / X)", bg: "bg-sky-400", countKey: "executedCount" as const },
  { id: "linkedin", label: "P4", title: "AssignXperts Outbound & LinkedIn", bg: "bg-violet-400", countKey: "dealsCount" as const },
  { id: "upwork", label: "P1", title: "Pillar 1 Listings & 20% Partners", bg: "bg-emerald-400", countKey: "partnersCount" as const },
];

export default function JourneyBoard({
  totalIngested,
  filteredOut,
  qualifiedCount,
  pendingCount,
  executedCount,
  dealsCount,
  partnersCount,
  busy,
  onRunDemoScan,
  onRunLiveScan,
  onOpenCapture,
  onNavigate,
}: JourneyBoardProps) {
  const [selectedAction, setSelectedAction] = useState<string>("approve");

  const countsMap = {
    totalIngested,
    qualifiedCount,
    pendingCount,
    executedCount,
    dealsCount,
    partnersCount,
  };

  const actionTiles = [
    { id: "approve", label: "Review & Approve", onClick: () => onNavigate("command", "overview") },
    { id: "demo", label: "Run Demo Scan", onClick: onRunDemoScan },
    { id: "capture", label: "Q/A Safe Capture", onClick: () => onNavigate("qa_websites", "capture") },
    { id: "content", label: "2. Content Studio", onClick: () => onNavigate("content", "miner") },
    { id: "outbound", label: "4. Outbound", onClick: () => onNavigate("outbound", "scraping") },
    { id: "crm", label: "CRM & Partner 20%", onClick: () => onNavigate("foundation", "crm") },
  ];

  return (
    <section className="glass-shell rounded-[28px] p-5 sm:p-6 space-y-5">
      {/* Header Row with Centered Agent Node Stack */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">GTM Pipeline Orchestration</h2>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-0.5">
            Gemini ≥ 7 Triage → Claude Brand-Voice Draft → 1-Click Approval
          </p>
        </div>

        {/* Centered Node Badges with Real Brand Logos */}
        <div className="flex flex-wrap items-center gap-2.5">
          {AGENT_NODES.map((node) => (
            <div key={node.id} title={node.title} className="relative flex flex-col items-center">
              <div className="rounded-full ring-2 ring-white dark:ring-slate-900 shadow-sm">
                <BrandLogo brand={node.id} size={36} label={node.title} />
              </div>
              <span className="-mt-2 h-5 min-w-[22px] px-1.5 rounded-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-[10px] font-bold flex items-center justify-center shadow-xs z-10">
                {countsMap[node.countKey]}
              </span>
            </div>
          ))}
        </div>

        {/* Top-Right Circular Action Buttons */}
        <div className="flex items-center gap-2">
          <button
            title="Quick Capture Thread"
            onClick={onOpenCapture}
            className="h-9 w-9 rounded-full icon-orb flex items-center justify-center hover:scale-105 transition"
          >
            <Plus className="h-4 w-4" />
          </button>
          <button
            disabled={busy}
            title="Run Demo Seed Scan"
            onClick={onRunDemoScan}
            className="h-9 w-9 rounded-full icon-orb flex items-center justify-center hover:scale-105 transition disabled:opacity-50"
          >
            <Upload className="h-4 w-4" />
          </button>
          <button
            disabled={busy}
            title="Poll Live Sources"
            onClick={onRunLiveScan}
            className="h-9 w-9 rounded-full icon-orb flex items-center justify-center hover:scale-105 transition disabled:opacity-50"
          >
            <Calendar className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* 4-Column Connected Stage Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4 items-stretch">
        {/* Column 1: Discovery */}
        <div className="flex flex-col justify-between gap-3">
          <div className="glass-card rounded-[22px] p-4 flex-1 flex flex-col justify-between gap-3">
            <div className="rounded-2xl bg-slate-50/90 dark:bg-slate-900/60 border border-slate-200/70 dark:border-slate-800 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center flex-wrap gap-1.5">
                  <BrandLogo brand="reddit" size={24} />
                  <BrandLogo brand="discord" size={24} />
                  <BrandLogo brand="substack" size={24} />
                  <BrandLogo brand="linkedin" size={24} />
                </div>
                <div className="flex items-center gap-1 text-slate-400 shrink-0">
                  <Check className="h-3.5 w-3.5 text-emerald-500" />
                  <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400">{totalIngested}</span>
                </div>
              </div>
              <p className="text-xs font-medium leading-snug">
                Poll Reddit, Discord, Substack RSS & Web Capture
              </p>
            </div>

            <div className="rounded-2xl bg-slate-50/90 dark:bg-slate-900/60 border border-slate-200/70 dark:border-slate-800 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center flex-wrap gap-1.5">
                  <BrandLogo brand="youtube" size={24} />
                  <BrandLogo brand="instagram" size={24} />
                  <BrandLogo brand="tiktok" size={24} />
                  <BrandLogo brand="upwork" size={24} />
                  <BrandLogo brand="calcom" size={24} />
                </div>
                <Calendar className="h-3.5 w-3.5 text-slate-400 shrink-0" />
              </div>
              <p className="text-xs font-medium leading-snug">
                Cal.com Bookings, Pillar 2 Reels/Shorts & AssignX Signals
              </p>
            </div>
          </div>
          <p className="text-center text-xs font-medium text-slate-500 dark:text-slate-400">1. Discovery</p>
        </div>

        {/* Column 2: Gemini Triage */}
        <div className="flex flex-col justify-between gap-3">
          <div className="glass-card rounded-[22px] p-4 flex-1 flex flex-col justify-center gap-2.5">
            {[
              { tag: "NOISE", label: "Filter Low Intent (< 7)", count: filteredOut, tone: "bg-slate-200/80 text-slate-700 dark:bg-slate-800 dark:text-slate-200" },
              { tag: "SCORE", label: "Buyer Intent ≥ 7 / 10", count: qualifiedCount, tone: "bg-[#8ea9f8]/30 text-indigo-800 dark:text-indigo-200" },
              { tag: "ICP", label: "Match Service & Geo", count: "US/UK/EU", tone: "bg-emerald-400/25 text-emerald-800 dark:text-emerald-200" },
              { tag: "AUDIT", label: "5-Bullet Pre-Call Brief", count: dealsCount, tone: "bg-amber-400/25 text-amber-800 dark:text-amber-200" },
            ].map((row) => (
              <div
                key={row.label}
                className="flex items-center justify-between gap-2 rounded-xl px-2.5 py-2 hover:bg-slate-100/70 dark:hover:bg-slate-800/40 transition"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className={`h-7 w-7 shrink-0 rounded-full text-[9px] font-bold flex items-center justify-center ${row.tone}`}
                  >
                    {row.tag}
                  </span>
                  <span className="text-xs font-medium truncate">{row.label}</span>
                </div>
                <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 shrink-0">{row.count}</span>
              </div>
            ))}
          </div>
          <p className="text-center text-xs font-medium text-slate-500 dark:text-slate-400 inline-flex items-center justify-center gap-1.5">
            <BrandLogo brand="gemini" size={14} bare /> 2. Gemini Triage
          </p>
        </div>

        {/* Column 3: Claude Craft & Safety */}
        <div className="flex flex-col justify-between gap-3">
          <div className="glass-card rounded-[22px] p-4 flex-1 flex flex-col justify-center gap-2.5">
            {[
              { title: "Case Study Proof Match", active: true, badge: "KB" },
              { title: "90/10 Value Reply Draft", active: true, badge: String(pendingCount) },
              { title: "Zero-Spam & Link Policy", active: true, badge: "OK" },
              { title: "Weekly Substack Digest", active: false, badge: "W52" },
            ].map((step) => (
              <div
                key={step.title}
                className="flex items-center justify-between gap-2 rounded-xl px-2.5 py-2 hover:bg-slate-100/70 dark:hover:bg-slate-800/40 transition"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className={`h-7 w-7 shrink-0 rounded-full text-[10px] font-bold flex items-center justify-center ${
                      step.active
                        ? "bg-[#e17066]/20 text-rose-700 dark:text-rose-300"
                        : "bg-slate-100 dark:bg-slate-800 text-slate-500"
                    }`}
                  >
                    {step.badge}
                  </span>
                  <span className="text-xs font-semibold truncate">{step.title}</span>
                </div>
                <MoreHorizontal className="h-3.5 w-3.5 text-slate-400 shrink-0" />
              </div>
            ))}
          </div>
          <p className="text-center text-xs font-medium text-slate-500 dark:text-slate-400 inline-flex items-center justify-center gap-1.5">
            <BrandLogo brand="claude" size={14} bare /> 3. Claude Studio
          </p>
        </div>

        {/* Column 4: 2x3 Action Tiles (Active Tile in Solid Black) */}
        <div className="flex flex-col justify-between gap-3">
          <div className="grid grid-cols-2 gap-2.5 flex-1">
            {actionTiles.map((tile) => {
              const isSelected = selectedAction === tile.id;
              return (
                <button
                  key={tile.id}
                  disabled={busy}
                  onClick={() => {
                    setSelectedAction(tile.id);
                    tile.onClick();
                  }}
                  className={`min-h-[60px] rounded-[18px] px-3 py-2.5 text-xs font-semibold flex items-center justify-center text-center leading-snug transition-all ${
                    isSelected
                      ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-lg scale-[1.02]"
                      : "bg-white/95 text-slate-800 border border-slate-200/80 hover:border-slate-400 hover:bg-white dark:bg-slate-900 dark:text-slate-100 dark:border-slate-700 shadow-xs hover:scale-[1.02]"
                  }`}
                >
                  {tile.label}
                </button>
              );
            })}
          </div>
          <p className="text-center text-xs font-medium text-slate-500 dark:text-slate-400">4. Next Actions</p>
        </div>
      </div>
    </section>
  );
}
