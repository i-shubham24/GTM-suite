"use client";

import { useState } from "react";
import { Calculator, CheckCircle2, ClipboardCopy, Radar, Sparkles } from "lucide-react";
import type { Pillar1ProposalItem } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface Pillar1ListingsWorkbenchProps {
  mode: "scorer" | "rates";
  proposals: Pillar1ProposalItem[];
  busy: boolean;
  onNotify: (kind: "ok" | "err", text: string) => void;
  onScoreAndDraft: (listing: {
    platform: string;
    external_id: string;
    title: string;
    description: string;
    budget_label: string;
    client_region: string;
  }) => Promise<{ fit_score: number; matched_service: string; cover_letter: string; amc_upsell_angle: string }>;
  onAutoWatchFeeds?: (payload: { query: string; feed_url: string }) => Promise<void>;
  onUpdateOutcome?: (approvalId: number, outcome: "sent" | "replied" | "interview" | "won" | "lost") => Promise<void>;
}

const STARTER_FEEDS: Array<{
  platform: "upwork" | "fiverr" | "freelancer" | "toptal";
  engagement: "project" | "hourly" | "long_term";
  region: string;
  budget: string;
  title: string;
  description: string;
}> = [
  {
    platform: "upwork",
    engagement: "project",
    region: "America",
    budget: "$4,500 + AMC",
    title: "Shopify Plus + Next.js Core Web Vitals Rescue & Ongoing Retainer",
    description:
      "US DTC store losing paid ads conversion due to 4.8s LCP and unmaintained third-party theme apps. Need immediate performance audit + clean monthly AMC partner.",
  },
  {
    platform: "toptal",
    engagement: "long_term",
    region: "UK",
    budget: "$55/hr (Long Term)",
    title: "White-Label Senior Next.js + FastAPI Engineering Pod for London Agency",
    description:
      "We are a 12-person UK digital agency needing reliable overflow full-stack engineering capacity under white-label NDA with weekly sprints and post-launch SLA.",
  },
  {
    platform: "fiverr",
    engagement: "project",
    region: "Australia",
    budget: "$1,800 Package",
    title: "SEO Technical Cleanup + Conversion Landing Page Rebuild",
    description:
      "Service business in Sydney needing technical SEO audit, Schema markup, mobile speed tuning, and ongoing monthly SEO retainer.",
  },
];

