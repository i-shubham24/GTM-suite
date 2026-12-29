"use client";

import { useEffect, useState } from "react";
import {
  Calendar,
  CheckCircle2,
  ClipboardCopy,
  Download,
  Film,
  Plus,
  Send,
  Sparkles,
  Trash2,
  Video,
} from "lucide-react";
import type {
  ContentDraftSpec,
  ContentRenderJobItem,
  ContentScheduleItem,
  ContentStyleSampleItem,
  TrendTopicPayload,
} from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

type ChannelChoice = "youtube" | "tiktok" | "instagram" | "linkedin" | "x";

export interface Pillar2HandoffSeed {
  channel: ChannelChoice;
  topic: string;
  keywordCluster: string[];
  demandScore: number;
  styleHint?: string;
}

interface Pillar2StudiosAndCalendarProps {
  mode: "camera" | "non_camera" | "calendar";
  styleSamples: ContentStyleSampleItem[];
  renderJobs: ContentRenderJobItem[];
  scheduleItems: ContentScheduleItem[];
  handoffSeed: Pillar2HandoffSeed | null;
  busy: boolean;
  onNotify: (kind: "ok" | "err", text: string) => void;
  onCreateStyleSample: (payload: { channel: string; title: string; sample_text: string }) => Promise<void>;
  onDeleteStyleSample: (id: number) => Promise<void>;
  onGenerateScript: (
    topic: TrendTopicPayload,
    options: { format_override?: string; style_notes?: string; queue_for_approval?: boolean }
  ) => Promise<ContentDraftSpec>;
  onBuildVideoPlan: (payload: {
    draft: ContentDraftSpec;
    config: { mode: "local_ffmpeg" | "api_avatar"; tts_provider: string; captions_enabled: boolean; avatar_provider?: string };
    title: string;
  }) => Promise<{
    job_id: number;
    manifest_path: string;
    plan: { mode: string; steps: Array<{ step: string; detail: string; status: string }> };
    postiz_payload: Record<string, unknown>;
  }>;
  onRenderRealAssets?: (payload: {
    draft: ContentDraftSpec;
    config: { mode: "local_ffmpeg" | "api_avatar"; tts_provider: string; captions_enabled: boolean; avatar_provider?: string };
    title: string;
  }) => Promise<{
    job_id: number;
    status: string;
    srt_download_url: string;
    voiceover_download_url: string;
    mp4_download_url: string | null;
    executed_local_media: boolean;
    note: string;
  }>;
  onCreateScheduleItem: (payload: {
    channel: string;
    format_type: string;
    title: string;
    scheduled_for: string;
    script_body: string;
    hook: string;
  }) => Promise<void>;
  onUpdateScheduleMetrics: (
    id: number,
    payload: { status?: string; views_48h?: number; clicks_48h?: number; leads_7d?: number }
  ) => Promise<void>;
  onDispatchScheduleItem?: (id: number) => Promise<void>;
  onDeleteScheduleItem: (id: number) => Promise<void>;
  onNavigateSub: (sub: string) => void;
}

