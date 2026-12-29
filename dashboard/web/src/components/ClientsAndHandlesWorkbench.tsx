"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  FolderKanban,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  Users,
} from "lucide-react";
import type { ClientHandleItem, ClientSettingsItem, EntityProfile } from "@/lib/types";
import { api } from "@/lib/api";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface ClientsAndHandlesWorkbenchProps {
  mode: "projects" | "settings";
  entities: EntityProfile[];
  activeClientId: string;
  activeHandles: ClientHandleItem[];
  clientSettings: ClientSettingsItem | null;
  busy: boolean;
  onSelectClient: (entityId: string) => void;
  onCreateClient: (payload: {
    name: string;
    tagline: string;
    website_url: string;
    primary_service: string;
    brand_tone: string;
    initial_handles: Array<{ platform: string; account_label: string; handle_or_url: string; publish_mode: string }>;
  }) => Promise<void>;
  onDeleteClient: (entityId: string) => Promise<void>;
  onAddHandle: (payload: {
    platform: string;
    account_label: string;
    handle_or_url: string;
    publish_mode: string;
  }) => Promise<void>;
  onRemoveHandle: (handleId: number) => Promise<void>;
  onSaveSettings: (payload: Partial<ClientSettingsItem>) => Promise<void>;
  onOpenKnowledgeBase: (entityId: string) => void;
}

