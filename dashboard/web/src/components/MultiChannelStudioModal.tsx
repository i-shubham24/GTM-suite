"use client";

import { useEffect, useState } from "react";
import { Calendar, Plus, Tag, Trash2, X } from "lucide-react";
import type { ApprovalItem } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface MultiChannelStudioModalProps {
  initialItem?: ApprovalItem | null;
  activeClientId?: string;
  activeClientLabel?: string;
  busy: boolean;
  onClose: () => void;
  onSaveToQueue: (payload: {
    pillar: string;
    entity_id: string;
    platform: string;
    channel_label: string;
    title: string;
    draft_text: string;
    context_preview: string;
    safety_flags: string[];
  }) => Promise<void>;
}

const CHANNELS = [
  { id: "linkedin", group: "Humble Solutions", label: "LinkedIn Founder", maxChars: 3000, pillar: "pillar2_content", entity: "humble_solutions" },
  { id: "reddit", group: "Humble Solutions", label: "Reddit r/SaaS", maxChars: 4000, pillar: "pillar3_qa", entity: "humble_solutions" },
  { id: "x", group: "Humble Solutions", label: "Twitter / X", maxChars: 280, pillar: "pillar2_content", entity: "humble_solutions" },
  { id: "youtube", group: "Humble Solutions", label: "YouTube Shorts", maxChars: 4000, pillar: "pillar2_content", entity: "humble_solutions" },
  { id: "instagram", group: "Humble Solutions", label: "Instagram Reels", maxChars: 2200, pillar: "pillar2_content", entity: "humble_solutions" },
  { id: "discord", group: "Humble Solutions", label: "Discord Community", maxChars: 2000, pillar: "pillar3_qa", entity: "humble_solutions" },
  { id: "email", group: "AssignXperts", label: "AssignX Outbound", maxChars: 1500, pillar: "pillar4_outbound", entity: "assignxperts" },
];

