"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, Download, ExternalLink, Mail, PenLine, Play, Plus, RefreshCw, Send, ShieldCheck, X } from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  IconCircleButton,
  ModalForm,
  Panel,
  StatusPill,
  TextField,
  SelectField,
} from "@/components/ui";
import outboundApi, { type Campaign, type CampaignQueueItem, type IcpTarget } from "./outboundApi";
import { errorText, Notice, ScorePill, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  sendingStopped: boolean;
}

export default function CampaignsTab({ clientId, toast, refreshKey, onChanged, sendingStopped }: Props) {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [icps, setIcps] = useState<IcpTarget[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [activeCamp, setActiveCamp] = useState<Campaign | null>(null);
  const [queue, setQueue] = useState<CampaignQueueItem[]>([]);

  const [createOpen, setCreateOpen] = useState(false);
  const [campForm, setCampForm] = useState({
    name: "",
    icp_id: "",
    sending_domain: "mail.assignxperts.example",
    domain_warmed: true,
    daily_limit: "50",
  });

  const [editingInboxId, setEditingInboxId] = useState<number | null>(null);
  const [editText, setEditText] = useState("");
  const [noteOpenId, setNoteOpenId] = useState<number | null>(null);
  const [noteText, setNoteText] = useState("");
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadCampaigns = useCallback(async () => {
    try {
      const [cRes, iRes] = await Promise.all([outboundApi.campaigns(clientId), outboundApi.icps(clientId)]);
      setCampaigns(cRes.campaigns);
      setIcps(iRes.icps);
      if (cRes.campaigns.length > 0 && selectedId === null) {
        setSelectedId(cRes.campaigns[0].id);
      }
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, selectedId]);

  const loadQueue = useCallback(async () => {
    if (selectedId === null) {
      setActiveCamp(null);
      setQueue([]);
      return;
    }
    try {
      const res = await outboundApi.campaignQueue(clientId, selectedId);
      setActiveCamp(res.campaign);
      setQueue(res.items);
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, selectedId]);

  useEffect(() => {
    void loadCampaigns();
  }, [loadCampaigns, refreshKey]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue, refreshKey]);

  const run = async (fn: () => Promise<unknown>, okTitle: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title: okTitle, tone: "done" });
      await loadCampaigns();
      await loadQueue();
      onChanged();
    } catch (e) {
      toast({ title: "Action failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const copyEmail = async (item: CampaignQueueItem) => {
    try {
      await navigator.clipboard.writeText(`Subject: ${item.subject}\n\n${item.body}`);
      setCopiedId(item.inbox_id);
      toast({ title: "Email copied", message: `Ready to paste for ${item.contact_email}.`, tone: "done" });
      setTimeout(() => setCopiedId((cur) => (cur === item.inbox_id ? null : cur)), 1800);
    } catch {
      toast({ title: "Copy failed", message: "Select and copy the email text manually.", tone: "waiting" });
    }
  };

  const exportCsv = () => {
    if (queue.length === 0) return;
    const esc = (v: string) => `"${(v || "").replace(/"/g, '""')}"`;
    const header = ["company", "contact_email", "subject", "body", "personal_fact", "status"].join(",");
    const rows = queue.map((q) =>
      [esc(q.company_name), esc(q.contact_email), esc(q.subject), esc(q.body), esc(q.personal_fact), esc(q.decision)].join(","),
    );
    const blob = new Blob([[header, ...rows].join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${activeCamp?.name?.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "outbound"}-emails.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast({ title: "CSV exported", message: `${queue.length} email(s) exported.`, tone: "done" });
  };

  const createCamp = async () => {
    setBusy(true);
    try {
      const created = await outboundApi.createCampaign(clientId, {
        name: campForm.name,
        icp_id: campForm.icp_id ? Number(campForm.icp_id) : null,
        sending_domain: campForm.sending_domain,
        domain_warmed: campForm.domain_warmed,
        daily_limit: Number(campForm.daily_limit) || 50,
      });
      setSelectedId(created.id);
      setCreateOpen(false);
      setCampForm({ ...campForm, name: "" });
      toast({ title: "Campaign created", message: "First 20 first-emails require L2 approval.", tone: "done" });
      await loadCampaigns();
      onChanged();
    } catch (e) {
      toast({ title: "Could not create campaign", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      <div className="grid gap-6 xl:grid-cols-[360px_1fr]">
        <Panel
          title="Outbound Campaigns"
          subtitle="Warmed domains + 20-sample L2 pilot gate before L3 follow-ups."
          actions={<IconCircleButton icon={Plus} label="New campaign" onClick={() => setCreateOpen(true)} />}
        >
          {campaigns.length === 0 ? (
            <EmptyState
              icon={Mail}
              title="No campaigns yet"
              description="Create a campaign, enroll verified leads, and approve the first 20 emails one by one."
              action={{ label: "Create campaign", onClick: () => setCreateOpen(true) }}
            />
          ) : (
            <ul className="space-y-3">
              {campaigns.map((c) => {
                const isSelected = selectedId === c.id;
                const pct = Math.min(100, Math.round((c.pilot_approved_count / Math.max(1, c.pilot_sample_size)) * 100));
                return (
                  <li key={c.id}>
                    <Card padding="md" compact>
                      <button
                        type="button"
                        onClick={() => setSelectedId(c.id)}
                        className="w-full text-left"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{c.name}</p>
                            <p className="mt-0.5 truncate text-[11px] text-[var(--gtm-muted)]">
                              {c.sending_domain || "No domain"} | {c.enrolled_count} enrolled | {c.pending_approval_count} pending
                            </p>
                          </div>
                          <StatusPill tone={c.pilot_gate_passed ? "done" : isSelected ? "waiting" : "neutral"} size="sm">
                            {c.pilot_gate_passed ? "Pilot Passed" : `Pilot ${c.pilot_approved_count}/${c.pilot_sample_size}`}
                          </StatusPill>
                        </div>
                        <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-[var(--gtm-hairline)]">
                          <div
                            className="h-full rounded-full bg-[var(--gtm-periwinkle)] transition-all"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </button>
                    </Card>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        <Panel
          title={activeCamp ? activeCamp.name : "Sequence Approval Queue"}
          subtitle={
            activeCamp
              ? `20-sample pilot: ${activeCamp.pilot_approved_count}/${activeCamp.pilot_sample_size} approved. Step 1 is L2; follow-ups (L3) stop automatically on reply or suppression.`
              : "Pick a campaign on the left to enroll verified leads and review step-1 drafts."
          }
          actions={
            activeCamp && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  icon={Plus}
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      const res = await outboundApi.enrollCampaign(clientId, activeCamp.id, { limit: 5 });
                      if (res.enrolled_count === 0) {
                        toast({
                          title: "No verified leads to enroll",
                          message:
                            res.blocked_count > 0
                              ? `${res.blocked_count} skipped (unverified, suppressed, or duplicate).`
                              : "Pull or import verified leads first.",
                          tone: "waiting",
                        });
                      } else if (res.blocked_count > 0) {
                        toast({
                          title: `${res.enrolled_count} enrolled`,
                          message: `${res.blocked_count} skipped (unverified, suppressed, or duplicate).`,
                          tone: "info",
                        });
                      }
                    }, "Leads enrolled into L2 review")
                  }
                >
                  Enroll verified leads
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  icon={Play}
                  disabled={busy || sendingStopped || !activeCamp.pilot_gate_passed}
                  onClick={() => void run(() => outboundApi.runFollowups(clientId, activeCamp.id, false), "Follow-ups checked")}
                >
                  Run L3 follow-ups
                </Button>
                {queue.length > 0 && (
                  <Button size="sm" variant="secondary" icon={Download} onClick={exportCsv}>
                    Export CSV
                  </Button>
                )}
                {activeCamp.pilot_gate_passed && activeCamp.pending_approval_count > 0 && (
                  <Button
                    size="sm"
                    icon={ShieldCheck}
                    disabled={busy || sendingStopped}
                    onClick={() => void run(() => outboundApi.approveBatch(clientId, activeCamp.id, 20), "Batch approved")}
                  >
                    Approve next batch
                  </Button>
                )}
              </div>
            )
          }
        >
          {activeCamp && !activeCamp.pilot_gate_passed && (
            <div className="mb-4">
              <Notice>
                Pilot gate active: approve {activeCamp.pilot_remaining} more first-email draft(s) one by one ({activeCamp.pilot_approved_count}/{activeCamp.pilot_sample_size}) before unlocking L3 follow-ups and batch sending.
              </Notice>
            </div>
          )}

          {!activeCamp ? (
            <EmptyState
              icon={Mail}
              title="No campaign selected"
              description="Create or select a campaign on the left."
            />
          ) : queue.length === 0 ? (
            <EmptyState
              icon={Mail}
              title="No sequences queued yet"
              description="Click 'Enroll verified leads' to generate 110-word step-1 emails with one personal website/trigger fact and a mandatory opt-out line."
              action={{
                label: "Enroll verified leads",
                onClick: () => void run(() => outboundApi.enrollCampaign(clientId, activeCamp.id, { limit: 5 }), "Leads enrolled"),
              }}
            />
          ) : (
            <ul className="space-y-4">
              {queue.map((item) => {
                const isEditing = editingInboxId === item.inbox_id;
                const isSent = item.decision === "sent" || item.decision === "handed_off";
                return (
                  <li key={item.inbox_id} className="glass-card rounded-[28px] p-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-semibold text-[var(--gtm-ink)]">
                          {item.company_name} ({item.contact_email})
                        </p>
                        <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                          Subject: {item.subject} | {item.word_count} / 110 words | Sent steps: {item.sent_steps.join(", ") || "none"}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <ScorePill score={item.score} />
                        <StatusPill tone="neutral" size="sm">{item.automation_level}</StatusPill>
                        {item.sequence_stopped ? (
                          <StatusPill tone="danger" size="sm">Stopped: {item.stop_reason || "replied"}</StatusPill>
                        ) : isSent ? (
                          <StatusPill tone="done" size="sm">Step 1 pushed</StatusPill>
                        ) : (
                          <StatusPill tone="waiting" size="sm">Needs approval</StatusPill>
                        )}
                      </div>
                    </div>

                    {item.personal_fact && (
                      <p className="mt-2 rounded-xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-3 py-1.5 text-xs text-[var(--gtm-muted)]">
                        Personal fact used: {item.personal_fact}
                      </p>
                    )}

                    <div className="mt-3">
                      {isEditing ? (
                        <TextField
                          label="Step 1 Email Body (max 110 words, 1 question, opt-out line)"
                          multiline
                          rows={6}
                          value={editText}
                          onChange={(e) => setEditText(e.target.value)}
                        />
                      ) : (
                        <p className="whitespace-pre-line rounded-[20px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3.5 text-sm leading-relaxed text-[var(--gtm-ink)]">
                          {item.body}
                        </p>
                      )}
                    </div>

                    {item.violations.length > 0 && (
                      <div className="mt-2.5 space-y-1">
                        {item.violations.map((v) => (
                          <p key={`${v.code}-${v.message}`} className="text-xs text-[var(--gtm-coral)]">
                            Check failed ({v.code}): {v.message}
                          </p>
                        ))}
                      </div>
                    )}

                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                      <TruthChips origin={item.origin} aiMode={item.ai_mode} sendMode={item.send_mode} />
                      <div className="flex flex-wrap gap-2">
                        {isEditing ? (
                          <>
                            <Button
                              size="sm"
                              icon={Check}
                              disabled={busy}
                              onClick={() =>
                                void run(async () => {
                                  await outboundApi.editSequence(clientId, item.inbox_id, editText);
                                  setEditingInboxId(null);
                                }, "Draft saved")
                              }
                            >
                              Save edit
                            </Button>
                            <Button size="sm" variant="ghost" onClick={() => setEditingInboxId(null)}>Cancel</Button>
                          </>
                        ) : (
                          <>
                            <Button
                              size="sm"
                              variant="secondary"
                              icon={copiedId === item.inbox_id ? Check : Copy}
                              onClick={() => void copyEmail(item)}
                            >
                              {copiedId === item.inbox_id ? "Copied" : "Copy email"}
                            </Button>
                            <a
                              href={`mailto:${encodeURIComponent(item.contact_email)}?subject=${encodeURIComponent(item.subject)}&body=${encodeURIComponent(item.body)}`}
                              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-3 text-xs font-medium text-[var(--gtm-ink)] transition hover:bg-[var(--gtm-glass-strong)]"
                            >
                              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                              Open in Mail
                            </a>
                            {!isSent && item.decision === "pending" && (
                              <>
                                <Button
                                  size="sm"
                                  icon={Send}
                                  disabled={busy || sendingStopped}
                                  onClick={() =>
                                    void run(
                                      () => outboundApi.approveEmail(clientId, activeCamp.id, item.inbox_id),
                                      "Approved & pushed to Instantly",
                                    )
                                  }
                                >
                                  Approve & send
                                </Button>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  icon={PenLine}
                                  onClick={() => {
                                    setEditText(item.body);
                                    setEditingInboxId(item.inbox_id);
                                  }}
                                >
                                  Edit
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  icon={RefreshCw}
                                  onClick={() => {
                                    setNoteText("");
                                    setNoteOpenId(item.inbox_id);
                                  }}
                                >
                                  Redraft
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  icon={X}
                                  disabled={busy}
                                  onClick={() =>
                                    void run(
                                      () => outboundApi.rejectEmail(clientId, activeCamp.id, item.inbox_id, "Skipped by operator"),
                                      "Draft skipped",
                                    )
                                  }
                                >
                                  Skip
                                </Button>
                              </>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>

      <ModalForm
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Outbound Campaign"
        description="First 20 first-emails are approved one by one (L2) before L3 follow-ups unlock."
        submitLabel={busy ? "Creating..." : "Create campaign"}
        submitDisabled={busy || !campForm.name.trim()}
        onSubmit={() => void createCamp()}
      >
        <div className="space-y-3">
          <TextField
            label="Campaign Name"
            value={campForm.name}
            onChange={(e) => setCampForm({ ...campForm, name: e.target.value })}
            placeholder="Q1 Operations Leaders"
          />
          <SelectField
            label="Target ICP (optional)"
            value={campForm.icp_id}
            onChange={(v) => setCampForm({ ...campForm, icp_id: v })}
            options={[
              { value: "", label: "Any qualified lead" },
              ...icps.map((i) => ({ value: String(i.id), label: i.name })),
            ]}
          />
          <TextField
            label="Warmed Sending Domain"
            value={campForm.sending_domain}
            onChange={(e) => setCampForm({ ...campForm, sending_domain: e.target.value })}
            placeholder="mail.assignxperts.example"
          />
          <label className="flex items-center gap-2 px-1 text-xs font-medium text-[var(--gtm-ink)]">
            <input
              type="checkbox"
              checked={campForm.domain_warmed}
              onChange={(e) => setCampForm({ ...campForm, domain_warmed: e.target.checked })}
            />
            Sending domain is warmed and DNS-verified (SPF/DKIM/DMARC)
          </label>
          <TextField
            label="Daily Send Limit"
            type="number"
            min={1}
            max={500}
            value={campForm.daily_limit}
            onChange={(e) => setCampForm({ ...campForm, daily_limit: e.target.value })}
          />
        </div>
      </ModalForm>

      <ModalForm
        open={noteOpenId !== null}
        onClose={() => setNoteOpenId(null)}
        title="Redraft with a note"
        description="Tell the email writer what to change for step 1."
        submitLabel="Redraft"
        submitDisabled={busy}
        onSubmit={() => {
          if (noteOpenId === null) return;
          const id = noteOpenId;
          setNoteOpenId(null);
          void run(() => outboundApi.redraftSequence(clientId, id, noteText), "Sequence redrafted");
        }}
      >
        <TextField
          label="Note for writer"
          multiline
          rows={3}
          value={noteText}
          onChange={(e) => setNoteText(e.target.value)}
          placeholder="Keep it shorter and focus on multi-branch SLA handoffs."
        />
      </ModalForm>
    </div>
  );
}
