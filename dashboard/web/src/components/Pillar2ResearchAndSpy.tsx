"use client";

import { useState } from "react";
import { ArrowRight, Flame, Globe, Plus, Rss, Search, Sparkles, Trash2 } from "lucide-react";
import type {
  ContentCompetitorItem,
  ContentOutlierItem,
  ContentQuestionItem,
  ContentTrendItem,
} from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

type ChannelChoice = "youtube" | "tiktok" | "instagram" | "linkedin" | "x";

interface CrawlPreviewState {
  id: number;
  profile_handle: string;
  url: string;
  title: string;
  excerpt: string;
  engine: string;
  load_ms: number;
  gated: boolean;
  gate_reason: string;
}

interface Pillar2ResearchAndSpyProps {
  mode: "miner" | "competitors";
  trends: ContentTrendItem[];
  questions: ContentQuestionItem[];
  competitors: ContentCompetitorItem[];
  outliers: ContentOutlierItem[];
  busy: boolean;
  onImportQuestions: () => Promise<void>;
  onRunResearch: (channel: string, seedSignals: string[]) => Promise<void>;
  onDeleteTrend: (id: number) => Promise<void>;
  onCreateCompetitor: (payload: {
    platform: string;
    profile_handle: string;
    profile_url?: string;
    median_views_24h?: number;
    notes?: string;
  }) => Promise<void>;
  onDeleteCompetitor: (id: number) => Promise<void>;
  onCrawlCompetitor: (id: number) => Promise<CrawlPreviewState>;
  onPullCompetitorRss?: (id: number) => Promise<void>;
  onDecodeCompetitors: (handles: string[]) => Promise<void>;
  onHandoffToStudio: (
    targetSub: "camera" | "non_camera",
    payload: {
      channel: ChannelChoice;
      topic: string;
      keywordCluster: string[];
      demandScore: number;
      styleHint?: string;
    }
  ) => void;
}

const CHANNEL_TABS: Array<{ id: ChannelChoice; label: string; group: string }> = [
  { id: "youtube", label: "YouTube", group: "Camera" },
  { id: "tiktok", label: "TikTok", group: "Camera" },
  { id: "instagram", label: "Insta", group: "Camera" },
  { id: "linkedin", label: "LinkedIn", group: "Non Camera" },
  { id: "x", label: "Twitter", group: "Non Camera" },
];

function normalizeChannelChoice(raw: string): ChannelChoice {
  const lower = (raw || "").toLowerCase();
  if (lower.includes("tiktok")) return "tiktok";
  if (lower.includes("insta")) return "instagram";
  if (lower.includes("linkedin")) return "linkedin";
  if (lower === "x" || lower.includes("twitter")) return "x";
  return "youtube";
}