export default function Pillar2StudiosAndCalendar({
  mode,
  styleSamples,
  renderJobs,
  scheduleItems,
  handoffSeed,
  busy,
  onNotify,
  onCreateStyleSample,
  onDeleteStyleSample,
  onGenerateScript,
  onBuildVideoPlan,
  onRenderRealAssets,
  onCreateScheduleItem,
  onUpdateScheduleMetrics,
  onDispatchScheduleItem,
  onDeleteScheduleItem,
  onNavigateSub,
}: Pillar2StudiosAndCalendarProps) {
  // Shared Studio state
  const [cameraSub, setCameraSub] = useState<"youtube" | "tiktok" | "instagram" | "others">("youtube");
  const [nonCameraSub, setNonCameraSub] = useState<"linkedin" | "x">("linkedin");
  const [formatType, setFormatType] = useState<string>(mode === "non_camera" ? "text_post" : "short_video");
  const [topicText, setTopicText] = useState(
    "Why Shopify & SaaS agencies lose 30% margin on unmaintained client builds"
  );
  const [demandScore, setDemandScore] = useState<number>(8);
  const [styleNotes, setStyleNotes] = useState("");

  // Active draft
  const [draft, setDraft] = useState<ContentDraftSpec | null>(null);
  const [selectedHookIdx, setSelectedHookIdx] = useState(0);
  const [editedBody, setEditedBody] = useState("");

  // Camera render config
  const [renderMode, setRenderMode] = useState<"local_ffmpeg" | "api_avatar">("local_ffmpeg");
  const [ttsProvider, setTtsProvider] = useState("edge_tts");
  const [captionsEnabled, setCaptionsEnabled] = useState(true);
  const [avatarProvider, setAvatarProvider] = useState("none");
  const [renderedAssetLinks, setRenderedAssetLinks] = useState<{
    srt_download_url: string;
    voiceover_download_url: string;
    mp4_download_url: string | null;
    note: string;
  } | null>(null);

  // Non-Camera style learner inputs
  const [sampleTitle, setSampleTitle] = useState("");
  const [sampleChannel, setSampleChannel] = useState<"linkedin" | "x">("linkedin");
  const [sampleBody, setSampleBody] = useState("");

  // Calendar composer & metric edits
  const [schedChannel, setSchedChannel] = useState<ChannelChoice>("youtube");
  const [schedFormat, setSchedFormat] = useState("short_video");
  const [schedTitle, setSchedTitle] = useState("");
  const [schedTime, setSchedTime] = useState("2027-01-05 18:00 UTC");
  const [schedHook, setSchedHook] = useState("");
  const [schedBody, setSchedBody] = useState("");
  const [metricEdits, setMetricEdits] = useState<
    Record<number, { views_48h: number; clicks_48h: number; leads_7d: number }>
  >({});

  useEffect(() => {
    if (handoffSeed) {
      setTopicText(handoffSeed.topic);
      setDemandScore(handoffSeed.demandScore);
      setStyleNotes(handoffSeed.styleHint || "");
      if (handoffSeed.channel === "tiktok" || handoffSeed.channel === "instagram" || handoffSeed.channel === "youtube") {
        setCameraSub(handoffSeed.channel);
      } else {
        setNonCameraSub(handoffSeed.channel);
      }
    }
  }, [handoffSeed]);

  useEffect(() => {
    setFormatType(mode === "non_camera" ? "text_post" : "short_video");
  }, [mode]);

  const handleGenerate = async (isCamera: boolean) => {
    const channelApi: ChannelChoice = isCamera
      ? cameraSub === "others"
        ? "youtube"
        : cameraSub
      : nonCameraSub;
    const notesCombined =
      isCamera && cameraSub === "others"
        ? `${styleNotes} (Target channel: Podcast / Vimeo Others video cut)`.trim()
        : styleNotes;
    const res = await onGenerateScript(
      {
        channel: channelApi,
        topic: topicText.trim() || "Technical AMC + Core Web Vitals walkthrough",
        keyword_cluster: handoffSeed?.keywordCluster ?? ["amc", "nextjs", "shopify"],
        demand_score: Math.max(1, Math.min(10, demandScore)),
      },
      {
        format_override: formatType,
        style_notes: notesCombined,
        queue_for_approval: true,
      }
    );
    setDraft(res);
    setSelectedHookIdx(0);
    setEditedBody(res.script_body);
    onNotify("ok", "Claude drafted 3 hooks & script and queued to Approval Desk.");
  };

  if (mode === "camera") {
    const activeHook = draft?.hooks[selectedHookIdx] ?? "";
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left: Channel + Claude Hook & Script Studio */}
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Camera Studio (YouTube, TikTok, Insta, Others)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Claude crafts hooks, teleprompter scripts &amp; B-roll cues, then builds your FFmpeg/API render plan
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold bg-amber-500/15 text-amber-800 dark:text-amber-200">
              <Sparkles className="h-3.5 w-3.5" /> Claude Stage 2
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "youtube", label: "YouTube", brand: "youtube" },
                { id: "tiktok", label: "TikTok", brand: "tiktok" },
                { id: "instagram", label: "Insta", brand: "instagram" },
                { id: "others", label: "Others", brand: "web" },
              ] as const
            ).map((ch) => (
              <button
                key={ch.id}
                type="button"
                onClick={() => setCameraSub(ch.id)}
                className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold ${
                  cameraSub === ch.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                    : "glass-card text-slate-700 dark:text-slate-200"
                }`}
              >
                <BrandLogo brand={ch.brand} size={18} />
                <span>{ch.label}</span>
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="space-y-1">
              <label className="font-semibold text-slate-600 dark:text-slate-300">Video Format</label>
              <GlassSelect
                value={formatType}
                onChange={setFormatType}
                options={[
                  { value: "short_video", label: "Short Video (Shorts / Reels 45s)" },
                  { value: "long_video", label: "Long Form (YouTube Deep Dive)" },
                ]}
              />
            </div>
            <div className="space-y-1">
              <label className="font-semibold text-slate-600 dark:text-slate-300">Demand Priority (1-10)</label>
              <input
                type="number"
                min={1}
                max={10}
                value={demandScore}
                onChange={(e) => setDemandScore(Number(e.target.value) || 8)}
                className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
              />
            </div>
          </div>

          <div className="space-y-1.5 text-xs">
            <label className="font-semibold text-slate-600 dark:text-slate-300">Video Topic / Angle</label>
            <input
              type="text"
              value={topicText}
              onChange={(e) => setTopicText(e.target.value)}
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
            />
          </div>

          <div className="space-y-1.5 text-xs">
            <label className="font-semibold text-slate-600 dark:text-slate-300">
              Hook Adaptation / Visual B-Roll Notes
            </label>
            <input
              type="text"
              value={styleNotes}
              onChange={(e) => setStyleNotes(e.target.value)}
              placeholder="Optional outlier hook pattern or screen recording cue"
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
            />
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={() => handleGenerate(true)}
            className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Sparkles className="h-3.5 w-3.5" /> Generate 3 Hooks &amp; Script
          </button>

          {draft && (
            <div className="glass-card rounded-2xl p-4 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  Select Winning Hook (Fact Check: {draft.fact_check_passed ? "Passed" : "Review"})
                </span>
              </div>
              <div className="space-y-1.5">
                {draft.hooks.map((h, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setSelectedHookIdx(i)}
                    className={`w-full text-left rounded-xl px-3 py-2 text-xs transition-all ${
                      selectedHookIdx === i
                        ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 font-semibold"
                        : "glass-card text-slate-700 dark:text-slate-200"
                    }`}
                  >
                    Hook #{i + 1}: {h}
                  </button>
                ))}
              </div>
              <div className="space-y-1">
                <label className="font-semibold text-slate-600 dark:text-slate-300">
                  Teleprompter &amp; B-Roll Script
                </label>
                <textarea
                  rows={7}
                  value={editedBody}
                  onChange={(e) => setEditedBody(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-3 text-xs text-slate-800 dark:text-slate-100 font-mono leading-relaxed"
                />
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  await onCreateScheduleItem({
                    channel: draft.channel,
                    format_type: draft.format_type,
                    title: topicText,
                    scheduled_for: schedTime,
                    hook: activeHook,
                    script_body: editedBody,
                  });
                  onNavigateSub("calendar");
                }}
                className="h-9 rounded-full glass-card px-4 text-xs font-semibold text-slate-800 dark:text-slate-100 inline-flex items-center gap-1.5"
              >
                <Calendar className="h-3.5 w-3.5" /> Queue -&gt; Calendar
              </button>
            </div>
          )}
        </div>

        {/* Right: Dual-Mode Video Producer + Saved Render Jobs */}
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Modular Video Production Engine
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Toggle between low-cost local FFmpeg + Whisper captions or optional API Avatar mode
              </p>
            </div>
            <Film className="h-5 w-5 text-slate-500 dark:text-slate-400" />
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                setRenderMode("local_ffmpeg");
                setTtsProvider("edge_tts");
                setAvatarProvider("none");
              }}
              className={`h-9 rounded-full px-4 text-xs font-semibold ${
                renderMode === "local_ffmpeg"
                  ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                  : "glass-card text-slate-700 dark:text-slate-200"
              }`}
            >
              Local Mode (FFmpeg + Whisper)
            </button>
            <button
              type="button"
              onClick={() => {
                setRenderMode("api_avatar");
                setTtsProvider("elevenlabs");
                setAvatarProvider("heygen_v2");
              }}
              className={`h-9 rounded-full px-4 text-xs font-semibold ${
                renderMode === "api_avatar"
                  ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                  : "glass-card text-slate-700 dark:text-slate-200"
              }`}
            >
              API Avatar Mode (ElevenLabs + HeyGen)
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="space-y-1">
              <label className="font-semibold text-slate-600 dark:text-slate-300">TTS Voice Engine</label>
              <GlassSelect
                value={ttsProvider}
                onChange={setTtsProvider}
                options={[
                  { value: "edge_tts", label: "edge-tts (Free Local)" },
                  { value: "elevenlabs", label: "ElevenLabs API" },
                  { value: "openai_tts", label: "OpenAI TTS" },
                ]}
              />
            </div>
            <div className="space-y-1">
              <label className="font-semibold text-slate-600 dark:text-slate-300">Whisper Captions</label>
              <button
                type="button"
                onClick={() => setCaptionsEnabled((v) => !v)}
                className="w-full h-9 rounded-xl glass-card px-3 text-xs font-semibold text-left flex items-center justify-between text-slate-800 dark:text-slate-100"
              >
                <span>faster-whisper Burn-in</span>
                <span className={captionsEnabled ? "text-emerald-600 dark:text-emerald-400" : "text-slate-400"}>
                  {captionsEnabled ? "Enabled" : "Off"}
                </span>
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                const activeDraft: ContentDraftSpec = draft ?? {
                  entity_id: "humble_solutions",
                  channel: cameraSub === "others" ? "youtube" : cameraSub,
                  format_type: formatType,
                  hooks: [topicText],
                  script_body: editedBody || topicText,
                  fact_check_passed: true,
                };
                const res = await onBuildVideoPlan({
                  draft: { ...activeDraft, script_body: editedBody || activeDraft.script_body },
                  config: {
                    mode: renderMode,
                    tts_provider: ttsProvider,
                    captions_enabled: captionsEnabled,
                    avatar_provider: avatarProvider,
                  },
                  title: topicText,
                });
                onNotify("ok", `Saved Video Render Job #${res.job_id} (${res.plan.mode}).`);
              }}
              className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Video className="h-3.5 w-3.5" /> Build Render Plan
            </button>
            {onRenderRealAssets && (
              <button
                type="button"
                disabled={busy}
                onClick={async () => {
                  const activeDraft: ContentDraftSpec = draft ?? {
                    entity_id: "humble_solutions",
                    channel: cameraSub === "others" ? "youtube" : cameraSub,
                    format_type: formatType,
                    hooks: [topicText],
                    script_body: editedBody || topicText,
                    fact_check_passed: true,
                  };
                  const res = await onRenderRealAssets({
                    draft: { ...activeDraft, script_body: editedBody || activeDraft.script_body },
                    config: {
                      mode: renderMode,
                      tts_provider: ttsProvider,
                      captions_enabled: captionsEnabled,
                      avatar_provider: avatarProvider,
                    },
                    title: topicText,
                  });
                  setRenderedAssetLinks(res);
                  onNotify("ok", res.note);
                }}
                className="h-10 rounded-full bg-indigo-600 hover:bg-indigo-500 text-white px-5 text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <Download className="h-3.5 w-3.5" /> Generate SRT &amp; Render Media
              </button>
            )}
          </div>

          {renderedAssetLinks && (
            <div className="glass-card rounded-2xl p-3.5 text-xs space-y-2 border border-emerald-500/30">
              <p className="font-semibold text-emerald-700 dark:text-emerald-300">{renderedAssetLinks.note}</p>
              <div className="flex flex-wrap gap-2">
                <a
                  href={renderedAssetLinks.srt_download_url}
                  target="_blank"
                  rel="noreferrer"
                  className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                >
                  <Download className="h-3 w-3" /> Download Captions (.srt)
                </a>
                <a
                  href={renderedAssetLinks.voiceover_download_url}
                  target="_blank"
                  rel="noreferrer"
                  className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                >
                  <Download className="h-3 w-3" /> Voiceover Script (.txt)
                </a>
                {renderedAssetLinks.mp4_download_url && (
                  <a
                    href={renderedAssetLinks.mp4_download_url}
                    target="_blank"
                    rel="noreferrer"
                    className="h-8 rounded-full bg-emerald-600 text-white px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                  >
                    <Download className="h-3 w-3" /> Download Rendered MP4
                  </a>
                )}
              </div>
            </div>
          )}

          <div className="space-y-2.5 pt-2 border-t border-slate-200/70 dark:border-slate-700/70">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Saved Render Manifests ({renderJobs.length})
            </h3>
            <div className="space-y-2.5 max-h-[340px] overflow-y-auto pr-1">
              {renderJobs.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  No render jobs yet. Generate a script and click &quot;Build Render Plan &amp; Save Job&quot;.
                </p>
              ) : (
                renderJobs.map((job) => (
                  <div key={job.id} className="glass-card rounded-2xl p-3.5 text-xs space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-2 font-semibold text-slate-900 dark:text-slate-100">
                        <BrandLogo brand={job.channel} size={18} />
                        #{job.id} · {job.title}
                      </span>
                      <span className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-indigo-500/15 text-indigo-700 dark:text-indigo-300">
                        {job.render_mode} · {job.status}
                      </span>
                    </div>
                    <p className="text-[11px] font-mono text-slate-500 dark:text-slate-400 truncate">
                      {job.manifest_path}
                    </p>
                    <div className="space-y-1">
                      {(job.plan?.steps ?? []).map((st, idx) => (
                        <div
                          key={idx}
                          className="flex items-center justify-between gap-2 rounded-lg bg-white/60 dark:bg-slate-900/70 px-2.5 py-1 text-[11px]"
                        >
                          <span className="font-semibold uppercase text-slate-700 dark:text-slate-200">{st.step}</span>
                          <span className="truncate text-slate-600 dark:text-slate-300 flex-1">{st.detail}</span>
                          <span className="text-emerald-600 dark:text-emerald-400 font-semibold">{st.status}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (mode === "non_camera") {
    const activeHook = draft?.hooks[selectedHookIdx] ?? "";
    const composedPost = activeHook ? `${activeHook}\n\n${editedBody}` : editedBody;
    const xLength = composedPost.length;

    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left: Style Learner + LinkedIn / Twitter Generator */}
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Non Camera Studio (LinkedIn, Twitter)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Brand Style Learner + Claude writer for founder posts, carousels, and X threads
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold bg-amber-500/15 text-amber-800 dark:text-amber-200">
              <Sparkles className="h-3.5 w-3.5" /> Style Memory ({styleSamples.length})
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "linkedin", label: "LinkedIn" },
                { id: "x", label: "Twitter" },
              ] as const
            ).map((ch) => (
              <button
                key={ch.id}
                type="button"
                onClick={() => setNonCameraSub(ch.id)}
                className={`inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-semibold ${
                  nonCameraSub === ch.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                    : "glass-card text-slate-700 dark:text-slate-200"
                }`}
              >
                <BrandLogo brand={ch.id} size={18} />
                <span>{ch.label}</span>
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="space-y-1">
              <label className="font-semibold text-slate-600 dark:text-slate-300">Post Format</label>
              <GlassSelect
                value={formatType}
                onChange={setFormatType}
                options={[
                  { value: "text_post", label: "Authority Text Post" },
                  { value: "carousel", label: "Slide Carousel Outline" },
                  { value: "thread", label: "Multi-Tweet Thread" },
                ]}
              />
            </div>
            <div className="space-y-1">
              <label className="font-semibold text-slate-600 dark:text-slate-300">Style Instructions</label>
              <input
                type="text"
                value={styleNotes}
                onChange={(e) => setStyleNotes(e.target.value)}
                placeholder="e.g. punchy 2-line opener, zero hype"
                className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
              />
            </div>
          </div>

          <div className="space-y-1.5 text-xs">
            <label className="font-semibold text-slate-600 dark:text-slate-300">Topic / Case Study Hook</label>
            <input
              type="text"
              value={topicText}
              onChange={(e) => setTopicText(e.target.value)}
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
            />
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={() => handleGenerate(false)}
            className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Sparkles className="h-3.5 w-3.5" /> Draft in Brand Voice (Claude)
          </button>

          {/* Brand Style Samples Learner */}
          <div className="space-y-2.5 pt-2 border-t border-slate-200/70 dark:border-slate-700/70">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Brand Style Learner Samples
            </h3>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!sampleTitle.trim() || !sampleBody.trim()) return;
                await onCreateStyleSample({
                  channel: sampleChannel,
                  title: sampleTitle.trim(),
                  sample_text: sampleBody.trim(),
                });
                setSampleTitle("");
                setSampleBody("");
              }}
              className="glass-card rounded-2xl p-3 space-y-2 text-xs"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <GlassSelect
                  value={sampleChannel}
                  onChange={(v) => setSampleChannel(v as "linkedin" | "x")}
                  options={[
                    { value: "linkedin", label: "LinkedIn Voice", brand: "linkedin" },
                    { value: "x", label: "Twitter Voice", brand: "x" },
                  ]}
                />
                <input
                  type="text"
                  value={sampleTitle}
                  onChange={(e) => setSampleTitle(e.target.value)}
                  placeholder="Sample post title"
                  className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={sampleBody}
                  onChange={(e) => setSampleBody(e.target.value)}
                  placeholder="Paste winning past post excerpt to teach brand tone"
                  className="flex-1 min-w-[180px] h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="h-9 rounded-full glass-card px-4 text-xs font-semibold text-slate-800 dark:text-slate-100 inline-flex items-center gap-1"
                >
                  <Plus className="h-3.5 w-3.5" /> Save Style
                </button>
              </div>
            </form>
            <div className="space-y-2 max-h-[210px] overflow-y-auto pr-1">
              {styleSamples.map((s) => (
                <div key={s.id} className="glass-card rounded-xl p-3 text-xs flex items-start justify-between gap-2">
                  <div className="space-y-1">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800 dark:text-slate-100">
                      <BrandLogo brand={s.channel} size={16} />
                      {s.title}
                    </span>
                    <p className="text-slate-600 dark:text-slate-300 line-clamp-2">{s.sample_text}</p>
                  </div>
                  <button
                    type="button"
                    aria-label="Delete style sample"
                    onClick={() => onDeleteStyleSample(s.id)}
                    className="h-8 w-8 rounded-full glass-card shrink-0 inline-flex items-center justify-center text-rose-600 dark:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Live LinkedIn / Twitter Preview + Schedule Handoff */}
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100 inline-flex items-center gap-2">
              <BrandLogo brand={nonCameraSub} size={22} />
              {nonCameraSub === "x" ? "Twitter Post & Thread Preview" : "LinkedIn Authority Post Preview"}
            </h2>
            {nonCameraSub === "x" && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  xLength > 280
                    ? "bg-amber-500/20 text-amber-800 dark:text-amber-300"
                    : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                }`}
              >
                {xLength}/280 chars {xLength > 280 ? "(Thread split)" : ""}
              </span>
            )}
          </div>

          {draft ? (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap gap-1.5">
                {draft.hooks.map((h, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => setSelectedHookIdx(idx)}
                    className={`rounded-full px-3 py-1 text-[11px] font-semibold ${
                      selectedHookIdx === idx
                        ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                        : "glass-card text-slate-700 dark:text-slate-200"
                    }`}
                  >
                    Opener #{idx + 1}
                  </button>
                ))}
              </div>
              <textarea
                rows={9}
                value={editedBody}
                onChange={(e) => setEditedBody(e.target.value)}
                className="w-full rounded-2xl border border-slate-200 dark:border-slate-700 bg-white/85 dark:bg-slate-900 p-3.5 text-xs text-slate-800 dark:text-slate-100 leading-relaxed"
              />
              <div className="glass-card rounded-2xl p-4 space-y-2">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Live Feed Card Render
                </p>
                <p className="whitespace-pre-wrap text-slate-800 dark:text-slate-100 leading-relaxed">
                  {composedPost}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={async () => {
                    await navigator.clipboard?.writeText(composedPost).catch(() => undefined);
                    onNotify("ok", "Copied formatted post to clipboard.");
                  }}
                  className="h-9 rounded-full glass-card px-4 text-xs font-semibold text-slate-800 dark:text-slate-100 inline-flex items-center gap-1.5"
                >
                  <ClipboardCopy className="h-3.5 w-3.5" /> Copy Post
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    await onCreateScheduleItem({
                      channel: nonCameraSub,
                      format_type: formatType,
                      title: topicText,
                      scheduled_for: schedTime,
                      hook: activeHook,
                      script_body: editedBody,
                    });
                    onNavigateSub("calendar");
                  }}
                  className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <Calendar className="h-3.5 w-3.5" /> Push -&gt; Calendar
                </button>
              </div>
            </div>
          ) : (
            <div className="glass-card rounded-2xl p-8 text-center text-xs text-slate-500 dark:text-slate-400">
              Pick LinkedIn or Twitter and click &quot;Draft in Brand Voice (Claude)&quot; to preview openers, post formatting, and queue it to the Approval Desk.
            </div>
          )}
        </div>
      </div>
    );
  }

  // mode === "calendar"
  const publishedCount = scheduleItems.filter((i) => i.status === "published").length;
  const totalViews48h = scheduleItems.reduce((sum, i) => sum + (i.views_48h || 0), 0);
  const totalLeads7d = scheduleItems.reduce((sum, i) => sum + (i.leads_7d || 0), 0);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      {/* Left: Create Schedule Slot */}
      <div className="lg:col-span-4 glass-shell rounded-[26px] p-5 space-y-4">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
            Schedule Content Slot
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            1-tap Postiz scheduling &amp; closed-loop 48h/7d attribution tracking
          </p>
        </div>

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!schedTitle.trim()) return;
            await onCreateScheduleItem({
              channel: schedChannel,
              format_type: schedFormat,
              title: schedTitle.trim(),
              scheduled_for: schedTime.trim(),
              hook: schedHook.trim(),
              script_body: schedBody.trim() || schedTitle.trim(),
            });
            setSchedTitle("");
            setSchedHook("");
            setSchedBody("");
          }}
          className="space-y-3 text-xs"
        >
          <div className="grid grid-cols-2 gap-2">
            <GlassSelect
              value={schedChannel}
              onChange={(v) => setSchedChannel(v as ChannelChoice)}
              options={[
                { value: "youtube", label: "YouTube", brand: "youtube" },
                { value: "tiktok", label: "TikTok", brand: "tiktok" },
                { value: "instagram", label: "Insta", brand: "instagram" },
                { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                { value: "x", label: "Twitter", brand: "x" },
              ]}
            />
            <GlassSelect
              value={schedFormat}
              onChange={setSchedFormat}
              options={[
                { value: "short_video", label: "Short Video" },
                { value: "long_video", label: "Long Video" },
                { value: "text_post", label: "Text Post" },
                { value: "carousel", label: "Carousel" },
                { value: "thread", label: "Thread" },
              ]}
            />
          </div>
          <input
            type="text"
            value={schedTitle}
            onChange={(e) => setSchedTitle(e.target.value)}
            placeholder="Content title"
            className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
          />
          <input
            type="text"
            value={schedTime}
            onChange={(e) => setSchedTime(e.target.value)}
            placeholder="Scheduled timestamp (UTC)"
            className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
          />
          <input
            type="text"
            value={schedHook}
            onChange={(e) => setSchedHook(e.target.value)}
            placeholder="Opening hook"
            className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
          />
          <textarea
            rows={4}
            value={schedBody}
            onChange={(e) => setSchedBody(e.target.value)}
            placeholder="Script or caption copy"
            className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-3 text-xs text-slate-800 dark:text-slate-100"
          />
          <button
            type="submit"
            disabled={busy}
            className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Plus className="h-3.5 w-3.5" /> Add to Content Calendar
          </button>
        </form>
      </div>

      {/* Right: Calendar Queue & 48h/7d Analytics Feedback */}
      <div className="lg:col-span-8 glass-shell rounded-[26px] p-5 space-y-4">
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Queued Slots</p>
            <p className="text-lg font-bold text-slate-900 dark:text-slate-100">{scheduleItems.length}</p>
          </div>
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Published</p>
            <p className="text-lg font-bold text-emerald-600 dark:text-emerald-400">{publishedCount}</p>
          </div>
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">48h Views</p>
            <p className="text-lg font-bold text-slate-900 dark:text-slate-100">{totalViews48h.toLocaleString()}</p>
          </div>
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">7d Inbound Leads</p>
            <p className="text-lg font-bold text-indigo-600 dark:text-indigo-400">{totalLeads7d}</p>
          </div>
        </div>

        <div className="space-y-3 max-h-[540px] overflow-y-auto pr-1">
          {scheduleItems.length === 0 ? (
            <div className="glass-card rounded-2xl p-6 text-center text-xs text-slate-500 dark:text-slate-400">
              Your Content Calendar is empty. Queue a draft from Camera / Non Camera studios or create a slot on the left.
            </div>
          ) : (
            scheduleItems.map((item) => {
              const edits = metricEdits[item.id] ?? {
                views_48h: item.views_48h,
                clicks_48h: item.clicks_48h,
                leads_7d: item.leads_7d,
              };
              return (
                <div key={item.id} className="glass-card rounded-2xl p-4 text-xs space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-slate-100">
                      <BrandLogo brand={item.channel} size={20} />
                      {item.title}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                        {item.scheduled_for}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                          item.status === "published"
                            ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                            : "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300"
                        }`}
                      >
                        {item.status}
                      </span>
                    </div>
                  </div>
                  {item.hook && (
                    <p className="font-semibold text-indigo-700 dark:text-indigo-300">Hook: {item.hook}</p>
                  )}
                  <p className="text-slate-600 dark:text-slate-300 line-clamp-2">{item.script_body}</p>

                  {/* 48h / 7d Analytics Feedback Inputs */}
                  <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-200/60 dark:border-slate-700/60">
                    <label className="space-y-1">
                      <span className="block text-[10px] font-semibold text-slate-500 dark:text-slate-400">
                        48h Views
                      </span>
                      <input
                        type="number"
                        min={0}
                        value={edits.views_48h}
                        onChange={(e) =>
                          setMetricEdits((prev) => ({
                            ...prev,
                            [item.id]: { ...edits, views_48h: Number(e.target.value) || 0 },
                          }))
                        }
                        className="w-full h-8 rounded-lg border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5 text-xs"
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="block text-[10px] font-semibold text-slate-500 dark:text-slate-400">
                        48h Clicks
                      </span>
                      <input
                        type="number"
                        min={0}
                        value={edits.clicks_48h}
                        onChange={(e) =>
                          setMetricEdits((prev) => ({
                            ...prev,
                            [item.id]: { ...edits, clicks_48h: Number(e.target.value) || 0 },
                          }))
                        }
                        className="w-full h-8 rounded-lg border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5 text-xs"
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="block text-[10px] font-semibold text-slate-500 dark:text-slate-400">
                        7d Leads
                      </span>
                      <input
                        type="number"
                        min={0}
                        value={edits.leads_7d}
                        onChange={(e) =>
                          setMetricEdits((prev) => ({
                            ...prev,
                            [item.id]: { ...edits, leads_7d: Number(e.target.value) || 0 },
                          }))
                        }
                        className="w-full h-8 rounded-lg border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5 text-xs"
                      />
                    </label>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onUpdateScheduleMetrics(item.id, edits)}
                      className="h-8 rounded-full glass-card px-3.5 text-[11px] font-semibold text-slate-800 dark:text-slate-100"
                    >
                      Save Metrics
                    </button>
                    {item.status !== "published" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          onDispatchScheduleItem
                            ? onDispatchScheduleItem(item.id)
                            : onUpdateScheduleMetrics(item.id, { status: "published", ...edits })
                        }
                        className="h-8 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-3.5 text-[11px] font-semibold inline-flex items-center gap-1"
                      >
                        <Send className="h-3.5 w-3.5" /> Publish / Push Postiz
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busy}
                      aria-label="Delete scheduled slot"
                      onClick={() => onDeleteScheduleItem(item.id)}
                      className="h-8 w-8 rounded-full glass-card inline-flex items-center justify-center text-rose-600 dark:text-rose-400 ml-auto"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
