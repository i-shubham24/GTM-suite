"use client";

import { useState } from "react";
import { CheckCircle2, ExternalLink, FlaskConical, Globe, Plus, Search, Sparkles, Trash2, Wand2 } from "lucide-react";
import type { Pillar3AutoFindResponse, QADirectoryItem, QAOpportunity } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface Pillar3CaptureAndTriageProps {
  mode: "capture" | "triage";
  directories: QADirectoryItem[];
  opportunities: QAOpportunity[];
  busy: boolean;
  onNotify: (kind: "ok" | "err", text: string) => void;
  onNavigateSub: (sub: string) => void;
  onAutoFind: (payload: { query: string; scope: string; auto_draft: boolean }) => Promise<Pillar3AutoFindResponse>;
  onCaptureSubmit: (payload: { platform: string; channel_label: string; url: string; title: string; body: string }) => Promise<void>;
  onFetchUrl: (url: string) => Promise<{
    url: string;
    title: string;
    body: string;
    platform_hint: string;
    engine: string;
    load_ms: number;
    detected_stack: string[];
    gated: boolean;
    gate_reason: string;
  }>;
  onCreateDirectory: (payload: { platform: string; name: string; url: string; check_cadence: string; notes: string }) => Promise<void>;
  onMarkDirectoryChecked: (id: number) => Promise<void>;
  onDeleteDirectory: (id: number) => Promise<void>;
  onDryRunTriage: (payload: { platform: string; channel_label: string; title: string; body: string }) => Promise<{
    intent_score: number;
    intent_category: string;
    matched_service: string;
    region_match: string;
    rationale: string;
    would_qualify: boolean;
    threshold: number;
    provider: string;
    model: string;
  }>;
  onPromoteOpportunity: (oppId: number) => Promise<void>;
}

