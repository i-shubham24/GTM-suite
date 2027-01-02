"use client";

import { useCallback, useEffect, useState } from "react";
import { CalendarCheck, Check, Copy, ExternalLink, PenLine, RefreshCw, Sparkles } from "lucide-react";
import { Button, Card, EmptyState, ModalForm, Panel, StatusPill, TextField } from "@/components/ui";
import jobsApi, { type FiverrPackage, type JobsTask, type PlatformProfile } from "./jobsApi";
import { copyToClipboard, errorText, Notice, PlatformAvatar, timeAgo, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

function formatProfileCopy(p: PlatformProfile): string {
  const parts: string[] = [];
  for (const fs of p.field_specs) {
    const val = p.fields[fs.key];
    if (fs.kind === "text") {
      parts.push(`${fs.label}:\n${String(val ?? "")}`);
    } else if (fs.kind === "tags") {
      parts.push(`${fs.label}: ${(Array.isArray(val) ? val : []).join(", ")}`);
    } else if (fs.kind === "packages" && Array.isArray(val)) {
      const lines = (val as FiverrPackage[]).map(
        (pk) => `- ${pk.name} (${pk.kind}${pk.price ? `, ${pk.price}` : ""}): ${pk.description}`,
      );
      parts.push(`${fs.label}:\n${lines.join("\n")}`);
    }
  }
  return parts.join("\n\n");
}

function ProfileCard({
  p,
  clientId,
  toast,
  onChanged,
}: {
  p: PlatformProfile;
  clientId: string;
  toast: PushToast;
  onChanged: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draftFields, setDraftFields] = useState<Record<string, unknown>>(p.fields);
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => setDraftFields(p.fields), [p.fields]);

  const run = async (fn: () => Promise<unknown>, title: string, message?: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title, message, tone: "done" });
      onChanged();
      return true;
    } catch (e) {
      toast({ title: "Could not complete action", message: errorText(e), tone: "waiting" });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const hasFields = p.status !== "not_started" && Object.keys(p.fields).length > 0;
  const statusTone = p.status === "live" || p.status === "approved" ? "good" : p.status === "draft" ? "waiting" : "soft";

  return (
    <li className="glass-card min-w-0 rounded-[28px] p-4 space-y-3">
      <div className="flex items-start gap-3">
        <PlatformAvatar platform={p.platform} label={p.label} />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-[var(--gtm-ink)]">{p.label}</p>
          <p className="mt-0.5 text-[11px] text-[var(--gtm-muted)]">
            {p.versions > 0 ? `Version ${p.versions}` : "Not drafted yet"}
            {p.updated_at ? ` · updated ${timeAgo(p.updated_at)}` : ""}
            {p.pasted_at ? ` · pasted ${timeAgo(p.pasted_at)}` : ""}
          </p>
        </div>
        <StatusPill tone={statusTone} size="sm">
          {p.status.replace("_", " ")}
        </StatusPill>
      </div>

      {!hasFields ? (
        <div className="rounded-[20px] border border-dashed border-[var(--gtm-hairline)] p-4 text-xs text-[var(--gtm-muted)]">
          No profile draft yet. Generate one from your Business Profile facts and case studies.
        </div>
      ) : (
        <div className="space-y-3">
          {p.field_specs.map((fs) => {
            const val = editing ? draftFields[fs.key] : p.fields[fs.key];
            if (fs.kind === "text") {
              const textVal = String(val ?? "");
              const over = textVal.length > fs.limit;
              return (
                <div key={fs.key} className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-x-2 text-xs">
                    <span className="font-semibold text-[var(--gtm-ink)]">{fs.label}</span>
                    <span className={over ? "font-semibold text-[var(--gtm-coral)]" : "text-[var(--gtm-muted)]"}>
                      {textVal.length} / {fs.limit} chars
                    </span>
                  </div>
                  {editing ? (
                    fs.limit > 140 ? (
                      <TextField
                        label={fs.label}
                        hideLabel
                        multiline
                        rows={fs.limit > 1000 ? 5 : 3}
                        value={textVal}
                        onChange={(e) => setDraftFields({ ...draftFields, [fs.key]: e.target.value })}
                      />
                    ) : (
                      <TextField
                        label={fs.label}
                        hideLabel
                        value={textVal}
                        onChange={(e) => setDraftFields({ ...draftFields, [fs.key]: e.target.value })}
                      />
                    )
                  ) : (
                    <p className="whitespace-pre-line break-words rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-xs leading-relaxed text-[var(--gtm-ink)]">
                      {textVal}
                    </p>
                  )}
                </div>
              );
            }
            if (fs.kind === "tags") {
              const tags = Array.isArray(val) ? (val as string[]) : [];
              return (
                <div key={fs.key} className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-x-2 text-xs">
                    <span className="font-semibold text-[var(--gtm-ink)]">{fs.label}</span>
                    <span className="text-[var(--gtm-muted)]">
                      {tags.length} / {fs.limit} items
                    </span>
                  </div>
                  {editing ? (
                    <TextField
                      label={fs.label}
                      hideLabel
                      value={tags.join(", ")}
                      onChange={(e) =>
                        setDraftFields({
                          ...draftFields,
                          [fs.key]: e.target.value
                            .split(",")
                            .map((s) => s.trim())
                            .filter(Boolean),
                        })
                      }
                      hint="Separate items with commas."
                    />
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {tags.map((t) => (
                        <span
                          key={t}
                          className="rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-2.5 py-0.5 text-[11px] text-[var(--gtm-ink)]"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            }
            const packages = Array.isArray(val) ? (val as FiverrPackage[]) : [];
            return (
              <div key={fs.key} className="space-y-1.5">
                <span className="text-xs font-semibold text-[var(--gtm-ink)]">{fs.label}</span>
                <div className="grid gap-2 sm:grid-cols-3">
                  {packages.map((pk, idx) => (
                    <Card key={`${pk.name}-${idx}`} padding="sm" compact>
                      <p className="text-xs font-semibold text-[var(--gtm-ink)]">
                        {pk.name} ({pk.kind})
                      </p>
                      <p className="mt-1 text-[11px] text-[var(--gtm-muted)]">{pk.description}</p>
                      <p className="mt-1 text-[11px] font-semibold text-[var(--gtm-ink)]">
                        {pk.price ? pk.price : "Price: set on Fiverr"}
                      </p>
                    </Card>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {(p.violations.length > 0 || p.warnings.length > 0) && (
        <div className="space-y-1">
          {p.violations.map((v) => (
            <p key={`${v.code}-${v.message}`} className="flex items-start gap-2 text-xs text-[var(--gtm-ink)]">
              <span aria-hidden="true" className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[var(--gtm-coral)]" />
              <span><b>Fix first:</b> {v.message}</span>
            </p>
          ))}
          {p.warnings.map((w) => (
            <p key={w} className="text-xs text-[var(--gtm-muted)]">{w}</p>
          ))}
        </div>
      )}

      <p className="text-[11px] text-[var(--gtm-muted)]">{p.limit_note}</p>
      <TruthChips origin={p.origin} aiMode={p.ai_mode} sendMode={p.send_mode} />

      <div className="flex flex-wrap gap-2 pt-1">
        {editing ? (
          <>
            <Button
              size="sm"
              icon={Check}
              disabled={busy}
              onClick={async () => {
                if (await run(() => jobsApi.editProfile(clientId, p.platform, draftFields), `${p.label} edit saved`)) {
                  setEditing(false);
                }
              }}
            >
              Save edits
            </Button>
            <Button size="sm" variant="ghost" onClick={() => { setDraftFields(p.fields); setEditing(false); }}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            <Button
              size="sm"
              variant={hasFields ? "secondary" : "primary"}
              icon={Sparkles}
              disabled={busy}
              onClick={() => void run(() => jobsApi.draftProfile(clientId, p.platform), `${p.label} drafted`)}
            >
              {hasFields ? "Redraft" : "Draft profile"}
            </Button>
            {hasFields && (
              <>
                <Button size="sm" variant="ghost" icon={PenLine} onClick={() => setEditing(true)}>
                  Edit
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setNoteOpen(true)}>
                  Redraft with note
                </Button>
                {p.status === "draft" && (
                  <Button
                    size="sm"
                    icon={Check}
                    disabled={busy || p.violations.length > 0}
                    onClick={() => void run(() => jobsApi.approveProfile(clientId, p.platform), `${p.label} approved`)}
                  >
                    Approve
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="secondary"
                  icon={Copy}
                  onClick={async () => {
                    const ok = await copyToClipboard(formatProfileCopy(p));
                    toast(ok ? { title: `${p.label} text copied`, tone: "done" } : { title: "Could not copy", tone: "waiting" });
                  }}
                >
                  Copy all
                </Button>
                {p.status === "approved" && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void run(() => jobsApi.markProfilePasted(clientId, p.platform), `${p.label} marked pasted`)}
                  >
                    Mark pasted
                  </Button>
                )}
              </>
            )}
            {p.edit_url && (
              <a
                href={p.edit_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
              >
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open {p.label}
              </a>
            )}
          </>
        )}
      </div>

      <ModalForm
        open={noteOpen}
        onClose={() => setNoteOpen(false)}
        title={`Redraft ${p.label} with a note`}
        description="Tell Profile Writer what to emphasize while staying within character limits."
        submitLabel="Redraft"
        submitDisabled={busy || note.trim().length < 3}
        onSubmit={async () => {
          if (await run(() => jobsApi.draftProfile(clientId, p.platform, note), `${p.label} redrafted`)) {
            setNote("");
            setNoteOpen(false);
          }
        }}
      >
        <TextField
          label="Note"
          multiline
          rows={3}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Highlight Shopify Core Web Vitals and white label agency support."
        />
      </ModalForm>
    </li>
  );
}

function HealthTaskCard({
  task,
  clientId,
  toast,
  onChanged,
}: {
  task: JobsTask;
  clientId: string;
  toast: PushToast;
  onChanged: () => void;
}) {
  const [checked, setChecked] = useState<Set<string>>(
    () => new Set(task.checklist.filter((c) => c.done).map((c) => c.key)),
  );
  const [busy, setBusy] = useState(false);

  const toggle = (key: string) => {
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const finish = async () => {
    setBusy(true);
    try {
      await jobsApi.completeTask(clientId, task.id, Array.from(checked));
      toast({ title: "Monthly check completed", message: task.title, tone: "done" });
      onChanged();
    } catch (e) {
      toast({ title: "Could not complete check", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card padding="md" compact className="space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="break-words text-sm font-semibold text-[var(--gtm-ink)]">{task.title}</p>
          <p className="text-[11px] text-[var(--gtm-muted)]">
            {task.due_at ? `Due ${new Date(task.due_at).toLocaleDateString()}` : "Monthly review"}
            {task.done && task.done_by ? ` · done by ${task.done_by}` : ""}
          </p>
        </div>
        <StatusPill tone={task.done ? "good" : task.overdue ? "danger" : "waiting"} size="sm">
          {task.done ? "Done" : task.overdue ? "Overdue" : "Open"}
        </StatusPill>
      </div>

      {task.checklist.length > 0 && (
        <ul className="space-y-1.5">
          {task.checklist.map((item) => (
            <li key={item.key}>
              <label className="flex items-center gap-2 text-xs text-[var(--gtm-ink)]">
                <input
                  type="checkbox"
                  disabled={task.done}
                  checked={task.done ? item.done : checked.has(item.key)}
                  onChange={() => toggle(item.key)}
                />
                <span>{item.label}</span>
              </label>
            </li>
          ))}
        </ul>
      )}

      {!task.done && (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon={Check} disabled={busy} onClick={() => void finish()}>
            Mark check done
          </Button>
          {typeof task.details?.edit_url === "string" && task.details.edit_url && (
            <a
              href={task.details.edit_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
            >
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open profile
            </a>
          )}
        </div>
      )}
    </Card>
  );
}

export default function ProfilesHealthTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [profiles, setProfiles] = useState<PlatformProfile[] | null>(null);
  const [healthTasks, setHealthTasks] = useState<JobsTask[]>([]);
  const [reviewTasks, setReviewTasks] = useState<JobsTask[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [profRes, taskRes] = await Promise.all([
        jobsApi.profiles(clientId),
        jobsApi.tasks(clientId, false),
      ]);
      setProfiles(profRes.profiles);
      setHealthTasks(profRes.health_tasks);
      setReviewTasks(taskRes.tasks.filter((t) => t.kind === "review_request"));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const generateHealthTasks = async () => {
    setBusy(true);
    try {
      const res = await jobsApi.createHealthTasks(clientId);
      toast({
        title: res.created > 0 ? `${res.created} monthly health tasks created` : "Monthly tasks already exist",
        message: `Checked ${res.platforms} platforms for ${res.month}.`,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not create health tasks", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      <Panel
        title="Platform profiles"
        subtitle="Drafted from Business Profile facts within each platform's limits. You paste by hand."
      >
        {profiles ? (
          <ul className="grid gap-4 2xl:grid-cols-2">
            {profiles.map((p) => (
              <ProfileCard
                key={p.platform}
                p={p}
                clientId={clientId}
                toast={toast}
                onChanged={() => {
                  void load();
                  onChanged();
                }}
              />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-[var(--gtm-muted)]">Loading platform profiles...</p>
        )}
      </Panel>

      <Panel
        title="Monthly listing health review"
        tone="sand"
        subtitle="Monthly checklist for every platform listing."
        actions={
          <Button size="sm" icon={RefreshCw} disabled={busy} onClick={() => void generateHealthTasks()}>
            Create monthly health tasks
          </Button>
        }
      >
        {healthTasks.length === 0 ? (
          <EmptyState
            icon={CalendarCheck}
            title="No monthly listing-health tasks yet"
            description="Create this month's review checklists for Upwork, Fiverr, Freelancer.com, and directories."
            action={{ label: "Create monthly health tasks", onClick: () => void generateHealthTasks() }}
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {healthTasks.map((t) => (
              <HealthTaskCard
                key={t.id}
                task={t}
                clientId={clientId}
                toast={toast}
                onChanged={() => {
                  void load();
                  onChanged();
                }}
              />
            ))}
          </div>
        )}
      </Panel>

      {reviewTasks.length > 0 && (
        <Panel
          title="Post-hire review requests"
          tone="mint"
          subtitle="Created automatically when a submitted proposal is marked hired."
        >
          <div className="grid gap-4 md:grid-cols-2">
            {reviewTasks.map((t) => (
              <Card key={t.id} padding="md" compact className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <p className="min-w-0 break-words text-sm font-semibold text-[var(--gtm-ink)]">{t.title}</p>
                  <StatusPill tone={t.done ? "good" : "waiting"} size="sm">
                    {t.done ? "Done" : "Open"}
                  </StatusPill>
                </div>
                {typeof t.details?.template === "string" && (
                  <p className="break-words rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-xs text-[var(--gtm-ink)]">
                    {t.details.template}
                  </p>
                )}
                {!t.done && (
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      icon={Copy}
                      onClick={async () => {
                        const ok = await copyToClipboard(String(t.details?.template ?? ""));
                        toast(ok ? { title: "Review request copied", tone: "done" } : { title: "Could not copy", tone: "waiting" });
                      }}
                    >
                      Copy message
                    </Button>
                    <Button
                      size="sm"
                      icon={Check}
                      onClick={async () => {
                        await jobsApi.completeTask(clientId, t.id);
                        toast({ title: "Review request marked done", tone: "done" });
                        void load();
                      }}
                    >
                      Mark done
                    </Button>
                  </div>
                )}
              </Card>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}
