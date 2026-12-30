"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Copy, ExternalLink, FileCheck2, PenLine, Send, X } from "lucide-react";
import { Button, EmptyState, ModalForm, Panel, PillTabs, StatusPill, TextField } from "@/components/ui";
import jobsApi, { type CopyProposalPayload, type ProposalItem } from "./jobsApi";
import { copyToClipboard, errorText, Notice, PlatformAvatar, ScorePill, timeAgo, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onFindJobs: () => void;
  sendingStopped: boolean;
}

function words(text: string): number {
  return (text.match(/\S+/g) ?? []).length;
}

function ProposalCard({
  p,
  clientId,
  toast,
  onChanged,
  sendingStopped,
}: {
  p: ProposalItem;
  clientId: string;
  toast: PushToast;
  onChanged: () => void;
  sendingStopped: boolean;
}) {
  const [text, setText] = useState(p.proposal_text);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [proposalUrl, setProposalUrl] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");
  const [stepsGuide, setStepsGuide] = useState<CopyProposalPayload | null>(null);

  useEffect(() => setText(p.proposal_text), [p.proposal_text]);

  const run = async (fn: () => Promise<unknown>, done: string, msg?: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title: done, message: msg, tone: "done" });
      onChanged();
      return true;
    } catch (e) {
      toast({ title: "Action failed", message: errorText(e), tone: "waiting" });
      return false;
    } finally {
      setBusy(false);
    }
  };

  const handleCopy = async () => {
    const ok = await copyToClipboard(text);
    try {
      const guide = await jobsApi.copyProposal(clientId, p.inbox_id);
      setStepsGuide(guide);
    } catch {
      /* copying still worked locally */
    }
    toast(
      ok
        ? { title: "Proposal copied", message: "Submit it on the platform yourself, then paste the proposal link.", tone: "done" }
        : { title: "Could not copy", message: "Select the text and copy it by hand.", tone: "waiting" },
    );
  };

  const submitted = ["sent", "replied", "won", "lost"].includes(p.status);
  const blocking = p.violations;
  const wordCount = words(text);

  return (
    <li className="glass-card rounded-[28px] p-4">
      <div className="flex items-start gap-3">
        <PlatformAvatar platform={p.platform} label={p.platform_label} />
        <div className="min-w-0 flex-1">
          <p className="line-clamp-2 text-sm font-semibold text-[var(--gtm-ink)]">{p.title}</p>
          <p className="mt-0.5 truncate text-[11px] text-[var(--gtm-muted)]">
            {p.platform_label}
            {p.budget_label ? ` · ${p.budget_label}` : ""}
            {p.client_region ? ` · ${p.client_region}` : ""}
            {p.versions > 1 ? ` · version ${p.versions}` : " · first draft"}
            {p.copied_at ? ` · copied ${timeAgo(p.copied_at)}` : ""}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <ScorePill score={p.score} />
          {submitted ? (
            <StatusPill tone="done" size="sm">Submitted</StatusPill>
          ) : p.status === "approved" ? (
            <StatusPill tone="done" size="sm">Approved (L2)</StatusPill>
          ) : (
            <StatusPill tone="waiting" size="sm">Submit by hand (L1)</StatusPill>
          )}
        </div>
      </div>

      {p.case_study_title && (
        <p className="mt-2 text-xs text-[var(--gtm-muted)]">
          Case study cited: <span className="font-semibold text-[var(--gtm-ink)]">{p.case_study_title}</span>
        </p>
      )}

      <div className="mt-3">
        {editing ? (
          <TextField label="Proposal text" multiline rows={8} value={text} onChange={(e) => setText(e.target.value)} />
        ) : (
          <p className="whitespace-pre-line rounded-[20px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3.5 text-sm leading-relaxed text-[var(--gtm-ink)]">
            {text}
          </p>
        )}
        <div className="mt-1.5 flex items-center justify-between text-[11px] text-[var(--gtm-muted)]">
          <span className={wordCount > p.word_limit ? "font-semibold text-[var(--gtm-coral)]" : ""}>
            {wordCount} / {p.word_limit} words max
          </span>
          <span>{text.length} characters</span>
        </div>
      </div>

      {(blocking.length > 0 || p.validator_warnings.length > 0 || p.ai_warnings.length > 0) && (
        <div className="mt-3 space-y-1.5">
          {blocking.map((v) => (
            <p key={`${v.code}-${v.message}`} className="flex items-start gap-2 text-xs text-[var(--gtm-ink)]">
              <span aria-hidden="true" className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[var(--gtm-coral)]" />
              <span><b>Fix before approving:</b> {v.message}</span>
            </p>
          ))}
          {[...p.validator_warnings, ...p.ai_warnings].map((w) => (
            <p key={w} className="flex items-start gap-2 text-xs text-[var(--gtm-muted)]">
              <span aria-hidden="true" className="mt-1 h-2 w-2 shrink-0 rounded-full border border-[var(--gtm-coral)]" />
              {w}
            </p>
          ))}
        </div>
      )}

      {stepsGuide && (
        <div className="mt-3 rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs text-[var(--gtm-ink)]">
          <p className="font-semibold">Manual submit steps ({stepsGuide.platform_label}):</p>
          <ol className="mt-1 list-decimal space-y-0.5 pl-4 text-[var(--gtm-muted)]">
            {stepsGuide.submit_steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </div>
      )}

      <div className="mt-3">
        <TruthChips origin={p.origin} aiMode={p.ai_mode} sendMode={p.send_mode} />
      </div>

      {submitted ? (
        <p className="mt-3 text-xs text-[var(--gtm-muted)]">
          Submitted by {p.submitted_by || "a teammate"} {timeAgo(p.submitted_at)}.{" "}
          {p.proposal_url && (
            <a className="font-semibold text-[var(--gtm-ink)] underline" href={p.proposal_url} target="_blank" rel="noopener noreferrer">
              Open submitted proposal
            </a>
          )}
        </p>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2">
          {editing ? (
            <>
              <Button
                size="sm"
                icon={Check}
                disabled={busy}
                onClick={async () => {
                  if (await run(() => jobsApi.editProposal(clientId, p.inbox_id, text), "Edit saved")) setEditing(false);
                }}
              >
                Save edit
              </Button>
              <Button size="sm" variant="ghost" onClick={() => { setText(p.proposal_text); setEditing(false); }}>
                Cancel
              </Button>
            </>
          ) : (
            <>
              {p.status !== "approved" && (
                <Button
                  size="sm"
                  icon={Check}
                  disabled={busy || blocking.length > 0}
                  onClick={() => void run(() => jobsApi.approveProposal(clientId, p.inbox_id), "Proposal approved")}
                >
                  Approve
                </Button>
              )}
              <Button size="sm" variant={p.status === "approved" ? "primary" : "secondary"} icon={Copy} onClick={() => void handleCopy()} disabled={sendingStopped}>
                Copy proposal
              </Button>
              {p.job_url && (
                <a
                  href={p.job_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
                >
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open job
                </a>
              )}
              <Button
                size="sm"
                variant="secondary"
                icon={Send}
                onClick={() => {
                  setSubmitError("");
                  setProposalUrl("");
                  setSubmitOpen(true);
                }}
              >
                Mark submitted
              </Button>
              <Button size="sm" variant="ghost" icon={PenLine} onClick={() => setEditing(true)}>
                Edit
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setNoteOpen(true)}>
                Redraft with a note
              </Button>
              <Button
                size="sm"
                variant="ghost"
                icon={X}
                onClick={() => void run(() => jobsApi.skipProposal(clientId, p.inbox_id, "Not worth a bid"), "Proposal skipped")}
              >
                Skip
              </Button>
            </>
          )}
        </div>
      )}

      <ModalForm
        open={submitOpen}
        onClose={() => setSubmitOpen(false)}
        title="Mark proposal as submitted"
        description="Paste the URL of the proposal you submitted by hand. This logs a manual send and starts win-rate tracking."
        submitLabel="Save proposal link"
        submitDisabled={busy || !/^https?:\/\//i.test(proposalUrl.trim())}
        onSubmit={async () => {
          setBusy(true);
          setSubmitError("");
          try {
            const res = await jobsApi.markSubmitted(
              clientId,
              p.inbox_id,
              proposalUrl.trim(),
              text !== p.proposal_text ? text : "",
            );
            toast({
              title: res.duplicate ? "Already recorded" : "Marked as submitted",
              message: res.warnings[0] ?? "You can now track views, replies, and hires in Metrics & Win Rates.",
              tone: "done",
            });
            setSubmitOpen(false);
            onChanged();
          } catch (e) {
            setSubmitError(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <TextField
          label="Submitted proposal URL"
          value={proposalUrl}
          onChange={(e) => setProposalUrl(e.target.value)}
          placeholder="https://www.upwork.com/ab/proposals/..."
          error={submitError || undefined}
          hint={`Paste your submitted proposal link from ${p.platform_label}.`}
        />
      </ModalForm>

      <ModalForm
        open={noteOpen}
        onClose={() => setNoteOpen(false)}
        title="Redraft proposal with a note"
        description="Describe what to adjust. The writer keeps the 180-word cap, AMC upsell, and single clarifying question."
        submitLabel="Redraft"
        submitDisabled={busy || note.trim().length < 3}
        onSubmit={async () => {
          if (
            p.opportunity_id &&
            (await run(() => jobsApi.draftProposal(clientId, p.opportunity_id as number, { note }), "Proposal redrafted"))
          ) {
            setNote("");
            setNoteOpen(false);
          }
        }}
      >
        <TextField
          label="Note for writer"
          multiline
          rows={3}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Focus on checkout speed first, keep the AMC line concise, ask about their theme version."
        />
      </ModalForm>
    </li>
  );
}

export default function ProposalsTab({ clientId, toast, refreshKey, onChanged, onFindJobs, sendingStopped }: Props) {
  const [state, setState] = useState<"open" | "submitted" | "skipped">("open");
  const [proposals, setProposals] = useState<ProposalItem[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setProposals((await jobsApi.proposals(clientId, state)).proposals);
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
      title="Proposals and manual submit"
      subtitle="Approve (L2), copy, submit on the platform by hand (L1), then paste your proposal link."
      center={
        <PillTabs
          label="Proposal filter"
          size="sm"
          active={state}
          onChange={(id) => setState(id as "open" | "submitted" | "skipped")}
          tabs={[
            { id: "open", label: "To review & submit" },
            { id: "submitted", label: "Submitted" },
            { id: "skipped", label: "Skipped" },
          ]}
        />
      }
    >
      {sendingStopped && (
        <div className="mb-4">
          <Notice tone="warning">Sending is stopped or Jobs is paused. Hold off on submitting proposals until it is turned back on.</Notice>
        </div>
      )}
      {error && <Notice tone="warning">{error}</Notice>}

      {proposals && proposals.length === 0 ? (
        <EmptyState
          icon={FileCheck2}
          title={state === "open" ? "No proposals waiting" : state === "submitted" ? "No submitted proposals yet" : "Nothing skipped"}
          description={
            state === "open"
              ? "Qualified jobs (score 7+) automatically receive an L2 proposal draft with a matched case study, AMC upsell, and one question."
              : "Proposals you submit by hand appear here with their live proposal links."
          }
          action={state === "open" ? { label: "Look at found jobs", onClick: onFindJobs } : undefined}
        />
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2">
          {(proposals ?? []).map((p) => (
            <ProposalCard
              key={p.inbox_id}
              p={p}
              clientId={clientId}
              toast={toast}
              onChanged={() => {
                void load();
                onChanged();
              }}
              sendingStopped={sendingStopped}
            />
          ))}
        </ul>
      )}
    </Panel>
  );
}
