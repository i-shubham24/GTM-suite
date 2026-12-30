"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, KeyRound, RefreshCw, Save, ShieldCheck } from "lucide-react";
import { Button, ModalForm, Panel, StatusPill, TextField } from "@/components/ui";
import inboundApi, {
  type InboundSettings,
  type InboundSettingsView,
  type ServiceOption,
  type TeamMemberOption,
} from "./inboundApi";
import { INQUIRY_LABELS, Notice, SELECT_CLASS, copyToClipboard, errorText, type PushToast } from "./shared";

export interface InboundSettingsPanelProps {
  clientId: string;
  toast?: PushToast;
  refreshKey?: number;
  onChanged?: () => void;
  /** When compact is true, shows SLA timers, owner/backup, and services without the full HTML embed preview. */
  compact?: boolean;
}

const DAY_LABELS: Array<{ id: number; label: string }> = [
  { id: 0, label: "Mon" },
  { id: 1, label: "Tue" },
  { id: 2, label: "Wed" },
  { id: 3, label: "Thu" },
  { id: 4, label: "Fri" },
  { id: 5, label: "Sat" },
  { id: 6, label: "Sun" },
];

/**
 * Reusable Inbound Settings Panel usable both inside the Settings & Public Form Embed tab
 * and from the main Settings view.
 */
