"use client";

import { useCallback, useEffect, useState } from "react";
import { Eye, ListChecks, Plus, Radar, RotateCw, Search, Sparkles, Trash2, Users } from "lucide-react";
import { Button, Card, EmptyState, IconCircleButton, ModalForm, Panel, SelectField, StatusPill, TextField, TINT_BG, cx } from "@/components/ui";
import communitiesApi, { type SearchQueryPreview, type WatchlistsResponse } from "@/lib/communitiesApi";
import { errorText, Notice, PlatformAvatar, timeAgo, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  onChanged: () => void;
  onRunFinder?: () => void;
  runningFinder?: boolean;
}

const EMPTY_WL = { name: "", service: "", keywords: "", negative_keywords: "for hire, hire me, homework, show hn", freshness_days: "7" };
const EMPTY_TARGET = { platform: "reddit", name: "", url: "", cadence: "daily", manual: false, globalSearch: true };

export default function WatchlistsTab({ clientId, toast, onChanged, onRunFinder, runningFinder }: Props) {
  const [data, setData] = useState<WatchlistsResponse | null>(null);
  const [error, setError] = useState("");
  const [wlOpen, setWlOpen] = useState(false);
  const [wl, setWl] = useState(EMPTY_WL);
  const [tgOpen, setTgOpen] = useState(false);
  const [tg, setTg] = useState(EMPTY_TARGET);
  const [queries, setQueries] = useState<{ count: number; within: number; list: SearchQueryPreview[] } | null>(null);
  const [budget, setBudget] = useState("");
  const [freshness, setFreshness] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const d = await communitiesApi.watchlists(clientId);
      setData(d);
      setBudget(String(d.settings.daily_query_budget));
      setFreshness(String(d.settings.freshness_days));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title: done, tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not save", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const targetType = data?.target_types.find((t) => t.id === tg.platform);

  return (
    <div className="grid gap-6 2xl:grid-cols-2">
      {error && <div className="2xl:col-span-2"><Notice tone="warning">{error}</Notice></div>}

      <Panel
        title="Watchlists"
        subtitle="Buyer phrases to search for, per service."
        actions={
          <>
            {onRunFinder && (
              <Button size="sm" icon={runningFinder ? Radar : Search} disabled={runningFinder || busy} onClick={onRunFinder}>
                {runningFinder ? "Searching..." : "Start search"}
              </Button>
            )}
            <IconCircleButton icon={Eye} label="Preview search queries" onClick={async () => {
              try {
                const q = await communitiesApi.previewQueries(clientId);
                setQueries({ count: q.count, within: q.within_budget_today, list: q.queries });
              } catch (e) {
                toast({ title: "Could not build queries", message: errorText(e), tone: "waiting" });
              }
            }} />
            <IconCircleButton icon={Plus} label="New watchlist" onClick={() => { setWl(EMPTY_WL); setWlOpen(true); }} />
          </>
        }
      >
        {data && data.watchlists.length === 0 ? (
          <EmptyState
            icon={ListChecks}
            title="No watchlists yet"
            description="Tell the Finder what buyers say when they need you. One watchlist per service works best."
            steps={["Add 3 to 8 phrases buyers use, like 'site keeps crashing'", "Add words to ignore, like 'for hire'", "Add the communities to search on the right"]}
            action={{ label: "Start from my services", onClick: () => void act(() => communitiesApi.starterWatchlists(clientId), "Starter watchlists added") }}
            secondary={<Button variant="secondary" size="sm" icon={Plus} onClick={() => setWlOpen(true)}>New watchlist</Button>}
          />
        ) : (
          <ul className="space-y-3">
            {data?.watchlists.map((w) => (
              <li key={w.id}>
                <Card padding="md" compact>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{w.name}</p>
                      <p className="mt-0.5 text-[11px] text-[var(--gtm-muted)]">
                        {w.service || "any service"} · {w.keywords.length} phrases{w.last_run_at ? ` · searched ${timeAgo(w.last_run_at)}` : " · not searched yet"}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        className="rounded-full"
                        aria-pressed={w.active}
                        onClick={() => void act(() => communitiesApi.updateWatchlist(clientId, w.id, { active: !w.active }), w.active ? "Watchlist paused" : "Watchlist on")}
                      >
                        <StatusPill tone={w.active ? "good" : "neutral"} size="sm">{w.active ? "On" : "Paused"}</StatusPill>
                      </button>
                      <IconCircleButton icon={Trash2} size="sm" label={`Delete ${w.name}`} onClick={() => {
                        if (window.confirm(`Delete the watchlist "${w.name}"? Threads already found stay.`)) void act(() => communitiesApi.deleteWatchlist(clientId, w.id), "Watchlist deleted");
                      }} />
                    </div>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {w.keywords.map((k) => (
                      <span key={k} className={cx("max-w-full break-words rounded-full px-2.5 py-1 text-[11px] text-[var(--gtm-ink)]", TINT_BG.blue)}>{k}</span>
                    ))}
                    {w.negative_keywords.map((k) => (
                      <span key={`n-${k}`} className="rounded-full border border-dashed border-[var(--gtm-coral)] bg-[var(--gtm-tint-rose)] max-w-full break-words px-2.5 py-1 text-[11px] text-[var(--gtm-muted)]">not: {k}</span>
                    ))}
                  </div>
                </Card>
              </li>
            ))}
          </ul>
        )}

        <div className={cx("mt-5 grid gap-3 rounded-[24px] p-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end", TINT_BG.sand)}>
          <TextField label="Daily search budget" type="number" min={0} value={budget} onChange={(e) => setBudget(e.target.value)} hint="Searches per day for this client." />
          <TextField label="Only threads newer than (days)" type="number" min={1} max={60} value={freshness} onChange={(e) => setFreshness(e.target.value)} />
          <Button variant="secondary" disabled={busy} onClick={() => void act(() => communitiesApi.updateSettings(clientId, { daily_query_budget: Number(budget), freshness_days: Number(freshness) }), "Settings saved")}>Save</Button>
        </div>

        {queries && (
          <div className="mt-5">
            <p className="text-xs font-semibold text-[var(--gtm-ink)]">
              {queries.count} search queries; {queries.within} fit in today&apos;s remaining budget. Exact phrases run first.
            </p>
            <ol className="mt-2 max-h-56 space-y-1 overflow-auto text-[11px] text-[var(--gtm-muted)]">
              {queries.list.slice(0, 40).map((q, i) => (
                <li key={`${q.q}-${i}`} className="break-all rounded-xl border border-[var(--gtm-hairline)] px-3 py-1.5 font-mono">{q.q}</li>
              ))}
            </ol>
          </div>
        )}
      </Panel>

      <Panel
        title="Communities"
        subtitle="Where to look. Private groups go to the manual round."
        actions={<IconCircleButton icon={Plus} label="Add a community" onClick={() => { setTg(EMPTY_TARGET); setTgOpen(true); }} />}
      >
        {data && data.targets.length === 0 ? (
          <EmptyState
            icon={Users}
            title="No communities added"
            description="Without communities the Finder searches Reddit, Quora, LinkedIn posts and Indie Hackers broadly. Add the exact places your buyers ask."
            steps={["Add subreddits like r/shopify or r/smallbusiness", "Add Facebook and LinkedIn groups you are a member of (manual round)", "Add Discord channels you joined (manual round)"]}
            action={{ label: "Add a community", onClick: () => setTgOpen(true) }}
          />
        ) : (
          <ul className="space-y-2">
            {data?.targets.map((t) => (
              <li key={t.id} className="glass-card flex items-center gap-3 rounded-full py-2 pl-2 pr-2.5">
                <PlatformAvatar platform={t.platform.replace("_group", "")} label={t.platform_label} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">
                    {t.platform === "reddit" && !t.name.startsWith("All of ") ? `r/${t.name}` : t.name}
                  </p>
                  <p className="truncate text-[11px] text-[var(--gtm-muted)]">{t.platform_label} · {t.searchable ? "searched automatically" : `manual round, ${t.cadence}`}</p>
                </div>
                <IconCircleButton icon={Trash2} size="sm" label={`Remove ${t.name}`} onClick={() => {
                  if (window.confirm(`Remove "${t.name}" from the list?`)) void act(() => communitiesApi.deleteTarget(clientId, t.id), "Community removed");
                }} />
              </li>
            ))}
          </ul>
        )}
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            icon={RotateCw}
            disabled={busy}
            onClick={() => {
              if (!window.confirm("Pause all current watchlists and start fresh ones from your services' buyer phrases? Paused watchlists keep their threads and can be switched back on.")) return;
              void act(() => communitiesApi.resetWatchlists(clientId), "Watchlists reset to your services");
            }}
          >
            Reset to my services
          </Button>
          <Button variant="ghost" size="sm" icon={Sparkles} onClick={() => void act(() => communitiesApi.starterWatchlists(clientId), "Starter watchlists added")}>
            Add watchlists from my services
          </Button>
        </div>
      </Panel>

      <ModalForm
        open={wlOpen}
        onClose={() => setWlOpen(false)}
        title="New watchlist"
        description="Phrases buyers use when they need this service. Separate with commas."
        submitLabel="Create watchlist"
        submitDisabled={busy || wl.keywords.trim().length === 0}
        onSubmit={() => {
          void act(async () => {
            await communitiesApi.createWatchlist(clientId, {
              name: wl.name,
              service: wl.service,
              keywords: wl.keywords,
              negative_keywords: wl.negative_keywords,
              freshness_days: wl.freshness_days ? Number(wl.freshness_days) : null,
            });
            setWlOpen(false);
          }, "Watchlist created");
        }}
      >
        <div className="space-y-4">
          <TextField label="Name" value={wl.name} onChange={(e) => setWl({ ...wl, name: e.target.value })} placeholder="e.g. Website maintenance buyers" editIcon />
          <SelectField
            label="Service (optional)"
            value={wl.service}
            onChange={(value) => setWl({ ...wl, service: value })}
            options={
              clientId === "assignxperts"
                ? [
                    { value: "", label: "Any service" },
                    { value: "assignx_managed", label: "AssignX Managed Freelance Delivery" },
                    { value: "dolancer_doers", label: "DoLancer Specialist Network (Doers)" },
                    { value: "gem_contracts", label: "GeM Portal & Government Contracts" },
                  ]
                : [
                    { value: "", label: "Any service" },
                    { value: "tech_amc", label: "Website & Tech AMC" },
                    { value: "white_label", label: "White-Label Agency Partner" },
                    { value: "seo_smm", label: "SEO & Social Media" },
                    { value: "perf_marketing", label: "Performance Marketing (Ads)" },
                    { value: "outbound", label: "Outbound & Lead Gen" },
                  ]
            }
          />
          <TextField label="Phrases to watch" multiline rows={3} value={wl.keywords} onChange={(e) => setWl({ ...wl, keywords: e.target.value })} placeholder="e.g. site keeps crashing, need shopify developer, wordpress hacked, looking for white label agency" />
          <TextField label="Ignore threads with" value={wl.negative_keywords} onChange={(e) => setWl({ ...wl, negative_keywords: e.target.value })} placeholder="e.g. for hire, hire me, homework, tutorial" />
          <TextField label="Only threads newer than (days, optional)" type="number" min={1} max={60} value={wl.freshness_days} onChange={(e) => setWl({ ...wl, freshness_days: e.target.value })} placeholder="7" />
        </div>
      </ModalForm>

      <ModalForm
        open={tgOpen}
        onClose={() => setTgOpen(false)}
        title="Add a community"
        description="Search globally across a platform, or narrow to one subreddit / group."
        submitLabel="Add community"
        submitDisabled={busy || ((!(targetType?.searchable !== false && tg.globalSearch)) && tg.name.trim().length === 0)}
        onSubmit={() => {
          void act(async () => {
            const isGlobal = targetType?.searchable !== false && tg.globalSearch && !tg.manual;
            await communitiesApi.createTarget(clientId, {
              platform: tg.platform,
              name: isGlobal ? "" : tg.name,
              url: isGlobal ? "" : tg.url,
              cadence: tg.cadence,
              manual: tg.manual,
            });
            setTgOpen(false);
          }, "Community added");
        }}
      >
        <div className="space-y-4">
          <SelectField
            label="Platform"
            value={tg.platform}
            onChange={(value) => setTg({ ...tg, platform: value, globalSearch: true, manual: false })}
            options={(data?.target_types ?? []).map((t) => ({
              value: t.id,
              label: `${t.label}${t.searchable ? "" : " (manual round)"}`,
            }))}
          />
          {targetType?.searchable !== false && !tg.manual && (
            <label className="flex items-center gap-2 rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-3.5 py-2.5 text-sm font-medium text-[var(--gtm-ink)]">
              <input
                type="checkbox"
                checked={tg.globalSearch}
                onChange={(e) => setTg({ ...tg, globalSearch: e.target.checked })}
              />
              Search globally across all of {targetType?.label ?? tg.platform}
            </label>
          )}
          {(!(targetType?.searchable !== false && tg.globalSearch && !tg.manual)) && (
            <>
              <TextField
                label={tg.platform === "reddit" ? "Subreddit (without r/)" : "Name"}
                value={tg.name}
                onChange={(e) => setTg({ ...tg, name: e.target.value })}
                placeholder={
                  tg.platform === "reddit"
                    ? "e.g. shopify, SaaS, smallbusiness"
                    : tg.platform === "substack"
                      ? "e.g. pragmaticengineer"
                      : "e.g. Shopify Entrepreneurs"
                }
              />
              <TextField label="Link (optional)" value={tg.url} onChange={(e) => setTg({ ...tg, url: e.target.value })} placeholder="https://" />
            </>
          )}
          {targetType && !targetType.searchable ? (
            <SelectField
              label="How often to check by hand"
              value={tg.cadence}
              onChange={(value) => setTg({ ...tg, cadence: value })}
              options={[
                { value: "4h", label: "Every 4 hours" },
                { value: "daily", label: "Daily" },
                { value: "weekly", label: "Weekly" },
              ]}
            />
          ) : (
            <label className="flex items-center gap-2 text-xs text-[var(--gtm-muted)]">
              <input
                type="checkbox"
                checked={tg.manual}
                onChange={(e) => setTg({ ...tg, manual: e.target.checked, globalSearch: e.target.checked ? false : tg.globalSearch })}
              />
              Check this one by hand instead of searching
            </label>
          )}
        </div>
      </ModalForm>
    </div>
  );
}
