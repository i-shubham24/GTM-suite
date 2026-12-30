"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Briefcase,
  Check,
  ClipboardCopy,
  Edit3,
  ExternalLink,
  Lock,
  RotateCcw,
  Save,
  Send,
  ShieldCheck,
  X,
} from "lucide-react";
import type { ApprovalItem } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface ApprovalInboxSplitProps {
  items: ApprovalItem[];
  allItemsForHistory: ApprovalItem[];
  counts: Record<string, number>;
  statusFilter: string;
  platformFilter: string;
  draftEdits: Record<number, string>;
  busy: boolean;
  onStatusFilter: (st: string) => void;
  onPlatformFilter: (pl: string) => void;
  onDraftChange: (id: number, text: string) => void;
  onSaveDraft: (id: number, text: string) => void;
  onApprove: (
    item: ApprovalItem,
    opts: { publishNow?: boolean; markPosted?: boolean; confirmOverride?: boolean }
  ) => void;
  onReject: (id: number) => void;
  onReopen: (id: number) => void;
  onConvertToCrm: (opportunityId: number) => void;
  /** Set when the last approve was blocked because the second check disagreed. */
  secondCheckBlock?: { id: number; publishNow?: boolean; markPosted?: boolean; message: string } | null;
}

const HISTORY_PILLS: Record<string, string> = {
  published: "bg-emerald-500/20 text-emerald-800 dark:text-emerald-200",
  copy_ready: "bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200",
  rejected: "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-400",
  failed: "bg-[#e17066]/20 text-rose-800 dark:text-rose-200",
};