export function InboundSettingsPanel({
  clientId,
  toast,
  refreshKey = 0,
  onChanged,
  compact = false,
}: InboundSettingsPanelProps) {
  const [view, setView] = useState<InboundSettingsView | null>(null);
  const [form, setForm] = useState<InboundSettings | null>(null);
  const [originsText, setOriginsText] = useState("");
  const [addressesText, setAddressesText] = useState("");
  const [snippet, setSnippet] = useState("");
  const [rotateConfirmOpen, setRotateConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [localMsg, setLocalMsg] = useState("");

  const notify = useCallback(
    (title: string, message?: string, tone: "done" | "waiting" | "info" = "done") => {
      if (toast) {
        toast({ title, message, tone });
      } else {
        setLocalMsg(message ? `${title}: ${message}` : title);
      }
    },
    [toast],
  );

  const load = useCallback(async () => {
    try {
      const [sView, snip] = await Promise.all([
        inboundApi.settings(clientId),
        compact ? Promise.resolve(null) : inboundApi.snippet(clientId),
      ]);
      setView(sView);
      setForm(sView.settings);
      setOriginsText((sView.settings.site_origins ?? []).join("\n"));
      setAddressesText((sView.settings.inbound_addresses ?? []).join(", "));
      if (snip) setSnippet(snip.snippet);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, compact]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const toggleService = (svcValue: string) => {
    if (!form || !view) return;
    const allIds = view.services.map((s) => s.value);
    const active = form.approved_services.length ? [...form.approved_services] : [...allIds];
    const next = active.includes(svcValue) ? active.filter((v) => v !== svcValue) : [...active, svcValue];
    setForm({ ...form, approved_services: next });
  };

  const toggleDay = (day: number) => {
    if (!form) return;
    const next = form.business_days.includes(day)
      ? form.business_days.filter((d) => d !== day)
      : [...form.business_days, day].sort((a, b) => a - b);
    setForm({ ...form, business_days: next });
  };

  const save = async () => {
    if (!form) return;
    setBusy(true);
    try {
      const siteOrigins = originsText
        .split(/\r?\n|,/)
        .map((s) => s.trim())
        .filter(Boolean);
      const inboundAddresses = addressesText
        .split(",")
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      await inboundApi.saveSettings(clientId, {
        site_origins: siteOrigins,
        reply_window_business_min: Number(form.reply_window_business_min),
        reply_window_offhours_min: Number(form.reply_window_offhours_min),
        business_hours_start: Number(form.business_hours_start),
        business_hours_end: Number(form.business_hours_end),
        business_days: form.business_days,
        timezone: form.timezone,
        approved_services: form.approved_services,
        owner_user_id: form.owner_user_id,
        backup_user_id: form.backup_user_id,
        inbound_addresses: inboundAddresses,
      });
      notify("Inbound settings saved", "Service dropdown, reply windows, and backup owner updated.");
      await load();
      onChanged?.();
    } catch (e) {
      notify("Could not save settings", errorText(e), "waiting");
    } finally {
      setBusy(false);
    }
  };

  const rotateKey = async () => {
    setBusy(true);
    try {
      await inboundApi.rotateKey(clientId);
      setRotateConfirmOpen(false);
      notify("Form key rotated", "Update the embed snippet on your website so new form submissions keep working.", "waiting");
      await load();
      onChanged?.();
    } catch (e) {
      notify("Could not rotate form key", errorText(e), "waiting");
    } finally {
      setBusy(false);
    }
  };

  if (error) {
    return <Notice tone="warning">{error}</Notice>;
  }

  if (!view || !form) {
    return <Notice>Loading inbound settings...</Notice>;
  }

  const members: TeamMemberOption[] = view.team_members ?? [];
  const allServices: ServiceOption[] = view.services ?? [];
  const enabledServices = form.approved_services.length ? form.approved_services : allServices.map((s) => s.value);

  return (
    <div className="space-y-6">
      {localMsg && <Notice>{localMsg}</Notice>}

      <Panel
        title="Reply windows, owners & service dropdown"
        subtitle="Control who gets alerted first, who takes over when a reply window is missed, and which services appear on the website form."
        actions={
          <Button size="sm" icon={Save} disabled={busy} onClick={() => void save()}>
            {busy ? "Saving..." : "Save settings"}
          </Button>
        }
      >
        <div className="grid gap-6 lg:grid-cols-12">
          {/* SLA timers & business hours */}
          <div className="space-y-4 lg:col-span-6">
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label="Business hours reply window (min)"
                type="number"
                min={1}
                max={1440}
                value={String(form.reply_window_business_min)}
                onChange={(e) => setForm({ ...form, reply_window_business_min: Number(e.target.value) || 30 })}
              />
              <TextField
                label="After-hours reply window (min)"
                type="number"
                min={1}
                max={1440}
                value={String(form.reply_window_offhours_min)}
                onChange={(e) => setForm({ ...form, reply_window_offhours_min: Number(e.target.value) || 120 })}
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <TextField
                label="Start hour (0 to 23)"
                type="number"
                min={0}
                max={23}
                value={String(form.business_hours_start)}
                onChange={(e) => setForm({ ...form, business_hours_start: Number(e.target.value) || 0 })}
              />
              <TextField
                label="End hour (1 to 24)"
                type="number"
                min={1}
                max={24}
                value={String(form.business_hours_end)}
                onChange={(e) => setForm({ ...form, business_hours_end: Number(e.target.value) || 18 })}
              />
              <TextField
                label="Time zone"
                value={form.timezone}
                onChange={(e) => setForm({ ...form, timezone: e.target.value })}
                placeholder="Asia/Kolkata"
              />
            </div>

            <div className="space-y-1.5">
              <p className="px-1 text-xs font-medium text-[var(--gtm-muted)]">Business days</p>
              <div className="flex flex-wrap gap-1.5">
                {DAY_LABELS.map((d) => {
                  const active = form.business_days.includes(d.id);
                  return (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => toggleDay(d.id)}
                      className={`h-8 rounded-full px-3 text-xs font-semibold border transition ${
                        active
                          ? "border-[var(--gtm-ink)] bg-[var(--gtm-ink)] text-white dark:bg-white dark:text-slate-950"
                          : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] text-[var(--gtm-muted)]"
                      }`}
                    >
                      {d.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Default inbound owner</label>
                <select
                  className={SELECT_CLASS}
                  value={form.owner_user_id ?? ""}
                  onChange={(e) => setForm({ ...form, owner_user_id: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">Role default (Inbound Ops)</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} ({m.team_role})
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Backup escalation owner</label>
                <select
                  className={SELECT_CLASS}
                  value={form.backup_user_id ?? ""}
                  onChange={(e) => setForm({ ...form, backup_user_id: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">Automatic backup</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name} ({m.team_role})
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Service dropdown config & origins */}
          <div className="space-y-4 lg:col-span-6">
            <div className="space-y-2">
              <p className="px-1 text-xs font-medium text-[var(--gtm-muted)]">
                Services in public form dropdown (Something else is always added and routed to a person)
              </p>
              <div className="flex flex-wrap gap-2">
                {allServices.map((s) => {
                  const active = enabledServices.includes(s.value);
                  return (
                    <button
                      key={s.value}
                      type="button"
                      onClick={() => toggleService(s.value)}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                        active
                          ? "border-[var(--gtm-ink)] bg-[var(--gtm-periwinkle)] text-slate-950"
                          : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] text-[var(--gtm-muted)]"
                      }`}
                    >
                      {active && <Check className="h-3.5 w-3.5" aria-hidden="true" />}
                      {s.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <TextField
              label="Allowed website origins (one per line)"
              multiline
              rows={3}
              value={originsText}
              onChange={(e) => setOriginsText(e.target.value)}
              placeholder="https://www.yourcompany.com"
              hint="Only websites in this list may post to your public form key."
            />

            <TextField
              label="Gmail inbound addresses (comma separated)"
              value={addressesText}
              onChange={(e) => setAddressesText(e.target.value)}
              placeholder="hello@yourcompany.com, sales@yourcompany.com"
            />
          </div>
        </div>
      </Panel>

      {!compact && (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Live Form Preview */}
          <div className="lg:col-span-5">
            <Panel
              dense
              title="Public website form preview"
              subtitle="Visitors pick a service and topic. Built-in honeypot, rate limit (5 per 10 min), and work-email check protect your queue."
              actions={
                <StatusPill tone="done" size="sm">
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  Protected
                </StatusPill>
              }
            >
              <div className="space-y-3 rounded-[22px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4 text-xs">
                <div>
                  <p className="font-semibold text-[var(--gtm-ink)]">Name & Work email</p>
                  <p className="text-[var(--gtm-muted)]">Personal domains (gmail, yahoo, outlook) are gently asked for a work email.</p>
                </div>
                <div className="space-y-1">
                  <p className="font-semibold text-[var(--gtm-ink)]">Service dropdown</p>
                  <select className={SELECT_CLASS} disabled value={view.form_options.services[0]?.value ?? ""}>
                    {view.form_options.services.map((s) => (
                      <option key={s.value} value={s.value}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1">
                  <p className="font-semibold text-[var(--gtm-ink)]">What is this about?</p>
                  <select className={SELECT_CLASS} disabled value="book_a_call">
                    {Object.entries(INQUIRY_LABELS).map(([k, label]) => (
                      <option key={k} value={k}>
                        {label}
                      </option>
                    ))}
                  </select>
                </div>
                <p className="text-[11px] text-[var(--gtm-muted)]">
                  Endpoint: <code className="break-all">{view.form_url}</code>
                </p>
              </div>
            </Panel>
          </div>

          {/* Copy-paste HTML+JS Embed Snippet */}
          <div className="lg:col-span-7">
            <Panel
              dense
              title="Website embed snippet"
              subtitle="Paste this HTML and script into any landing page. Posts as text/plain so no CORS preflight is needed."
              actions={
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    icon={KeyRound}
                    disabled={busy}
                    onClick={() => setRotateConfirmOpen(true)}
                  >
                    Rotate form key
                  </Button>
                  <Button
                    size="sm"
                    icon={Copy}
                    disabled={!snippet}
                    onClick={() =>
                      void copyToClipboard(snippet).then((ok) =>
                        notify(ok ? "Embed snippet copied" : "Could not copy snippet", undefined, ok ? "done" : "waiting"),
                      )
                    }
                  >
                    Copy snippet
                  </Button>
                </div>
              }
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between text-xs text-[var(--gtm-muted)]">
                  <span>Active form key: <code>{form.form_key}</code></span>
                  <Button size="sm" variant="ghost" icon={RefreshCw} onClick={() => void load()}>
                    Refresh
                  </Button>
                </div>
                <pre className="max-h-72 overflow-auto rounded-[20px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4 text-[11px] leading-relaxed text-[var(--gtm-ink)]">
                  <code>{snippet}</code>
                </pre>
              </div>
            </Panel>
          </div>
        </div>
      )}

      <ModalForm
        open={rotateConfirmOpen}
        onClose={() => setRotateConfirmOpen(false)}
        title="Rotate public form key?"
        description="The old form URL will stop accepting submissions right away. Replace the embed snippet on your website after rotating."
        submitLabel="Rotate key"
        submitDisabled={busy}
        onSubmit={() => void rotateKey()}
      >
        <Notice tone="warning">
          Any website page still posting to the old key will receive a 404 Form not found response.
        </Notice>
      </ModalForm>
    </div>
  );
}

export default InboundSettingsPanel;
