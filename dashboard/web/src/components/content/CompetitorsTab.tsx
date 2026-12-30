"use client";

import { useCallback, useEffect, useState } from "react";
import { ClipboardPaste, ExternalLink, Plus, Radar, Sparkles, Trash2, Video } from "lucide-react";
import { Button, EmptyState, ModalForm, Panel, StatusPill, TextField } from "@/components/ui";
import contentApi, { type CompetitorItem, type OutlierItem } from "./contentApi";
import { errorText, Notice, PlatformAvatar, SELECT_CLASS, TruthChips, type PushToast } from "./shared";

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
  const [useRss, setUseRss] = useState(false);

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

  const addPractice = async () => {
    setBusy(true);
    try {
      const res = await contentApi.addPracticeCompetitors(clientId);
      toast({ title: `Added ${res.added.length} sample channels`, message: "Click Check channels to find 2.5x+ outliers.", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not add sample channels", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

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

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_1.5fr]">
      <Panel
        title="Tracked Channels"
        subtitle="Median views use each channel's last 20 videos (minimum 5 videos needed)."
        actions={
          <>
            <Button size="sm" variant="secondary" icon={Sparkles} disabled={busy} onClick={() => void addPractice()}>
              Load sample channels
            </Button>
            <Button size="sm" icon={Plus} onClick={() => setAddOpen(true)}>
              Add channel
            </Button>
          </>
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}

        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-3.5 py-2.5">
          <label className="flex items-center gap-2 text-xs font-medium text-[var(--gtm-ink)]">
            <input type="checkbox" checked={useRss} onChange={(e) => setUseRss(e.target.checked)} />
            Use YouTube public RSS feed (when channel UC id is in URL)
          </label>
          <Button size="sm" icon={Radar} disabled={busy || competitors.length === 0} onClick={() => void watchAll()}>
            {busy ? "Checking..." : "Check channels"}
          </Button>
        </div>

        {!loading && competitors.length === 0 ? (
          <EmptyState
            icon={Radar}
            title="No competitor channels yet"
            description="Add a YouTube handle, paste Instagram or TikTok videos, or load the recorded sample channels."
            action={{ label: "Load sample channels", onClick: () => void addPractice() }}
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
                    {c.notes && <p className="mt-1 text-xs text-[var(--gtm-muted)]">{c.notes}</p>}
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
                    <p className="text-sm font-semibold text-[var(--gtm-ink)]">{o.video_title}</p>
                    <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                      {o.profile_handle} · {o.views.toLocaleString()} views
                    </p>
                  </div>
                  <StatusPill tone="done" size="sm">
                    {o.multiplier}x median
                  </StatusPill>
                </div>

                <div className="mt-3 space-y-1.5 rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-xs text-[var(--gtm-ink)]">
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
          <label className="block text-xs font-medium text-[var(--gtm-muted)]">
            Platform
            <select className={`${SELECT_CLASS} mt-1.5`} value={platform} onChange={(e) => setPlatform(e.target.value)}>
              <option value="youtube">YouTube</option>
              <option value="instagram">Instagram</option>
              <option value="tiktok">TikTok</option>
              <option value="linkedin">LinkedIn</option>
              <option value="x">X</option>
              <option value="facebook">Facebook</option>
            </select>
          </label>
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
