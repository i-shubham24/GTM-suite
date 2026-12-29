"use client";

import { useState } from "react";
import { Eye, Pause, Play, Plus, RefreshCw, ShieldAlert, Sparkles, Trash2 } from "lucide-react";
import type { Pillar3RadarData, Pillar3StrategyPlan, PreviewSourceItem, QASource } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface Pillar3RadarAndStreamsProps {
  mode: "radar" | "streams";
  radar: Pillar3RadarData | null;
  strategyPlan: Pillar3StrategyPlan | null;
  sources: QASource[];
  busy: boolean;
  onRefresh: () => Promise<void>;
  onNotify: (kind: "ok" | "err", text: string) => void;
  onRunScan: (fixturesOnly: boolean) => Promise<void>;
  onNavigateSub: (subId: string) => void;
  onSaveSettings: (payload: Partial<Pillar3RadarData["settings"]>) => Promise<void>;
  onCreateWatchlist: (payload: { service_line: string; keyword: string; is_negative: boolean }) => Promise<void>;
  onDeleteWatchlist: (id: number) => Promise<void>;
  onCreateSource: (payload: { platform: string; source_key: string; display_name: string; ingestion_mode: string }) => Promise<void>;
  onToggleSource: (id: number, enabled: boolean) => Promise<void>;
  onDeleteSource: (id: number) => Promise<void>;
  onPreviewSource: (id: number) => Promise<{ source_id: number; display_name: string; count: number; items: PreviewSourceItem[] }>;
  onCapturePreviewItem: (item: PreviewSourceItem) => Promise<void>;
}

