"use client";

import { useCallback, useEffect, useState } from "react";
import { Bookmark, CheckCircle2, ClipboardPaste, ExternalLink, Users } from "lucide-react";
import { Button, EmptyState, Panel, StatusPill, TextField } from "@/components/ui";
import communitiesApi, { type CaptureResult, type ManualRound } from "@/lib/communitiesApi";
import { errorText, Notice, PlatformAvatar, SELECT_CLASS, timeAgo, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onSetup: () => void;
}

const CAPTURE_PLATFORMS = [
  ["", "Work it out from the link"],
  ["facebook", "Facebook group"],
  ["linkedin", "LinkedIn"],
  ["quora", "Quora"],
  ["discord", "Discord"],
  ["reddit", "Reddit"],
  ["web", "Other site"],
];

export default function ManualRoundTab({ clientId, toast, refreshKey, onChanged, onSetup }: Props) {
  const [round, setRound] = useState<ManualRound | null>(null);
  const [error, setError] = useState("");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [platform, setPlatform] = useState("");
  const [targetId, setTargetId] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [last, setLast] = useState<CaptureResult | null>(null);
  const [bookmarklet, setBookmarklet] = useState("");

  const load = useCallback(async () => {
    try {
      setRound(await communitiesApi.manualRound(clientId));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const capture = async () => {
    setBusy(true);
    try {
      const res = await communitiesApi.capture(clientId, { url: url.trim(), text: text.trim(), platform, target_id: targetId ? Number(targetId) : null });
      setLast(res);
      toast({ title: res.duplicate ? "Already captured" : "Captured", message: res.message, tone: "done" });
      setUrl("");
      setText("");
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Capture failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const loadBookmarklet = async () => {
    try {
      const res = await communitiesApi.bookmarklet(clientId, window.location.origin);
      setBookmarklet(res.bookmarklet);
    } catch (e) {
      toast({ title: "Could not make the bookmarklet", message: errorText(e), tone: "waiting" });
    }
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
      <Panel
        title="Today's manual round"
        subtitle={round ? `${round.due_count} to check · ${round.checked_today} checked today · captured ${round.captured_today} today` : "Private groups search cannot reach."}
      >
        {error && <Notice tone="warning">{error}</Notice>}
        {round && round.items.length === 0 ? (
          <EmptyState
            icon={Users}
            title="No private groups in the round"
            description="Add the Facebook groups, LinkedIn groups and Discord channels you are a member of. They show up here each day with a link and a check box."
            action={{ label: "Add a group", onClick: onSetup }}
          />
        ) : (
          <ul className="space-y-2.5">
            {(round?.items ?? []).map((it) => (
              <li key={it.id} className="glass-card flex items-center gap-3 rounded-full py-2 pl-2 pr-2.5">
                <PlatformAvatar platform={it.platform.replace("_group", "")} label={it.platform_label} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{it.name}</p>
                  <p className="truncate text-[11px] text-[var(--gtm-muted)]">
                    {it.platform_label} · {it.cadence} · {it.last_checked_at ? `checked ${timeAgo(it.last_checked_at)}` : "never checked"}
                    {it.captured_today ? ` · ${it.captured_today} captured today` : ""}
                  </p>
                </div>
                {it.url && (
                  <a href={it.url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${it.name}`} className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[var(--gtm-hairline)] text-[var(--gtm-ink)]">
                    <ExternalLink className="h-4 w-4" aria-hidden="true" />
                  </a>
                )}
                {it.due ? (
                  <Button size="sm" variant="secondary" icon={CheckCircle2} onClick={async () => {
                    try {
                      await communitiesApi.markChecked(clientId, it.id);
                      toast({ title: `${it.name} checked`, tone: "done" });
                      await load();
                    } catch (e) {
                      toast({ title: "Could not save", message: errorText(e), tone: "waiting" });
                    }
                  }}>Mark checked</Button>
                ) : (
                  <StatusPill tone="done" size="sm">Done</StatusPill>
                )}
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <div className="space-y-6">
        <Panel title="Quick capture" subtitle="Paste a thread link or the post text. It gets scored and a reply is drafted.">
          <div className="space-y-3">
            <TextField label="Thread link" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
            <TextField label="Post text (paste it for groups we cannot open)" multiline rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste the question and any useful comments" />
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs font-semibold text-[var(--gtm-ink)]">
                Where is it from
                <select className={`${SELECT_CLASS} mt-1.5`} value={platform} onChange={(e) => setPlatform(e.target.value)}>
                  {CAPTURE_PLATFORMS.map(([v, l]) => (
                    <option key={v} value={v}>{l}</option>
                  ))}
                </select>
              </label>
              <label className="text-xs font-semibold text-[var(--gtm-ink)]">
                Group (optional)
                <select className={`${SELECT_CLASS} mt-1.5`} value={targetId} onChange={(e) => setTargetId(e.target.value)}>
                  <option value="">None</option>
                  {(round?.items ?? []).map((it) => (
                    <option key={it.id} value={it.id}>{it.name}</option>
                  ))}
                </select>
              </label>
            </div>
            <Button icon={ClipboardPaste} disabled={busy || (!url.trim() && !text.trim())} onClick={() => void capture()}>Capture and draft</Button>
            {last && (
              <Notice tone={last.trap ? "warning" : "info"}>
                {last.message} {last.inbox_id ? "The draft is in the Replies tab." : ""}
              </Notice>
            )}
          </div>
        </Panel>

        <Panel title="One-click capture from any page" subtitle="Add a bookmark that sends the page you are on (and any text you selected) here.">
          {bookmarklet ? (
            <div className="space-y-3 text-sm text-[var(--gtm-ink)]">
              <p>Drag this button to your bookmarks bar:</p>
              <a
                // React blocks javascript: URLs in props, so the bookmarklet is set on the element directly.
                ref={(el) => {
                  if (el && bookmarklet) el.setAttribute("href", bookmarklet);
                }}
                href="#capture-bookmarklet"
                onClick={(e) => {
                  e.preventDefault();
                  toast({ title: "Drag it to your bookmarks bar", message: "Clicking it here does nothing. Use it on a thread page.", tone: "info" });
                }}
                className="inline-flex items-center gap-2 rounded-full bg-[var(--gtm-obsidian)] px-4 py-2 text-sm font-semibold text-white dark:text-slate-950"
              >
                <Bookmark className="h-4 w-4" aria-hidden="true" /> Capture to GTM
              </a>
              <ol className="list-decimal space-y-1 pl-5 text-xs text-[var(--gtm-muted)]">
                <li>Open a Facebook, LinkedIn, Quora or Reddit thread.</li>
                <li>Select the question text (optional but better).</li>
                <li>Click the bookmark. A new tab confirms the capture.</li>
              </ol>
              <p className="text-[11px] text-[var(--gtm-muted)]">This bookmark carries your personal capture key. Do not share it.</p>
              <Button size="sm" variant="ghost" onClick={async () => {
                if (!window.confirm("Turn off every existing capture bookmark for this client? Everyone has to reinstall it.")) return;
                try {
                  await communitiesApi.rotateBookmarklet(clientId);
                  await loadBookmarklet();
                  toast({ title: "Old bookmarks turned off", message: "Install the new one.", tone: "done" });
                } catch (e) {
                  toast({ title: "Could not reset", message: errorText(e), tone: "waiting" });
                }
              }}>Turn off old bookmarks</Button>
            </div>
          ) : (
            <Button variant="secondary" icon={Bookmark} onClick={() => void loadBookmarklet()}>Get my capture bookmark</Button>
          )}
        </Panel>
      </div>
    </div>
  );
}
