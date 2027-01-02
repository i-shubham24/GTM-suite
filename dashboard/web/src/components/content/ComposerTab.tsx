"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Calendar, Eye, FileText, Plus, Save, Send, Sparkles } from "lucide-react";
import {
  AccountPicker,
  Button,
  CharCounter,
  ComposerBlock,
  ModalForm,
  Panel,
  PreviewCard,
  SelectField,
  StatusPill,
  TextField,
  type ComposerAccount,
  type Platform,
} from "@/components/ui";
import contentApi, {
  type ComposePayload,
  type ContentAccount,
  type ContentPlatform,
  type ContentScript,
  type ContentTopic,
  type ScheduleItem,
  type TelegramPreviewResponse,
  type VideoBuild,
  type WrittenPost,
} from "./contentApi";
import { errorText, Notice, SELECT_CLASS, stripDashes, type PushToast } from "./shared";

export interface ComposerSeed {
  topic?: ContentTopic | null;
  script?: ContentScript | null;
  video?: VideoBuild | null;
  post?: WrittenPost | null;
  schedule?: ScheduleItem | null;
  planItem?: { day: string; platform: string; topic: string; caption: string } | null;
}

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  seed: ComposerSeed | null;
  onChanged: () => void;
  onScheduled: () => void;
}

function defaultFutureLocal(): string {
  const d = new Date(Date.now() + 24 * 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function toLocalInput(iso: string): string {
  if (!iso) return defaultFutureLocal();
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return defaultFutureLocal();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function ComposerTab({ clientId, toast, refreshKey, seed, onChanged, onScheduled }: Props) {
  const [accounts, setAccounts] = useState<ContentAccount[]>([]);
  const [videos, setVideos] = useState<VideoBuild[]>([]);
  const [topics, setTopics] = useState<ContentTopic[]>([]);
  const [posts, setPosts] = useState<WrittenPost[]>([]);

  const [scheduleId, setScheduleId] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [variants, setVariants] = useState<Record<string, string>>({});
  const [thread, setThread] = useState<string[]>([]);
  const [tagsText, setTagsText] = useState("");
  const [repeat, setRepeat] = useState<"none" | "daily" | "weekly" | "monthly">("none");
  const [scheduledLocal, setScheduledLocal] = useState<string>(defaultFutureLocal);
  const [renderJobId, setRenderJobId] = useState<number | null>(null);
  const [sourceDraftId, setSourceDraftId] = useState<number | null>(null);

  const [mediaOpen, setMediaOpen] = useState(false);
  const [acctOpen, setAcctOpen] = useState(false);
  const [newPlatform, setNewPlatform] = useState<ContentPlatform>("linkedin");
  const [newHandle, setNewHandle] = useState("");
  const [newLabel, setNewLabel] = useState("");

  const [writeKind, setWriteKind] = useState("linkedin_post");
  const [writeTopicId, setWriteTopicId] = useState("");
  const [issues, setIssues] = useState<string[]>([]);
  const [tgPreview, setTgPreview] = useState<TelegramPreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [aRes, vRes, tRes, pRes] = await Promise.all([
        contentApi.accounts(clientId),
        contentApi.videos(clientId),
        contentApi.topics(clientId),
        contentApi.posts(clientId),
      ]);
      setAccounts(aRes.accounts);
      setVideos(vRes.videos);
      setTopics(tRes.topics);
      setPosts(pRes.posts);
      if (aRes.accounts.length > 0 && selectedIds.length === 0) {
        setSelectedIds([String(aRes.accounts[0].id)]);
      }
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, selectedIds.length]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  useEffect(() => {
    if (seed) return;
    try {
      const raw = window.sessionStorage.getItem(`gtm_composer_${clientId}`);
      if (!raw) return;
      const saved = JSON.parse(raw) as { title?: string; text?: string; thread?: string[]; variants?: Record<string, string>; tagsText?: string };
      if (saved.title !== undefined) setTitle(saved.title);
      if (saved.text !== undefined) setText(saved.text);
      if (Array.isArray(saved.thread)) setThread(saved.thread);
      if (saved.variants) setVariants(saved.variants);
      if (saved.tagsText !== undefined) setTagsText(saved.tagsText);
    } catch {
      // ignore storage errors
    }
  }, [clientId, seed]);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(
        `gtm_composer_${clientId}`,
        JSON.stringify({ title, text, thread, variants, tagsText }),
      );
    } catch {
      // ignore storage errors
    }
  }, [clientId, title, text, thread, variants, tagsText]);

  useEffect(() => {
    if (!writeTopicId && topics.length > 0) {
      const picked = topics.find((t) => t.status === "picked") ?? topics[0];
      setWriteTopicId(String(picked.id));
    }
  }, [topics, writeTopicId]);

  useEffect(() => {
    if (!seed) return;
    if (seed.schedule) {
      const s = seed.schedule;
      setScheduleId(s.id);
      setTitle(s.title);
      setSelectedIds((s.compose.account_ids ?? []).map(String));
      setText(s.compose.text ?? "");
      setVariants(s.compose.variants ?? {});
      setThread(s.compose.thread ?? []);
      setTagsText((s.compose.tags ?? []).join(", "));
      setRepeat(s.compose.repeat ?? "none");
      setScheduledLocal(toLocalInput(s.compose.scheduled_for || s.scheduled_for));
      setRenderJobId(s.compose.media?.render_job_id ?? null);
      setSourceDraftId(s.compose.source_draft_id ?? null);
      setIssues(s.issues ?? []);
      return;
    }
    if (seed.post) {
      setScheduleId(null);
      setTitle(seed.post.topic);
      setText(seed.post.blocks[0] ?? "");
      setThread(seed.post.blocks.slice(1));
      setSourceDraftId(seed.post.id);
      setRenderJobId(null);
      return;
    }
    if (seed.script) {
      setScheduleId(null);
      setTitle(seed.script.best_hook || seed.script.topic);
      setText(seed.script.script_text);
      setSourceDraftId(seed.script.id);
      setRenderJobId(seed.video?.id ?? null);
      return;
    }
    if (seed.planItem) {
      setScheduleId(null);
      setTitle(`${seed.planItem.day}: ${seed.planItem.topic}`);
      setText(seed.planItem.caption);
      setVariants({ [seed.planItem.platform]: seed.planItem.caption });
      setThread([]);
      setRenderJobId(null);
      return;
    }
    if (seed.topic) {
      setWriteTopicId(String(seed.topic.id));
      setTitle(seed.topic.topic);
    }
  }, [seed]);

  const pickerAccounts: ComposerAccount[] = useMemo(
    () =>
      accounts.map((a) => ({
        id: String(a.id),
        name: a.label || a.handle,
        platform: a.platform as Platform,
        group: clientId,
      })),
    [accounts, clientId],
  );

  const selectedAccounts = useMemo(
    () => accounts.filter((a) => selectedIds.includes(String(a.id))),
    [accounts, selectedIds],
  );

  const selectedPlatforms = useMemo(
    () => Array.from(new Set(selectedAccounts.map((a) => a.platform))) as Platform[],
    [selectedAccounts],
  );

  const tags = useMemo(
    () =>
      tagsText
        .split(",")
        .map((t) => t.trim().replace(/^#/, ""))
        .filter(Boolean),
    [tagsText],
  );

  const buildPayload = (): ComposePayload => {
    const dt = scheduledLocal ? new Date(scheduledLocal) : null;
    const scheduledIso = dt && !Number.isNaN(dt.getTime()) ? dt.toISOString() : "";
    return {
      title: stripDashes(title.trim()),
      account_ids: selectedIds.map(Number),
      text: stripDashes(text),
      variants: Object.fromEntries(
        Object.entries(variants)
          .filter(([, v]) => v.trim())
          .map(([k, v]) => [k, stripDashes(v)]),
      ),
      thread: thread.map((b) => stripDashes(b)).filter((b) => b.trim()),
      tags,
      repeat,
      scheduled_for: scheduledIso,
      media: renderJobId ? { render_job_id: renderJobId, paths: [] } : { paths: [] },
      source_draft_id: sourceDraftId,
    };
  };

  const handleSaveDraft = async (): Promise<ScheduleItem | null> => {
    setBusy(true);
    try {
      const saved = await contentApi.saveDraft(clientId, buildPayload(), scheduleId ?? undefined);
      setScheduleId(saved.id);
      setIssues(saved.issues ?? []);
      toast({
        title: "Draft saved",
        message: saved.issues.length ? `${saved.issues.length} check(s) to fix before scheduling.` : "Ready to schedule.",
        tone: saved.issues.length ? "waiting" : "done",
      });
      onChanged();
      return saved;
    } catch (e) {
      toast({ title: "Could not save draft", message: errorText(e), tone: "waiting" });
      return null;
    } finally {
      setBusy(false);
    }
  };

  const handleSchedule = async () => {
    setBusy(true);
    try {
      const saved = await contentApi.saveDraft(clientId, buildPayload(), scheduleId ?? undefined);
      setScheduleId(saved.id);
      const res = await contentApi.requestApproval(clientId, saved.id);
      if (!res.ok) {
        setIssues(res.issues);
        toast({ title: "Fix checks before scheduling", message: res.issues[0], tone: "waiting" });
        return;
      }
      setIssues([]);
      toast({
        title: "Sent to approval",
        message: "Waiting for one-tap approval in Schedule & results and Telegram.",
        tone: "done",
      });
      onChanged();
      onScheduled();
    } catch (e) {
      toast({ title: "Schedule failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const handleBuildWrittenPost = async () => {
    if (!writeTopicId) return;
    setBusy(true);
    try {
      const p = await contentApi.buildPost(clientId, { kind: writeKind, topic_id: Number(writeTopicId) });
      setScheduleId(null);
      setTitle(p.topic);
      setText(p.blocks[0] ?? "");
      setThread(p.blocks.slice(1));
      setSourceDraftId(p.id);
      toast({
        title: p.status === "blocked" ? "Post flagged by fact check" : p.ai_mode === "real" ? "Written post loaded" : "Template post, not AI",
        message:
          p.status === "blocked"
            ? "Edit flagged claims before scheduling."
            : p.warnings?.[0] || "Loaded into the composer below.",
        tone: p.status === "blocked" || p.ai_mode !== "real" ? "waiting" : "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not draft post", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewTelegram = async () => {
    setBusy(true);
    try {
      const saved = scheduleId ? { id: scheduleId } : await contentApi.saveDraft(clientId, buildPayload());
      setScheduleId(saved.id);
      setTgPreview(await contentApi.telegramPreview(clientId, saved.id));
    } catch (e) {
      toast({ title: "Could not build Telegram preview", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const textForPlatform = (platform: string) => {
    const joined = thread.length > 0 ? [text, ...thread].filter((b) => b.trim()).join("\n\n---\n\n") : text;
    const base = variants[platform]?.trim() ? variants[platform] : joined;
    if (tags.length === 0) return base;
    const tagLine = tags.map((t) => `#${t}`).join(" ");
    return base ? `${base}\n\n${tagLine}` : tagLine;
  };

  const attachedBuild = videos.find((v) => v.id === renderJobId) ?? null;

  return (
    <div className="space-y-6">
      <Panel
        title="Written Posts Quick Draft"
        tone="sand"
        subtitle="Draft a post from a topic, then edit it below."
      >
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_200px_auto] md:items-end">
          <SelectField
            label="Topic"
            value={writeTopicId}
            onChange={setWriteTopicId}
            options={[
              { value: "", label: "Select a topic..." },
              ...topics.map((t) => ({ value: String(t.id), label: t.topic })),
            ]}
          />
          <SelectField
            label="Post format"
            value={writeKind}
            onChange={setWriteKind}
            options={[
              { value: "linkedin_post", label: "LinkedIn post" },
              { value: "x_thread", label: "X thread" },
              { value: "carousel", label: "Carousel slides" },
              { value: "facebook_post", label: "Facebook post" },
            ]}
          />
          <Button icon={Sparkles} disabled={busy || !writeTopicId} onClick={() => void handleBuildWrittenPost()}>
            Generate post into Composer
          </Button>
        </div>

        {posts.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2">
            {posts.slice(0, 4).map((p) => (
              <Button
                key={p.id}
                size="sm"
                variant="secondary"
                icon={FileText}
                onClick={() => {
                  setScheduleId(null);
                  setTitle(p.topic);
                  setText(p.blocks[0] ?? "");
                  setThread(p.blocks.slice(1));
                  setSourceDraftId(p.id);
                }}
              >
                Load {p.platform_label} ({p.kind.replace("_", " ")})
              </Button>
            ))}
          </div>
        )}
      </Panel>

      <div className="grid gap-6 2xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <Panel
          title="Multi-Platform Composer"
          subtitle="Write once, tweak per platform, then schedule."
          actions={
            <Button size="sm" variant="secondary" icon={Plus} onClick={() => setAcctOpen(true)}>
              Add account
            </Button>
          }
        >
          {error && <Notice tone="warning">{error}</Notice>}
          {issues.length > 0 && (
            <div className="mb-4">
              <Notice tone="warning">
                <p className="text-xs font-semibold">Checks to fix before scheduling:</p>
                <ul className="mt-1 list-disc pl-4 text-xs">
                  {issues.map((iss) => (
                    <li key={iss}>{iss}</li>
                  ))}
                </ul>
              </Notice>
            </div>
          )}

          <div className="space-y-4">
            <TextField
              label="Post title (internal)"
              editIcon
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Checkout speed checklist"
            />

            {accounts.length === 0 ? (
              <Notice tone="warning">
                No social accounts added for this client yet. Click Add account to connect LinkedIn, X, YouTube, Instagram, TikTok, or Facebook.
              </Notice>
            ) : (
              <AccountPicker accounts={pickerAccounts} selected={selectedIds} onChange={setSelectedIds} />
            )}

            <ComposerBlock
              value={text}
              onChange={setText}
              platforms={selectedPlatforms}
              onInsertMedia={() => setMediaOpen(true)}
            />

            {attachedBuild && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--gtm-tint-mint-line)] bg-[var(--gtm-tint-mint)] px-3.5 py-2.5 text-xs">
                <span className="min-w-0 break-words text-[var(--gtm-ink)]">
                  Attached video build: <b>{attachedBuild.title}</b> ({attachedBuild.publishable ? "publishable" : attachedBuild.status.replace(/_/g, " ")})
                </span>
                <Button size="sm" variant="ghost" onClick={() => setRenderJobId(null)}>
                  Remove video
                </Button>
              </div>
            )}

            {selectedPlatforms.length > 0 && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-[var(--gtm-muted)]">Per-platform variants (optional)</p>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedPlatforms.map((plat) => (
                      <Button
                        key={plat}
                        size="sm"
                        variant={variants[plat] !== undefined ? "secondary" : "ghost"}
                        onClick={() =>
                          setVariants((prev) =>
                            prev[plat] !== undefined
                              ? Object.fromEntries(Object.entries(prev).filter(([k]) => k !== plat))
                              : { ...prev, [plat]: text },
                          )
                        }
                      >
                        {variants[plat] !== undefined ? `Hide ${plat} override` : `Custom ${plat} text`}
                      </Button>
                    ))}
                  </div>
                </div>

                {Object.entries(variants).map(([plat, val]) => (
                  <div key={plat} className="space-y-1">
                    <p className="px-1 text-xs font-medium text-[var(--gtm-muted)]">Custom text for {plat}</p>
                    <ComposerBlock
                      value={val}
                      onChange={(next) => setVariants((prev) => ({ ...prev, [plat]: next }))}
                      platforms={[plat as Platform]}
                      rows={3}
                      onInsertMedia={() => setMediaOpen(true)}
                      onRemove={() =>
                        setVariants((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => k !== plat)))
                      }
                    />
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold text-[var(--gtm-muted)]">Thread / Follow-up comment blocks ({thread.length})</p>
                <Button size="sm" variant="ghost" icon={Plus} onClick={() => setThread((prev) => [...prev, ""])}>
                  Add block
                </Button>
              </div>
              {thread.map((blk, idx) => (
                <ComposerBlock
                  key={idx}
                  value={blk}
                  onChange={(next) => setThread((prev) => prev.map((x, i) => (i === idx ? next : x)))}
                  platforms={selectedPlatforms}
                  rows={3}
                  placeholder={`Follow-up block ${idx + 2}...`}
                  onInsertMedia={() => setMediaOpen(true)}
                  onRemove={() => setThread((prev) => prev.filter((_, i) => i !== idx))}
                />
              ))}
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <TextField
                label="Tags (comma separated)"
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                placeholder="shopify, speed, ops"
              />
              <SelectField
                label="Repeat"
                value={repeat}
                onChange={(v) => setRepeat(v as typeof repeat)}
                options={[
                  { value: "none", label: "One-time" },
                  { value: "daily", label: "Daily" },
                  { value: "weekly", label: "Weekly" },
                  { value: "monthly", label: "Monthly" },
                ]}
              />
              <label className="block text-xs font-medium text-[var(--gtm-muted)]">
                Schedule time
                <input
                  type="datetime-local"
                  value={scheduledLocal}
                  onChange={(e) => setScheduledLocal(e.target.value)}
                  className={`${SELECT_CLASS} mt-1.5`}
                />
              </label>
            </div>

            {selectedPlatforms.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-3.5 py-2.5">
                <span className="text-xs font-medium text-[var(--gtm-muted)]">Per-platform counts:</span>
                {selectedPlatforms.map((plat) => (
                  <CharCounter key={plat} platform={plat} count={Array.from(textForPlatform(plat)).length} />
                ))}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
              <Button variant="ghost" size="sm" icon={Eye} disabled={busy} onClick={() => void handlePreviewTelegram()}>
                Preview Telegram card
              </Button>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" icon={Save} disabled={busy} onClick={() => void handleSaveDraft()}>
                  Save draft
                </Button>
                <Button icon={Calendar} disabled={busy || selectedIds.length === 0} onClick={() => void handleSchedule()}>
                  {busy ? "Checking..." : "Schedule"}
                </Button>
              </div>
            </div>
          </div>
        </Panel>

        <Panel tone="blue" title="Live Post Previews" subtitle="Shows exactly what will go to each selected account.">
          {selectedAccounts.length === 0 ? (
            <Notice>Pick one or more accounts to see live previews.</Notice>
          ) : (
            <div className="space-y-4">
              {selectedAccounts.map((acc) => (
                <PreviewCard
                  key={acc.id}
                  platform={acc.platform as Platform}
                  accountName={acc.label || acc.handle}
                  handle={acc.handle}
                  text={textForPlatform(acc.platform)}
                  timeLabel={scheduledLocal ? new Date(scheduledLocal).toLocaleString() : "Draft"}
                  mediaCount={renderJobId ? 1 : 0}
                />
              ))}
            </div>
          )}
        </Panel>
      </div>

      <ModalForm
        open={acctOpen}
        onClose={() => setAcctOpen(false)}
        title="Add social account"
        description="Accounts are scoped to this client and published via Postiz after approval."
        submitLabel="Add account"
        submitDisabled={busy || !newHandle.trim()}
        onSubmit={async () => {
          setBusy(true);
          try {
            const added = await contentApi.addAccount(clientId, {
              platform: newPlatform,
              handle: newHandle.trim(),
              label: newLabel.trim(),
            });
            setSelectedIds((prev) => Array.from(new Set([...prev, String(added.id)])));
            setNewHandle("");
            setNewLabel("");
            setAcctOpen(false);
            toast({ title: "Account added", tone: "done" });
            await load();
            onChanged();
          } catch (e) {
            toast({ title: "Could not add account", message: errorText(e), tone: "waiting" });
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-4">
          <SelectField
            label="Platform"
            value={newPlatform}
            onChange={(v) => setNewPlatform(v as ContentPlatform)}
            options={[
              { value: "linkedin", label: "LinkedIn" },
              { value: "youtube", label: "YouTube" },
              { value: "instagram", label: "Instagram" },
              { value: "tiktok", label: "TikTok" },
              { value: "x", label: "X" },
              { value: "facebook", label: "Facebook" },
            ]}
          />
          <TextField
            label="Handle or profile URL"
            value={newHandle}
            onChange={(e) => setNewHandle(e.target.value)}
            placeholder={clientId === "assignxperts" ? "@assignxperts" : "@yourhandle"}
          />
          <TextField
            label="Display label (optional)"
            value={newLabel}
            onChange={(e) => setNewLabel(e.target.value)}
            placeholder={clientId === "assignxperts" ? "AssignXperts LinkedIn" : "Company LinkedIn"}
          />
        </div>
      </ModalForm>

      <ModalForm
        open={mediaOpen}
        onClose={() => setMediaOpen(false)}
        title="Attach a video build"
        description="Choose a video build from Scripts & Video to attach to this post."
        submitLabel="Done"
        onSubmit={() => setMediaOpen(false)}
      >
        {videos.length === 0 ? (
          <Notice>No video builds exist yet. Create one in Scripts & Video first.</Notice>
        ) : (
          <ul className="space-y-2">
            {videos.map((v) => (
              <li key={v.id}>
                <button
                  type="button"
                  onClick={() => {
                    setRenderJobId(v.id);
                    setMediaOpen(false);
                  }}
                  className="flex w-full items-center justify-between gap-3 rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-left hover:bg-[var(--gtm-glass-strong)]"
                >
                  <div className="min-w-0">
                    <p className="break-words text-sm font-semibold text-[var(--gtm-ink)]">{v.title}</p>
                    <p className="text-xs text-[var(--gtm-muted)]">
                      {v.channel_label} · {v.mode === "camera" ? "Camera" : "AI voice"}
                    </p>
                  </div>
                  <StatusPill tone={v.publishable ? "good" : "waiting"} size="sm">
                    {v.publishable ? "Publishable" : v.status.replace(/_/g, " ")}
                  </StatusPill>
                </button>
              </li>
            ))}
          </ul>
        )}
      </ModalForm>

      <ModalForm
        open={tgPreview !== null}
        onClose={() => setTgPreview(null)}
        title="Telegram one-tap approval preview"
        description={tgPreview?.note}
        submitLabel="Close"
        onSubmit={() => setTgPreview(null)}
      >
        {tgPreview?.payload ? (
          <div className="space-y-3">
            <pre className="whitespace-pre-wrap break-words rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3.5 text-xs text-[var(--gtm-ink)]">
              {tgPreview.payload.text
                .replace(/<[^>]+>/g, "")
                .replace(/&amp;/g, "&")
                .replace(/&lt;/g, "<")
                .replace(/&gt;/g, ">")}
            </pre>
            <div className="flex flex-wrap gap-2">
              {(tgPreview.payload.reply_markup?.inline_keyboard ?? []).flat().map((btn, idx) => (
                <StatusPill key={idx} tone="neutral" size="sm">
                  <Send className="h-3 w-3" aria-hidden="true" />
                  {btn.text}
                </StatusPill>
              ))}
            </div>
          </div>
        ) : (
          <Notice>No preview available yet.</Notice>
        )}
      </ModalForm>
    </div>
  );
}