export default function Pillar1ListingsWorkbench({
  mode,
  proposals,
  busy,
  onNotify,
  onScoreAndDraft,
  onAutoWatchFeeds,
  onUpdateOutcome,
}: Pillar1ListingsWorkbenchProps) {
  const [watchQuery, setWatchQuery] = useState("nextjs shopify seo");
  const [watchFeedUrl, setWatchFeedUrl] = useState("");
  const [platform, setPlatform] = useState<"upwork" | "fiverr" | "freelancer" | "toptal">("upwork");
  const [engagement, setEngagement] = useState<"project" | "hourly" | "long_term">("project");
  const [region, setRegion] = useState("America");
  const [budget, setBudget] = useState("$3,500 + AMC");
  const [title, setTitle] = useState(STARTER_FEEDS[0].title);
  const [description, setDescription] = useState(STARTER_FEEDS[0].description);
  const [latestDraft, setLatestDraft] = useState<{
    fit_score: number;
    matched_service: string;
    cover_letter: string;
    amc_upsell_angle: string;
  } | null>(null);

  // Rates & AMC Packaging state
  const [hourlyRate, setHourlyRate] = useState(55);
  const [projectHours, setProjectHours] = useState(60);
  const [monthlyAmc, setMonthlyAmc] = useState(850);
  const [amcMonths, setAmcMonths] = useState(12);

  if (mode === "scorer") {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                1. Platform listing (Fiverr, Freelancing, Upwork, Toptal)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Filter Project vs Pay/Hour vs Long-Term contracts across America, Canada, Europe, Australia &amp; UK
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold bg-amber-500/15 text-amber-800 dark:text-amber-200">
              <Sparkles className="h-3.5 w-3.5" /> Gemini Fit + Claude Bid
            </span>
          </div>

          {/* Live Job Feed Auto-Watcher */}
          {onAutoWatchFeeds && (
            <div className="glass-card rounded-2xl p-3.5 space-y-2.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-900 dark:text-slate-100 inline-flex items-center gap-1.5">
                  <Radar className="h-3.5 w-3.5 text-emerald-500" /> Auto-Watch Live Contract Feeds
                </span>
                <span className="text-[11px] text-slate-500 dark:text-slate-400">Remotive · HN Jobs · Upwork RSS</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input
                  value={watchQuery}
                  onChange={(e) => setWatchQuery(e.target.value)}
                  placeholder="Keywords (e.g. shopify nextjs)"
                  className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
                />
                <input
                  value={watchFeedUrl}
                  onChange={(e) => setWatchFeedUrl(e.target.value)}
                  placeholder="Optional Upwork/Freelancer RSS URL"
                  className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
                />
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => onAutoWatchFeeds({ query: watchQuery, feed_url: watchFeedUrl })}
                className="h-9 rounded-full bg-emerald-600 hover:bg-emerald-500 text-white px-4 text-xs font-semibold"
              >
                Pull Live Jobs &amp; Queue Qualified Bids
              </button>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {(
              [
                { id: "upwork", label: "Upwork" },
                { id: "fiverr", label: "Fiverr" },
                { id: "freelancer", label: "Freelancing" },
                { id: "toptal", label: "Toptal" },
              ] as const
            ).map((pl) => (
              <button
                key={pl.id}
                type="button"
                onClick={() => setPlatform(pl.id)}
                className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold ${
                  platform === pl.id
                    ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-sm"
                    : "glass-card text-slate-700 dark:text-slate-200"
                }`}
              >
                <BrandLogo brand={pl.id} size={18} />
                <span>{pl.label}</span>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-1.5">
            {STARTER_FEEDS.map((preset, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  setPlatform(preset.platform);
                  setEngagement(preset.engagement);
                  setRegion(preset.region);
                  setBudget(preset.budget);
                  setTitle(preset.title);
                  setDescription(preset.description);
                }}
                className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold text-slate-700 dark:text-slate-200"
              >
                Load Sample: {preset.platform} ({preset.region})
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
            <GlassSelect
              value={engagement}
              onChange={(v) => setEngagement(v as typeof engagement)}
              options={[
                { value: "project", label: "Project Fixed" },
                { value: "hourly", label: "Pay Per Hour" },
                { value: "long_term", label: "Long / Part-Time" },
              ]}
            />
            <GlassSelect
              value={region}
              onChange={setRegion}
              options={[
                { value: "America", label: "America" },
                { value: "Canada", label: "Canada" },
                { value: "Europe", label: "Europe" },
                { value: "Australia", label: "Australia" },
                { value: "UK", label: "UK" },
              ]}
            />
            <input
              type="text"
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              placeholder="Budget / Rate"
              className="h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
            />
          </div>

          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Job / Brief Title"
            className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs text-slate-800 dark:text-slate-100"
          />

          <textarea
            rows={4}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Paste client job description..."
            className="w-full rounded-2xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-3 text-xs text-slate-800 dark:text-slate-100"
          />

          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              const res = await onScoreAndDraft({
                platform,
                external_id: `${platform}_${Date.now()}`,
                title,
                description: `[Engagement: ${engagement}] ${description}`,
                budget_label: budget,
                client_region: region,
              });
              setLatestDraft(res);
              onNotify("ok", `Scored ${res.fit_score}/10 (${res.matched_service}) and queued proposal.`);
            }}
            className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
          >
            Score Fit &amp; Draft AMC Proposal
          </button>

          {latestDraft && (
            <div className="glass-card rounded-2xl p-4 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  Latest Proposal Draft ({latestDraft.matched_service})
                </span>
                <span className="rounded-full px-2.5 py-0.5 font-semibold bg-emerald-500/20 text-emerald-700 dark:text-emerald-300">
                  Fit {latestDraft.fit_score}/10
                </span>
              </div>
              <p className="font-semibold text-indigo-700 dark:text-indigo-300">
                AMC Hook: {latestDraft.amc_upsell_angle}
              </p>
              <p className="whitespace-pre-wrap text-slate-700 dark:text-slate-200 leading-relaxed">
                {latestDraft.cover_letter}
              </p>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(latestDraft.cover_letter).catch(() => undefined);
                  onNotify("ok", "Copied proposal cover letter.");
                }}
                className="h-8 rounded-full glass-card px-3.5 text-[11px] font-semibold inline-flex items-center gap-1.5"
              >
                <ClipboardCopy className="h-3.5 w-3.5" /> Copy Proposal
              </button>
            </div>
          )}
        </div>

        {/* Right: Saved Proposals & Pipeline Tracker */}
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-3">
          <div>
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Platform Proposal Tracker ({proposals.length})
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              All qualified &gt;= 7/10 freelance bids queued with post-launch Tech AMC hooks
            </p>
          </div>
          <div className="space-y-3 max-h-[600px] overflow-y-auto pr-1">
            {proposals.length === 0 ? (
              <div className="glass-card rounded-2xl p-6 text-center text-xs text-slate-500 dark:text-slate-400">
                No queued proposals yet. Score any Upwork, Fiverr, Freelancer, or Toptal job on the left.
              </div>
            ) : (
              proposals.map((p) => (
                <div key={p.id} className="glass-card rounded-2xl p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-slate-100">
                      <BrandLogo brand={p.platform} size={20} />
                      {p.channel_label}
                    </span>
                    <div className="flex items-center gap-2">
                      <span className="rounded-full px-2.5 py-0.5 font-semibold bg-[#8ea9f8]/25 text-indigo-800 dark:text-indigo-200">
                        {p.intent_score}/10
                      </span>
                      <span className="rounded-full px-2.5 py-0.5 font-semibold bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                        {p.status}
                      </span>
                    </div>
                  </div>
                  <p className="font-semibold text-slate-900 dark:text-slate-100">{p.title}</p>
                  <p className="text-slate-600 dark:text-slate-300 line-clamp-3">{p.draft_text}</p>
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard?.writeText(p.draft_text).catch(() => undefined);
                        onNotify("ok", "Copied queued proposal to clipboard.");
                      }}
                      className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <ClipboardCopy className="h-3 w-3" /> Copy Cover Letter
                    </button>
                    {onUpdateOutcome && (
                      <>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => onUpdateOutcome(p.id, "sent")}
                          className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold"
                        >
                          Sent Bid
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => onUpdateOutcome(p.id, "replied")}
                          className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold"
                        >
                          Client Replied
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => onUpdateOutcome(p.id, "won")}
                          className="h-8 rounded-full bg-emerald-600 text-white px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                        >
                          <CheckCircle2 className="h-3 w-3" /> Won -&gt; CRM
                        </button>
                      </>
                    )}
                    {p.outcome && (
                      <span className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 ml-auto">
                        Outcome: {p.outcome}
                      </span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    );
  }

  // mode === "rates"
  const buildValue = hourlyRate * projectHours;
  const amcLtv = monthlyAmc * amcMonths;
  const totalContract = buildValue + amcLtv;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Project / Hour + Tech AMC Retainer Calculator
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Convert one-time Upwork/Fiverr builds into compounding 12-month AMC recurring cash flow
            </p>
          </div>
          <Calculator className="h-5 w-5 text-indigo-600 dark:text-indigo-300" />
        </div>

        <div className="grid grid-cols-2 gap-3 text-xs">
          <label className="space-y-1">
            <span className="font-semibold text-slate-600 dark:text-slate-300">Hourly Rate ($ USD)</span>
            <input
              type="number"
              min={15}
              value={hourlyRate}
              onChange={(e) => setHourlyRate(Number(e.target.value) || 0)}
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
          </label>
          <label className="space-y-1">
            <span className="font-semibold text-slate-600 dark:text-slate-300">Scoped Build Hours</span>
            <input
              type="number"
              min={1}
              value={projectHours}
              onChange={(e) => setProjectHours(Number(e.target.value) || 0)}
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
          </label>
          <label className="space-y-1">
            <span className="font-semibold text-slate-600 dark:text-slate-300">Monthly Tech AMC ($ USD)</span>
            <input
              type="number"
              min={0}
              value={monthlyAmc}
              onChange={(e) => setMonthlyAmc(Number(e.target.value) || 0)}
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
          </label>
          <label className="space-y-1">
            <span className="font-semibold text-slate-600 dark:text-slate-300">Retention Horizon (Months)</span>
            <input
              type="number"
              min={1}
              max={36}
              value={amcMonths}
              onChange={(e) => setAmcMonths(Number(e.target.value) || 1)}
              className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
          </label>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">One-Time Build</p>
            <p className="text-lg font-bold text-slate-900 dark:text-slate-100">${buildValue.toLocaleString()}</p>
          </div>
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">{amcMonths}m AMC MRR</p>
            <p className="text-lg font-bold text-indigo-600 dark:text-indigo-400">${amcLtv.toLocaleString()}</p>
          </div>
          <div className="glass-card rounded-2xl p-3">
            <p className="text-[11px] text-slate-500 dark:text-slate-400">Total LTV</p>
            <p className="text-lg font-bold text-emerald-600 dark:text-emerald-400">${totalContract.toLocaleString()}</p>
          </div>
        </div>
      </div>

      <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-3">
        <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
          Fiverr &amp; Upwork Gig Tier Blueprints
        </h2>
        {[
          {
            tier: "Basic One-Time Diagnostic",
            price: "$490 Fixed",
            copy: "Core Web Vitals speed audit, staging security hardening, and prioritized 48h fix roadmap.",
          },
          {
            tier: "Standard Next.js / Shopify Rebuild",
            price: "$2,800 Fixed",
            copy: "Full conversion landing/storefront rebuild with staging QA, analytics pixels, and 30-day warranty.",
          },
          {
            tier: "Premium + Monthly Tech AMC SLA",
            price: "$1,250 + $750/mo AMC",
            copy: "End-to-end delivery plus proactive 24/7 uptime monitoring, weekly backups, and 10h monthly sprint allocation.",
          },
        ].map((g) => (
          <div key={g.tier} className="glass-card rounded-2xl p-4 text-xs space-y-1.5">
            <div className="flex justify-between font-semibold text-slate-900 dark:text-slate-100">
              <span>{g.tier}</span>
              <span className="text-indigo-600 dark:text-indigo-300">{g.price}</span>
            </div>
            <p className="text-slate-600 dark:text-slate-300">{g.copy}</p>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard?.writeText(`${g.tier} (${g.price}): ${g.copy}`).catch(() => undefined);
                onNotify("ok", `Copied "${g.tier}" package text.`);
              }}
              className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold inline-flex items-center gap-1"
            >
              <ClipboardCopy className="h-3 w-3" /> Copy Gig Copy
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
