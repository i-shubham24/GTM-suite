"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, BarChart3, Calendar, Check, ExternalLink, Eye, Link2, PenLine, RefreshCw, ShieldCheck, X } from "lucide-react";
import { Button, Card, EmptyState, HalfDonutGauge, ModalForm, Panel, PillTabs, StatusPill, TextField } from "@/components/ui";
import contentApi, { type ContentResultsOverview, type PauseRulesStatus, type ScheduleItem, type TelegramPreviewResponse } from "./contentApi";
import { errorText, Notice, PlatformAvatar, timeAgo, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onEditInComposer: (item: ScheduleItem) => void;
}

const STATUS_TONE: Record<string, "done" | "waiting" | "neutral" | "danger"> = {
  sent: "done",
  scheduled: "done",
  handed_off: "done",
  awaiting_approval: "waiting",
  draft: "neutral",
  held: "danger",
  rejected: "danger",
  failed: "danger",
  partly_failed: "danger",
};

export default function ScheduleResultsTab({ clientId, toast, refreshKey, onChanged, onEditInComposer }: Props) {
  const [items, setItems] = useState<ScheduleItem[]>([]);
  const [results, setResults] = useState<ContentResultsOverview | null>(null);
  const [pauseRules, setPauseRules] = useState<PauseRulesStatus | null>(null);
  const [statusFilter, setStatusFilter] = useState("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const [rejectFor, setRejectFor] = useState<ScheduleItem | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [fixFor, setFixFor] = useState<ScheduleItem | null>(null);
  const [fixNote, setFixNote] = useState("");
  const [liveUrlTarget, setLiveUrlTarget] = useState<{ scheduleId: number; accountId: number; label: string } | null>(null);
  const [liveUrl, setLiveUrl] = useState("");
  const [tgPreview, setTgPreview] = useState<TelegramPreviewResponse | null>(null);

  const load = useCallback(async () => {
    try {
      const [sRes, rRes, pRes] = await Promise.all([
        contentApi.schedule(clientId, statusFilter === "all" ? undefined : statusFilter),
        contentApi.results(clientId),
        contentApi.pauseRules(clientId),
      ]);
      setItems(sRes.items);
      setResults(rRes);
      setPauseRules(pRes);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, statusFilter]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const runAction = async (fn: () => Promise<unknown>, title: string, message?: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title, message, tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Action did not complete", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const runResults = async (force: boolean) => {
    setBusy(true);
    try {
      const res = await contentApi.runResults(clientId, force);
      toast({
        title: "Results Reader finished",
        message: res.summary,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Results check failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 2xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
      <Panel
        title="Schedule & Approvals"
        subtitle="Posts go out only after one-tap approval."
        center={
          <PillTabs
            label="Schedule status filter"
            size="sm"
            active={statusFilter}
            onChange={setStatusFilter}
            tabs={[
              { id: "all", label: "All" },
              { id: "awaiting_approval", label: "Waiting" },
              { id: "draft", label: "Drafts" },
              { id: "sent", label: "Sent" },
              { id: "handed_off", label: "Practice" },
              { id: "rejected", label: "Rejected" },
            ]}
          />
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}

        {items.length === 0 ? (
          <EmptyState
            icon={Calendar}
            title="No posts in this view"
            description="Create a post in Composer and click Schedule to queue it for one-tap approval."
          />
        ) : (
          <ul className="space-y-3">
            {items.map((item) => {
              const acctEntries = Object.entries(item.accounts_result ?? {});
              const canApprove = ["awaiting_approval", "held", "partly_failed", "failed"].includes(item.status);
              const canRequestApproval = ["draft", "held"].includes(item.status);
              const canEdit = ["draft", "rejected", "held", "awaiting_approval"].includes(item.status);
              const canReject = !["sent", "scheduled", "handed_off"].includes(item.status);

              return (
                <li key={item.id} className="glass-card rounded-[24px] p-4">
                  <div className="flex flex-wrap items-start gap-3">
                    <PlatformAvatar platform={item.channel} label={item.channel} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="min-w-0 break-words text-sm font-semibold text-[var(--gtm-ink)]">{item.title}</p>
                        <StatusPill tone={STATUS_TONE[item.status] ?? "neutral"} size="sm">
                          {item.status.replace(/_/g, " ")}
                        </StatusPill>
                        {(item.rejection_count ?? 0) >= 2 && (
                          <StatusPill tone="danger" size="sm">
                            Rejected twice (paused)
                          </StatusPill>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                        Scheduled: {item.scheduled_for ? new Date(item.scheduled_for).toLocaleString() : "Not set"} · Format: {item.format_type.replace("_", " ")}
                        {item.views_48h > 0 ? ` · 48h views: ${item.views_48h.toLocaleString()}` : ""}
                        {item.leads_7d > 0 ? ` · 7d leads: ${item.leads_7d}` : ""}
                      </p>
                      {item.reason && <p className="mt-1 text-xs font-medium text-[var(--gtm-ink)]">Reason: {item.reason}</p>}
                      {item.fix_note && <p className="mt-1 text-xs text-[var(--gtm-muted)]">Fix note: {item.fix_note}</p>}
                    </div>
                  </div>

                  {item.issues.length > 0 && (
                    <div className="mt-2 sm:pl-12">
                      <Notice tone="warning">
                        <ul className="list-disc pl-4 text-xs">
                          {item.issues.map((iss) => (
                            <li key={iss}>{iss}</li>
                          ))}
                        </ul>
                      </Notice>
                    </div>
                  )}

                  {acctEntries.length > 0 && (
                    <ul className="mt-3 space-y-1.5 sm:pl-12">
                      {acctEntries.map(([aid, res]) => (
                        <li
                          key={aid}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-3 py-2 text-xs"
                        >
                          <div className="min-w-0 break-words">
                            <span className="font-semibold text-[var(--gtm-ink)]">
                              {res.platform} ({res.label})
                            </span>
                            <span className="text-[var(--gtm-muted)]"> · {res.status.replace(/_/g, " ")} ({res.send_mode})</span>
                            {res.error && <p className="text-[var(--gtm-ink)]">Error: {res.error}</p>}
                          </div>
                          <div className="flex items-center gap-2">
                            {res.live_url ? (
                              <a
                                href={res.live_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 font-semibold text-[var(--gtm-ink)] underline"
                              >
                                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Live URL
                              </a>
                            ) : (
                              ["scheduled", "handed_off"].includes(res.status) && (
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  icon={Link2}
                                  onClick={() => {
                                    setLiveUrlTarget({ scheduleId: item.id, accountId: Number(aid), label: `${res.platform} (${res.label})` });
                                    setLiveUrl("");
                                  }}
                                >
                                  Add live URL
                                </Button>
                              )
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}

                  <div className="mt-3 flex flex-wrap gap-2 sm:pl-12">
                    {canApprove && (
                      <Button
                        size="sm"
                        icon={Check}
                        disabled={busy}
                        onClick={() => void runAction(() => contentApi.approveSchedule(clientId, item.id), "Approval processed")}
                      >
                        Approve & publish
                      </Button>
                    )}
                    {canRequestApproval && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={busy}
                        onClick={() =>
                          void runAction(async () => {
                            const out = await contentApi.requestApproval(clientId, item.id);
                            if (!out.ok) throw new Error(out.issues[0] ?? "Checks failed");
                          }, "Approval requested")
                        }
                      >
                        Request approval
                      </Button>
                    )}
                    {canEdit && (
                      <Button size="sm" variant="secondary" icon={PenLine} onClick={() => onEditInComposer(item)}>
                        Edit
                      </Button>
                    )}
                    {item.status === "awaiting_approval" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          setFixFor(item);
                          setFixNote("");
                        }}
                      >
                        Send back to fix
                      </Button>
                    )}
                    {canReject && (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={X}
                        onClick={() => {
                          setRejectFor(item);
                          setRejectReason("");
                        }}
                      >
                        Reject
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={Eye}
                      onClick={async () => {
                        try {
                          setTgPreview(await contentApi.telegramPreview(clientId, item.id));
                        } catch (e) {
                          toast({ title: "Preview unavailable", message: errorText(e), tone: "waiting" });
                        }
                      }}
                    >
                      Telegram card
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>

      <div className="grid min-w-0 content-start items-start gap-6 xl:grid-cols-2 2xl:grid-cols-1">
        <Panel
          title="48h & 7d Results"
          subtitle="Winning hooks feed back to Topics."
          actions={
            <>
              <Button size="sm" variant="secondary" icon={RefreshCw} disabled={busy} onClick={() => void runResults(false)}>
                Check due
              </Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => void runResults(true)}>
                Check now
              </Button>
            </>
          }
        >
          {results ? (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <HalfDonutGauge label="Posts measured" value={results.measured} max={Math.max(1, items.length)} tone="periwinkle" />
                <HalfDonutGauge
                  label="7d leads"
                  value={results.leads_7d_total}
                  max={Math.max(1, results.clicks_48h_total)}
                  tone="coral"
                />
              </div>
              <dl className="grid grid-cols-3 gap-2 text-xs">
                {[
                  ["48h views", results.views_48h_total.toLocaleString()],
                  ["48h clicks", results.clicks_48h_total.toLocaleString()],
                  ["7d leads", results.leads_7d_total.toLocaleString()],
                ].map(([label, val], i) => (
                  <Card key={label} padding="sm" compact tone={(["blue", "violet", "mint"] as const)[i]}>
                    <dt className="text-[var(--gtm-muted)]">{label}</dt>
                    <dd className="mt-0.5 text-base font-semibold text-[var(--gtm-ink)]">{val}</dd>
                  </Card>
                ))}
              </dl>

              {results.alerts.length > 0 && (
                <div>
                  <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-[var(--gtm-ink)]">
                    <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" /> Recent Content Alerts ({results.alerts.length})
                  </h3>
                  <ul className="space-y-2">
                    {results.alerts.slice(0, 6).map((a) => (
                      <li
                        key={a.id}
                        className="rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs text-[var(--gtm-ink)]"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <StatusPill tone={a.kind.includes("viral") ? "done" : "waiting"} size="sm">
                            {a.kind.replace(/_/g, " ")}
                          </StatusPill>
                          <span className="text-[11px] text-[var(--gtm-muted)]">{timeAgo(a.created_at)}</span>
                        </div>
                        <p className="mt-1.5 break-words">{a.message}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <p className="text-sm text-[var(--gtm-muted)]">Loading results...</p>
          )}
        </Panel>

        <Panel
          title="Pause Rules & Guardrails"
          tone="sand"
          subtitle="Holds risky posts until someone reviews them."
          actions={
            pauseRules?.paused ? (
              <Button
                size="sm"
                icon={ShieldCheck}
                disabled={busy}
                onClick={() =>
                  void runAction(() => contentApi.resumePauseRules(clientId, "Reviewed by operator"), "Content posting resumed")
                }
              >
                Resume posting
              </Button>
            ) : (
              <StatusPill tone="good" size="sm">
                Guardrails healthy
              </StatusPill>
            )
          }
        >
          {pauseRules ? (
            <div className="space-y-4">
              {(pauseRules.paused || pauseRules.stop_all_sending) && (
                <Notice tone="warning">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--gtm-coral)]" />
                    <div>
                      <p className="font-semibold">
                        {pauseRules.stop_all_sending ? "Global Stop All Sending is active" : "Content posting is auto-paused"}
                      </p>
                      {pauseRules.pause_reason && <p className="mt-0.5 text-xs">{pauseRules.pause_reason}</p>}
                    </div>
                  </div>
                </Notice>
              )}

              <ul className="space-y-2">
                {pauseRules.rules.map((rule) => (
                  <li
                    key={rule.id}
                    className="rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="min-w-0 font-semibold text-[var(--gtm-ink)]">{rule.trigger}</span>
                      <StatusPill tone={rule.triggered ? "waiting" : "good"} size="sm">
                        {rule.triggered ? `Triggered (${rule.active_count})` : "Clear"}
                      </StatusPill>
                    </div>
                    <p className="mt-1 text-[var(--gtm-muted)]">{rule.action}</p>
                    <p className="mt-1 font-medium text-[var(--gtm-ink)]">{rule.detail}</p>
                  </li>
                ))}
              </ul>

              {pauseRules.pending_reviews.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold text-[var(--gtm-ink)]">
                    Operator Reviews Needed ({pauseRules.pending_reviews.length})
                  </h3>
                  <ul className="space-y-2">
                    {pauseRules.pending_reviews.map((rev) => (
                      <li
                        key={rev.inbox_id}
                        className="rounded-[18px] border border-[var(--gtm-coral)] bg-[var(--gtm-coral)]/10 p-3 text-xs text-[var(--gtm-ink)]"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="min-w-0 break-words font-semibold">{rev.title}</span>
                          <StatusPill tone="waiting" size="sm">
                            {rev.kind === "viral_review" ? "Viral review" : "Negative comment"}
                          </StatusPill>
                        </div>
                        <p className="mt-1">{rev.summary}</p>
                        {rev.suggested_action && <p className="mt-1 text-[var(--gtm-muted)]">Suggested: {rev.suggested_action}</p>}
                        <div className="mt-2 flex flex-wrap gap-2">
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            onClick={() =>
                              void runAction(() => contentApi.acknowledgeReview(clientId, rev.inbox_id), "Review marked done")
                            }
                          >
                            Mark reviewed
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <p className="text-sm text-[var(--gtm-muted)]">Loading pause rules...</p>
          )}
        </Panel>
      </div>

      <ModalForm
        open={rejectFor !== null}
        onClose={() => setRejectFor(null)}
        title="Reject this post"
        description="Rejecting stops this piece, logs the reason on the topic, and auto-pauses Content if rejected twice."
        submitLabel="Reject post"
        submitDisabled={busy}
        onSubmit={async () => {
          if (!rejectFor) return;
          await runAction(
            () => contentApi.rejectSchedule(clientId, rejectFor.id, rejectReason.trim() || "Rejected by operator"),
            "Post rejected",
          );
          setRejectFor(null);
        }}
      >
        <TextField
          label="Reason"
          multiline
          rows={3}
          value={rejectReason}
          onChange={(e) => setRejectReason(e.target.value)}
          placeholder="Off brand tone or needs stronger proof."
        />
      </ModalForm>

      <ModalForm
        open={fixFor !== null}
        onClose={() => setFixFor(null)}
        title="Send back with a fix note"
        description="Moves the post back to draft so it can be edited before re-scheduling."
        submitLabel="Send back"
        submitDisabled={busy || !fixNote.trim()}
        onSubmit={async () => {
          if (!fixFor) return;
          await runAction(
            () => contentApi.fixSchedule(clientId, fixFor.id, fixNote.trim()),
            "Sent back to draft",
          );
          setFixFor(null);
        }}
      >
        <TextField
          label="What should change?"
          multiline
          rows={3}
          value={fixNote}
          onChange={(e) => setFixNote(e.target.value)}
          placeholder="Shorten the opening line and add a clearer CTA."
        />
      </ModalForm>

      <ModalForm
        open={liveUrlTarget !== null}
        onClose={() => setLiveUrlTarget(null)}
        title={`Confirm live URL for ${liveUrlTarget?.label ?? ""}`}
        description="Paste the published post link so it moves to Sent and 48h/7d results can be tracked."
        submitLabel="Save live URL"
        submitDisabled={busy || !/^https?:\/\//i.test(liveUrl.trim())}
        onSubmit={async () => {
          if (!liveUrlTarget) return;
          await runAction(
            () => contentApi.confirmLiveUrl(clientId, liveUrlTarget.scheduleId, liveUrlTarget.accountId, liveUrl.trim()),
            "Live URL saved",
          );
          setLiveUrlTarget(null);
        }}
      >
        <TextField label="Live post URL" value={liveUrl} onChange={(e) => setLiveUrl(e.target.value)} placeholder="https://" />
      </ModalForm>

      <ModalForm
        open={tgPreview !== null}
        onClose={() => setTgPreview(null)}
        title="Telegram approval card"
        description={tgPreview?.note}
        submitLabel="Close"
        onSubmit={() => setTgPreview(null)}
      >
        {tgPreview?.payload ? (
          <div className="space-y-3">
            <pre className="whitespace-pre-wrap break-words rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3.5 text-xs text-[var(--gtm-ink)]">
              {tgPreview.payload.text.replace(/<[^>]+>/g, "")}
            </pre>
            <div className="flex flex-wrap gap-2">
              {(tgPreview.payload.reply_markup?.inline_keyboard ?? []).flat().map((btn, idx) => (
                <StatusPill key={idx} tone="neutral" size="sm">
                  {btn.text}
                </StatusPill>
              ))}
            </div>
          </div>
        ) : (
          <Notice>No Telegram preview available.</Notice>
        )}
      </ModalForm>
    </div>
  );
}
