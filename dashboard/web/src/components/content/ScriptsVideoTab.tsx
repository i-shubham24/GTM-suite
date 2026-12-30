"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Camera, Check, Clapperboard, Film, Mic, PenLine, Play, RefreshCw, Sparkles, Upload } from "lucide-react";
import { Button, Card, EmptyState, Panel, PillTabs, StatusPill, TextField } from "@/components/ui";
import contentApi, { type ContentScript, type ContentTopic, type ScriptBeat, type VideoBuild } from "./contentApi";
import { errorText, Notice, PlatformAvatar, ScorePill, SELECT_CLASS, stripDashes, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  selectedTopicId: number | null;
  onChanged: () => void;
  onSendToComposer: (seed: { script: ContentScript; video?: VideoBuild | null }) => void;
}

const STEP_TONE: Record<string, "done" | "waiting" | "neutral" | "danger"> = {
  real: "done",
  local: "done",
  practice: "waiting",
  estimated: "waiting",
  skipped: "neutral",
  failed: "danger",
  blocked: "danger",
};

export default function ScriptsVideoTab({ clientId, toast, refreshKey, selectedTopicId, onChanged, onSendToComposer }: Props) {
  const [topics, setTopics] = useState<ContentTopic[]>([]);
  const [scripts, setScripts] = useState<ContentScript[]>([]);
  const [videos, setVideos] = useState<VideoBuild[]>([]);
  const [mediaModes, setMediaModes] = useState<Record<string, string>>({});
  const [serviceHealth, setServiceHealth] = useState<{ healthy: boolean; detail: string } | null>(null);

  const [topicId, setTopicId] = useState<string>("");
  const [channel, setChannel] = useState("youtube");
  const [formatType, setFormatType] = useState("short_video");
  const [note, setNote] = useState("");
  const [activeScriptId, setActiveScriptId] = useState<number | null>(null);

  const [editing, setEditing] = useState(false);
  const [editHooks, setEditHooks] = useState<string[]>([]);
  const [editBeats, setEditBeats] = useState<ScriptBeat[]>([]);

  // Camera-first default
  const [videoMode, setVideoMode] = useState<"camera" | "ai_voice">("camera");
  const [composition, setComposition] = useState<string>("");
  const [brollQuery, setBrollQuery] = useState("");
  const [uploadedClip, setUploadedClip] = useState<{ path: string; name: string; bytes: number } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [previewJob, setPreviewJob] = useState<VideoBuild | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [tRes, sRes, vRes] = await Promise.all([
        contentApi.topics(clientId),
        contentApi.scripts(clientId),
        contentApi.videos(clientId),
      ]);
      setTopics(tRes.topics);
      setScripts(sRes.scripts);
      setVideos(vRes.videos);
      setMediaModes(vRes.media_modes);
      if (sRes.scripts.length > 0 && !activeScriptId) {
        setActiveScriptId(sRes.scripts[0].id);
      }
      if (vRes.videos.length > 0 && !previewJob) {
        setPreviewJob(vRes.videos[0]);
      }
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, activeScriptId, previewJob]);

  const checkService = useCallback(async () => {
    try {
      const h = await contentApi.videoServiceHealth(clientId);
      setServiceHealth({ healthy: h.healthy, detail: h.detail });
    } catch {
      setServiceHealth({ healthy: false, detail: "Video render server status unavailable." });
    }
  }, [clientId]);

  useEffect(() => {
    void load();
    void checkService();
  }, [load, checkService, refreshKey]);

  useEffect(() => {
    if (selectedTopicId) {
      setTopicId(String(selectedTopicId));
    }
  }, [selectedTopicId]);

  useEffect(() => {
    if (!topicId && topics.length > 0) {
      const picked = topics.find((t) => t.status === "picked") ?? topics[0];
      setTopicId(String(picked.id));
    }
  }, [topics, topicId]);

  const activeScript = scripts.find((s) => s.id === activeScriptId) ?? scripts[0] ?? null;
  const scriptBuilds = videos.filter((v) => activeScript && v.draft_id === activeScript.id);

  const startEdit = (s: ContentScript) => {
    setEditHooks(s.hooks.length ? [...s.hooks] : [""]);
    setEditBeats(s.beats.map((b) => ({ ...b })));
    setEditing(true);
  };

  const handleWriteScript = async () => {
    if (!topicId) {
      toast({ title: "Pick a topic first", message: "Rank or add a topic in Topics & Questions.", tone: "waiting" });
      return;
    }
    setBusy(true);
    try {
      const created = await contentApi.writeScript(clientId, {
        topic_id: Number(topicId),
        channel,
        format_type: formatType,
        note: stripDashes(note.trim()),
      });
      setActiveScriptId(created.id);
      setEditing(false);
      toast({
        title: created.status === "blocked" ? "Script created (claim flagged)" : "Script ready",
        message: created.status === "blocked" ? created.blocked_reason : "3 hooks scored and fact check passed.",
        tone: created.status === "blocked" ? "waiting" : "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not write script", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!activeScript) return;
    setBusy(true);
    try {
      const updated = await contentApi.updateScript(clientId, activeScript.id, {
        hooks: editHooks.map((h) => stripDashes(h)),
        beats: editBeats.map((b) => ({ ...b, text: stripDashes(b.text) })),
      });
      setEditing(false);
      toast({
        title: updated.status === "blocked" ? "Still blocked by fact check" : "Script updated & passed",
        message: updated.status === "blocked" ? updated.blocked_reason : "Ready to build video or send to Composer.",
        tone: updated.status === "blocked" ? "waiting" : "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Save failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const handleUploadClip = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    try {
      const res = await contentApi.uploadCameraClip(clientId, file);
      setUploadedClip(res);
      toast({ title: "Camera clip uploaded", message: `${res.name} (${Math.round(res.bytes / 1024)} KB)`, tone: "done" });
    } catch (e) {
      toast({ title: "Upload failed", message: errorText(e), tone: "waiting" });
    } finally {
      setUploading(false);
    }
  };

  const handleBuildVideo = async () => {
    if (!activeScript) return;
    setBusy(true);
    try {
      const job = await contentApi.makeVideo(clientId, {
        draft_id: activeScript.id,
        mode: videoMode,
        camera_clip_path: videoMode === "camera" ? uploadedClip?.path ?? null : null,
        composition: composition || null,
        broll_query: videoMode === "ai_voice" && brollQuery.trim() ? brollQuery.trim() : null,
      });
      setPreviewJob(job);
      toast({
        title: job.rendered ? "Video rendered" : job.status === "blocked" ? "Build blocked" : "Build finished in practice mode",
        message: job.blocked_reason || (job.publishable ? "Ready to publish." : job.publish_blockers[0] ?? "Props JSON saved."),
        tone: job.publishable ? "done" : "waiting",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Video build failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const captionWords = Array.isArray((previewJob?.props as { captions?: unknown[] } | undefined)?.captions)
    ? ((previewJob?.props as { captions: Array<{ word: string; start: number; end: number }> }).captions)
    : [];

  return (
    <div className="space-y-6">
      <div className="grid gap-6 xl:grid-cols-[1.05fr_1.45fr]">
        <Panel
          title="1. Script Writer & Fact Check"
          subtitle="Writes 3 hooks, scores them, builds timed beats, and blocks unverified claims."
        >
          {error && <Notice tone="warning">{error}</Notice>}

          <div className="space-y-3 rounded-[24px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4">
            <label className="block text-xs font-medium text-[var(--gtm-muted)]">
              Topic
              <select className={`${SELECT_CLASS} mt-1.5`} value={topicId} onChange={(e) => setTopicId(e.target.value)}>
                <option value="">Select a topic...</option>
                {topics.map((t) => (
                  <option key={t.id} value={t.id}>
                    [{t.status}] {t.topic} ({t.score}/10)
                  </option>
                ))}
              </select>
            </label>

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs font-medium text-[var(--gtm-muted)]">
                Channel
                <select className={`${SELECT_CLASS} mt-1.5`} value={channel} onChange={(e) => setChannel(e.target.value)}>
                  <option value="youtube">YouTube</option>
                  <option value="tiktok">TikTok</option>
                  <option value="instagram">Instagram</option>
                  <option value="linkedin">LinkedIn</option>
                  <option value="x">X</option>
                  <option value="facebook">Facebook</option>
                </select>
              </label>
              <label className="block text-xs font-medium text-[var(--gtm-muted)]">
                Video format
                <select className={`${SELECT_CLASS} mt-1.5`} value={formatType} onChange={(e) => setFormatType(e.target.value)}>
                  <option value="short_video">Short video (55s)</option>
                  <option value="long_video">Long video (8 min)</option>
                </select>
              </label>
            </div>

            <TextField
              label="Optional direction note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Start with the checkout timeout example."
            />

            <Button icon={Sparkles} disabled={busy || !topicId} onClick={() => void handleWriteScript()}>
              {busy ? "Writing..." : "Write script"}
            </Button>
          </div>

          <div className="mt-5">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--gtm-muted)]">
              Saved Scripts ({scripts.length})
            </h3>
            {scripts.length === 0 ? (
              <EmptyState
                icon={PenLine}
                title="No scripts yet"
                description="Pick a topic above and click Write script to generate 3 hooks and timed beats."
              />
            ) : (
              <ul className="space-y-2">
                {scripts.map((s) => {
                  const selected = activeScript?.id === s.id;
                  return (
                    <li key={s.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setActiveScriptId(s.id);
                          setEditing(false);
                        }}
                        className={`w-full rounded-[20px] border p-3 text-left transition ${
                          selected
                            ? "border-[var(--gtm-ink)] bg-[var(--gtm-glass-strong)]"
                            : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] hover:bg-[var(--gtm-glass-strong)]"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2.5 min-w-0">
                            <PlatformAvatar platform={s.channel} label={s.channel_label} size="sm" />
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{s.best_hook || s.topic}</p>
                              <p className="truncate text-xs text-[var(--gtm-muted)]">
                                {s.channel_label} · {s.format_type.replace("_", " ")} · v{s.versions}
                              </p>
                            </div>
                          </div>
                          <StatusPill tone={s.status === "blocked" ? "danger" : "done"} size="sm">
                            {s.status === "blocked" ? "Blocked" : "Ready"}
                          </StatusPill>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </Panel>

        <Panel
          title="2. Active Script & Camera-First Video Studio"
          subtitle="Camera track runs first (upload clip, auto-cut, captions, Remotion render). AI voice + B-roll is optional."
          actions={
            activeScript && (
              <>
                {!editing ? (
                  <Button size="sm" variant="secondary" icon={PenLine} onClick={() => startEdit(activeScript)}>
                    Edit hooks & beats
                  </Button>
                ) : (
                  <>
                    <Button size="sm" icon={Check} disabled={busy} onClick={() => void handleSaveEdit()}>
                      Save & re-check
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                      Cancel
                    </Button>
                  </>
                )}
                <Button
                  size="sm"
                  disabled={activeScript.status === "blocked"}
                  onClick={() => onSendToComposer({ script: activeScript, video: scriptBuilds[0] ?? previewJob })}
                >
                  Send to Composer
                </Button>
              </>
            )
          }
        >
          {!activeScript ? (
            <EmptyState
              icon={Clapperboard}
              title="Select or write a script"
              description="Once a script is ready, review its hooks and fact check, then build a Camera or AI voice video."
            />
          ) : (
            <div className="space-y-5">
              {activeScript.status === "blocked" && (
                <Notice tone="warning">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--gtm-coral)]" />
                    <div>
                      <p className="font-semibold">Pause rule active: unverified claim flagged</p>
                      <p className="mt-0.5 text-xs">{activeScript.blocked_reason}</p>
                    </div>
                  </div>
                </Notice>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2">
                <TruthChips aiMode={activeScript.ai_mode} />
                <StatusPill tone={activeScript.fact_check.passed ? "done" : "danger"} size="sm">
                  {activeScript.fact_check.passed ? "Fact check passed" : "Fact check failed"}
                </StatusPill>
              </div>

              {editing ? (
                <div className="space-y-4">
                  <div className="space-y-2">
                    <p className="text-xs font-semibold text-[var(--gtm-ink)]">Hooks (first hook is used in the video)</p>
                    {editHooks.map((h, idx) => (
                      <TextField
                        key={idx}
                        label={`Hook ${idx + 1}`}
                        value={h}
                        onChange={(e) => setEditHooks((prev) => prev.map((x, i) => (i === idx ? e.target.value : x)))}
                      />
                    ))}
                  </div>
                  <div className="space-y-2">
                    <p className="text-xs font-semibold text-[var(--gtm-ink)]">Timed Beats</p>
                    {editBeats.map((b, idx) => (
                      <TextField
                        key={idx}
                        label={`${b.start}s to ${b.end}s (${b.role})`}
                        multiline
                        rows={2}
                        value={b.text}
                        onChange={(e) =>
                          setEditBeats((prev) => prev.map((x, i) => (i === idx ? { ...x, text: e.target.value } : x)))
                        }
                      />
                    ))}
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="space-y-2">
                    <p className="text-xs font-semibold text-[var(--gtm-muted)]">3 Hooks & Scores</p>
                    <div className="grid gap-2">
                      {activeScript.hook_scores.map((hs, idx) => (
                        <div
                          key={idx}
                          className="flex items-start justify-between gap-3 rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="text-sm font-medium text-[var(--gtm-ink)]">
                              {idx === 0 ? "Primary hook: " : `Alt ${idx}: `}
                              {hs.hook}
                            </p>
                            {hs.reason && <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">{hs.reason}</p>}
                          </div>
                          <ScorePill score={hs.score} />
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-2">
                    <p className="text-xs font-semibold text-[var(--gtm-muted)]">Timed Beats</p>
                    <ul className="space-y-1.5">
                      {activeScript.beats.map((b, idx) => (
                        <li
                          key={idx}
                          className="rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-3.5 py-2.5 text-sm text-[var(--gtm-ink)]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--gtm-muted)]">
                            <span className="font-semibold uppercase">
                              {b.start}s to {b.end}s · {b.role}
                            </span>
                            {b.visual && <span>{b.visual}</span>}
                          </div>
                          <p className="mt-1">{b.text}</p>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}

              <div className="border-t border-[var(--gtm-hairline)] pt-5">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-[var(--gtm-ink)]">Build Video (Remotion Render)</h3>
                    <p className="text-xs text-[var(--gtm-muted)]">
                      Modes: voice ({mediaModes.voice ?? "practice"}), captions ({mediaModes.captions ?? "estimated"}), b-roll (
                      {mediaModes.broll ?? "practice"}), render ({serviceHealth?.healthy ? "render server online" : mediaModes.render ?? "practice"}).
                    </p>
                  </div>
                  <Button size="sm" variant="ghost" icon={RefreshCw} onClick={() => void checkService()}>
                    Check renderer
                  </Button>
                </div>

                <div className="mb-4">
                  <PillTabs
                    label="Video track mode"
                    size="sm"
                    active={videoMode}
                    onChange={(id) => setVideoMode(id as "camera" | "ai_voice")}
                    tabs={[
                      { id: "camera", label: "Camera track (team phone clip)" },
                      { id: "ai_voice", label: "AI voice + B-roll (optional)" },
                    ]}
                  />
                </div>

                <div className="space-y-3 rounded-[22px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4">
                  {videoMode === "camera" ? (
                    <div className="space-y-3">
                      <p className="text-xs text-[var(--gtm-muted)]">
                        Upload raw phone clip (.mp4, .mov, .m4v, .webm, .mkv). Pipeline runs: auto-cut silences, transcribe captions, overlay hook card, and render in Remotion.
                      </p>
                      <div className="flex flex-wrap items-center gap-3">
                        <label className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2 text-xs font-semibold text-[var(--gtm-ink)] hover:border-slate-300">
                          <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                          {uploading ? "Uploading..." : "Upload camera clip"}
                          <input
                            type="file"
                            accept=".mp4,.mov,.m4v,.webm,.mkv,video/*"
                            className="sr-only"
                            disabled={uploading}
                            onChange={(e) => void handleUploadClip(e.target.files?.[0])}
                          />
                        </label>
                        {uploadedClip ? (
                          <StatusPill tone="done" size="sm">
                            Clip ready: {uploadedClip.name}
                          </StatusPill>
                        ) : (
                          <StatusPill tone="waiting" size="sm">
                            No clip uploaded yet
                          </StatusPill>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <TextField
                        label="Optional B-roll search query"
                        value={brollQuery}
                        onChange={(e) => setBrollQuery(e.target.value)}
                        placeholder="laptop ecommerce dashboard analytics"
                      />
                      <label className="block text-xs font-medium text-[var(--gtm-muted)]">
                        Remotion template
                        <select className={`${SELECT_CLASS} mt-1.5`} value={composition} onChange={(e) => setComposition(e.target.value)}>
                          <option value="">Auto for {activeScript.channel_label}</option>
                          <option value="Vertical916">Vertical 9:16 (Reels, Shorts, TikTok)</option>
                          <option value="Square11">Square 1:1 (LinkedIn feed)</option>
                          <option value="Landscape169">Landscape 16:9 (YouTube long, X)</option>
                        </select>
                      </label>
                    </div>
                  )}

                  {videoMode === "camera" && (
                    <label className="block text-xs font-medium text-[var(--gtm-muted)]">
                      Remotion template
                      <select className={`${SELECT_CLASS} mt-1.5`} value={composition} onChange={(e) => setComposition(e.target.value)}>
                        <option value="">Auto for {activeScript.channel_label}</option>
                        <option value="Vertical916">Vertical 9:16 (Reels, Shorts, TikTok)</option>
                        <option value="Square11">Square 1:1 (LinkedIn feed)</option>
                        <option value="Landscape169">Landscape 16:9 (YouTube long, X)</option>
                      </select>
                    </label>
                  )}

                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      icon={videoMode === "camera" ? Camera : Mic}
                      disabled={busy || activeScript.status === "blocked"}
                      onClick={() => void handleBuildVideo()}
                    >
                      {busy ? "Building..." : videoMode === "camera" ? "Run camera pipeline & render" : "Build AI voice video"}
                    </Button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </Panel>
      </div>

      <Panel
        title="Remotion Render Preview & Build History"
        subtitle="Shows every pipeline step honestly. A build is publishable only when real media and a verified MP4 render exist."
      >
        {videos.length === 0 ? (
          <EmptyState
            icon={Film}
            title="No video builds yet"
            description="Write a script above and run the Camera or AI voice build pipeline."
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[1fr_1.3fr]">
            <ul className="space-y-2.5">
              {videos.map((v) => {
                const selected = previewJob?.id === v.id;
                return (
                  <li key={v.id}>
                    <button
                      type="button"
                      onClick={() => setPreviewJob(v)}
                      className={`w-full rounded-[22px] border p-3.5 text-left transition ${
                        selected
                          ? "border-[var(--gtm-ink)] bg-[var(--gtm-glass-strong)]"
                          : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] hover:bg-[var(--gtm-glass-strong)]"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{v.title}</p>
                          <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                            {v.channel_label} · {v.mode === "camera" ? "Camera track" : "AI voice"} · {v.composition || "Vertical916"}
                          </p>
                        </div>
                        <StatusPill
                          tone={v.publishable ? "done" : v.status === "blocked" || v.status === "render_failed" ? "danger" : "waiting"}
                          size="sm"
                        >
                          {v.publishable ? "Publishable" : v.status.replace(/_/g, " ")}
                        </StatusPill>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>

            {previewJob && (
              <Card padding="md" className="space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h3 className="text-base font-semibold text-[var(--gtm-ink)]">{previewJob.title}</h3>
                    <p className="text-xs text-[var(--gtm-muted)]">
                      Composition: {previewJob.composition || "Vertical916"} · Mode: {previewJob.mode === "camera" ? "Camera" : "AI voice"}
                    </p>
                  </div>
                  <StatusPill tone={previewJob.publishable ? "done" : "waiting"} size="sm">
                    {previewJob.rendered ? "MP4 rendered" : "Practice props saved"}
                  </StatusPill>
                </div>

                {previewJob.publish_blockers.length > 0 && (
                  <Notice tone="warning">
                    <p className="text-xs font-semibold">Why this build cannot publish yet:</p>
                    <ul className="mt-1 list-disc pl-4 text-xs">
                      {previewJob.publish_blockers.map((b) => (
                        <li key={b}>{b}</li>
                      ))}
                    </ul>
                  </Notice>
                )}

                {previewJob.rendered && previewJob.video_path && (
                  <div className="overflow-hidden rounded-[20px] border border-[var(--gtm-hairline)] bg-black">
                    <video
                      controls
                      className="max-h-72 w-full"
                      src={contentApi.videoFileUrl(clientId, previewJob.id, "video")}
                    />
                  </div>
                )}

                {previewJob.thumbnail_path && (
                  <div>
                    <p className="mb-1.5 text-xs font-semibold text-[var(--gtm-muted)]">Generated Thumbnail</p>
                    <img
                      src={contentApi.videoFileUrl(clientId, previewJob.id, "thumbnail")}
                      alt="Video thumbnail preview"
                      className="max-h-44 rounded-[18px] border border-[var(--gtm-hairline)] object-cover"
                    />
                  </div>
                )}

                <div>
                  <p className="mb-2 text-xs font-semibold text-[var(--gtm-muted)]">Pipeline Steps</p>
                  <ul className="space-y-1.5">
                    {previewJob.steps.map((st) => (
                      <li
                        key={st.name}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <span className="font-semibold capitalize text-[var(--gtm-ink)]">{st.name}</span>
                          {st.provider && <span className="text-[var(--gtm-muted)]"> ({st.provider})</span>}
                          {st.detail && <p className="mt-0.5 text-[var(--gtm-muted)]">{st.detail}</p>}
                          {st.error && <p className="mt-0.5 text-[var(--gtm-ink)]">Error: {st.error}</p>}
                        </div>
                        <StatusPill tone={STEP_TONE[st.mode] ?? "neutral"} size="sm">
                          {st.mode}
                        </StatusPill>
                      </li>
                    ))}
                  </ul>
                </div>

                {captionWords.length > 0 && (
                  <div>
                    <p className="mb-1.5 text-xs font-semibold text-[var(--gtm-muted)]">
                      Burned-in Caption Preview ({captionWords.length} timed words)
                    </p>
                    <p className="rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-xs leading-relaxed text-[var(--gtm-ink)]">
                      {captionWords.slice(0, 40).map((w) => w.word).join(" ")}
                      {captionWords.length > 40 ? "..." : ""}
                    </p>
                  </div>
                )}

                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    icon={Play}
                    onClick={() => {
                      const matchingScript = scripts.find((s) => s.id === previewJob.draft_id) ?? activeScript;
                      if (matchingScript) onSendToComposer({ script: matchingScript, video: previewJob });
                    }}
                  >
                    Use in Composer
                  </Button>
                </div>
              </Card>
            )}
          </div>
        )}
      </Panel>
    </div>
  );
}