export default function MultiChannelStudioModal({
  initialItem,
  activeClientId,
  activeClientLabel,
  busy,
  onClose,
  onSaveToQueue,
}: MultiChannelStudioModalProps) {
  const [selectedChannels, setSelectedChannels] = useState<string[]>([
    initialItem?.platform && CHANNELS.some((c) => c.id === initialItem.platform)
      ? initialItem.platform
      : "linkedin",
  ]);
  const [title, setTitle] = useState(
    initialItem?.title || "3 Website Speed Bottlenecks Killing Paid Ad ROAS"
  );
  const [mainBody, setMainBody] = useState(
    initialItem
      ? initialItem.edited_text || initialItem.draft_text
      : "Before raising your Meta or Google Ads spend, audit mobile LCP and third-party checkout scripts on staging.\n\nOn a recent DTC storefront rescue, fixing render-blocking scripts brought mobile load times under 1.8s and stopped peak checkout drops."
  );
  const [followups, setFollowups] = useState<string[]>([
    "If you share your current stack (Shopify / Next.js / WordPress), happy to list the exact 3 checks to run first.",
  ]);
  const [tag, setTag] = useState("Tech AMC");
  const [scheduleAt, setScheduleAt] = useState("2026-12-30T10:00");

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const primaryChannel = CHANNELS.find((c) => c.id === selectedChannels[0]) ?? CHANNELS[0];
  const charLimit = Math.min(
    ...selectedChannels.map((id) => CHANNELS.find((c) => c.id === id)?.maxChars ?? 4000)
  );

  const toggleChannel = (id: string) => {
    setSelectedChannels((prev) =>
      prev.includes(id) ? (prev.length > 1 ? prev.filter((x) => x !== id) : prev) : [...prev, id]
    );
  };

  const handleSubmit = async () => {
    const combinedText = [mainBody.trim(), ...followups.filter((f) => f.trim()).map((f, i) => `[Follow-up ${i + 1}] ${f.trim()}`)]
      .filter(Boolean)
      .join("\n\n");

    for (const chId of selectedChannels) {
      const ch = CHANNELS.find((c) => c.id === chId) ?? primaryChannel;
      await onSaveToQueue({
        pillar: ch.pillar,
        entity_id: activeClientId || ch.entity,
        platform: ch.id,
        channel_label: activeClientLabel ? `${activeClientLabel} · ${ch.label}` : ch.label,
        title,
        draft_text: combinedText,
        context_preview: `Tag: ${tag} | Scheduled: ${scheduleAt} | Multi-Channel Studio`,
        safety_flags: ["studio_composed", `tag:${tag.toLowerCase().replace(/\s+/g, "_")}`],
      });
    }
    onClose();
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Multi-Channel Draft Studio & Live Preview"
      className="fixed inset-0 z-50 bg-slate-950/45 backdrop-blur-sm flex items-center justify-center p-3 sm:p-6 ios-backdrop-enter"
    >
      <div className="glass-shell w-full max-w-6xl max-h-[92vh] rounded-[28px] overflow-hidden flex flex-col shadow-2xl ios-sheet-enter">
        {/* Top Modal Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200/70 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 text-slate-900 dark:text-slate-100">
          <div className="flex items-center gap-2.5">
            <BrandLogo brand={primaryChannel.id} size={32} label={primaryChannel.label} />
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">Multi-Channel Draft Studio & Live Preview</h2>
              <p className="text-xs text-slate-600 dark:text-slate-400">
                Compose once, chain follow-ups, preview live per handle, and push straight to Approval Desk
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="h-8 w-8 rounded-full icon-orb flex items-center justify-center hover:scale-105 transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 3-Column Pastis-Inspired Body */}
        <div className="grid grid-cols-1 lg:grid-cols-12 flex-1 overflow-y-auto bg-white/60 dark:bg-slate-950/70">
          {/* Left Channels Sidebar */}
          <div className="lg:col-span-3 border-b lg:border-b-0 lg:border-r border-slate-200/70 dark:border-slate-800 p-4 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Channels</span>
              <span className="text-[11px] font-semibold text-indigo-600">{selectedChannels.length} selected</span>
            </div>

            {["Humble Solutions", "AssignXperts"].map((group) => (
              <div key={group} className="space-y-1.5">
                <p className="text-[11px] font-semibold text-slate-400 px-1">{group}</p>
                {CHANNELS.filter((c) => c.group === group).map((ch) => {
                  const active = selectedChannels.includes(ch.id);
                  return (
                    <button
                      key={ch.id}
                      onClick={() => toggleChannel(ch.id)}
                      className={`w-full flex items-center justify-between rounded-2xl px-3 py-2 text-xs transition ${
                        active
                          ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                          : "glass-card hover:bg-white dark:hover:bg-slate-900"
                      }`}
                    >
                      <div className="flex items-center gap-2.5">
                        <BrandLogo brand={ch.id} size={24} label={ch.label} />
                        <span className="font-medium">{ch.label}</span>
                      </div>
                      <span className="text-[10px] opacity-70">{ch.maxChars}c</span>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>

          {/* Center Multi-Step Composer */}
          <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-slate-200/70 dark:border-slate-800 p-5 space-y-4">
            {/* Avatar Channel Multi-Toggle Strip */}
            <div className="flex flex-wrap items-center gap-2">
              {CHANNELS.map((ch) => {
                const active = selectedChannels.includes(ch.id);
                return (
                  <button
                    key={ch.id}
                    onClick={() => toggleChannel(ch.id)}
                    title={ch.label}
                    className={`rounded-full flex items-center justify-center transition ${
                      active ? "ring-2 ring-offset-2 ring-[#0d0e12] dark:ring-white dark:ring-offset-slate-900 scale-105" : "opacity-45 hover:opacity-90"
                    }`}
                  >
                    <BrandLogo brand={ch.id} size={36} label={ch.label} />
                  </button>
                );
              })}
            </div>

            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Topic / Subject / Thread headline"
              className="w-full rounded-2xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 px-3.5 py-2 text-sm font-semibold focus:outline-none"
            />

            {/* Primary Post Card */}
            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 p-3.5 space-y-2.5 shadow-xs">
              <textarea
                rows={6}
                value={mainBody}
                onChange={(e) => setMainBody(e.target.value)}
                placeholder="Write primary post, community answer, or cold email step 1..."
                className="w-full bg-transparent text-slate-900 dark:text-slate-100 placeholder:text-slate-400 text-sm leading-relaxed focus:outline-none resize-none"
              />
              <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800 text-xs">
                <span className="text-slate-500 dark:text-slate-400">Primary Draft ({primaryChannel.label})</span>
                <span
                  className={`px-2.5 py-0.5 rounded-full font-semibold ${
                    mainBody.length > charLimit
                      ? "bg-[#e17066]/20 text-rose-700 dark:text-rose-200"
                      : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                  }`}
                >
                  {mainBody.length}/{charLimit}
                </span>
              </div>
            </div>

            {/* Chained Follow-Up Cards */}
            {followups.map((stepText, idx) => (
              <div
                key={idx}
                className="ml-4 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 p-3.5 space-y-2 shadow-xs relative"
              >
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>↳ Follow-up / Thread Reply #{idx + 1}</span>
                  <button
                    onClick={() => setFollowups(followups.filter((_, i) => i !== idx))}
                    className="text-rose-600 dark:text-rose-300 hover:underline inline-flex items-center gap-1"
                  >
                    <Trash2 className="h-3 w-3" /> Remove
                  </button>
                </div>
                <textarea
                  rows={2}
                  value={stepText}
                  onChange={(e) => {
                    const copy = [...followups];
                    copy[idx] = e.target.value;
                    setFollowups(copy);
                  }}
                  className="w-full bg-transparent text-slate-900 dark:text-slate-100 text-xs leading-relaxed focus:outline-none resize-none"
                />
              </div>
            ))}

            <button
              onClick={() => setFollowups([...followups, ""])}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600 hover:underline"
            >
              <Plus className="h-3.5 w-3.5" /> Add Follow-up Comment / Step
            </button>
          </div>

          {/* Right Live Post Preview */}
          <div className="lg:col-span-4 p-5 space-y-4 bg-slate-50/70 dark:bg-slate-900/40">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-sm">Post Preview</h3>
              <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-[#8ea9f8]/25 text-indigo-800 font-semibold">
                Live Render
              </span>
            </div>

            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-4 space-y-3 shadow-xs">
              <div className="flex items-center gap-2.5">
                <BrandLogo brand={primaryChannel.id} size={32} label={primaryChannel.label} />
                <div>
                  <p className="text-xs font-bold">{primaryChannel.group}</p>
                  <p className="text-[11px] text-slate-400">{primaryChannel.label} · {tag}</p>
                </div>
              </div>
              <p className="text-xs font-semibold">{title}</p>
              <p className="text-xs text-slate-600 dark:text-slate-300 whitespace-pre-wrap leading-relaxed">
                {mainBody}
              </p>
            </div>

            {followups
              .filter((f) => f.trim())
              .map((f, idx) => (
                <div
                  key={idx}
                  className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-3.5 space-y-1.5 shadow-xs"
                >
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span className="font-semibold text-slate-700 dark:text-slate-200">
                      {primaryChannel.group}
                    </span>
                    <span>Step +{idx + 1}</span>
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-300 whitespace-pre-wrap">{f}</p>
                </div>
              ))}
          </div>
        </div>

        {/* Bottom Studio Action Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-3.5 border-t border-slate-200/70 dark:border-slate-800 bg-white/80 dark:bg-slate-900/90">
          <div className="flex flex-wrap items-center gap-2.5 text-xs">
            <div className="inline-flex items-center gap-1.5">
              <Tag className="h-3.5 w-3.5 text-slate-500 shrink-0" />
              <GlassSelect
                value={tag}
                onChange={setTag}
                rounded="full"
                placement="up"
                className="w-44"
                ariaLabel="Campaign tag"
                options={[
                  { value: "Tech AMC", label: "Tech AMC" },
                  { value: "Agency 20% Partner", label: "Agency 20% Partner" },
                  { value: "AssignX Outbound", label: "AssignX Outbound" },
                  { value: "SEO / CRO", label: "SEO / CRO" },
                ]}
              />
            </div>
            <label className="inline-flex items-center gap-1.5 glass-card rounded-full px-3 py-1.5">
              <Calendar className="h-3.5 w-3.5 text-slate-500" />
              <input
                type="datetime-local"
                value={scheduleAt}
                onChange={(e) => setScheduleAt(e.target.value)}
                className="bg-transparent focus:outline-none text-xs"
              />
            </label>
          </div>

          <div className="flex items-center gap-2">
            <button onClick={onClose} className="h-10 inline-flex items-center justify-center rounded-full glass-card px-5 text-xs font-semibold whitespace-nowrap">
              Cancel
            </button>
            <button
              disabled={busy || !title.trim() || !mainBody.trim()}
              onClick={handleSubmit}
              className="h-10 inline-flex items-center justify-center rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold hover:opacity-90 disabled:opacity-50 whitespace-nowrap"
            >
              Queue {selectedChannels.length} Draft{selectedChannels.length > 1 ? "s" : ""} → Approval Desk
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