const PLATFORM_OPTIONS = [
  { value: "reddit", label: "Reddit", brand: "reddit" },
  { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
  { value: "youtube", label: "YouTube", brand: "youtube" },
  { value: "instagram", label: "Instagram", brand: "instagram" },
  { value: "tiktok", label: "TikTok", brand: "tiktok" },
  { value: "x", label: "Twitter / X", brand: "x" },
  { value: "discord", label: "Discord", brand: "discord" },
  { value: "substack", label: "Substack", brand: "substack" },
  { value: "upwork", label: "Upwork", brand: "upwork" },
  { value: "fiverr", label: "Fiverr", brand: "fiverr" },
  { value: "email", label: "Outbound Email", brand: "email" },
  { value: "gem", label: "GeM Portal", brand: "gem" },
];

const PUBLISH_MODE_OPTIONS = [
  { value: "copy_only", label: "1-Click Copy (Zero Ban Risk)" },
  { value: "postiz_queue", label: "Schedule via Postiz Queue" },
  { value: "oauth_auto", label: "Safe OAuth Auto-Post (Capped)" },
];

export default function ClientsAndHandlesWorkbench({
  mode,
  entities,
  activeClientId,
  activeHandles,
  clientSettings,
  busy,
  onSelectClient,
  onCreateClient,
  onDeleteClient,
  onAddHandle,
  onRemoveHandle,
  onSaveSettings,
  onOpenKnowledgeBase,
}: ClientsAndHandlesWorkbenchProps) {
  const activeEntity = entities.find((e) => e.id === activeClientId) ?? entities[0];
  const [offerCheck, setOfferCheck] = useState<{
    ready_for_live: boolean;
    checks: Record<string, boolean | number>;
    missing: string[];
    warnings: string[];
  } | null>(null);

  useEffect(() => {
    let active = true;
    if (!activeClientId) return;
    void api
      .getEntityOfferCheck(activeClientId)
      .then((res) => {
        if (active) setOfferCheck(res);
      })
      .catch(() => {
        if (active) setOfferCheck(null);
      });
    return () => {
      active = false;
    };
  }, [activeClientId, entities]);

  // Add client form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [clientName, setClientName] = useState("");
  const [clientTagline, setClientTagline] = useState("");
  const [clientWebsite, setClientWebsite] = useState("");
  const [clientService, setClientService] = useState("");
  const [clientTone, setClientTone] = useState("Helpful, peer-to-peer, practical, non-spammy");
  const [starterPlatform, setStarterPlatform] = useState("linkedin");
  const [starterHandle, setStarterHandle] = useState("");

  // Add handle form state
  const [handlePlatform, setHandlePlatform] = useState("reddit");
  const [handleLabel, setHandleLabel] = useState("");
  const [handleUrl, setHandleUrl] = useState("");
  const [handleMode, setHandleMode] = useState("copy_only");

  // Settings form state synced with active client
  const [minIntent, setMinIntent] = useState<number>(clientSettings?.min_intent_score ?? 7);
  const [dailyCap, setDailyCap] = useState<number>(clientSettings?.daily_post_cap ?? 5);
  const [cooldownMins, setCooldownMins] = useState<number>(clientSettings?.cooldown_minutes ?? 30);
  const [workerEnabled, setWorkerEnabled] = useState<boolean>(clientSettings?.worker_enabled ?? true);
  const [requireRegion, setRequireRegion] = useState<boolean>(clientSettings?.require_target_region ?? false);

  useEffect(() => {
    if (!clientSettings) return;
    setMinIntent(clientSettings.min_intent_score);
    setDailyCap(clientSettings.daily_post_cap);
    setCooldownMins(clientSettings.cooldown_minutes);
    setWorkerEnabled(clientSettings.worker_enabled);
    setRequireRegion(clientSettings.require_target_region);
  }, [clientSettings, activeClientId]);

  const submitNewClient = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clientName.trim()) return;
    await onCreateClient({
      name: clientName.trim(),
      tagline: clientTagline.trim(),
      website_url: clientWebsite.trim(),
      primary_service: clientService.trim() || "Tech & Growth Automation",
      brand_tone: clientTone.trim() || "Helpful, peer-to-peer, non-spammy",
      initial_handles: starterHandle.trim()
        ? [
            {
              platform: starterPlatform,
              account_label: `${clientName.trim()} ${starterPlatform}`,
              handle_or_url: starterHandle.trim(),
              publish_mode: "copy_only",
            },
          ]
        : [],
    });
    setClientName("");
    setClientTagline("");
    setClientWebsite("");
    setClientService("");
    setStarterHandle("");
    setShowCreateForm(false);
  };

  const submitNewHandle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!handleUrl.trim()) return;
    await onAddHandle({
      platform: handlePlatform,
      account_label: handleLabel.trim() || `${activeEntity?.name ?? "Client"} ${handlePlatform}`,
      handle_or_url: handleUrl.trim(),
      publish_mode: handleMode,
    });
    setHandleLabel("");
    setHandleUrl("");
  };

  if (mode === "settings") {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 sm:p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="h-10 w-10 rounded-full icon-orb flex items-center justify-center text-indigo-600 dark:text-indigo-300">
                <SlidersHorizontal className="h-4 w-4" />
              </div>
              <div>
                <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                  Tool Settings for {activeEntity?.name ?? activeClientId}
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Changes apply ONLY to this client workspace without affecting your other clients.
                </p>
              </div>
            </div>
            <span className="text-[11px] font-semibold px-3 py-1 rounded-full bg-indigo-500/15 text-indigo-700 dark:text-indigo-300">
              Isolated Scope: {activeClientId}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className="rounded-2xl glass-card p-3.5 space-y-1.5 block">
              <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                Min Buyer Score (1 to 10)
              </span>
              <input
                type="number"
                min={1}
                max={10}
                value={minIntent}
                onChange={(e) => setMinIntent(Math.max(1, Math.min(10, Number(e.target.value) || 7)))}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-sm font-semibold text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <span className="text-[10px] text-slate-500 block">AI skips threads below this score.</span>
            </label>

            <label className="rounded-2xl glass-card p-3.5 space-y-1.5 block">
              <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                Daily Auto-Post Limit
              </span>
              <input
                type="number"
                min={1}
                max={25}
                value={dailyCap}
                onChange={(e) => setDailyCap(Math.max(1, Math.min(25, Number(e.target.value) || 5)))}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-sm font-semibold text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <span className="text-[10px] text-slate-500 block">Keeps accounts safe from spam locks.</span>
            </label>

            <label className="rounded-2xl glass-card p-3.5 space-y-1.5 block">
              <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 block">
                Reply Gap (Minutes)
              </span>
              <input
                type="number"
                min={5}
                max={180}
                value={cooldownMins}
                onChange={(e) => setCooldownMins(Math.max(5, Math.min(180, Number(e.target.value) || 30)))}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-sm font-semibold text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <span className="text-[10px] text-slate-500 block">Minimum wait between auto posts.</span>
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <button
              type="button"
              onClick={() => setWorkerEnabled((v) => !v)}
              className="rounded-2xl glass-card p-4 flex items-center justify-between text-left hover:brightness-105"
            >
              <div>
                <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                  Background Auto-Finder Worker
                </p>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Check feeds every 15 minutes for this client
                </p>
              </div>
              <span
                className={`px-3 py-1 rounded-full text-[11px] font-bold ${
                  workerEnabled
                    ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                    : "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
                }`}
              >
                {workerEnabled ? "ON" : "OFF"}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setRequireRegion((v) => !v)}
              className="rounded-2xl glass-card p-4 flex items-center justify-between text-left hover:brightness-105"
            >
              <div>
                <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                  Strict Target Region Filter
                </p>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Only queue buyers matching {activeEntity?.target_regions.join(", ") || "target geos"}
                </p>
              </div>
              <span
                className={`px-3 py-1 rounded-full text-[11px] font-bold ${
                  requireRegion
                    ? "bg-indigo-500/20 text-indigo-700 dark:text-indigo-300"
                    : "bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
                }`}
              >
                {requireRegion ? "STRICT" : "GLOBAL"}
              </span>
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <button
              type="button"
              onClick={() => onOpenKnowledgeBase(activeClientId)}
              className="h-10 px-4 rounded-full icon-orb text-xs font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1.5"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Edit Full Brand Voice &amp; YAML
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() =>
                onSaveSettings({
                  min_intent_score: minIntent,
                  daily_post_cap: dailyCap,
                  cooldown_minutes: cooldownMins,
                  worker_enabled: workerEnabled,
                  require_target_region: requireRegion,
                })
              }
              className="h-10 px-5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Save Settings for {activeEntity?.name ?? "Client"}
            </button>
          </div>
        </div>

        <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 sm:p-6 space-y-4">
          <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">
            Active Client Brand Strategy &amp; Voice
          </h3>
          {activeEntity ? (
            <div className="space-y-3">
              {offerCheck && (
                <div
                  className={`rounded-2xl p-3.5 border text-xs space-y-1.5 ${
                    offerCheck.ready_for_live
                      ? "bg-emerald-500/10 border-emerald-500/25 text-emerald-800 dark:text-emerald-200"
                      : "bg-amber-500/10 border-amber-500/25 text-amber-800 dark:text-amber-200"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      Offer Check: {offerCheck.ready_for_live ? "Ready for Live" : "Needs Details"}
                    </span>
                    <span className="rounded-full px-2 py-0.5 text-[10px] font-bold bg-white/70 dark:bg-black/30">
                      {Number(offerCheck.checks?.top_10_faq_count ?? 0)} FAQs
                    </span>
                  </div>
                  {offerCheck.missing.length > 0 && (
                    <p className="text-[11px] opacity-90">{offerCheck.missing.join(" · ")}</p>
                  )}
                  {offerCheck.warnings.length > 0 && (
                    <p className="text-[11px] opacity-90">{offerCheck.warnings.join(" · ")}</p>
                  )}
                </div>
              )}
              <div className="rounded-2xl glass-card p-3.5 space-y-1">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-300">
                  Positioning
                </p>
                <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">{activeEntity.name}</p>
                <p className="text-xs text-slate-600 dark:text-slate-300">{activeEntity.tagline || "Custom GTM workspace"}</p>
              </div>
              <div className="rounded-2xl glass-card p-3.5 space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Target Markets &amp; Services ({activeEntity.service_lines.length})
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {activeEntity.target_regions.map((geo) => (
                    <span
                      key={geo}
                      className="text-[11px] px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 font-medium"
                    >
                      {geo}
                    </span>
                  ))}
                </div>
                <ul className="text-xs text-slate-600 dark:text-slate-300 space-y-1 pt-1">
                  {activeEntity.service_lines.map((s) => (
                    <li key={s.id} className="truncate">
                      · <strong className="text-slate-900 dark:text-slate-100">{s.name}</strong> ({s.billing_model})
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-2xl glass-card p-3.5 space-y-1">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  AI Reply &amp; Content Voice
                </p>
                <p className="text-xs text-slate-700 dark:text-slate-200">
                  Tone: {activeEntity.brand_voice?.tone || "Helpful, practical, non-spammy"}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-300">
                  CTA Style: {activeEntity.brand_voice?.cta_style || "Invite conversation calmly"}
                </p>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Top Client Projects Header & Creation Form */}
      <div className="glass-shell rounded-[26px] p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="h-10 w-10 rounded-full icon-orb flex items-center justify-center text-indigo-600 dark:text-indigo-300">
              <FolderKanban className="h-4 w-4" />
            </div>
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Client Workspaces (100% Isolated Projects)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Switch projects anytime just like an SEO dashboard. Every client keeps its own handles, leads, scripts, and AI data.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowCreateForm((v) => !v)}
            className="h-10 px-4 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Plus className="h-3.5 w-3.5" />
            {showCreateForm ? "Close Form" : "Add New Client"}
          </button>
        </div>

        {showCreateForm && (
          <form onSubmit={submitNewClient} className="rounded-2xl glass-card p-4 sm:p-5 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              <input
                required
                value={clientName}
                onChange={(e) => setClientName(e.target.value)}
                placeholder="Client Name (e.g. Acme Clinic UK)"
                className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <input
                value={clientService}
                onChange={(e) => setClientService(e.target.value)}
                placeholder="Main Service (e.g. Shopify Speed + SEO)"
                className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <input
                value={clientWebsite}
                onChange={(e) => setClientWebsite(e.target.value)}
                placeholder="Website (https://client.com)"
                className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <input
                value={clientTagline}
                onChange={(e) => setClientTagline(e.target.value)}
                placeholder="Short Description (who they help & promise)"
                className="sm:col-span-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <input
                value={clientTone}
                onChange={(e) => setClientTone(e.target.value)}
                placeholder="Brand Voice Tone"
                className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2.5 pt-1">
              <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                Optional Starter Handle:
              </span>
              <GlassSelect
                value={starterPlatform}
                onChange={setStarterPlatform}
                options={PLATFORM_OPTIONS}
                className="w-40"
                ariaLabel="Starter handle platform"
              />
              <input
                value={starterHandle}
                onChange={(e) => setStarterHandle(e.target.value)}
                placeholder="@clienthandle or profile URL"
                className="flex-1 min-w-[180px] rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
              />
              <button
                type="submit"
                disabled={busy}
                className="h-9 px-4 rounded-full bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-500"
              >
                Create &amp; Switch Workspace
              </button>
            </div>
          </form>
        )}

        {/* Client Cards Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {entities.map((ent) => {
            const isSelected = ent.id === activeClientId;
            const isBuiltin = ent.id === "humble_solutions" || ent.id === "assignxperts";
            const handleCount = ent.handles?.length ?? 0;
            return (
              <div
                key={ent.id}
                className={`rounded-[22px] p-4 flex flex-col justify-between gap-3 transition-all ${
                  isSelected
                    ? "glass-card ring-2 ring-[#0d0e12] dark:ring-white shadow-md"
                    : "glass-card opacity-90 hover:opacity-100"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100 truncate">
                        {ent.name}
                      </h3>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                        {ent.website_url || `${ent.id}.yaml`}
                      </p>
                    </div>
                    <span className="shrink-0 text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-700 dark:text-indigo-300">
                      {handleCount} handles
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-300 line-clamp-2">
                    {ent.tagline || "Isolated multi-pillar GTM workspace"}
                  </p>
                </div>

                <div className="flex items-center justify-between gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => onSelectClient(ent.id)}
                    className={`h-8 px-3.5 rounded-full text-xs font-semibold inline-flex items-center gap-1.5 ${
                      isSelected
                        ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                        : "icon-orb text-slate-800 dark:text-slate-200 hover:brightness-105"
                    }`}
                  >
                    {isSelected ? <CheckCircle2 className="h-3.5 w-3.5" /> : <Users className="h-3.5 w-3.5" />}
                    {isSelected ? "Active Client" : "Switch Workspace"}
                  </button>

                  {!isBuiltin && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onDeleteClient(ent.id)}
                      title="Delete custom client workspace"
                      className="h-8 w-8 rounded-full icon-orb inline-flex items-center justify-center text-rose-600 dark:text-rose-400 hover:brightness-105"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Handles Manager for Active Client */}
      <div className="glass-shell rounded-[26px] p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Handles &amp; Channels for {activeEntity?.name ?? activeClientId}
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Manage all social, community, freelance, and outbound handles owned by this client only.
            </p>
          </div>
          <span className="text-xs font-semibold px-3 py-1 rounded-full icon-orb text-slate-700 dark:text-slate-200">
            {activeHandles.length} Connected
          </span>
        </div>

        <form onSubmit={submitNewHandle} className="rounded-2xl glass-card p-3.5 grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-center">
          <div className="sm:col-span-3">
            <GlassSelect
              value={handlePlatform}
              onChange={setHandlePlatform}
              options={PLATFORM_OPTIONS}
              ariaLabel="Handle platform"
            />
          </div>
          <input
            value={handleLabel}
            onChange={(e) => setHandleLabel(e.target.value)}
            placeholder="Label (e.g. Founder LinkedIn)"
            className="sm:col-span-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
          />
          <input
            required
            value={handleUrl}
            onChange={(e) => setHandleUrl(e.target.value)}
            placeholder="@handle or channel URL"
            className="sm:col-span-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900/80 px-3 py-2 text-xs text-slate-900 dark:text-slate-100 focus:outline-none"
          />
          <div className="sm:col-span-2">
            <GlassSelect
              value={handleMode}
              onChange={setHandleMode}
              options={PUBLISH_MODE_OPTIONS}
              menuAlign="right"
              ariaLabel="Publishing mode"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="sm:col-span-1 h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold inline-flex items-center justify-center px-3"
          >
            Add
          </button>
        </form>

        {activeHandles.length === 0 ? (
          <div className="rounded-2xl glass-card p-6 text-center text-xs text-slate-500 dark:text-slate-400">
            No handles added yet for {activeEntity?.name ?? activeClientId}. Add your first handle above so scripts and queues stay mapped cleanly.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {activeHandles.map((h) => (
              <div key={h.id} className="rounded-2xl glass-card p-3.5 flex items-center justify-between gap-3">
                <div className="flex items-center gap-2.5 min-w-0">
                  <BrandLogo brand={h.platform} size={28} label={h.platform} />
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                      {h.account_label}
                    </p>
                    <p className="text-[11px] text-indigo-600 dark:text-indigo-300 truncate font-medium">
                      {h.handle_or_url}
                    </p>
                    <span className="inline-block mt-0.5 text-[10px] text-slate-500 dark:text-slate-400">
                      {h.publish_mode === "copy_only"
                        ? "Safe 1-Click Copy"
                        : h.publish_mode === "postiz_queue"
                          ? "Postiz Schedule"
                          : "OAuth Auto-Post"}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onRemoveHandle(h.id)}
                  title="Remove handle"
                  className="h-8 w-8 shrink-0 rounded-full icon-orb inline-flex items-center justify-center text-slate-500 hover:text-rose-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
