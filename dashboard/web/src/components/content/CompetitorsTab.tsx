"use client";

import { useCallback, useEffect, useState } from "react";
import { ClipboardPaste, ExternalLink, Plus, Radar, Search, Trash2, Video } from "lucide-react";
import { Button, EmptyState, ModalForm, Panel, SelectField, StatusPill, TextField } from "@/components/ui";
import contentApi, { type CompetitorItem, type CompetitorSuggestion, type OutlierItem } from "./contentApi";
import { errorText, Notice, PlatformAvatar, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onUseOutlierTopic: (title: string, channel: string, note: string) => void;
}

export default function CompetitorsTab({ clientId, toast, refreshKey, onChanged, onUseOutlierTopic }: Props) {
  const [competitors, setCompetitors] = useState<CompetitorItem[]>([]);
  const [outliers, setOutliers] = useState<OutlierItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [useRss, setUseRss] = useState(true);

  const [suggestOpen, setSuggestOpen] = useState(false);
  const [suggestPlatform, setSuggestPlatform] = useState("youtube");
  const [suggestTopic, setSuggestTopic] = useState("");
  const [suggestions, setSuggestions] = useState<CompetitorSuggestion[]>([]);
  const [suggestMode, setSuggestMode] = useState("");
  const [suggesting, setSuggesting] = useState(false);
  const [suggestWarnings, setSuggestWarnings] = useState<string[]>([]);

  const [addOpen, setAddOpen] = useState(false);
  const [platform, setPlatform] = useState("youtube");
  const [handle, setHandle] = useState("");
  const [profileUrl, setProfileUrl] = useState("");
  const [notes, setNotes] = useState("");

  const [pasteFor, setPasteFor] = useState<CompetitorItem | null>(null);
  const [pasteText, setPasteText] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await contentApi.competitors(clientId);
      setCompetitors(res.competitors);
      setOutliers(res.outliers);
      setError("");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const watchAll = async () => {
    setBusy(true);
    try {
      const res = await contentApi.watchCompetitors(clientId, useRss);
      toast({
        title: "Competitor check finished",
        message: res.summary,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Competitor check failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const findSuggestions = async () => {
    setSuggesting(true);
    try {
      const res = await contentApi.suggestCompetitors(clientId, { platform: suggestPlatform, topic: suggestTopic.trim(), limit: 8 });
      setSuggestions(res.suggestions);
      setSuggestMode(res.mode);
      setSuggestWarnings(res.warnings ?? []);
      if (res.suggestions.length === 0) {
        toast({ title: "No new channels found", message: res.warnings[0] || "Try a broader keyword.", tone: "waiting" });
      }
    } catch (e) {
      toast({ title: "Could not suggest channels", message: errorText(e), tone: "waiting" });
    } finally {
      setSuggesting(false);
    }
  };

  const trackSuggestion = async (s: CompetitorSuggestion) => {
    setBusy(true);
    try {
      await contentApi.addCompetitor(clientId, {
        platform: s.platform,
        profile_handle: s.profile_handle,
        profile_url: s.profile_url,
        notes: s.notes,
      });
      setSuggestions((prev) => prev.filter((item) => item.profile_handle !== s.profile_handle));
      toast({ title: `Added ${s.profile_handle}`, message: "Click Check channels to pull videos and outliers.", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not add channel", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 2xl:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)]">
      <Panel
        title="Tracked Channels"
        subtitle="Median views use each channel's last 20 videos (minimum 5 videos needed)."
        actions={
          <>
            <Button size="sm" variant="secondary" icon={Search} disabled={busy} onClick={() => setSuggestOpen((v) => !v)}>
              Find competitors
            </Button>
            <Button size="sm" icon={Plus} onClick={() => setAddOpen(true)}>
              Add channel
            </Button>
          </>
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}

        {suggestOpen && (
          <div className="mb-4 space-y-3 rounded-[24px] border border-[var(--gtm-tint-sand-line)] bg-[var(--gtm-tint-sand)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-semibold text-[var(--gtm-ink)]">Discover competitor channels automatically</p>
              {suggestMode && <StatusPill tone={suggestMode === "real" ? "done" : "waiting"} size="sm">{suggestMode === "real" ? "Live search" : "Sample"}</StatusPill>}
            </div>
            {suggestWarnings.length > 0 && (
              <Notice tone="warning">
                {suggestWarnings.map((w) => (
                  <span key={w} className="block">
                    {w}
                  </span>
                ))}
              </Notice>
            )}
            <div className="grid gap-3 sm:grid-cols-[160px_minmax(0,1fr)_auto] sm:items-end">
              <SelectField
                label="Platform"
                value={suggestPlatform}
                onChange={setSuggestPlatform}
                options={[
                  { value: "youtube", label: "YouTube" },
                  { value: "x", label: "X (Twitter)" },
                  { value: "linkedin", label: "LinkedIn" },
                  { value: "instagram", label: "Instagram" },
                  { value: "tiktok", label: "TikTok" },
                ]}
              />
              <TextField
                label="Niche / keyword (optional)"
                value={suggestTopic}
                onChange={(e) => setSuggestTopic(e.target.value)}
                placeholder="e.g. shopify agency, freelance marketplace, saas seo"
              />
              <Button size="sm" icon={Search} disabled={suggesting} onClick={() => void findSuggestions()}>
                {suggesting ? "Searching..." : "Find channels"}
              </Button>
            </div>
            {suggestions.length > 0 && (
              <ul className="space-y-2 pt-1">
                {suggestions.map((s) => (
                  <li key={`${s.platform}-${s.profile_handle}`} className="glass-card flex flex-wrap items-center justify-between gap-3 rounded-2xl p-3">
                    <div className="min-w-0 flex-[1_1_12rem]">
                      <div className="flex items-center gap-2">
                        <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{s.profile_handle}</p>
                        <StatusPill tone={s.origin === "live" ? "good" : "info"} size="sm">{s.origin === "live" ? "Live" : "Sample"}</StatusPill>
                      </div>
                      <p className="truncate text-xs text-[var(--gtm-muted)]">{s.title}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {s.profile_url && (
                        <a
                          href={s.profile_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="rounded-full border border-[var(--gtm-hairline)] px-2.5 py-1 text-xs font-medium text-[var(--gtm-ink)]"
                        >
                          Open
                        </a>
                      )}
                      <Button size="sm" icon={Plus} disabled={busy} onClick={() => void trackSuggestion(s)}>
                        Track
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--gtm-tint-blue-line)] bg-[var(--gtm-tint-blue)] px-3.5 py-2.5">
          <label className="flex items-center gap-2 text-xs font-medium text-[var(--gtm-ink)]">
            <input type="checkbox" checked={useRss} onChange={(e) => setUseRss(e.target.checked)} />
            Fetch YouTube videos via free public RSS (works for @handles &amp; UC links)
          </label>
          <Button size="sm" icon={Radar} disabled={busy || competitors.length === 0} onClick={() => void watchAll()}>
            {busy ? "Checking..." : "Check channels"}
          </Button>
        </div>

        {!loading && competitors.length === 0 ? (
          <EmptyState
            icon={Radar}
            title="No competitor channels yet"
            description="Discover competitor channels automatically or add a YouTube handle, X, LinkedIn, Instagram, or TikTok creator."
            action={{ label: "Find competitors", onClick: () => setSuggestOpen(true) }}
          />
        ) : (
          <ul className="space-y-3">
            {competitors.map((c) => (
              <li key={c.id} className="glass-card rounded-[24px] p-3.5">
                <div className="flex items-start gap-3">
                  <PlatformAvatar platform={c.platform} label={c.platform_label} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{c.profile_handle}</p>
                    <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                      {c.platform_label} · Median views: {c.median_views > 0 ? c.median_views.toLocaleString() : "Not measured yet"}
                    </p>
                    {c.notes && <p className="mt-1 break-words text-xs text-[var(--gtm-muted)]">{c.notes}</p>}
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    icon={ClipboardPaste}
                    onClick={() => {
                      setPasteFor(c);
                      setPasteText("");
                    }}
                  >
                    Paste videos
                  </Button>
                  {c.profile_url && (
                    <a
                      href={c.profile_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
                    >
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open
                    </a>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={Trash2}
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await contentApi.deleteCompetitor(clientId, c.id);
                        toast({ title: "Channel removed", tone: "info" });
                        await load();
                        onChanged();
                      } catch (e) {
                        toast({ title: "Could not remove", message: errorText(e), tone: "waiting" });
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    Remove
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel
        title="Outlier Videos (2.5x+ Median)"
        subtitle="Videos beating their own channel median by 2.5x or more, with decoded hook and format."
      >
        {outliers.length === 0 ? (
          <EmptyState
            icon={Video}
            title="No outlier videos yet"
            description="Add a channel and click Check channels to spot genuine 2.5x+ spikes."
          />
        ) : (
          <ul className="space-y-3">
            {outliers.map((o) => (
              <li key={o.id} className="glass-card rounded-[24px] p-4">
                <div className="flex flex-wrap items-start gap-3">
                  <PlatformAvatar platform={o.platform} label={o.platform_label} />
                  <div className="min-w-0 flex-1">
                    <p className="break-words text-sm font-semibold text-[var(--gtm-ink)]">{o.video_title}</p>
                    <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                      {o.profile_handle} · {o.views.toLocaleString()} views
                    </p>
                  </div>
                  <StatusPill tone="soft" size="sm">
                    {o.multiplier}x median
                  </StatusPill>
                </div>

                <div className="mt-3 space-y-1.5 rounded-[18px] border border-[var(--gtm-tint-violet-line)] bg-[var(--gtm-tint-violet)] p-3 text-xs text-[var(--gtm-ink)]">
                  <p>
                    <span className="font-semibold text-[var(--gtm-muted)]">Hook pattern: </span>
                    {o.hook_pattern}
                  </p>
                  <p>
                    <span className="font-semibold text-[var(--gtm-muted)]">Format decode: </span>
                    {o.format_notes}
                  </p>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <TruthChips origin={o.origin} aiMode={o.ai_mode} />
                  <div className="flex flex-wrap gap-2">
                    {o.video_url && (
                      <a
                        href={o.video_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
                      >
                        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Watch
                      </a>
                    )}
                    <Button
                      size="sm"
                      onClick={() =>
                        onUseOutlierTopic(
                          `Our take: ${o.video_title}`,
                          o.platform,
                          `Inspired by ${o.profile_handle} (${o.multiplier}x median): ${o.hook_pattern}`,
                        )
                      }
                    >
                      Turn into topic & script
                    </Button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <ModalForm
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add competitor channel"
        description="Watch a YouTube channel or track an Instagram, TikTok, or LinkedIn creator manually."
        submitLabel="Add channel"
        submitDisabled={busy || (!handle.trim() && !profileUrl.trim())}
        onSubmit={async () => {
          setBusy(true);
          try {
            await contentApi.addCompetitor(clientId, {
              platform,
              profile_handle: handle.trim(),
              profile_url: profileUrl.trim(),
              notes: notes.trim(),
            });
            toast({ title: "Competitor added", tone: "done" });
            setHandle("");
            setProfileUrl("");
            setNotes("");
            setAddOpen(false);
            await load();
            onChanged();
          } catch (e) {
            toast({ title: "Could not add competitor", message: errorText(e), tone: "waiting" });
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-4">
          <SelectField
            label="Platform"
            value={platform}
            onChange={setPlatform}
            options={[
              { value: "youtube", label: "YouTube" },
              { value: "instagram", label: "Instagram" },
              { value: "tiktok", label: "TikTok" },
              { value: "linkedin", label: "LinkedIn" },
              { value: "x", label: "X" },
              { value: "facebook", label: "Facebook" },
            ]}
          />
          <TextField label="Handle" value={handle} onChange={(e) => setHandle(e.target.value)} placeholder="@competitor" />
          <TextField
            label="Profile URL (optional)"
            value={profileUrl}
            onChange={(e) => setProfileUrl(e.target.value)}
            placeholder="https://www.youtube.com/@competitor"
          />
          <TextField label="Notes (optional)" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Strong short-form hooks" />
        </div>
      </ModalForm>

      <ModalForm
        open={pasteFor !== null}
        onClose={() => setPasteFor(null)}
        title={`Paste recent videos for ${pasteFor?.profile_handle ?? ""}`}
        description="Paste one video per line: link, views, title. Needs at least 5 videos to compute a median."
        submitLabel="Save videos"
        submitDisabled={busy || !pasteText.trim()}
        onSubmit={async () => {
          if (!pasteFor) return;
          setBusy(true);
          try {
            const res = await contentApi.addManualVideos(clientId, pasteFor.id, pasteText);
            toast({
              title: `Saved ${res.added} video(s)`,
              message: "Click Check channels to calculate median and outliers.",
              tone: "done",
            });
            setPasteFor(null);
            setPasteText("");
            await load();
            onChanged();
          } catch (e) {
            toast({ title: "Could not parse pasted videos", message: errorText(e), tone: "waiting" });
          } finally {
            setBusy(false);
          }
        }}
      >
        <TextField
          label="Videos (one per line: link, views, title)"
          multiline
          rows={6}
          value={pasteText}
          onChange={(e) => setPasteText(e.target.value)}
          placeholder={"https://instagram.com/p/1, 1200, Speed check before launch\nhttps://instagram.com/p/2, 9500, Why checkout drops at step 2"}
        />
      </ModalForm>
    </div>
  );
}