export default function Pillar3CaptureAndTriage({
  mode,
  directories,
  opportunities,
  busy,
  onNotify,
  onNavigateSub,
  onAutoFind,
  onCaptureSubmit,
  onFetchUrl,
  onCreateDirectory,
  onMarkDirectoryChecked,
  onDeleteDirectory,
  onDryRunTriage,
  onPromoteOpportunity,
}: Pillar3CaptureAndTriageProps) {
  const [captureForm, setCaptureForm] = useState({
    platform: "linkedin",
    channel_label: "LinkedIn Founder Group",
    url: "",
    title: "",
    body: "",
  });
  const [crawlNote, setCrawlNote] = useState<string>("");
  const [crawling, setCrawling] = useState(false);

  const [dirForm, setDirForm] = useState({
    platform: "linkedin",
    name: "",
    url: "",
    check_cadence: "daily",
    notes: "",
  });

  const [triageFilter, setTriageFilter] = useState<"all" | "qualified" | "filtered_out">("all");
  const [findQuery, setFindQuery] = useState("shopify speed optimization OR white label web developer");
  const [findScope, setFindScope] = useState("all");
  const [findingBusy, setFindingBusy] = useState(false);
  const [findResult, setFindResult] = useState<Pillar3AutoFindResponse | null>(null);

  const [dryInput, setDryInput] = useState({
    platform: "reddit",
    channel_label: "r/ecommerce",
    title: "Looking for developer to fix slow Shopify checkout and handle monthly maintenance",
    body: "We spend $15k/mo on Meta ads from UK & US, but our current freelancer disappeared and checkout LCP hits 4.5s.",
  });
  const [dryResult, setDryResult] = useState<Awaited<ReturnType<typeof onDryRunTriage>> | null>(null);
  const [dryBusy, setDryBusy] = useState(false);

  if (mode === "capture") {
    return (
      <div className="space-y-5">
        <div className="glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100 inline-flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-600 dark:text-indigo-300" />
                Auto-Find Buyers From Here (No External Apps Needed)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Type what buyers are asking for and let AI search live founder/tech Q/A discussions, score buyers, and write ready replies automatically.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {[
              { label: "White-Label Dev Agencies", q: "white label developer agency" },
              { label: "Shopify Speed & Maintenance", q: "shopify speed maintenance" },
              { label: "SEO & Marketing Help", q: "need seo agency marketing" },
              { label: "Website Redesign Buyers", q: "redesign website developer" },
            ].map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => setFindQuery(preset.q)}
                className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-slate-700 dark:text-slate-200"
              >
                {preset.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              value={findQuery}
              onChange={(e) => setFindQuery(e.target.value)}
              placeholder="e.g. looking for web developer, slow shopify site, seo retainer..."
              className="flex-1 min-w-[230px] h-10 rounded-xl glass-card px-3.5 text-xs"
            />
            <GlassSelect
              value={findScope}
              onChange={setFindScope}
              className="w-48"
              options={[
                { value: "all", label: "All Live Sources" },
                { value: "hn", label: "Founders (Hacker News)" },
                { value: "quora", label: "Tech Q/A (StackExchange)" },
                { value: "web", label: "Web & Industry News" },
                { value: "reddit", label: "Reddit Feed", brand: "reddit" },
              ]}
            />
            <button
              type="button"
              disabled={busy || findingBusy || !findQuery.trim()}
              onClick={async () => {
                setFindingBusy(true);
                try {
                  const res = await onAutoFind({ query: findQuery.trim(), scope: findScope, auto_draft: true });
                  setFindResult(res);
                  onNotify(
                    "ok",
                    `Checked ${res.searched_count} live threads, found ${res.qualified_count} strong buyers, wrote ${res.drafted_count} new replies.`
                  );
                } catch (err) {
                  onNotify("err", err instanceof Error ? err.message : "Auto-find search failed");
                } finally {
                  setFindingBusy(false);
                }
              }}
              className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Search className={`h-3.5 w-3.5 ${findingBusy ? "animate-spin" : ""}`} />
              {findingBusy ? "Searching & Writing Replies..." : "Auto-Find Buyers & Write Replies"}
            </button>
          </div>

          {findResult && (
            <div className="space-y-2.5 pt-2">
              {findResult.warnings.length > 0 && (
                <p className="text-[11px] text-amber-700 dark:text-amber-300">
                  {findResult.warnings.join(" ")}
                </p>
              )}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 max-h-[340px] overflow-y-auto pr-1">
                {findResult.items.map((it) => (
                  <div key={it.external_id} className="glass-card rounded-2xl p-3.5 text-xs space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800 dark:text-slate-100">
                        <BrandLogo brand={it.platform} size={16} />
                        {it.channel_label}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          it.intent_score >= 7
                            ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                            : "bg-slate-200/70 dark:bg-slate-800 text-slate-600 dark:text-slate-300"
                        }`}
                      >
                        Buyer Score {it.intent_score}/10 {it.drafted ? "· Reply Ready" : ""}
                      </span>
                    </div>
                    <p className="font-semibold text-slate-900 dark:text-slate-100 line-clamp-2">{it.title}</p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 line-clamp-2">{it.rationale}</p>
                    <div className="flex items-center justify-between pt-1">
                      {it.url && (
                        <a href={it.url} target="_blank" rel="noreferrer" className="text-[11px] text-indigo-600 dark:text-indigo-300 hover:underline">
                          View Source
                        </a>
                      )}
                      {it.drafted && (
                        <button
                          type="button"
                          onClick={() => onNavigateSub("scripting")}
                          className="h-7 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-3 text-[11px] font-semibold"
                        >
                          Edit &amp; Send Reply
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            await onCaptureSubmit(captureForm);
            setCaptureForm({ ...captureForm, url: "", title: "", body: "" });
            setCrawlNote("");
          }}
          className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-3.5"
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-semibold text-base inline-flex items-center gap-2">
              <BrandLogo brand={captureForm.platform} size={24} />
              Already Have a Post? Paste Link or Text
            </h2>
            <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400">
              Scores &amp; writes reply
            </span>
          </div>

          <div className="flex flex-wrap gap-2">
            <input
              value={captureForm.url}
              onChange={(e) => setCaptureForm({ ...captureForm, url: e.target.value })}
              placeholder="Paste public thread URL (https://...)"
              className="h-10 rounded-xl glass-card px-3 text-xs flex-1 min-w-[200px]"
            />
            <button
              type="button"
              disabled={crawling || !captureForm.url.trim()}
              onClick={async () => {
                setCrawling(true);
                setCrawlNote("");
                try {
                  const res = await onFetchUrl(captureForm.url.trim());
                  setCaptureForm((prev) => ({
                    ...prev,
                    platform: ["linkedin", "quora", "facebook", "reddit", "substack"].includes(res.platform_hint)
                      ? res.platform_hint
                      : prev.platform,
                    title: res.title || prev.title,
                    body: res.body || prev.body,
                  }));
                  setCrawlNote(
                    res.gated
                      ? res.gate_reason
                      : `Fetched via ${res.engine} in ${res.load_ms}ms${res.detected_stack.length ? ` | Stack: ${res.detected_stack.join(", ")}` : ""}`
                  );
                } catch (err) {
                  onNotify("err", err instanceof Error ? err.message : "Failed to inspect URL");
                } finally {
                  setCrawling(false);
                }
              }}
              className="h-10 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap"
            >
              <Globe className="h-3.5 w-3.5 text-indigo-600" />
              {crawling ? "Reading Page..." : "Pull Text from Link"}
            </button>
          </div>

          {crawlNote && (
            <div className="rounded-xl bg-indigo-50/90 dark:bg-indigo-950/50 border border-indigo-200/70 dark:border-indigo-800/60 px-3 py-2 text-[11px] text-indigo-900 dark:text-indigo-200">
              {crawlNote}
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <GlassSelect
              value={captureForm.platform}
              onChange={(v) => setCaptureForm({ ...captureForm, platform: v })}
              options={[
                { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                { value: "quora", label: "Quora", brand: "quora" },
                { value: "facebook", label: "FB Group", brand: "facebook" },
                { value: "reddit", label: "Reddit", brand: "reddit" },
                { value: "discord", label: "Discord", brand: "discord" },
              ]}
            />
            <input
              value={captureForm.channel_label}
              onChange={(e) => setCaptureForm({ ...captureForm, channel_label: e.target.value })}
              placeholder="Group / Space label"
              className="h-10 rounded-xl glass-card px-3 text-xs"
            />
          </div>

          <input
            required
            value={captureForm.title}
            onChange={(e) => setCaptureForm({ ...captureForm, title: e.target.value })}
            placeholder="Question headline or buyer post title"
            className="w-full h-10 rounded-xl glass-card px-3 text-xs"
          />
          <textarea
            required
            rows={5}
            value={captureForm.body}
            onChange={(e) => setCaptureForm({ ...captureForm, body: e.target.value })}
            placeholder="Paste thread text here (or fetch above for public pages)..."
            className="w-full rounded-xl glass-card p-3 text-xs"
          />
          <div className="flex justify-end">
            <button
              disabled={busy}
              type="submit"
              className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
            >
              Score &amp; Write Helpful Reply
            </button>
          </div>
        </form>

        {/* Right: Saved Community Spaces */}
        <div className="lg:col-span-6 space-y-5">
          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-base">Saved Facebook, LinkedIn &amp; Quora Spaces</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Keep your favorite community links handy here so you never forget where your buyers ask questions.
            </p>
            <div className="space-y-2.5 max-h-[340px] overflow-y-auto pr-1">
              {directories.map((dir) => (
                <div key={dir.id} className="glass-card rounded-2xl p-3.5 text-xs space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <BrandLogo brand={dir.platform} size={26} />
                      <div className="min-w-0">
                        <p className="font-semibold truncate">{dir.name}</p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Cadence: {dir.check_cadence} ·{" "}
                          {dir.last_checked_at ? `Checked ${new Date(dir.last_checked_at).toLocaleDateString()}` : "Never checked"}
                        </p>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {dir.url && (
                        <a
                          href={dir.url}
                          target="_blank"
                          rel="noreferrer"
                          className="h-8 px-3 rounded-full glass-card text-[11px] font-semibold inline-flex items-center gap-1 text-indigo-600 dark:text-indigo-300"
                        >
                          Open <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                      <button
                        onClick={() => onMarkDirectoryChecked(dir.id)}
                        className="h-8 px-3 rounded-full bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 text-[11px] font-semibold inline-flex items-center gap-1"
                      >
                        <CheckCircle2 className="h-3 w-3" /> Checked
                      </button>
                      <button
                        onClick={() => onDeleteDirectory(dir.id)}
                        className="h-8 w-8 rounded-full inline-flex items-center justify-center text-rose-500 hover:bg-rose-500/10"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                  {dir.notes && <p className="text-[11px] text-slate-500 dark:text-slate-400 pl-8">{dir.notes}</p>}
                </div>
              ))}
            </div>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!dirForm.name.trim()) return;
              await onCreateDirectory(dirForm);
              setDirForm({ platform: "linkedin", name: "", url: "", check_cadence: "daily", notes: "" });
            }}
            className="glass-shell rounded-[26px] p-5 space-y-3"
          >
            <h3 className="font-semibold text-sm flex items-center gap-2">
              <Plus className="h-4 w-4" /> Add Group or Topic Watchlink
            </h3>
            <div className="grid grid-cols-2 gap-2">
              <GlassSelect
                value={dirForm.platform}
                onChange={(v) => setDirForm({ ...dirForm, platform: v })}
                options={[
                  { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                  { value: "quora", label: "Quora", brand: "quora" },
                  { value: "facebook", label: "Facebook Group", brand: "facebook" },
                ]}
              />
              <GlassSelect
                value={dirForm.check_cadence}
                onChange={(v) => setDirForm({ ...dirForm, check_cadence: v })}
                options={[
                  { value: "4h", label: "Every 4 hours" },
                  { value: "daily", label: "Daily" },
                  { value: "weekly", label: "Weekly" },
                ]}
              />
            </div>
            <input
              required
              value={dirForm.name}
              onChange={(e) => setDirForm({ ...dirForm, name: e.target.value })}
              placeholder="Group / Search title"
              className="w-full h-10 rounded-xl glass-card px-3 text-xs"
            />
            <input
              value={dirForm.url}
              onChange={(e) => setDirForm({ ...dirForm, url: e.target.value })}
              placeholder="Search URL or group link"
              className="w-full h-10 rounded-xl glass-card px-3 text-xs"
            />
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={busy}
                className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
              >
                Save Community Link
              </button>
            </div>
          </form>
        </div>
        </div>
      </div>
    );
  }

  // mode === "triage" -> Test Any Post Score + Review Skipped Posts
  const visibleOpps = opportunities.filter((o) => {
    if (triageFilter === "qualified") return o.status !== "filtered_out";
    if (triageFilter === "filtered_out") return o.status === "filtered_out";
    return true;
  });

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex items-center gap-2">
          <BrandLogo brand="gemini" size={20} bare />
          <h2 className="font-semibold text-base">Test Any Post (Preview Buyer Score)</h2>
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Paste any question to preview how AI scores buyer intent (1 to 10) and which service it matches before saving anything.
        </p>
        <div className="grid grid-cols-2 gap-2">
          <GlassSelect
            value={dryInput.platform}
            onChange={(v) => setDryInput({ ...dryInput, platform: v })}
            options={[
              { value: "reddit", label: "Reddit", brand: "reddit" },
              { value: "discord", label: "Discord", brand: "discord" },
              { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
              { value: "quora", label: "Quora", brand: "quora" },
              { value: "facebook", label: "FB Group", brand: "facebook" },
            ]}
          />
          <input
            value={dryInput.channel_label}
            onChange={(e) => setDryInput({ ...dryInput, channel_label: e.target.value })}
            placeholder="Channel"
            className="h-10 rounded-xl glass-card px-3 text-xs"
          />
        </div>
        <input
          value={dryInput.title}
          onChange={(e) => setDryInput({ ...dryInput, title: e.target.value })}
          placeholder="Test post title"
          className="w-full h-10 rounded-xl glass-card px-3 text-xs"
        />
        <textarea
          rows={4}
          value={dryInput.body}
          onChange={(e) => setDryInput({ ...dryInput, body: e.target.value })}
          className="w-full rounded-xl glass-card p-3 text-xs"
        />
        <div className="flex justify-end">
          <button
            disabled={busy || dryBusy}
            onClick={async () => {
              setDryBusy(true);
              try {
                setDryResult(await onDryRunTriage(dryInput));
              } catch (err) {
                onNotify("err", err instanceof Error ? err.message : "Dry-run triage failed");
              } finally {
                setDryBusy(false);
              }
            }}
            className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <FlaskConical className={`h-3.5 w-3.5 ${dryBusy ? "animate-pulse" : ""}`} />
            {dryBusy ? "Scoring..." : "Check Buyer Score"}
          </button>
        </div>

        {dryResult && (
          <div className="glass-card rounded-2xl p-4 text-xs space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-bold text-sm">{dryResult.intent_score}/10 ({dryResult.intent_category})</span>
              <span
                className={`px-2.5 py-0.5 rounded-full font-semibold ${
                  dryResult.would_qualify
                    ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                    : "bg-[#e17066]/20 text-rose-700 dark:text-rose-200"
                }`}
              >
                {dryResult.would_qualify ? `Qualifies (>= ${dryResult.threshold})` : `Filtered (< ${dryResult.threshold})`}
              </span>
            </div>
            <p className="text-slate-500 dark:text-slate-400">
              Service: <strong>{dryResult.matched_service}</strong> · Region: <strong>{dryResult.region_match}</strong> · Model: {dryResult.model}
            </p>
            <p>{dryResult.rationale}</p>
          </div>
        )}
      </div>

      <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold text-base">All Finds & Filtered-Out Recovery ({visibleOpps.length})</h2>
          <div className="flex gap-1.5">
            {(
              [
                { id: "all", label: "All Finds" },
                { id: "qualified", label: "Qualified" },
                { id: "filtered_out", label: "Filtered Out" },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                onClick={() => setTriageFilter(t.id)}
                className={`h-8 px-3 rounded-full text-xs font-semibold ${
                  triageFilter === t.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                    : "glass-card text-slate-600 dark:text-slate-300"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-2.5 max-h-[620px] overflow-y-auto pr-1">
          {visibleOpps.map((opp) => (
            <div key={opp.id} className="glass-card rounded-2xl p-4 text-xs space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <BrandLogo brand={opp.platform} size={22} />
                  <span className="font-semibold text-sm truncate">{opp.title}</span>
                </div>
                <span className="px-2.5 py-0.5 rounded-full bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200 font-semibold shrink-0">
                  {opp.intent_score}/10 · {opp.status}
                </span>
              </div>
              {opp.body && <p className="text-slate-600 dark:text-slate-300 line-clamp-2">{opp.body}</p>}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <span className="text-[11px] text-slate-500 dark:text-slate-400">
                  {opp.matched_service} · {opp.region_match} · {opp.triage_rationale}
                </span>
                {(opp.status === "filtered_out" || opp.status === "qualified_queued") && (
                  <button
                    disabled={busy}
                    onClick={() => onPromoteOpportunity(opp.id)}
                    className="h-8 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-3.5 text-[11px] font-semibold inline-flex items-center gap-1 shrink-0"
                  >
                    <Wand2 className="h-3 w-3" /> Write Reply Anyway
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
