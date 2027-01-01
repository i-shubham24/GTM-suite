"use client";

import { useCallback, useEffect, useState } from "react";
import { CalendarDays, Check, Copy, Image as ImageIcon, Send, Sparkles, Video } from "lucide-react";
import { Button, EmptyState, Panel, StatusPill, TextField } from "@/components/ui";
import contentApi, { type WeeklyPlanItem, type WeeklyPlanResponse } from "./contentApi";
import { errorText, Notice, PlatformAvatar, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onSendToComposer: (item: WeeklyPlanItem) => void;
}

const ALL_PLATFORMS = [
  { id: "x", label: "X" },
  { id: "linkedin", label: "LinkedIn" },
  { id: "instagram", label: "Instagram" },
  { id: "facebook", label: "Facebook" },
  { id: "youtube", label: "YouTube" },
];

export default function WeeklyPlanTab({ clientId, toast, refreshKey, onChanged, onSendToComposer }: Props) {
  const [plan, setPlan] = useState<WeeklyPlanResponse | null>(null);
  const [focus, setFocus] = useState("");
  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>(ALL_PLATFORMS.map((p) => p.id));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copiedKey, setCopiedKey] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const res = await contentApi.weeklyPlan(clientId);
      setPlan(res);
      // Prefill only an empty box; typing (or clearing) the focus never triggers a reload.
      if (res.focus) setFocus((prev) => prev || res.focus || "");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  // A new client starts with its own focus, not the previous client's.
  useEffect(() => {
    setFocus("");
    setPlan(null);
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const togglePlatform = (id: string) => {
    setSelectedPlatforms((prev) =>
      prev.includes(id) ? (prev.length > 1 ? prev.filter((p) => p !== id) : prev) : [...prev, id],
    );
  };

  const handleGenerate = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await contentApi.generateWeeklyPlan(clientId, {
        focus: focus.trim(),
        platforms: selectedPlatforms,
      });
      setPlan(res);
      toast({
        title: "7-day plan ready",
        message: `${res.items.length} days planned (${res.ai_mode === "real" ? "Claude AI" : "Template"}).`,
        tone: "done",
      });
      if (res.warnings?.length) {
        toast({ title: res.ai_mode === "real" ? "Note" : "Template used, not AI", message: res.warnings[0], tone: "waiting" });
      }
      onChanged();
    } catch (e) {
      const msg = errorText(e);
      setError(msg);
      toast({ title: "Could not build weekly plan", message: msg, tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const copyText = async (key: string, label: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      toast({ title: `${label} copied`, tone: "done" });
      setTimeout(() => setCopiedKey((cur) => (cur === key ? "" : cur)), 1800);
    } catch {
      toast({ title: "Clipboard blocked", message: "Select and copy the text manually.", tone: "waiting" });
    }
  };

  return (
    <div className="space-y-6">
      <Panel
        title="Weekly Uploading Plan & Prompts"
        subtitle="Generate a 7-day (Mon-Sun) content calendar with hooks, copyable captions, and image/video prompts for X, LinkedIn, Instagram, Facebook & YouTube."
        actions={
          <Button size="sm" icon={Sparkles} disabled={busy} onClick={() => void handleGenerate()}>
            {busy ? "Planning 7 days..." : plan?.items?.length ? "Regenerate 7-day plan" : "Generate 7-day plan"}
          </Button>
        }
      >
        <div className="space-y-4">
          <div className="grid gap-3 md:grid-cols-[1fr_auto] md:items-end">
            <TextField
              label="This week's focus or campaign angle (optional)"
              value={focus}
              onChange={(e) => setFocus(e.target.value)}
              placeholder="e.g. Why agencies switch to supervisor-managed freelance execution (AssignX & DoLancer)"
            />
            <div className="flex flex-wrap items-center gap-1.5">
              {ALL_PLATFORMS.map((p) => {
                const active = selectedPlatforms.includes(p.id);
                return (
                  <button
                    key={p.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => togglePlatform(p.id)}
                    className={`rounded-full px-3 py-1.5 text-xs font-medium transition ${
                      active
                        ? "bg-[var(--gtm-obsidian)] text-white"
                        : "border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] text-[var(--gtm-muted)] hover:text-[var(--gtm-ink)]"
                    }`}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
          </div>

          {error && <Notice tone="warning">{error}</Notice>}
          {plan?.warnings?.length ? (
            <Notice tone="warning">
              {plan.warnings.map((w) => (
                <span key={w} className="block">
                  {w}
                </span>
              ))}
            </Notice>
          ) : null}

          {plan?.items?.length ? (
            <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--gtm-muted)]">
              <StatusPill tone="done" size="sm">
                {plan.week}
              </StatusPill>
              <TruthChips aiMode={plan.ai_mode} />
              {plan.theme && <span className="font-medium text-[var(--gtm-ink)]">{plan.theme}</span>}
            </div>
          ) : null}
        </div>
      </Panel>

      {!plan || plan.items.length === 0 ? (
        <Panel>
          <EmptyState
            icon={CalendarDays}
            title="No weekly uploading plan yet"
            description="Click Generate 7-day plan above to get Monday-Sunday topics, hooks, ready captions, and image/video prompts across your selected platforms."
            action={{ label: busy ? "Planning..." : "Generate 7-day plan", onClick: () => void handleGenerate() }}
          />
        </Panel>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {plan.items.map((item, idx) => {
            const capKey = `cap-${idx}`;
            const imgKey = `img-${idx}`;
            const vidKey = `vid-${idx}`;
            return (
              <div key={`${item.day}-${idx}`} className="glass-card flex flex-col justify-between rounded-[24px] p-5">
                <div className="space-y-3.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <PlatformAvatar platform={item.platform} label={item.platform_label} />
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-[var(--gtm-ink)]">{item.day}</span>
                          <StatusPill tone="neutral" size="sm">
                            {item.platform_label} · {item.format}
                          </StatusPill>
                          {item.source === "template" && plan.ai_mode === "real" && (
                            <StatusPill tone="waiting" size="sm">
                              Template
                            </StatusPill>
                          )}
                        </div>
                        <p className="mt-0.5 text-sm font-medium text-[var(--gtm-ink)]">{item.topic}</p>
                      </div>
                    </div>
                  </div>

                  <div className="rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-3.5 py-2.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Hook</p>
                    <p className="mt-0.5 text-sm font-medium text-[var(--gtm-ink)]">{item.hook}</p>
                  </div>

                  <div className="rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
                        Ready Caption
                      </p>
                      <button
                        type="button"
                        onClick={() => void copyText(capKey, "Caption", item.caption)}
                        className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium text-[var(--gtm-muted)] transition hover:bg-[var(--gtm-glass)] hover:text-[var(--gtm-ink)]"
                      >
                        {copiedKey === capKey ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                        {copiedKey === capKey ? "Copied" : "Copy"}
                      </button>
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap text-xs leading-relaxed text-[var(--gtm-ink)]">
                      {item.caption}
                    </p>
                  </div>

                  <div className="grid gap-2.5 sm:grid-cols-2">
                    <div className="rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3">
                      <div className="flex items-center justify-between gap-1">
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
                          <ImageIcon className="h-3 w-3" /> Image Prompt
                        </span>
                        <button
                          type="button"
                          onClick={() => void copyText(imgKey, "Image prompt", item.image_prompt)}
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium text-[var(--gtm-muted)] hover:text-[var(--gtm-ink)]"
                        >
                          {copiedKey === imgKey ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                          {copiedKey === imgKey ? "Copied" : "Copy"}
                        </button>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-[var(--gtm-ink)]">{item.image_prompt}</p>
                    </div>

                    <div className="rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3">
                      <div className="flex items-center justify-between gap-1">
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
                          <Video className="h-3 w-3" /> Video Prompt
                        </span>
                        <button
                          type="button"
                          onClick={() => void copyText(vidKey, "Video prompt", item.video_prompt)}
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium text-[var(--gtm-muted)] hover:text-[var(--gtm-ink)]"
                        >
                          {copiedKey === vidKey ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                          {copiedKey === vidKey ? "Copied" : "Copy"}
                        </button>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-[var(--gtm-ink)]">{item.video_prompt}</p>
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex justify-end border-t border-[var(--gtm-hairline)] pt-3">
                  <Button size="sm" variant="secondary" icon={Send} onClick={() => onSendToComposer(item)}>
                    Send caption to Composer
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