export default function Pillar3RadarAndStreams({
  mode,
  radar,
  strategyPlan,
  sources,
  busy,
  onNotify,
  onRunScan,
  onNavigateSub,
  onSaveSettings,
  onCreateWatchlist,
  onDeleteWatchlist,
  onCreateSource,
  onToggleSource,
  onDeleteSource,
  onPreviewSource,
  onCapturePreviewItem,
}: Pillar3RadarAndStreamsProps) {
  const [minScore, setMinScore] = useState<number>(radar?.settings.min_intent_score ?? 7);
  const [dailyCap, setDailyCap] = useState<number>(radar?.settings.daily_post_cap ?? 5);
  const [cooldownMins, setCooldownMins] = useState<number>(radar?.settings.cooldown_minutes ?? 30);

  const [kwText, setKwText] = useState("");
  const [kwService, setKwService] = useState("tech_amc");
  const [kwNeg, setKwNeg] = useState("positive");

  const [sourceForm, setSourceForm] = useState({
    platform: "reddit",
    source_key: "",
    display_name: "",
    ingestion_mode: "reddit_json",
  });
  const [previewData, setPreviewData] = useState<{
    source_id: number;
    display_name: string;
    count: number;
    items: PreviewSourceItem[];
  } | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);

  if (mode === "radar") {
    const workerOn = radar?.settings.worker_enabled ?? true;
    return (
      <div className="space-y-5">
        {/* Newbie Guided Daily Plan & AI Strategy Card */}
        {strategyPlan && (
          <div className="glass-shell rounded-[26px] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100 inline-flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-indigo-600 dark:text-indigo-300" />
                  {strategyPlan.headline}
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Do everything right here without leaving the app or manually opening multiple websites
                </p>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => onNavigateSub("capture")}
                className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold"
              >
                Auto-Find Buyers Now
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {strategyPlan.daily_steps.map((st) => (
                <div key={st.step} className="glass-card rounded-2xl p-4 space-y-2 flex flex-col justify-between">
                  <div className="space-y-1">
                    <span className="inline-block rounded-full px-2.5 py-0.5 text-[10px] font-bold bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200">
                      {st.step}
                    </span>
                    <h3 className="font-semibold text-xs text-slate-900 dark:text-slate-100">{st.title}</h3>
                    <p className="text-[11px] text-slate-600 dark:text-slate-300 leading-relaxed">{st.description}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onNavigateSub(st.target_sub)}
                    className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300 self-start"
                  >
                    {st.action_label}
                  </button>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
              <div className="glass-card rounded-2xl p-3.5 space-y-2">
                <p className="font-semibold text-slate-800 dark:text-slate-100">
                  Suggested Keywords to Track (Click to Add)
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {strategyPlan.recommended_keywords.map((kw) => (
                    <button
                      key={kw}
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        onCreateWatchlist({
                          service_line: "tech_amc",
                          keyword: kw,
                          is_negative: false,
                        })
                      }
                      className="h-7 rounded-full glass-card px-3 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300 inline-flex items-center gap-1"
                    >
                      <Plus className="h-3 w-3" /> {kw}
                    </button>
                  ))}
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  <strong>Auto-Reply Tip:</strong> {strategyPlan.auto_reply_tip}
                </p>
              </div>
              <div className="glass-card rounded-2xl p-3.5 space-y-1.5">
                <p className="font-semibold text-slate-800 dark:text-slate-100">
                  Content &amp; Competitor Ideas from Buyer Questions
                </p>
                <ul className="space-y-1 text-[11px] text-slate-600 dark:text-slate-300">
                  {strategyPlan.content_ideas_from_qa.slice(0, 3).map((idea, i) => (
                    <li key={i}>• {idea}</li>
                  ))}
                </ul>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 pt-1">
                  <strong>Competitor Angle:</strong> {strategyPlan.competitor_focus}
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Auto-Scan Command Bar */}
        <div className="glass-shell rounded-[26px] p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className={`h-2.5 w-2.5 rounded-full ${workerOn ? "bg-emerald-500 animate-pulse" : "bg-amber-500"}`} />
              <h2 className="font-semibold text-base">Auto-Check Connected Communities ({workerOn ? `Every ${radar?.settings.poll_interval_minutes ?? 15} mins` : "Paused"})</h2>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {radar?.last_run ? `Last check: ${radar.last_run.summary}` : "Automatically scans communities, picks high-intent buyers, and drafts helpful replies."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              disabled={busy}
              onClick={() => onSaveSettings({ worker_enabled: !workerOn })}
              className="h-10 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              {workerOn ? <Pause className="h-3.5 w-3.5 text-amber-600" /> : <Play className="h-3.5 w-3.5 text-emerald-600" />}
              {workerOn ? "Pause Auto-Check" : "Turn On Auto-Check"}
            </button>
            <button
              disabled={busy}
              onClick={() => onRunScan(true)}
              className="h-10 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <Play className="h-3.5 w-3.5 text-emerald-600" />
              Try Sample Data
            </button>
            <button
              disabled={busy}
              onClick={() => onRunScan(false)}
              className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              Scan Live Now
            </button>
          </div>
        </div>

        {/* 6-Channel Live Telemetry Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {(radar?.channels ?? []).map((ch) => {
            const isSafeCapture = ch.mode_label === "Safe Capture";
            return (
              <div key={ch.platform} className="glass-shell rounded-[24px] p-4 space-y-3 flex flex-col justify-between">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <BrandLogo brand={ch.platform} size={32} label={ch.label} />
                    <div>
                      <p className="font-semibold text-sm">{ch.label}</p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">{ch.mode_label}</p>
                    </div>
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200 text-[11px] font-semibold">
                    {ch.pending_drafts} pending
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-2 text-center text-xs">
                  <div className="glass-card rounded-xl p-2">
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">Sources</p>
                    <p className="font-bold">{ch.enabled_sources}</p>
                  </div>
                  <div className="glass-card rounded-xl p-2">
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">Fetched</p>
                    <p className="font-bold">{ch.total_fetched}</p>
                  </div>
                  <div className="glass-card rounded-xl p-2">
                    <p className="text-[10px] text-slate-500 dark:text-slate-400">Qualified</p>
                    <p className="font-bold text-emerald-600 dark:text-emerald-400">{ch.qualified_count}</p>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 pt-1 text-[11px]">
                  <span className="text-slate-500 dark:text-slate-400">
                    Cap: <strong>{ch.posted_today}/{ch.daily_limit}</strong> today
                    {ch.cooldown_remaining_minutes > 0 ? ` · ${ch.cooldown_remaining_minutes}m cooldown` : ""}
                  </span>
                  <button
                    onClick={() => onNavigateSub(isSafeCapture ? "capture" : "streams")}
                    className="font-semibold text-indigo-600 dark:text-indigo-300 hover:underline"
                  >
                    {isSafeCapture ? "Open Capture" : "Manage Feed"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom 2-Column: Trigger Watchlist & Safety Rules */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-4">
            <div>
              <h3 className="font-semibold text-sm">Keywords to Find Buyers &amp; Words to Ignore</h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Tell AI which phrases mean someone needs your help, and which words to skip automatically.
              </p>
            </div>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!kwText.trim()) return;
                await onCreateWatchlist({
                  service_line: kwNeg === "negative" ? "negative_exclude" : kwService,
                  keyword: kwText.trim(),
                  is_negative: kwNeg === "negative",
                });
                setKwText("");
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                required
                value={kwText}
                onChange={(e) => setKwText(e.target.value)}
                placeholder="e.g. white label dev, shopify slow..."
                className="h-10 rounded-xl glass-card px-3 text-xs flex-1 min-w-[180px]"
              />
              <GlassSelect
                value={kwService}
                onChange={setKwService}
                className="w-40"
                options={[
                  { value: "tech_amc", label: "Tech AMC" },
                  { value: "tech_outsourcing", label: "Agency Partner" },
                  { value: "marketing_retainer", label: "SEO / Marketing" },
                  { value: "web_portfolio", label: "Website Build" },
                ]}
              />
              <GlassSelect
                value={kwNeg}
                onChange={setKwNeg}
                className="w-36"
                options={[
                  { value: "positive", label: "Find Buyers" },
                  { value: "negative", label: "Skip Word" },
                ]}
              />
              <button
                type="submit"
                disabled={busy}
                className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <Plus className="h-3.5 w-3.5" /> Add Keyword
              </button>
            </form>

            <div className="flex flex-wrap gap-2">
              {(radar?.watchlists ?? []).map((w) => (
                <span
                  key={w.id}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                    w.is_negative
                      ? "bg-[#e17066]/20 text-rose-800 dark:text-rose-200"
                      : "bg-[#8ea9f8]/25 text-indigo-900 dark:text-indigo-100"
                  }`}
                >
                  <span>{w.is_negative ? "Skip:" : `${w.service_line}:`} {w.keyword}</span>
                  <button
                    type="button"
                    onClick={() => onDeleteWatchlist(w.id)}
                    className="opacity-70 hover:opacity-100"
                    title="Remove rule"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-4">
            <h3 className="font-semibold text-sm flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-amber-500" /> Safety Limits &amp; Minimum Buyer Score
            </h3>
            <div className="grid grid-cols-3 gap-2.5 text-xs">
              <label className="glass-card rounded-2xl p-3 space-y-1">
                <span className="text-[11px] text-slate-500 dark:text-slate-400">Reply Score (1-10)</span>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={minScore}
                  onChange={(e) => setMinScore(Number(e.target.value))}
                  className="w-full bg-transparent font-bold text-sm focus:outline-none"
                />
              </label>
              <label className="glass-card rounded-2xl p-3 space-y-1">
                <span className="text-[11px] text-slate-500 dark:text-slate-400">Max Posts / Day</span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={dailyCap}
                  onChange={(e) => setDailyCap(Number(e.target.value))}
                  className="w-full bg-transparent font-bold text-sm focus:outline-none"
                />
              </label>
              <label className="glass-card rounded-2xl p-3 space-y-1">
                <span className="text-[11px] text-slate-500 dark:text-slate-400">Wait Time (mins)</span>
                <input
                  type="number"
                  min={1}
                  max={1440}
                  value={cooldownMins}
                  onChange={(e) => setCooldownMins(Number(e.target.value))}
                  className="w-full bg-transparent font-bold text-sm focus:outline-none"
                />
              </label>
            </div>
            <div className="flex justify-end">
              <button
                disabled={busy}
                onClick={() =>
                  onSaveSettings({
                    min_intent_score: minScore,
                    daily_post_cap: dailyCap,
                    cooldown_minutes: cooldownMins,
                  })
                }
                className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
              >
                Save Guardrails
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // mode === "streams" -> Reddit, Discord & Substack Streams + Peek Live Stream
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div className="lg:col-span-5 space-y-5">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!sourceForm.source_key.trim()) return;
            await onCreateSource({
              ...sourceForm,
              display_name: sourceForm.display_name || sourceForm.source_key,
            });
            setSourceForm({ platform: "reddit", source_key: "", display_name: "", ingestion_mode: "reddit_json" });
          }}
          className="glass-shell rounded-[26px] p-5 space-y-3"
        >
          <h2 className="font-semibold text-sm flex items-center gap-2">
            <Plus className="h-4 w-4" /> Add Automated Stream Source
          </h2>
          <div className="grid grid-cols-2 gap-2">
            <GlassSelect
              value={sourceForm.platform}
              onChange={(v) => setSourceForm({ ...sourceForm, platform: v })}
              options={[
                { value: "reddit", label: "Reddit", brand: "reddit" },
                { value: "discord", label: "Discord", brand: "discord" },
                { value: "substack", label: "Substack RSS", brand: "substack" },
              ]}
            />
            <GlassSelect
              value={sourceForm.ingestion_mode}
              onChange={(v) => setSourceForm({ ...sourceForm, ingestion_mode: v })}
              options={[
                { value: "reddit_json", label: "reddit_json" },
                { value: "discord_api", label: "discord_api" },
                { value: "rss", label: "rss" },
                { value: "fixture", label: "fixture (Demo)" },
              ]}
            />
          </div>
          <input
            required
            value={sourceForm.source_key}
            onChange={(e) => setSourceForm({ ...sourceForm, source_key: e.target.value })}
            placeholder="e.g. r/shopify or https://pub.substack.com/feed"
            className="w-full h-10 rounded-xl glass-card px-3 text-xs"
          />
          <input
            value={sourceForm.display_name}
            onChange={(e) => setSourceForm({ ...sourceForm, display_name: e.target.value })}
            placeholder="Display label"
            className="w-full h-10 rounded-xl glass-card px-3 text-xs"
          />
          <div className="flex justify-end">
            <button
              disabled={busy}
              type="submit"
              className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
            >
              Add Stream Source
            </button>
          </div>
        </form>

        <div className="glass-shell rounded-[26px] p-5 space-y-2.5">
          <h2 className="font-semibold text-sm">Configured Streams ({sources.length})</h2>
          {sources.map((src) => (
            <div key={src.id} className="glass-card rounded-2xl p-3 flex items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2.5 min-w-0">
                <BrandLogo brand={src.platform} size={28} />
                <div className="min-w-0">
                  <p className="font-semibold truncate">{src.display_name}</p>
                  <p className="text-slate-500 dark:text-slate-400 truncate">
                    {src.ingestion_mode} · {src.source_key}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  disabled={previewBusy}
                  title="Peek live raw items before scoring"
                  onClick={async () => {
                    setPreviewBusy(true);
                    try {
                      setPreviewData(await onPreviewSource(src.id));
                    } catch (err) {
                      onNotify("err", err instanceof Error ? err.message : "Could not peek stream.");
                    } finally {
                      setPreviewBusy(false);
                    }
                  }}
                  className="h-8 px-2.5 rounded-full glass-card text-[11px] font-semibold inline-flex items-center gap-1"
                >
                  <Eye className="h-3 w-3" /> Peek
                </button>
                <button
                  onClick={() => onToggleSource(src.id, !src.enabled)}
                  className={`h-8 px-2.5 rounded-full text-[11px] font-semibold ${
                    src.enabled
                      ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                      : "bg-slate-200 text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                  }`}
                >
                  {src.enabled ? "On" : "Paused"}
                </button>
                <button
                  onClick={() => onDeleteSource(src.id)}
                  title="Delete source"
                  className="h-8 w-8 rounded-full inline-flex items-center justify-center text-rose-500 hover:bg-rose-500/10"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Right Column: Live Raw Feed Inspector */}
      <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="font-semibold text-base">
              {previewData ? `Raw Stream Peek: ${previewData.display_name}` : "Live Raw Stream Peek"}
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Click Peek on any source to inspect fresh posts & keyword matches before running Gemini + Claude.
            </p>
          </div>
          {previewData && (
            <span className="px-3 py-1 rounded-full bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200 text-xs font-semibold">
              {previewData.count} raw posts
            </span>
          )}
        </div>

        {!previewData ? (
          <div className="glass-card rounded-2xl p-10 text-center text-xs text-slate-500 dark:text-slate-400">
            Select a stream on the left and click <strong>Peek</strong> to pull live posts cleanly.
          </div>
        ) : (
          <div className="space-y-2.5 max-h-[620px] overflow-y-auto pr-1">
            {previewData.items.map((item) => (
              <div key={item.external_id} className="glass-card rounded-2xl p-4 text-xs space-y-2">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2 min-w-0">
                    <BrandLogo brand={item.platform} size={22} />
                    <h3 className="font-semibold text-sm line-clamp-1">{item.title}</h3>
                  </div>
                  <button
                    disabled={busy}
                    onClick={() => onCapturePreviewItem(item)}
                    className="h-8 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-3.5 text-[11px] font-semibold shrink-0"
                  >
                    Triage & Draft
                  </button>
                </div>
                <p className="text-slate-600 dark:text-slate-300 line-clamp-3">{item.body}</p>
                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  {item.positive_matches.map((kw) => (
                    <span key={kw} className="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 text-[10px] font-semibold">
                      + {kw}
                    </span>
                  ))}
                  {item.negative_matches.map((kw) => (
                    <span key={kw} className="px-2 py-0.5 rounded-full bg-[#e17066]/20 text-rose-700 dark:text-rose-200 text-[10px] font-semibold">
                      - {kw}
                    </span>
                  ))}
                  <span className="text-[11px] text-slate-400 ml-auto">{item.author}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
