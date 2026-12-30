"use client";

import { useCallback, useEffect, useState } from "react";
import { CalendarCheck, Phone, PhoneMissed, PhoneOff, RefreshCw, Voicemail } from "lucide-react";
import {
  Button,
  EmptyState,
  Panel,
  StatusPill,
  TextField,
} from "@/components/ui";
import outboundApi, { type CallQueueItem } from "./outboundApi";
import { errorText, Notice, ScorePill, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

const OUTCOME_LABELS: Record<string, string> = {
  connected: "Connected",
  voicemail: "Voicemail",
  no_answer: "No answer",
  booked: "Booked",
  not_interested: "Not interested",
};

export default function CallListTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [calls, setCalls] = useState<CallQueueItem[]>([]);
  const [includeCompleted, setIncludeCompleted] = useState(false);
  const [notesByOpp, setNotesByOpp] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await outboundApi.calls(clientId, includeCompleted);
      setCalls(res.calls);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, includeCompleted]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const refreshBrief = async (oppId: number) => {
    setBusyId(oppId);
    try {
      await outboundApi.refreshCallBrief(clientId, oppId);
      toast({ title: "60-second brief updated", tone: "done" });
      await load();
    } catch (e) {
      toast({ title: "Could not refresh brief", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyId(null);
    }
  };

  const logOutcome = async (item: CallQueueItem, outcome: string) => {
    setBusyId(item.opportunity_id);
    try {
      const res = await outboundApi.logCallOutcome(
        clientId,
        item.opportunity_id,
        outcome,
        notesByOpp[item.opportunity_id] ?? "",
      );
      toast({
        title: `Logged: ${OUTCOME_LABELS[outcome] ?? outcome}`,
        message: res.deal_id ? `Deal #${res.deal_id} updated.` : "Outcome saved.",
        tone: outcome === "booked" ? "done" : "info",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not log outcome", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Panel
      title="Cold Call List & 60-Second Briefs"
      subtitle="Grounded facts from website and Apollo data, plus one-tap call outcome logging."
      actions={
        <Button
          size="sm"
          variant={includeCompleted ? "primary" : "secondary"}
          onClick={() => setIncludeCompleted((v) => !v)}
        >
          {includeCompleted ? "Showing completed calls" : "Hide completed"}
        </Button>
      }
    >
      {error && <Notice tone="warning">{error}</Notice>}

      {calls.length === 0 ? (
        <EmptyState
          icon={Phone}
          title="No prospects in call queue"
          description="Pull and verify leads in ICP & Lead Discovery first. Qualified prospects appear here automatically with a 60-second call brief."
        />
      ) : (
        <ul className="space-y-4">
          {calls.map((c) => {
            const busy = busyId === c.opportunity_id;
            return (
              <li key={c.opportunity_id} className="glass-card rounded-[28px] p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-base font-semibold text-[var(--gtm-ink)]">
                      {c.company_name} {c.country ? `(${c.country})` : ""}
                    </p>
                    <p className="text-xs text-[var(--gtm-muted)]">
                      {c.contact_name} {c.contact_title ? `| ${c.contact_title}` : ""} {c.phone ? `| ${c.phone}` : ""} | {c.contact_email}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <ScorePill score={c.score} />
                    {c.last_outcome && (
                      <StatusPill tone={c.last_outcome === "booked" ? "done" : "neutral"} size="sm">
                        Last: {OUTCOME_LABELS[c.last_outcome] ?? c.last_outcome} ({c.call_attempts})
                      </StatusPill>
                    )}
                    {c.deal_id && <StatusPill tone="done" size="sm">Deal #{c.deal_id}</StatusPill>}
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={RefreshCw}
                      disabled={busy}
                      onClick={() => void refreshBrief(c.opportunity_id)}
                    >
                      Refresh brief
                    </Button>
                  </div>
                </div>

                <div className="mt-3 grid gap-3 rounded-[20px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3.5 lg:grid-cols-2">
                  <div className="space-y-2 text-xs">
                    <p className="font-semibold text-[var(--gtm-ink)]">60-Second Call Brief</p>
                    <p className="text-[var(--gtm-ink)]">
                      <b>Opener:</b> {c.call_brief.opener}
                    </p>
                    <p className="text-[var(--gtm-ink)]">
                      <b>Question:</b> {c.call_brief.question}
                    </p>
                    <p className="text-[var(--gtm-muted)]">
                      <b>Likely objection:</b> {c.call_brief.likely_objection}
                    </p>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <p className="font-semibold text-[var(--gtm-ink)]">Verified Source Facts</p>
                    {c.call_brief.facts.length === 0 ? (
                      <p className="text-[var(--gtm-muted)]">No website facts recorded yet.</p>
                    ) : (
                      <ul className="space-y-1">
                        {c.call_brief.facts.map((f, idx) => (
                          <li key={idx} className="text-[var(--gtm-ink)]">
                            {f.fact} <span className="text-[var(--gtm-muted)]">[{f.source}]</span>
                          </li>
                        ))}
                      </ul>
                    )}
                    <div className="pt-1">
                      <TruthChips origin={c.origin} aiMode={c.call_brief.ai_mode} />
                    </div>
                  </div>
                </div>

                <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-end">
                  <TextField
                    label="Call notes (optional)"
                    value={notesByOpp[c.opportunity_id] ?? ""}
                    onChange={(e) => setNotesByOpp({ ...notesByOpp, [c.opportunity_id]: e.target.value })}
                    placeholder="Key takeaway, next step, or who owns handoffs"
                    className="flex-1"
                  />
                  <div className="flex flex-wrap gap-1.5">
                    <Button size="sm" variant="secondary" icon={Phone} disabled={busy} onClick={() => void logOutcome(c, "connected")}>
                      Connected
                    </Button>
                    <Button size="sm" variant="secondary" icon={Voicemail} disabled={busy} onClick={() => void logOutcome(c, "voicemail")}>
                      Voicemail
                    </Button>
                    <Button size="sm" variant="ghost" icon={PhoneMissed} disabled={busy} onClick={() => void logOutcome(c, "no_answer")}>
                      No answer
                    </Button>
                    <Button size="sm" icon={CalendarCheck} disabled={busy} onClick={() => void logOutcome(c, "booked")}>
                      Booked
                    </Button>
                    <Button size="sm" variant="ghost" icon={PhoneOff} disabled={busy} onClick={() => void logOutcome(c, "not_interested")}>
                      Not interested
                    </Button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}
