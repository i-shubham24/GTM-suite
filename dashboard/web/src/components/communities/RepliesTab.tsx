"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, ExternalLink, MessageSquareText, PenLine, RotateCw, Send, X } from "lucide-react";
import { Button, EmptyState, ModalForm, Panel, PillTabs, StatusPill, TextField, TINT_BG, cx } from "@/components/ui";
import communitiesApi, { type Reply } from "@/lib/communitiesApi";
import { copyToClipboard, errorText, Notice, PlatformAvatar, ScorePill, timeAgo, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onFindThreads: () => void;
  sendingStopped: boolean;
}

const WORD_LIMITS: Record<string, number> = { x: 50, reddit: 160, linkedin: 150, quora: 180, indiehackers: 150, hackernews: 120, stackoverflow: 180, discord: 80, facebook: 120, substack: 120 };

function words(text: string): number {
  return (text.match(/\S+/g) ?? []).length;
}

function ReplyCard({ r, clientId, toast, onChanged }: { r: Reply; clientId: string; toast: PushToast; onChanged: () => void }) {
  const [text, setText] = useState(r.reply_text);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [postOpen, setPostOpen] = useState(false);
  const [liveUrl, setLiveUrl] = useState("");
  const [postError, setPostError] = useState("");
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => setText(r.reply_text), [r.reply_text]);

  const run = async (fn: () => Promise<unknown>, done: string, msg?: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title: done, message: msg, tone: "done" });
      onChanged();
      return true;
    } catch (e) {
      toast({ title: "That did not work", message: errorText(e), tone: "waiting" });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    const ok = await copyToClipboard(text);
    try {
      await communitiesApi.copyReply(clientId, r.inbox_id); // records "copied" for the team
    } catch {
      /* copying still worked locally */
    }
    toast(ok ? { title: "Reply copied", message: "Paste it in the thread from your own account.", tone: "done" } : { title: "Could not copy", message: "Select the text and copy it by hand.", tone: "waiting" });
  };

  const limit = WORD_LIMITS[r.platform] ?? 150;
  const posted = ["sent", "replied", "won", "lost"].includes(r.status);
  const blocking = r.violations;

  return (
    <li className="glass-card min-w-0 rounded-[28px] p-4">
      <div className="flex items-start gap-3">
        <PlatformAvatar platform={r.platform} label={r.platform_label} />
        <div className="min-w-0 flex-1">
          <p className="line-clamp-2 text-sm font-semibold text-[var(--gtm-ink)]">{r.title}</p>
          <p className="mt-0.5 truncate text-[11px] text-[var(--gtm-muted)]">
            {r.platform_label}{r.community ? ` · ${r.community}` : ""} · {r.versions > 1 ? `version ${r.versions}` : "first draft"}{r.copied_at ? ` · copied ${timeAgo(r.copied_at)}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <ScorePill score={r.score} />
          {posted ? <StatusPill tone="good" size="sm">Posted</StatusPill> : r.status === "approved" ? <StatusPill tone="good" size="sm">Approved</StatusPill> : <StatusPill tone="waiting" size="sm">Post by hand</StatusPill>}
        </div>
      </div>

      <div className="mt-3">
        {editing ? (
          <TextField label="Reply" multiline rows={7} value={text} onChange={(e) => setText(e.target.value)} />
        ) : (
          <p className="whitespace-pre-line break-words rounded-[20px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3.5 text-sm leading-relaxed text-[var(--gtm-ink)]">{text}</p>
        )}
        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--gtm-muted)]">
          <span>{words(text)} / {limit} words for {r.platform_label}</span>
          <span>{text.length} characters</span>
        </div>
      </div>

      {(blocking.length > 0 || r.validator_warnings.length > 0 || r.ai_warnings.length > 0) && (
        <div className={cx("mt-3 space-y-1.5 rounded-[20px] p-3", blocking.length > 0 ? TINT_BG.rose : TINT_BG.peach)}>
          {blocking.map((v) => (
            <p key={`${v.code}-${v.message}`} className="flex items-start gap-2 text-xs text-[var(--gtm-ink)]">
              <span aria-hidden="true" className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[var(--gtm-coral)]" />
              <span><b>Fix before posting:</b> {v.message}</span>
            </p>
          ))}
          {[...r.validator_warnings, ...r.ai_warnings].map((w) => (
            <p key={w} className="flex items-start gap-2 text-xs text-[var(--gtm-muted)]">
              <span aria-hidden="true" className="mt-1 h-2 w-2 shrink-0 rounded-full border border-[var(--gtm-coral)]" />
              {w}
            </p>
          ))}
        </div>
      )}

      <div className="mt-3"><TruthChips origin={r.origin} aiMode={r.ai_mode} sendMode={r.send_mode} /></div>

      {posted ? (
        <p className="mt-3 text-xs text-[var(--gtm-muted)]">
          Posted by {r.posted_by || "a teammate"} {timeAgo(r.posted_at)}.{" "}
          {r.live_url && <a className="font-semibold text-[var(--gtm-ink)] underline" href={r.live_url} target="_blank" rel="noopener noreferrer">Open your comment</a>}
        </p>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          {editing ? (
            <>
              <Button size="sm" icon={Check} disabled={busy} onClick={async () => { if (await run(() => communitiesApi.editReply(clientId, r.inbox_id, text), "Edit saved")) setEditing(false); }}>Save edit</Button>
              <Button size="sm" variant="ghost" onClick={() => { setText(r.reply_text); setEditing(false); }}>Cancel</Button>
            </>
          ) : (
            <>
              <Button
                size="sm"
                icon={Copy}
                disabled={busy || blocking.length > 0}
                title={blocking.length > 0 ? "Fix the flagged issues before posting" : undefined}
                onClick={() => void copy()}
              >
                Copy reply
              </Button>
              {r.thread_url && (
                <a href={r.thread_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]">
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open thread
                </a>
              )}
              <Button size="sm" variant="secondary" icon={Send} onClick={() => { setPostError(""); setLiveUrl(""); setPostOpen(true); }}>Mark posted</Button>
              {r.opportunity_id && (
                <Button
                  size="sm"
                  variant="ghost"
                  icon={RotateCw}
                  disabled={busy}
                  onClick={() => {
                    if (r.edited && !window.confirm("Regenerating replaces your edited text with a new draft. Continue?")) return;
                    void run(() => communitiesApi.draft(clientId, r.opportunity_id as number, { note: "" }), "Reply regenerated");
                  }}
                >
                  {r.ai_mode === "practice" ? "Regenerate with AI" : "Regenerate"}
                </Button>
              )}
              <Button size="sm" variant="ghost" icon={PenLine} onClick={() => setEditing(true)}>Edit</Button>
              <Button size="sm" variant="ghost" onClick={() => setNoteOpen(true)}>Redraft with a note</Button>
              <Button size="sm" variant="ghost" icon={X} onClick={() => void run(() => communitiesApi.skipReply(clientId, r.inbox_id, "Not worth answering"), "Skipped")}>Skip</Button>
            </>
          )}
        </div>
      )}

      <ModalForm
        open={postOpen}
        onClose={() => setPostOpen(false)}
        title="Mark as posted"
        description="Paste the link to your live comment. We use it to check for replies after 24 and 72 hours."
        submitLabel="Save link"
        submitDisabled={busy || !/^https?:\/\//i.test(liveUrl.trim())}
        onSubmit={async () => {
          setBusy(true);
          setPostError("");
          try {
            const res = await communitiesApi.markPosted(clientId, r.inbox_id, liveUrl.trim(), text !== r.reply_text ? text : undefined);
            toast({ title: "Marked as posted", message: res.warnings[0] ?? "Reply checks are scheduled for 24 h and 72 h.", tone: "done" });
            setPostOpen(false);
            onChanged();
          } catch (e) {
            setPostError(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <TextField label="Link to your comment" value={liveUrl} onChange={(e) => setLiveUrl(e.target.value)} placeholder="https://" error={postError || undefined} hint={`On ${r.platform_label}: use the comment's share or timestamp link, not the thread link.`} />
      </ModalForm>

      <ModalForm
        open={noteOpen}
        onClose={() => setNoteOpen(false)}
        title="Redraft with a note"
        description="Say what to change. The writer keeps the thread and the rules."
        submitLabel="Redraft"
        submitDisabled={busy || note.trim().length < 3}
        onSubmit={async () => {
          if (r.opportunity_id && (await run(() => communitiesApi.draft(clientId, r.opportunity_id as number, { note }), "Redrafted"))) {
            setNote("");
            setNoteOpen(false);
          }
        }}
      >
        <TextField label="Note" multiline rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Shorter. Start with backups. Ask what host they use." />
      </ModalForm>
    </li>
  );
}

