"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ExternalLink, Globe, Mail, Radar, RefreshCw, Store } from "lucide-react";
import { Button, EmptyState, Panel, StatusPill, type StatusTone } from "@/components/ui";
import jobsApi, {
  type JobsSettings,
  type PlatformInfo,
  type PlatformJobSource,
  type PlatformStatus,
  type PlatformsOverview,
  type ScanSourceKey,
} from "./jobsApi";
import { errorText, Notice, PlatformAvatar, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

const STATUS_TONE: Record<PlatformStatus, StatusTone> = {
  live: "done",
  ready: "good",
  practice: "waiting",
  needs_setup: "danger",
  off: "neutral",
};

const GROUPS: { key: PlatformInfo["group"]; title: string; subtitle: string }[] = [
  { key: "marketplace", title: "Freelance marketplaces", subtitle: "Jobs come in by API or alert email; proposals are always submitted by hand." },
  { key: "job_board", title: "Job boards", subtitle: "Labelled Job board, never a marketplace. Full-time roles are filtered out." },
  { key: "talent_network", title: "Talent networks", subtitle: "Apply once; no job feed." },
  { key: "directory", title: "Directories and listings", subtitle: "No jobs: keep the listing fresh so buyers find us." },
];

const VIA_TEXT: Record<PlatformJobSource["via"], string> = {
  api: "Official API",
  public_feed: "Free public feed",
  email_alert: "Alert emails (Gmail)",
  none: "No job feed",
};

const SCAN_SOURCES: { key: ScanSourceKey; label: string }[] = [
  { key: "freelancer", label: "Freelancer.com search" },
  { key: "job_boards", label: "Job boards (Remotive, HN)" },
  { key: "upwork_api", label: "Upwork API" },
];

function SourceLine({ src }: { src: PlatformJobSource }) {
  const Icon = src.via === "email_alert" ? Mail : src.via === "none" ? Store : Globe;
  return (
    <li className="flex items-start gap-2.5 text-sm">
      <Icon aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-[var(--gtm-muted)]" />
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-1.5">
          <span className="font-semibold">{VIA_TEXT[src.via]}</span>
          {src.state !== "none" && (
            <StatusPill tone={STATUS_TONE[src.state as PlatformStatus] ?? "neutral"} size="sm">
              {src.state.replace("_", " ")}
            </StatusPill>
          )}
        </span>
        <span className="mt-0.5 block break-words text-[var(--gtm-muted)]">{src.detail}</span>
      </span>
    </li>
  );
}

function PlatformCard({ p }: { p: PlatformInfo }) {
  const [open, setOpen] = useState(false);
  return (
    <Panel
      dense
      as="h3"
      className="flex h-full flex-col"
      bodyClassName="flex flex-1 flex-col"
      title={
        <span className="flex min-w-0 items-center gap-3">
          <PlatformAvatar platform={p.key} label={p.label} />
          <span className="min-w-0">
            <span className="block truncate text-base font-semibold">{p.label}</span>
            <span className="mt-0.5 block text-xs font-normal text-[var(--gtm-muted)]">
              {p.live_jobs_recent > 0 ? `${p.live_jobs_recent} real jobs recently` : p.needs_account ? "Account needed" : "No account needed"}
            </span>
          </span>
        </span>
      }
      actions={
        <StatusPill tone={STATUS_TONE[p.status]} size="sm">
          {p.status_label}
        </StatusPill>
      }
    >
      <ul className="space-y-2">
        {p.sources.map((s, i) => (
          <SourceLine key={`${s.via}-${i}`} src={s} />
        ))}
      </ul>

      {p.next_steps.length > 0 && (
        <div className="mt-3 rounded-2xl border border-[var(--gtm-tint-blue-line)] bg-[var(--gtm-tint-blue)] px-3 py-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">Next step</p>
          <ul className="mt-1 list-disc space-y-1 break-words pl-4 text-sm">
            {p.next_steps.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      )}

      {p.notes.map((n) => (
        <p key={n} className="mt-2 text-xs text-[var(--gtm-muted)]">
          {n}
        </p>
      ))}

      <div className="mt-auto pt-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--gtm-hairline)] pt-3">
          <Button size="sm" variant="secondary" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            {open ? "Hide details" : "What it can do and setup"}
          </Button>
          {p.signup_url && (
            <a
              className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--gtm-ink)] underline-offset-2 hover:underline"
              href={p.signup_url}
              target="_blank"
              rel="noreferrer"
            >
              Open {p.label} <ExternalLink aria-hidden className="h-3.5 w-3.5" />
            </a>
          )}
        </div>
      </div>

      {open && (
        <dl className="mt-3 space-y-2 text-sm">
          <div>
            <dt className="font-semibold">We can</dt>
            <dd className="text-[var(--gtm-muted)]">{p.can}</dd>
          </div>
          <div>
            <dt className="font-semibold">We cannot</dt>
            <dd className="text-[var(--gtm-muted)]">{p.cannot}</dd>
          </div>
          <div>
            <dt className="font-semibold">Alternative</dt>
            <dd className="text-[var(--gtm-muted)]">{p.alternative}</dd>
          </div>
          <div>
            <dt className="font-semibold">Setup checklist</dt>
            <dd>
              <ol className="mt-1 list-decimal space-y-1 pl-5 text-[var(--gtm-muted)]">
                {p.setup.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
            </dd>
          </div>
        </dl>
      )}
    </Panel>
  );
}

export default function PlatformsTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [data, setData] = useState<PlatformsOverview | null>(null);
  const [settings, setSettings] = useState<JobsSettings | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [pl, st] = await Promise.all([jobsApi.platforms(clientId), jobsApi.getSettings(clientId)]);
      setData(pl);
      setSettings(st);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const saveSettings = async (patch: Parameters<typeof jobsApi.updateSettings>[1], label: string) => {
    setBusy(true);
    try {
      setSettings(await jobsApi.updateSettings(clientId, patch));
      toast({ title: label, tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not save", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const grouped = useMemo(
    () => GROUPS.map((g) => ({ ...g, items: (data?.platforms ?? []).filter((p) => p.group === g.key) })).filter((g) => g.items.length),
    [data],
  );

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      <Panel
        title="Platform support"
        subtitle={`Every platform the app supports and what it still needs. "Live" means real jobs arrived in the last ${data?.live_window_days ?? 14} days.`}
        actions={
          <Button size="sm" variant="secondary" icon={RefreshCw} disabled={busy} onClick={() => void load()}>
            Refresh
          </Button>
        }
      >
        {data ? (
          <div className="flex flex-wrap gap-2">
            {(Object.keys(data.status_labels) as PlatformStatus[]).map((s) =>
              data.totals[s] ? (
                <StatusPill key={s} tone={STATUS_TONE[s]} size="sm">
                  {data.totals[s]} {data.status_labels[s].toLowerCase()}
                </StatusPill>
              ) : null,
            )}
          </div>
        ) : (
          <p className="text-sm text-[var(--gtm-muted)]">Loading platforms...</p>
        )}

        {settings && (
          <div className="mt-4 rounded-[22px] border border-[var(--gtm-tint-sand-line)] bg-[var(--gtm-tint-sand)] p-4">
            <p className="text-sm font-semibold">Scan sources (every 30 minutes)</p>
            <p className="text-xs text-[var(--gtm-muted)]">
              Switch a source off to stop scanning it. A source that is on still needs its connection set to Real in Settings.
            </p>
            <div className="mt-2.5 flex flex-wrap items-center gap-x-5 gap-y-2.5">
              {SCAN_SOURCES.map((s) => (
                <label key={s.key} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={settings.sources?.[s.key] ?? true}
                    disabled={busy}
                    onChange={(e) =>
                      void saveSettings({ sources: { [s.key]: e.target.checked } }, `${s.label} ${e.target.checked ? "on" : "off"}`)
                    }
                  />
                  {s.label}
                </label>
              ))}
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={settings.job_board_contract_only ?? true}
                  disabled={busy}
                  onChange={(e) =>
                    void saveSettings(
                      { job_board_contract_only: e.target.checked },
                      e.target.checked ? "Job boards: contract roles only" : "Job boards: all roles",
                    )
                  }
                />
                Job boards: contract roles only
              </label>
            </div>
          </div>
        )}
      </Panel>

      {data && data.platforms.length === 0 && (
        <EmptyState icon={Radar} title="No platforms" description="The platform list is empty." />
      )}

      {grouped.map((g) => (
        <section key={g.key} aria-labelledby={`platform-group-${g.key}`} className="space-y-3">
          <div>
            <h2 id={`platform-group-${g.key}`} className="text-lg font-semibold">
              {g.title}
            </h2>
            <p className="text-sm text-[var(--gtm-muted)]">{g.subtitle}</p>
          </div>
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 2xl:grid-cols-3">
            {g.items.map((p) => (
              <PlatformCard key={p.key} p={p} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