export default function ApprovalInboxSplit({
  items,
  allItemsForHistory,
  counts,
  statusFilter,
  platformFilter,
  draftEdits,
  busy,
  onStatusFilter,
  onPlatformFilter,
  onDraftChange,
  onSaveDraft,
  onApprove,
  onReject,
  onReopen,
  onConvertToCrm,
  secondCheckBlock = null,
}: ApprovalInboxSplitProps) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detailTab, setDetailTab] = useState<"draft" | "evidence" | "history">("draft");
  const [sortBy, setSortBy] = useState<"intent" | "recent">("intent");
  const draftTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  const sortedItems = [...items].sort((a, b) => {
    if (sortBy === "intent") return b.intent_score - a.intent_score || b.id - a.id;
    return b.id - a.id;
  });

  const activeItem = sortedItems.find((i) => i.id === selectedId) ?? sortedItems[0] ?? null;

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === "input" || tag === "textarea" || target?.isContentEditable || !activeItem || busy) {
        return;
      }
      const key = ev.key.toLowerCase();
      if (key === "a") {
        ev.preventDefault();
        onApprove(activeItem, { publishNow: false });
      } else if (key === "r") {
        ev.preventDefault();
        onReject(activeItem.id);
      } else if (key === "e") {
        ev.preventDefault();
        setDetailTab("draft");
        setTimeout(() => draftTextareaRef.current?.focus(), 30);
      } else if (key === "j" || key === "k") {
        ev.preventDefault();
        const idx = sortedItems.findIndex((x) => x.id === activeItem.id);
        if (idx >= 0) {
          const nextIdx = key === "j" ? Math.min(sortedItems.length - 1, idx + 1) : Math.max(0, idx - 1);
          setSelectedId(sortedItems[nextIdx].id);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeItem, busy, onApprove, onReject, sortedItems]);
  const historyRows = allItemsForHistory.filter((i) => i.status !== "pending").slice(0, 12);

  const confidencePct = activeItem ? Math.min(99, activeItem.intent_score * 10) : 0;
  const ringR = 20;
  const ringCirc = 2 * Math.PI * ringR;
  const ringDash = (confidencePct / 100) * ringCirc;

  const isCopyOnly = activeItem
    ? activeItem.safety_flags_json.includes("copy_only_platform") ||
      ["quora", "linkedin", "facebook", "substack", "upwork", "gem_portal"].includes(activeItem.platform)
    : false;

  return (
    <section className="glass-shell rounded-[28px] p-5 space-y-4">
      {/* Top Filter & Sort Row (Pattern from Image 1) */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-2 border-b border-slate-200/60 dark:border-slate-800/70">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "pending", label: "Pending Review" },
            { id: "copy_ready", label: "Copy Ready" },
            { id: "published", label: "Published" },
            { id: "rejected", label: "Rejected" },
            { id: "all", label: "All Items" },
          ].map((st) => {
            const count =
              st.id === "all"
                ? Object.values(counts).reduce((a, b) => a + b, 0)
                : counts[st.id] ?? 0;
            const active = statusFilter === st.id;
            return (
              <button
                key={st.id}
                onClick={() => onStatusFilter(st.id)}
                className={`px-3.5 py-1.5 rounded-full text-xs font-semibold transition ${
                  active
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                    : "glass-card text-slate-600 dark:text-slate-300 hover:text-slate-950"
                }`}
              >
                {st.label} ({count})
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <GlassSelect
            value={sortBy}
            onChange={(v) => setSortBy(v as "intent" | "recent")}
            rounded="full"
            menuAlign="right"
            className="w-44"
            ariaLabel="Sort approvals"
            options={[
              { value: "intent", label: "Sort: Highest Intent" },
              { value: "recent", label: "Sort: Most Recent" },
            ]}
          />
          <GlassSelect
            value={platformFilter}
            onChange={onPlatformFilter}
            rounded="full"
            menuAlign="right"
            className="w-44"
            ariaLabel="Filter channel"
            options={[
              { value: "all", label: "All Channels" },
              { value: "reddit", label: "Reddit", brand: "reddit" },
              { value: "discord", label: "Discord", brand: "discord" },
              { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
              { value: "quora", label: "Quora", brand: "quora" },
              { value: "facebook", label: "Facebook", brand: "facebook" },
              { value: "substack", label: "Substack", brand: "substack" },
              { value: "youtube", label: "YouTube", brand: "youtube" },
              { value: "tiktok", label: "TikTok", brand: "tiktok" },
              { value: "instagram", label: "Instagram", brand: "instagram" },
              { value: "x", label: "Twitter / X", brand: "x" },
              { value: "email", label: "Outbound Email", brand: "email" },
              { value: "upwork", label: "Upwork", brand: "upwork" },
              { value: "fiverr", label: "Fiverr", brand: "fiverr" },
              { value: "gem_portal", label: "GeM Portal", brand: "gem_portal" },
            ]}
          />
        </div>
      </div>

      {/* Master-Detail Split Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Scrollable Card Queue */}
        <div className="lg:col-span-5 space-y-2.5 max-h-[680px] overflow-y-auto pr-1">
          <div className="flex items-center justify-between px-1 text-xs text-slate-500">
            <span>Total {sortedItems.length} in view</span>
            <span className="hidden sm:inline text-[11px] text-slate-400">Hotkeys: A Approve · E Edit · R Reject · J/K Next/Prev</span>
          </div>

          {sortedItems.length === 0 ? (
            <div className="glass-card rounded-2xl p-8 text-center space-y-2">
              <p className="text-sm font-semibold">Inbox is clear</p>
              <p className="text-xs text-slate-500">
                Open <strong>Today</strong> and click Find Jobs, Find Community Buyers, or Find Leads to fill the queue.
              </p>
            </div>
          ) : (
            sortedItems.map((item) => {
              const selected = activeItem?.id === item.id;
              const isHigh = item.intent_score >= 9;

              return (
                <div
                  key={item.id}
                  onClick={() => {
                    setSelectedId(item.id);
                    if (detailTab === "history") setDetailTab("draft");
                  }}
                  className={`cursor-pointer rounded-[20px] p-4 space-y-2.5 transition-all glass-card ${
                    selected
                      ? "ring-2 ring-[#0d0e12] dark:ring-white shadow-md"
                      : "hover:scale-[1.01]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <span
                      className={`font-bold uppercase tracking-wide ${
                        isHigh ? "text-[#e17066]" : "text-indigo-600 dark:text-indigo-300"
                      }`}
                    >
                      {isHigh ? "▲ High Intent" : "● Qualified"} · {item.channel_label || item.platform}
                    </span>
                    <span className="text-slate-400">#{item.id}</span>
                  </div>

                  <div className="flex items-start gap-3">
                    <BrandLogo
                      brand={item.platform}
                      size={36}
                      label={item.channel_label || item.platform}
                    />
                    <div className="min-w-0 flex-1 space-y-1">
                      <h4 className="font-semibold text-sm leading-snug line-clamp-1">{item.title}</h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-2">
                        {item.context_preview}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[10px] font-semibold">
                    <span className="px-2 py-0.5 rounded-full bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                      origin: {item.origin || "manual"}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-full ${
                        item.ai_mode === "real"
                          ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          : "bg-amber-500/15 text-amber-800 dark:text-amber-300"
                      }`}
                    >
                      ai: {item.ai_mode || "practice"}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-slate-200/70 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                      send: {item.send_mode || "not_sent"}
                    </span>
                  </div>

                  <div className="flex items-center justify-between pt-1 text-xs">
                    <div className="flex items-center gap-2 text-slate-500">
                      <span className="font-semibold text-slate-700 dark:text-slate-200">
                        Intent: {item.intent_score}/10
                      </span>
                      {item.matched_case_study_id && (
                        <span className="truncate max-w-[130px] text-indigo-600 dark:text-indigo-300">
                          · {item.matched_case_study_id}
                        </span>
                      )}
                    </div>
                    <span className="px-2.5 py-1 rounded-full bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-100 text-[11px] font-semibold">
                      Review →
                    </span>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Right Detail Inspector Pane */}
        <div className="lg:col-span-7 glass-card rounded-[24px] p-5 space-y-4">
          {/* Sub-Tabs inside Detail Pane */}
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-200/60 dark:border-slate-800/70">
            <div className="flex items-center gap-1.5">
              {[
                { id: "draft" as const, label: "Draft & Reply" },
                { id: "evidence" as const, label: "Thread & Evidence (Diff)" },
                { id: "history" as const, label: `Action History & Undo (${historyRows.length})` },
              ].map((t) => (
                <button
                  key={t.id}
                  onClick={() => setDetailTab(t.id)}
                  className={`px-3 py-1.5 rounded-full text-xs font-semibold transition ${
                    detailTab === t.id
                      ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                      : "text-slate-500 hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {activeItem?.source_url && detailTab !== "history" && (
              <a
                href={activeItem.source_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-300 hover:underline"
              >
                Open Original <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </div>

          {detailTab === "history" ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  04 · Undo while you still can
                </p>
                <span className="text-[11px] text-slate-400">
                  Copy-ready & rejected actions can be restored to Pending
                </span>
              </div>
              {historyRows.length === 0 ? (
                <p className="text-xs text-slate-500 py-8 text-center">
                  No completed or rejected decisions yet. Approve or reject an item to inspect audit & undo history.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-slate-400 border-b border-slate-200/70 dark:border-slate-800">
                      <tr>
                        <th className="py-2 font-medium">Pillar / Channel</th>
                        <th className="py-2 font-medium">Action</th>
                        <th className="py-2 font-medium">Status</th>
                        <th className="py-2 font-medium text-right">Undo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {historyRows.map((row) => {
                        const mode = String(row.publish_result_json?.mode ?? "");
                        const locked =
                          row.status === "published" && (mode === "reddit_oauth" || mode === "discord_bot");
                        return (
                          <tr key={row.id} className="border-b border-slate-200/40 dark:border-slate-800/40">
                            <td className="py-2.5 pr-2 font-medium">
                              <span className="inline-flex items-center gap-2">
                                <BrandLogo brand={row.platform} size={20} label={row.channel_label || row.platform} />
                                <span>{row.pillar.replace("_", " ")} · {row.platform}</span>
                              </span>
                            </td>
                            <td className="py-2.5 pr-2 max-w-[220px] truncate">{row.title}</td>
                            <td className="py-2.5 pr-2">
                              <span
                                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold capitalize ${
                                  HISTORY_PILLS[row.status] ?? "bg-slate-200 text-slate-700"
                                }`}
                              >
                                • {row.status.replace("_", " ")}
                              </span>
                            </td>
                            <td className="py-2.5 text-right">
                              {locked ? (
                                <span className="inline-flex items-center gap-1 text-[11px] text-slate-400">
                                  <Lock className="h-3 w-3" /> Locked
                                </span>
                              ) : (
                                <button
                                  disabled={busy}
                                  onClick={() => onReopen(row.id)}
                                  className="inline-flex items-center gap-1 rounded-full border border-slate-300 dark:border-slate-700 px-2.5 py-1 text-[11px] font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
                                >
                                  <RotateCcw className="h-3 w-3" /> Undo
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : !activeItem ? (
            <div className="py-12 text-center text-xs text-slate-500">Select an item on the left to review.</div>
          ) : detailTab === "evidence" ? (
            /* 03 ApprovalCard: Before / After / Evidence pattern */
            <div className="space-y-4">
              <div className="rounded-2xl bg-slate-100/80 dark:bg-slate-900/70 p-3.5 text-xs space-y-1">
                <p className="font-semibold text-slate-700 dark:text-slate-200">
                  Why Qualified ({activeItem.intent_score}/10) · origin: {activeItem.origin || "manual"} · ai: {activeItem.ai_mode || "practice"} · send: {activeItem.send_mode || "not_sent"}
                </p>
                <p className="text-slate-500 dark:text-slate-400">
                  Matched channel: {activeItem.channel_label} · Pillar: {activeItem.pillar}
                </p>
              </div>

              <div className="overflow-hidden rounded-2xl border border-slate-200/80 dark:border-slate-800 text-xs">
                <table className="w-full text-left">
                  <thead className="bg-slate-100/70 dark:bg-slate-900/70 text-slate-500">
                    <tr>
                      <th className="py-2 px-3 font-medium">Dimension</th>
                      <th className="py-2 px-3 font-medium">Incoming Signal</th>
                      <th className="py-2 px-3 font-medium">Proposed Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/50 dark:divide-slate-800/50">
                    <tr>
                      <td className="py-2.5 px-3 font-medium">Platform Mode</td>
                      <td className="py-2.5 px-3 text-slate-500 dark:text-slate-400">
                        <span className="inline-flex items-center gap-2">
                          <BrandLogo brand={activeItem.platform} size={18} />
                          <span>{activeItem.platform}</span>
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-semibold text-indigo-700 dark:text-indigo-300">
                        {isCopyOnly ? "Safe Copy-Post (Human Publish)" : "OAuth Auto-Post or Copy"}
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2.5 px-3 font-medium">Proof / Link Policy</td>
                      <td className="py-2.5 px-3 text-slate-500">Unverified thread</td>
                      <td className="py-2.5 px-3 font-semibold text-emerald-700 dark:text-emerald-300">
                        {activeItem.matched_case_study_id || "Pure diagnostic value"} ·{" "}
                        {activeItem.safety_flags_json.join(", ") || "Clean"}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className="rounded-2xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200/60 dark:border-slate-800 p-3.5 text-xs whitespace-pre-wrap leading-relaxed">
                <p className="font-semibold mb-1.5 text-slate-500 uppercase tracking-wider text-[10px]">
                  Original Thread Context
                </p>
                {activeItem.context_preview}
              </div>
            </div>
          ) : (
            /* Image 1: Agent Confidence Ring + Tone + Strategy + Amber Safety + Editable Draft */
            <div className="space-y-4">
              <div className="rounded-2xl bg-slate-50/90 dark:bg-slate-900/70 border border-slate-200/70 dark:border-slate-800 p-4 space-y-3">
                <div className="flex flex-wrap items-center gap-5">
                  {/* Confidence / Intent Ring */}
                  <div className="flex items-center gap-3">
                    <div className="relative h-12 w-12 flex items-center justify-center">
                      <svg width="48" height="48" viewBox="0 0 48 48" className="-rotate-90">
                        <circle
                          cx="24"
                          cy="24"
                          r={ringR}
                          fill="none"
                          stroke="rgba(148,163,184,0.2)"
                          strokeWidth="4.5"
                        />
                        <circle
                          cx="24"
                          cy="24"
                          r={ringR}
                          fill="none"
                          stroke="#10b981"
                          strokeWidth="4.5"
                          strokeLinecap="round"
                          strokeDasharray={`${ringDash} ${ringCirc}`}
                        />
                      </svg>
                      <span className="absolute text-xs font-bold">{activeItem.intent_score}/10</span>
                    </div>
                    <div>
                      <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Buyer Intent
                      </p>
                      <p className="text-xs font-semibold inline-flex items-center gap-1.5">
                        <BrandLogo brand="gemini" size={14} bare />
                        Gemini Triage Pass
                      </p>
                    </div>
                  </div>

                  <div>
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Tone</p>
                    <p className="text-xs font-semibold">Peer-to-peer · 90/10 Help</p>
                  </div>

                  <div className="flex-1 min-w-[160px]">
                    <p className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Strategy</p>
                    <p className="text-xs font-semibold truncate">
                      {activeItem.matched_case_study_id
                        ? `Diagnostic → ${activeItem.matched_case_study_id} → Soft CTA`
                        : "Direct diagnostic checklist → Soft question"}
                    </p>
                  </div>
                </div>

                {/* Soft Amber Safety Notice Strip */}
                <div className="rounded-xl bg-amber-100/80 dark:bg-amber-500/15 border border-amber-300/60 dark:border-amber-500/30 px-3.5 py-2 text-xs text-amber-900 dark:text-amber-200 flex items-center gap-2">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                  <span>
                    {isCopyOnly
                      ? `${activeItem.platform.toUpperCase()} is protected: 1-Click Approve & Copy copies the draft safely without risking account suspension.`
                      : `${activeItem.platform.toUpperCase()} supports OAuth auto-post (capped at 5/day, 30m cooldown) or 1-Click Copy.`}
                  </span>
                </div>

                {/* Draft confidence, automation level and quality checks (only when present) */}
                {(typeof activeItem.confidence === "number" || activeItem.automation_level) && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
                    {typeof activeItem.confidence === "number" && (
                      <span className="px-2.5 py-0.5 rounded-full bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-200">
                        Confidence: {Math.round(activeItem.confidence * 100)}%
                      </span>
                    )}
                    {activeItem.automation_level && (
                      <span
                        className="px-2.5 py-0.5 rounded-full bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200"
                        title={
                          activeItem.automation_level === "L1"
                            ? "Tool prepares, a person acts on the platform"
                            : activeItem.automation_level === "L2"
                              ? "One tap approve"
                              : "Tool acts alone, weekly spot-check"
                        }
                      >
                        Level {activeItem.automation_level}
                      </span>
                    )}
                  </div>
                )}

                {activeItem.violations && activeItem.violations.length > 0 && (
                  <div className="rounded-xl bg-rose-500/10 border border-rose-300/60 dark:border-rose-500/30 px-3.5 py-2 text-xs text-rose-800 dark:text-rose-200 space-y-1">
                    <p className="font-semibold">Checks failed</p>
                    <ul className="list-disc pl-4 space-y-0.5">
                      {activeItem.violations.map((v, i) => (
                        <li key={`${v.code}-${i}`}>{v.message || v.code}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {activeItem.second_opinion && activeItem.second_opinion.agree === false && (
                  <div className="rounded-xl bg-amber-100/80 dark:bg-amber-500/15 border border-amber-300/60 dark:border-amber-500/30 px-3.5 py-2 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600 mt-0.5" />
                    <span>
                      Second check disagrees: {(activeItem.second_opinion.reasons ?? []).join("; ") || "no reason given"}
                    </span>
                  </div>
                )}
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span className="inline-flex items-center gap-1 font-medium">
                    <Edit3 className="h-3.5 w-3.5" /> Claude Prepared Reply (Editable)
                  </span>
                  <span className="inline-flex items-center gap-1 text-emerald-600 font-medium">
                    <ShieldCheck className="h-3.5 w-3.5" /> {activeItem.safety_flags_json.join(" · ") || "Safety OK"}
                  </span>
                </div>
                <textarea
                  ref={draftTextareaRef}
                  rows={7}
                  value={draftEdits[activeItem.id] ?? (activeItem.edited_text || activeItem.draft_text)}
                  onChange={(e) => onDraftChange(activeItem.id, e.target.value)}
                  className="w-full rounded-2xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 p-3.5 text-sm leading-relaxed focus:outline-none focus:ring-2 focus:ring-[#8ea9f8]"
                />
              </div>

              {secondCheckBlock && secondCheckBlock.id === activeItem.id && (
                <div className="rounded-xl bg-amber-100/80 dark:bg-amber-500/15 border border-amber-300/60 dark:border-amber-500/30 px-3.5 py-2.5 text-xs text-amber-900 dark:text-amber-200 flex flex-wrap items-center justify-between gap-2">
                  <span className="flex items-start gap-2 min-w-0">
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600 mt-0.5" />
                    <span>{secondCheckBlock.message}</span>
                  </span>
                  <button
                    disabled={busy}
                    onClick={() =>
                      onApprove(activeItem, {
                        publishNow: secondCheckBlock.publishNow,
                        markPosted: secondCheckBlock.markPosted,
                        confirmOverride: true,
                      })
                    }
                    className="h-8 inline-flex items-center justify-center gap-1.5 rounded-full bg-amber-500 text-white px-4 text-[11px] font-semibold hover:bg-amber-600 whitespace-nowrap"
                  >
                    <Send className="h-3.5 w-3.5" /> Send anyway
                  </button>
                </div>
              )}

              {/* Action Footer */}
              <div className="flex flex-wrap items-center justify-between gap-2.5 pt-1">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    disabled={busy}
                    onClick={() => onApprove(activeItem, { publishNow: false })}
                    className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold hover:opacity-90 whitespace-nowrap"
                  >
                    <ClipboardCopy className="h-3.5 w-3.5" />
                    Approve & Copy
                  </button>

                  {!isCopyOnly && (
                    <button
                      disabled={busy}
                      onClick={() => onApprove(activeItem, { publishNow: true })}
                      className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full bg-[#8ea9f8]/30 text-indigo-900 dark:text-indigo-200 px-4 text-xs font-semibold whitespace-nowrap"
                    >
                      <Send className="h-3.5 w-3.5" />
                      Approve & Auto-Post
                    </button>
                  )}

                  {draftEdits[activeItem.id] !== undefined && (
                    <button
                      disabled={busy}
                      onClick={() => onSaveDraft(activeItem.id, draftEdits[activeItem.id])}
                      className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full glass-card px-4 text-xs font-semibold whitespace-nowrap"
                    >
                      <Save className="h-3.5 w-3.5" /> Save Edit
                    </button>
                  )}

                  {activeItem.opportunity_id && (
                    <button
                      disabled={busy}
                      onClick={() => onConvertToCrm(activeItem.opportunity_id!)}
                      className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full glass-card px-4 text-xs font-semibold whitespace-nowrap"
                    >
                      <Briefcase className="h-3.5 w-3.5" /> + CRM
                    </button>
                  )}

                  {activeItem.status === "copy_ready" && (
                    <button
                      disabled={busy}
                      onClick={() => onApprove(activeItem, { markPosted: true })}
                      className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full bg-emerald-500/20 text-emerald-800 dark:text-emerald-200 px-4 text-xs font-semibold whitespace-nowrap"
                    >
                      <Check className="h-3.5 w-3.5" /> Mark Posted
                    </button>
                  )}
                </div>

                {activeItem.status !== "rejected" && (
                  <button
                    disabled={busy}
                    onClick={() => onReject(activeItem.id)}
                    className="h-10 inline-flex items-center justify-center gap-1.5 rounded-full px-4 text-xs font-semibold text-rose-600 dark:text-rose-400 hover:bg-rose-500/10 whitespace-nowrap"
                  >
                    <X className="h-3.5 w-3.5" /> Discard
                  </button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
