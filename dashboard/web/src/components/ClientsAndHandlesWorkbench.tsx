"use client";

import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  FolderKanban,
  Plus,
  ShieldCheck,
  Trash2,
  Users,
} from "lucide-react";
import type { ClientHandleItem, ClientSettingsItem, EntityProfile } from "@/lib/types";
import { api } from "@/lib/api";
import {
  Avatar,
  Button,
  DataTable,
  EmptyState,
  IconCircleButton,
  Panel,
  StatusPill,
  TextField,
  FIELD_SURFACE,
  FOCUS_RING,
  MOTION,
  type DataColumn,
} from "@/components/ui";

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
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <Panel
          className="xl:col-span-7"
          title={`Tool Settings for ${activeEntity?.name ?? activeClientId}`}
          subtitle="Changes apply ONLY to this client workspace without affecting your other clients."
          actions={<StatusPill tone="neutral">Isolated Scope: {activeClientId}</StatusPill>}
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <TextField
              type="number"
              label="Min Buyer Score (1 to 10)"
              min={1}
              max={10}
              value={minIntent}
              hint="AI skips threads below this score."
              onChange={(e) => setMinIntent(Math.max(1, Math.min(10, Number(e.target.value) || 7)))}
            />
            <TextField
              type="number"
              label="Daily Auto-Post Limit"
              min={1}
              max={25}
              value={dailyCap}
              hint="Keeps accounts safe from spam locks."
              onChange={(e) => setDailyCap(Math.max(1, Math.min(25, Number(e.target.value) || 5)))}
            />
            <TextField
              type="number"
              label="Reply Gap (Minutes)"
              min={5}
              max={180}
              value={cooldownMins}
              hint="Minimum wait between auto posts."
              onChange={(e) => setCooldownMins(Math.max(5, Math.min(180, Number(e.target.value) || 30)))}
            />
          </div>

          <div className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <button
              type="button"
              aria-pressed={workerEnabled}
              onClick={() => setWorkerEnabled((v) => !v)}
              className={`flex items-center justify-between gap-4 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-5 text-left hover:bg-[var(--gtm-glass-strong)] ${MOTION} ${FOCUS_RING}`}
            >
              <span>
                <span className="block text-sm font-semibold text-[var(--gtm-ink)]">Background Auto-Finder Worker</span>
                <span className="mt-1 block text-xs text-[var(--gtm-muted)]">Check feeds every 15 minutes for this client</span>
              </span>
              <StatusPill tone={workerEnabled ? "done" : "neutral"}>{workerEnabled ? "On" : "Off"}</StatusPill>
            </button>

            <button
              type="button"
              aria-pressed={requireRegion}
              onClick={() => setRequireRegion((v) => !v)}
              className={`flex items-center justify-between gap-4 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-5 text-left hover:bg-[var(--gtm-glass-strong)] ${MOTION} ${FOCUS_RING}`}
            >
              <span>
                <span className="block text-sm font-semibold text-[var(--gtm-ink)]">Strict Target Region Filter</span>
                <span className="mt-1 block text-xs text-[var(--gtm-muted)]">
                  Only queue buyers matching {activeEntity?.target_regions.join(", ") || "target geos"}
                </span>
              </span>
              <StatusPill tone={requireRegion ? "done" : "neutral"}>{requireRegion ? "Strict" : "Global"}</StatusPill>
            </button>
          </div>

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
            <Button variant="secondary" icon={ExternalLink} onClick={() => onOpenKnowledgeBase(activeClientId)}>
              Edit Full Brand Voice &amp; YAML
            </Button>
            <Button
              disabled={busy}
              icon={ShieldCheck}
              onClick={() =>
                onSaveSettings({
                  min_intent_score: minIntent,
                  daily_post_cap: dailyCap,
                  cooldown_minutes: cooldownMins,
                  worker_enabled: workerEnabled,
                  require_target_region: requireRegion,
                })
              }
            >
              Save Settings for {activeEntity?.name ?? "Client"}
            </Button>
          </div>
        </Panel>

        <Panel
          className="xl:col-span-5"
          title="Active Client Brand Strategy &amp; Voice"
          subtitle={activeEntity?.name ?? activeClientId}
        >
          {activeEntity ? (
            <div className="space-y-4">
              {offerCheck && (
                <div
                  className={`rounded-2xl p-3.5 border text-xs space-y-1.5 ${
                    offerCheck.ready_for_live
                      ? "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] text-[var(--gtm-ink)]"
                      : "border-[var(--gtm-coral)] bg-[var(--gtm-glass)] text-[var(--gtm-ink)]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <StatusPill tone={offerCheck.ready_for_live ? "done" : "waiting"}>
                      {offerCheck.ready_for_live ? "Ready for live" : "Needs details"}
                    </StatusPill>
                    <span className="rounded-full border border-[var(--gtm-hairline)] px-3 py-1 text-[11px] font-semibold text-[var(--gtm-muted)]">
                      {Number(offerCheck.checks?.top_10_faq_count ?? 0)} FAQs
                    </span>
                  </div>
                  {offerCheck.missing.length > 0 && (
                    <p className="text-xs text-[var(--gtm-muted)]">{offerCheck.missing.join(" · ")}</p>
                  )}
                  {offerCheck.warnings.length > 0 && (
                    <p className="text-xs text-[var(--gtm-muted)]">{offerCheck.warnings.join(" · ")}</p>
                  )}
                </div>
              )}
              <div className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Positioning</p>
                <p className="mt-2 text-base font-semibold text-[var(--gtm-ink)]">{activeEntity.name}</p>
                <p className="mt-1 text-sm text-[var(--gtm-muted)]">{activeEntity.tagline || "Custom GTM workspace"}</p>
              </div>
              <div className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
                  Target Markets &amp; Services ({activeEntity.service_lines.length})
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {activeEntity.target_regions.map((geo) => (
                    <StatusPill key={geo} tone="neutral" size="sm">{geo}</StatusPill>
                  ))}
                </div>
                <ul className="mt-3 space-y-2 text-sm text-[var(--gtm-muted)]">
                  {activeEntity.service_lines.map((s) => (
                    <li key={s.id} className="truncate">
                      <strong className="text-[var(--gtm-ink)]">{s.name}</strong> ({s.billing_model})
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
                  AI Reply &amp; Content Voice
                </p>
                <p className="mt-3 text-sm text-[var(--gtm-ink)]">
                  Tone: {activeEntity.brand_voice?.tone || "Helpful, practical, non-spammy"}
                </p>
                <p className="mt-1 text-sm text-[var(--gtm-muted)]">
                  CTA Style: {activeEntity.brand_voice?.cta_style || "Invite conversation calmly"}
                </p>
              </div>
            </div>
          ) : null}
        </Panel>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <Panel
        title="Client workspaces"
        subtitle="Every client keeps its own handles, leads, scripts, and AI data."
        actions={
          <IconCircleButton
            icon={Plus}
            label={showCreateForm ? "Close client form" : "Add new client"}
            variant="solid"
            onClick={() => setShowCreateForm((v) => !v)}
          />
        }
      >
        {showCreateForm && (
          <form onSubmit={submitNewClient} className="mb-6 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-5">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <TextField
                required
                label="Client name"
                value={clientName}
                onChange={(e) => setClientName(e.target.value)}
                placeholder="e.g. Acme Clinic UK"
              />
              <TextField
                label="Main service"
                value={clientService}
                onChange={(e) => setClientService(e.target.value)}
                placeholder="e.g. Shopify Speed + SEO"
              />
              <TextField
                label="Website"
                value={clientWebsite}
                onChange={(e) => setClientWebsite(e.target.value)}
                placeholder="https://client.com"
              />
              <TextField
                className="sm:col-span-2"
                label="Short description"
                value={clientTagline}
                onChange={(e) => setClientTagline(e.target.value)}
                placeholder="Who they help and the promise"
              />
              <TextField
                label="Brand voice tone"
                value={clientTone}
                onChange={(e) => setClientTone(e.target.value)}
                placeholder="Helpful, peer-to-peer, practical, non-spammy"
              />
            </div>
            <div className="mt-5 grid grid-cols-1 items-end gap-4 md:grid-cols-[1fr_2fr_auto]">
              <label className="space-y-1.5 text-xs text-[var(--gtm-muted)]">
                <span className="block px-1 font-medium">Starter handle platform</span>
                <select
                  value={starterPlatform}
                  onChange={(e) => setStarterPlatform(e.target.value)}
                  aria-label="Starter handle platform"
                  className={`${FIELD_SURFACE} h-12 rounded-full px-5`}
                >
                  {PLATFORM_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </select>
              </label>
              <TextField
                label="Optional starter handle"
                value={starterHandle}
                onChange={(e) => setStarterHandle(e.target.value)}
                placeholder="@clienthandle or profile URL"
              />
              <Button type="submit" disabled={busy} className="mb-0.5">
                Create and switch workspace
              </Button>
            </div>
          </form>
        )}

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {entities.map((ent) => {
            const isSelected = ent.id === activeClientId;
            const isBuiltin = ent.id === "humble_solutions" || ent.id === "assignxperts";
            const handleCount = ent.handles?.length ?? 0;
            return (
              <div
                key={ent.id}
                className={`flex flex-col justify-between gap-4 rounded-[var(--gtm-radius-card,24px)] border p-5 transition ${
                  isSelected ? "border-[var(--gtm-ink)] bg-[var(--gtm-glass-strong)]" : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)]"
                }`}
              >
                <div className="flex items-start gap-3">
                  <Avatar name={ent.name} size="md" />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{ent.name}</h3>
                      <StatusPill tone={isSelected ? "done" : "neutral"} size="sm">{handleCount} handles</StatusPill>
                    </div>
                    <p className="mt-1 truncate text-xs text-[var(--gtm-muted)]">{ent.website_url || `${ent.id}.yaml`}</p>
                    <p className="mt-2 line-clamp-2 text-sm text-[var(--gtm-muted)]">
                      {ent.tagline || "Isolated multi-pillar GTM workspace"}
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <Button
                    variant={isSelected ? "primary" : "secondary"}
                    size="sm"
                    icon={isSelected ? CheckCircle2 : Users}
                    onClick={() => onSelectClient(ent.id)}
                  >
                    {isSelected ? "Active client" : "Switch workspace"}
                  </Button>

                  {!isBuiltin && (
                    <IconCircleButton
                      disabled={busy}
                      icon={Trash2}
                      label={`Delete ${ent.name} workspace`}
                      onClick={() => onDeleteClient(ent.id)}
                    />
                  )}
                </div>
              </div>
            );
          })}
        </div>
        {entities.length === 0 && (
          <EmptyState
            icon={FolderKanban}
            title="No client workspaces yet"
            description="Add a client workspace to manage its channels and settings."
            action={{ label: "Add new client", onClick: () => setShowCreateForm(true) }}
          />
        )}
      </Panel>

      <Panel
        title={`Handles and channels for ${activeEntity?.name ?? activeClientId}`}
        subtitle="Manage social, community, freelance, and outbound handles owned by this client."
        actions={<StatusPill tone={activeHandles.length > 0 ? "done" : "neutral"}>{activeHandles.length} connected</StatusPill>}
      >
        <form onSubmit={submitNewHandle} className="mb-6 grid grid-cols-1 items-end gap-4 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-5 md:grid-cols-2 xl:grid-cols-5">
          <label className="space-y-1.5 text-xs text-[var(--gtm-muted)]">
            <span className="block px-1 font-medium">Platform</span>
            <select
              value={handlePlatform}
              onChange={(e) => setHandlePlatform(e.target.value)}
              aria-label="Handle platform"
              className={`${FIELD_SURFACE} h-12 rounded-full px-5`}
            >
              {PLATFORM_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
          <TextField
            label="Account label"
            value={handleLabel}
            onChange={(e) => setHandleLabel(e.target.value)}
            placeholder="e.g. Founder LinkedIn"
          />
          <TextField
            required
            label="Handle or URL"
            value={handleUrl}
            onChange={(e) => setHandleUrl(e.target.value)}
            placeholder="@handle or channel URL"
          />
          <label className="space-y-1.5 text-xs text-[var(--gtm-muted)]">
            <span className="block px-1 font-medium">Publishing mode</span>
            <select
              value={handleMode}
              onChange={(e) => setHandleMode(e.target.value)}
              aria-label="Publishing mode"
              className={`${FIELD_SURFACE} h-12 rounded-full px-5`}
            >
              {PUBLISH_MODE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>
          </label>
          <Button type="submit" disabled={busy}>Add handle</Button>
        </form>

        {activeHandles.length === 0 ? (
          <EmptyState
            icon={Users}
            title="No handles added yet"
            description={`Add the first handle for ${activeEntity?.name ?? activeClientId} so scripts and queues stay mapped cleanly.`}
          />
        ) : (
          <DataTable
            caption="Client handles and publishing modes"
            rows={activeHandles}
            getRowId={(h) => String(h.id)}
            columns={[
              {
                key: "account",
                header: "Account",
                render: (h) => (
                  <div className="flex items-center gap-3">
                    <Avatar name={h.platform} size="md" />
                    <span className="min-w-0">
                      <span className="block truncate font-semibold text-[var(--gtm-ink)]">{h.account_label}</span>
                      <span className="block truncate text-xs text-[var(--gtm-muted)]">{h.handle_or_url}</span>
                    </span>
                  </div>
                ),
              },
              {
                key: "publish_mode",
                header: "Publishing mode",
                render: (h) => (
                  <StatusPill tone="neutral" size="sm">
                    {h.publish_mode === "copy_only"
                      ? "Safe 1-click copy"
                      : h.publish_mode === "postiz_queue"
                        ? "Postiz schedule"
                        : "OAuth auto-post"}
                  </StatusPill>
                ),
              },
              {
                key: "action",
                header: "",
                className: "text-right",
                render: (h) => (
                  <IconCircleButton
                    disabled={busy}
                    icon={Trash2}
                    label={`Remove ${h.account_label}`}
                    onClick={() => onRemoveHandle(h.id)}
                  />
                ),
              },
            ] satisfies DataColumn<ClientHandleItem>[]}
          />
        )}
      </Panel>
    </div>
  );
}