export default function RepliesTab({ clientId, toast, refreshKey, onChanged, onFindThreads, sendingStopped }: Props) {
  const [state, setState] = useState<"open" | "posted" | "skipped">("open");
  const [replies, setReplies] = useState<Reply[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setReplies((await communitiesApi.replies(clientId, state)).replies);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, state]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  return (
    <Panel
      title="Replies"
      subtitle="Copy, post from your own account, then paste the comment link."
      center={
        <PillTabs
          label="Reply filter"
          size="sm"
          active={state}
          onChange={(id) => setState(id as "open" | "posted" | "skipped")}
          tabs={[
            { id: "open", label: "To post" },
            { id: "posted", label: "Posted" },
            { id: "skipped", label: "Skipped" },
          ]}
        />
      }
    >
      {sendingStopped && <div className="mb-4"><Notice tone="warning">Sending is stopped or Communities is paused. Do not post replies until it is turned back on.</Notice></div>}
      {error && <Notice tone="warning">{error}</Notice>}
      {replies && replies.length === 0 ? (
        <EmptyState
          icon={MessageSquareText}
          title={state === "open" ? "No replies waiting" : state === "posted" ? "Nothing posted yet" : "Nothing skipped"}
          description={state === "open" ? "Drafts appear here when the Finder finds a thread worth answering, or when you capture one by hand." : "Posted replies show here with their live links."}
          action={state === "open" ? { label: "Look at found threads", onClick: onFindThreads } : undefined}
        />
      ) : (
        <ul className="grid gap-4 2xl:grid-cols-2">
          {(replies ?? []).map((r) => (
            <ReplyCard key={r.inbox_id} r={r} clientId={clientId} toast={toast} onChanged={() => { void load(); onChanged(); }} />
          ))}
        </ul>
      )}
    </Panel>
  );
}