export default function Pillar2ResearchAndSpy({
  mode,
  trends,
  questions,
  competitors,
  outliers,
  busy,
  onImportQuestions,
  onRunResearch,
  onDeleteTrend,
  onCreateCompetitor,
  onDeleteCompetitor,
  onCrawlCompetitor,
  onPullCompetitorRss,
  onDecodeCompetitors,
  onHandoffToStudio,
}: Pillar2ResearchAndSpyProps) {
  // Miner state
  const [targetChannel, setTargetChannel] = useState<ChannelChoice>("youtube");
  const [seedText, setSeedText] = useState(
    "Next.js agency outsourcing, Shopify Core Web Vitals, Technical AMC retainer"
  );
  const [trendFilter, setTrendFilter] = useState<string>("all");

  // Competitor spy state
  const [compPlatform, setCompPlatform] = useState<ChannelChoice>("youtube");
  const [compHandle, setCompHandle] = useState("@");
  const [compUrl, setCompUrl] = useState("");
  const [compMedian, setCompMedian] = useState("1500");
  const [compNotes, setCompNotes] = useState("");
  const [crawlPreview, setCrawlPreview] = useState<CrawlPreviewState | null>(null);

  if (mode === "miner") {
    const visibleTrends =
      trendFilter === "all"
        ? trends
        : trends.filter((t) => normalizeChannelChoice(t.channel) === trendFilter);

    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left: Gemini Researcher + P3 Buyer Questions Bridge */}
        <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Topic &amp; Trend Miner
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Gemini ranks topics across Camera (YouTube, TikTok, Insta) &amp; Non Camera (LinkedIn, Twitter)
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200">
              <Sparkles className="h-3.5 w-3.5" /> Gemini Stage 1
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {CHANNEL_TABS.map((ch) => (
              <button
                key={ch.id}
                type="button"
                onClick={() => setTargetChannel(ch.id)}
                className={`inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold transition-all ${
                  targetChannel === ch.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                    : "glass-card text-slate-700 dark:text-slate-200"
                }`}
              >
                <BrandLogo brand={ch.id} size={18} />
                <span>{ch.label}</span>
              </button>
            ))}
          </div>

          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-600 dark:text-slate-300">
              Seed Signals &amp; Service Keywords
            </label>
            <textarea
              rows={2}
              value={seedText}
              onChange={(e) => setSeedText(e.target.value)}
              placeholder="Comma-separated topics, e.g. Shopify CRO, white-label Next.js builds, technical AMC"
              className="w-full rounded-2xl border border-slate-200/80 dark:border-slate-700 bg-white/80 dark:bg-slate-900/90 px-3.5 py-2.5 text-xs text-slate-800 dark:text-slate-100 focus:outline-none"
            />
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  onRunResearch(
                    targetChannel,
                    seedText
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean)
                  )
                }
                className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5 hover:opacity-90"
              >
                <Search className="h-3.5 w-3.5" />
                Run Gemini Researcher
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={onImportQuestions}
                className="h-9 rounded-full glass-card px-4 text-xs font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5"
              >
                <Plus className="h-3.5 w-3.5" />
                Sync P3 Q/A Questions
              </button>
            </div>
          </div>

          <div className="space-y-2 pt-2 border-t border-slate-200/70 dark:border-slate-700/70">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                questions.db ({questions.length} Buyer Signals)
              </h3>
            </div>
            <div className="space-y-2 max-h-[290px] overflow-y-auto pr-1">
              {questions.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-slate-400 py-3">
                  No imported Q/A questions yet. Click &quot;Sync P3 Q/A Questions&quot; to pull high-intent posts from Pillar 3.
                </p>
              ) : (
                questions.map((q) => (
                  <div
                    key={q.id}
                    className="glass-card rounded-2xl p-3 text-xs space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-slate-700 dark:text-slate-200 capitalize">
                        <BrandLogo brand={q.source_platform} size={16} />
                        {q.source_platform}
                      </span>
                      <span className="rounded-full px-2 py-0.5 text-[11px] font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                        Demand {q.demand_score}/10
                      </span>
                    </div>
                    <p className="text-slate-800 dark:text-slate-100 leading-snug">{q.question_text}</p>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          onHandoffToStudio("camera", {
                            channel: "youtube",
                            topic: q.question_text,
                            keywordCluster: ["buyer-qa", q.source_platform],
                            demandScore: Math.max(1, Math.min(10, Math.round(q.demand_score))),
                            styleHint: `Source question from ${q.source_platform}`,
                          })
                        }
                        className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1"
                      >
                        Camera <ArrowRight className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          onHandoffToStudio("non_camera", {
                            channel: "linkedin",
                            topic: q.question_text,
                            keywordCluster: ["buyer-qa", q.source_platform],
                            demandScore: Math.max(1, Math.min(10, Math.round(q.demand_score))),
                            styleHint: `Answer real buyer pain point from ${q.source_platform}`,
                          })
                        }
                        className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1"
                      >
                        Non Camera <ArrowRight className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Right: trends.db Ranked Topics */}
        <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Ranked Content Topics (`trends.db`)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {visibleTrends.length} topics ready to route into Camera or Non Camera studios
              </p>
            </div>
            <GlassSelect
              value={trendFilter}
              onChange={setTrendFilter}
              className="min-w-[165px]"
              options={[
                { value: "all", label: "All Channels" },
                { value: "youtube", label: "YouTube", brand: "youtube" },
                { value: "tiktok", label: "TikTok", brand: "tiktok" },
                { value: "instagram", label: "Insta", brand: "instagram" },
                { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                { value: "x", label: "Twitter", brand: "x" },
              ]}
            />
          </div>

          <div className="space-y-3 max-h-[620px] overflow-y-auto pr-1">
            {visibleTrends.length === 0 ? (
              <div className="glass-card rounded-2xl p-6 text-center text-xs text-slate-500 dark:text-slate-400">
                No topics in `trends.db` for this filter yet. Click &quot;Run Gemini Researcher&quot; to discover opportunities.
              </div>
            ) : (
              visibleTrends.map((t) => {
                const normChannel = normalizeChannelChoice(t.channel);
                return (
                  <div
                    key={t.id}
                    className="glass-card rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs"
                  >
                    <div className="space-y-1.5 flex-1 min-w-[230px]">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200 font-semibold capitalize">
                          <BrandLogo brand={normChannel} size={16} />
                          {normChannel === "x" ? "Twitter" : normChannel} · {t.score}/10
                        </span>
                        {(t.metadata?.keywords ?? []).slice(0, 3).map((kw) => (
                          <span
                            key={kw}
                            className="rounded-full px-2 py-0.5 bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300 text-[11px]"
                          >
                            {kw}
                          </span>
                        ))}
                      </div>
                      <p className="font-semibold text-sm text-slate-900 dark:text-slate-100">{t.topic}</p>
                      {t.metadata?.angle && (
                        <p className="text-slate-500 dark:text-slate-400">{t.metadata.angle}</p>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          onHandoffToStudio("camera", {
                            channel: ["youtube", "tiktok", "instagram"].includes(normChannel)
                              ? normChannel
                              : "youtube",
                            topic: t.topic,
                            keywordCluster: t.metadata?.keywords ?? [],
                            demandScore: Math.max(1, Math.min(10, Math.round(t.score))),
                            styleHint: t.metadata?.angle ?? "",
                          })
                        }
                        className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        Draft in Camera
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          onHandoffToStudio("non_camera", {
                            channel: ["linkedin", "x"].includes(normChannel) ? normChannel : "linkedin",
                            topic: t.topic,
                            keywordCluster: t.metadata?.keywords ?? [],
                            demandScore: Math.max(1, Math.min(10, Math.round(t.score))),
                            styleHint: t.metadata?.angle ?? "",
                          })
                        }
                        className="h-9 rounded-full glass-card px-4 text-xs font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5"
                      >
                        Draft in Non Camera
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        aria-label="Delete trend"
                        onClick={() => onDeleteTrend(t.id)}
                        className="h-9 w-9 rounded-full glass-card inline-flex items-center justify-center text-rose-600 dark:text-rose-400 hover:bg-rose-500/10"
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

  // mode === "competitors"
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      {/* Left: Competitor Watchlist + Chromium Profile Inspector */}
      <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Competitor Spy Watchlist
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Track competitor handles, crawl live via internal Chromium, and flag 24h viral outliers (&gt;= 2.5x)
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              onDecodeCompetitors(
                competitors.length > 0 ? competitors.map((c) => c.profile_handle) : ["@agency_growth_lab"]
              )
            }
            className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Flame className="h-3.5 w-3.5" /> Scan All 24h Outliers
          </button>
        </div>

        {/* Add Competitor Form */}
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!compHandle.trim() || compHandle.trim() === "@") return;
            await onCreateCompetitor({
              platform: compPlatform,
              profile_handle: compHandle.trim(),
              profile_url: compUrl.trim(),
              median_views_24h: Math.max(100, Number(compMedian) || 1500),
              notes: compNotes.trim(),
            });
            setCompHandle("@");
            setCompUrl("");
            setCompNotes("");
          }}
          className="glass-card rounded-2xl p-3.5 space-y-2.5 text-xs"
        >
          <p className="font-semibold text-slate-800 dark:text-slate-100">Add Competitor Profile</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <GlassSelect
              value={compPlatform}
              onChange={(v) => setCompPlatform(v as ChannelChoice)}
              options={[
                { value: "youtube", label: "YouTube", brand: "youtube" },
                { value: "tiktok", label: "TikTok", brand: "tiktok" },
                { value: "instagram", label: "Insta", brand: "instagram" },
                { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                { value: "x", label: "Twitter", brand: "x" },
              ]}
            />
            <input
              type="text"
              value={compHandle}
              onChange={(e) => setCompHandle(e.target.value)}
              placeholder="@competitor_handle"
              className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100 focus:outline-none"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <input
              type="text"
              value={compUrl}
              onChange={(e) => setCompUrl(e.target.value)}
              placeholder="Profile URL (optional)"
              className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100 focus:outline-none"
            />
            <input
              type="number"
              min={100}
              value={compMedian}
              onChange={(e) => setCompMedian(e.target.value)}
              placeholder="24h Median Views"
              className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100 focus:outline-none"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={compNotes}
              onChange={(e) => setCompNotes(e.target.value)}
              placeholder="Positioning / format notes"
              className="flex-1 min-w-[160px] h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100 focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy}
              className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1"
            >
              <Plus className="h-3.5 w-3.5" /> Add
            </button>
          </div>
        </form>

        {/* Tracked Competitors */}
        <div className="space-y-2.5 max-h-[380px] overflow-y-auto pr-1">
          {competitors.map((comp) => (
            <div key={comp.id} className="glass-card rounded-2xl p-3.5 text-xs space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-slate-100">
                  <BrandLogo brand={comp.platform} size={22} />
                  {comp.profile_handle}
                </span>
                <span className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                  Median 24h: {comp.median_views_24h.toLocaleString()}
                </span>
              </div>
              {comp.notes && <p className="text-slate-600 dark:text-slate-300">{comp.notes}</p>}
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    const res = await onCrawlCompetitor(comp.id);
                    setCrawlPreview(res);
                  }}
                  className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5"
                >
                  <Globe className="h-3.5 w-3.5" /> Inspect Chromium
                </button>
                {onPullCompetitorRss && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onPullCompetitorRss(comp.id)}
                    className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300 inline-flex items-center gap-1.5"
                  >
                    <Rss className="h-3.5 w-3.5" /> Pull YT RSS
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onDecodeCompetitors([comp.profile_handle])}
                  className="h-8 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-3 text-[11px] font-semibold"
                >
                  Decode Outliers
                </button>
                <button
                  type="button"
                  disabled={busy}
                  aria-label="Delete competitor"
                  onClick={() => onDeleteCompetitor(comp.id)}
                  className="h-8 w-8 rounded-full glass-card inline-flex items-center justify-center text-rose-600 dark:text-rose-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>

        {crawlPreview && (
          <div className="glass-card rounded-2xl p-3.5 text-xs space-y-1.5 border border-indigo-400/40">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-indigo-700 dark:text-indigo-300">
                Chromium Crawl: {crawlPreview.profile_handle} ({crawlPreview.engine}, {crawlPreview.load_ms}ms)
              </span>
              {crawlPreview.gated && (
                <span className="rounded-full px-2 py-0.5 text-[10px] font-semibold bg-amber-500/20 text-amber-700 dark:text-amber-300">
                  Gate: {crawlPreview.gate_reason || "Bot/Auth wall"}
                </span>
              )}
            </div>
            <p className="font-semibold text-slate-800 dark:text-slate-100">{crawlPreview.title}</p>
            <p className="text-slate-600 dark:text-slate-300 line-clamp-4">{crawlPreview.excerpt}</p>
          </div>
        )}
      </div>

      {/* Right: Decoded Viral Outliers */}
      <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-4">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
            Decoded Viral Outliers (&gt;= 2.5x Baseline)
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Persistent outlier hook library decoded by Gemini &amp; ready to adapt into your brand voice
          </p>
        </div>

        <div className="space-y-3 max-h-[620px] overflow-y-auto pr-1">
          {outliers.length === 0 ? (
            <div className="glass-card rounded-2xl p-6 text-center text-xs text-slate-500 dark:text-slate-400">
              No saved viral outliers yet. Click &quot;Scan All 24h Outliers&quot; or &quot;Decode Outliers&quot; on any competitor card.
            </div>
          ) : (
            outliers.map((o) => {
              const norm = normalizeChannelChoice(o.platform);
              return (
                <div key={o.id} className="glass-card rounded-2xl p-4 text-xs space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-slate-100">
                      <BrandLogo brand={norm} size={20} />
                      {o.profile_handle}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="rounded-full px-2.5 py-0.5 font-semibold bg-amber-500/20 text-amber-800 dark:text-amber-300">
                        {o.outlier_multiplier.toFixed(1)}x Outlier
                      </span>
                      <span className="rounded-full px-2.5 py-0.5 font-semibold bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                        {o.views_24h.toLocaleString()} views / 24h
                      </span>
                    </div>
                  </div>
                  <p className="font-semibold text-sm text-slate-900 dark:text-slate-100">{o.video_title}</p>
                  <div className="rounded-xl bg-white/60 dark:bg-slate-900/70 p-2.5 space-y-1">
                    <p className="font-semibold text-indigo-700 dark:text-indigo-300">
                      Decoded Hook Pattern: {o.hook_pattern}
                    </p>
                    <p className="text-slate-600 dark:text-slate-300">{o.format_notes}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        onHandoffToStudio("camera", {
                          channel: ["youtube", "tiktok", "instagram"].includes(norm) ? norm : "youtube",
                          topic: o.video_title,
                          keywordCluster: ["viral-outlier", o.profile_handle],
                          demandScore: 9,
                          styleHint: `Adapt outlier hook (${o.hook_pattern}) with structure: ${o.format_notes}`,
                        })
                      }
                      className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                    >
                      Adapt Hook -&gt; Camera
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onHandoffToStudio("non_camera", {
                          channel: ["linkedin", "x"].includes(norm) ? norm : "linkedin",
                          topic: o.video_title,
                          keywordCluster: ["viral-outlier", o.profile_handle],
                          demandScore: 9,
                          styleHint: `Adapt outlier hook (${o.hook_pattern}) into crisp written insight`,
                        })
                      }
                      className="h-9 rounded-full glass-card px-4 text-xs font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5"
                    >
                      Adapt Hook -&gt; Non Camera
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
