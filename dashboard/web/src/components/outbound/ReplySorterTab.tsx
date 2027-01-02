"use client";

import { useCallback, useEffect, useState } from "react";
import { Ban, Inbox, Send, Sparkles, Trash2 } from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  IconCircleButton,
  Panel,
  StatusPill,
  TextField,
  TINT_BG,
  type StatusTone,
} from "@/components/ui";
import outboundApi, { type SortedReplyItem, type SuppressionRow } from "./outboundApi";
import { errorText, Notice, timeAgo, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  sendingStopped: boolean;
}

const CATEGORY_TONE: Record<string, StatusTone> = {
  interested: "good",
  later: "waiting",
  out_of_office: "info",
  not_interested: "soft",
  unsubscribe: "danger",
  bounce: "danger",
};

export default function ReplySorterTab({ clientId, toast, refreshKey, onChanged, sendingStopped }: Props) {
  const [replies, setReplies] = useState<SortedReplyItem[]>([]);
  const [suppression, setSuppression] = useState<SuppressionRow[]>([]);
  const [senderEmail, setSenderEmail] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [replyText, setReplyText] = useState("");
  const [manualEmail, setManualEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await outboundApi.replies(clientId);
      setReplies(res.replies);
      setSuppression(res.suppression);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const classify = async () => {
    if (!senderEmail.trim() || !replyText.trim()) return;
    setBusy(true);
    try {
      const res = await outboundApi.classifyReply(clientId, {
        sender_email: senderEmail.trim(),
        company_name: companyName.trim(),
        reply_text: replyText.trim(),
      });
      toast({
        title: `Sorted as ${res.category}`,
        message: res.suppressed
          ? "Contact added to global suppression list and sequence stopped."
          : res.inbox_id
            ? "Response draft placed in Inbox (L2) and deal updated."
            : "Sequence stopped.",
        tone: res.suppressed ? "waiting" : "done",
      });
      setSenderEmail("");
      setCompanyName("");
      setReplyText("");
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Classification failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const approveDraft = async (inboxId: number) => {
    setBusy(true);
    try {
      await outboundApi.approveReplyDraft(clientId, inboxId);
      toast({ title: "Reply approved and queued", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Send failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const addSup = async () => {
    if (!manualEmail.trim()) return;
    setBusy(true);
    try {
      await outboundApi.addSuppression(clientId, manualEmail.trim(), "manual");
      setManualEmail("");
      toast({ title: "Added to suppression list", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not add suppression", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const removeSup = async (entryId: number) => {
    setBusy(true);
    try {
      await outboundApi.removeSuppression(clientId, entryId);
      toast({ title: "Removed from suppression list", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not remove", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      <div className="grid gap-6 2xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="min-w-0 space-y-6">
          <Panel
            tone="sand"
            title="Sort Inbound Reply (L3)"
            subtitle="Opt-outs are suppressed; positive replies get a draft and update Deals."
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label="Prospect Email"
                value={senderEmail}
                onChange={(e) => setSenderEmail(e.target.value)}
                placeholder="maya@meridianclinics.example"
              />
              <TextField
                label="Company (optional)"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                placeholder="Meridian Clinics Group"
              />
            </div>
            <div className="mt-3">
              <TextField
                label="Reply Text"
                multiline
                rows={3}
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                placeholder="Paste a reply, for example: 'Interested. Does Thursday work for a short look?' or 'Please unsubscribe me.'"
              />
            </div>
            <div className="mt-3 flex justify-end">
              <Button icon={Sparkles} disabled={busy || !senderEmail.trim() || !replyText.trim()} onClick={() => void classify()}>
                Classify & route reply
              </Button>
            </div>
          </Panel>

          <Panel
            title="Positive Replies & L2 Response Drafts"
            subtitle="Every AI response waits here for human approval before sending."
          >
            {replies.length === 0 ? (
              <EmptyState
                icon={Inbox}
                title="No replies routed yet"
                description="Positive replies from Instantly webhooks or manual classification appear here with an L2 response draft."
              />
            ) : (
              <ul className="space-y-3">
                {replies.map((r) => (
                  <li key={r.find_id} className="glass-card rounded-[24px] p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-[1_1_14rem] break-words">
                        <p className="text-sm font-semibold text-[var(--gtm-ink)]">
                          {r.company_name} ({r.contact_email})
                        </p>
                        <p className="text-[11px] text-[var(--gtm-muted)]">
                          {r.deal_id ? `Deal #${r.deal_id}` : "No deal linked"} {r.created_at ? `| ${timeAgo(r.created_at)}` : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusPill tone={CATEGORY_TONE[r.category] ?? "neutral"} size="sm">{r.category}</StatusPill>
                        <StatusPill tone={r.decision === "sent" || r.decision === "handed_off" ? "done" : "waiting"} size="sm">
                          {r.decision}
                        </StatusPill>
                      </div>
                    </div>
                    <p className={`mt-2 break-words rounded-xl p-2.5 text-xs text-[var(--gtm-muted)] ${TINT_BG.blue}`}>
                      Prospect wrote: {r.reply_text}
                    </p>
                    {r.draft_text && (
                      <div className="mt-2.5">
                        <p className="whitespace-pre-line break-words rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-sm text-[var(--gtm-ink)]">
                          {r.draft_text}
                        </p>
                        {r.inbox_id && r.decision === "pending" && (
                          <div className="mt-2.5 flex justify-end">
                            <Button
                              size="sm"
                              icon={Send}
                              disabled={busy || sendingStopped}
                              onClick={() => void approveDraft(r.inbox_id!)}
                            >
                              Approve & send reply
                            </Button>
                          </div>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <Panel
          tone="rose"
          title="Do-Not-Contact Suppression List"
          subtitle="These emails are never contacted."
        >
          <div className="flex items-end gap-2">
            <TextField
              label="Add email manually"
              value={manualEmail}
              onChange={(e) => setManualEmail(e.target.value)}
              placeholder="optout@company.com"
              className="min-w-0 flex-1"
            />
            <Button size="sm" variant="secondary" icon={Ban} disabled={busy || !manualEmail.trim()} onClick={() => void addSup()}>
              Block
            </Button>
          </div>

          <ul className="mt-4 space-y-2">
            {suppression.length === 0 ? (
              <li className="py-6 text-center text-xs text-[var(--gtm-muted)]">No suppressed emails yet.</li>
            ) : (
              suppression.map((s) => (
                <li key={s.id}>
                  <Card padding="sm" compact>
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-[var(--gtm-ink)]">{s.email}</p>
                        <p className="text-[11px] text-[var(--gtm-muted)]">
                          Reason: {s.reason} {s.created_at ? `| ${timeAgo(s.created_at)}` : ""}
                        </p>
                      </div>
                      <IconCircleButton
                        icon={Trash2}
                        size="sm"
                        label={`Remove ${s.email}`}
                        onClick={() => void removeSup(s.id)}
                      />
                    </div>
                  </Card>
                </li>
              ))
            )}
          </ul>
        </Panel>
      </div>
    </div>
  );
}
