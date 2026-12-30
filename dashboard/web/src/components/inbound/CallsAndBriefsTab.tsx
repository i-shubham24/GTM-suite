"use client";

import { useCallback, useEffect, useState } from "react";
import { BookOpen, Copy, ExternalLink, FileText, PhoneCall, Sparkles } from "lucide-react";
import { Button, EmptyState, Panel, StatusPill, TextField } from "@/components/ui";
import inboundApi, {
  type CallSummaryCreateResult,
  type CallSummaryRecord,
  type DealBriefOption,
  type PreCallBriefRecord,
} from "./inboundApi";
import { Notice, SELECT_CLASS, copyToClipboard, errorText, timeAgo, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

export default function CallsAndBriefsTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [deals, setDeals] = useState<DealBriefOption[]>([]);
  const [briefs, setBriefs] = useState<PreCallBriefRecord[]>([]);
  const [summaries, setSummaries] = useState<CallSummaryRecord[]>([]);
  const [selectedDealId, setSelectedDealId] = useState<number>(0);
  const [selectedBrief, setSelectedBrief] = useState<PreCallBriefRecord | null>(null);
  const [transcript, setTranscript] = useState("");
  const [noteSource, setNoteSource] = useState<"transcript" | "meet_doc">("transcript");
  const [latestSummary, setLatestSummary] = useState<CallSummaryCreateResult | null>(null);
  const [busyBrief, setBusyBrief] = useState(false);
  const [busySummary, setBusySummary] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await inboundApi.callsAndBriefs(clientId);
      setDeals(res.deals);
      setBriefs(res.briefs);
      setSummaries(res.call_summaries);
      setSelectedDealId((prev) => (prev && res.deals.some((d) => d.id === prev) ? prev : res.deals[0]?.id ?? 0));
      setSelectedBrief((prev) => {
        if (prev) {
          const hit = res.briefs.find((b) => b.activity_id === prev.activity_id);
          if (hit) return hit;
        }
        return res.briefs[0] ?? null;
      });
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const buildBrief = async () => {
    if (!selectedDealId) return;
    setBusyBrief(true);
    try {
      const res = await inboundApi.buildPreCallBrief(clientId, selectedDealId);
      toast({
        title: res.created ? "Pre-call brief created (L3)" : "Loaded existing brief",
        message: "Saved to the deal timeline with source links.",
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not build brief", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyBrief(false);
    }
  };

  const runSummary = async () => {
    if (!selectedDealId || transcript.trim().length < 20) return;
    setBusySummary(true);
    try {
      const res = await inboundApi.summarizeCall(clientId, selectedDealId, transcript.trim(), noteSource);
      setLatestSummary(res);
      toast({
        title: "Call summary & follow-up draft ready (L2)",
        message: res.inbox_item_id
          ? `Follow-up email saved to Inbox item #${res.inbox_item_id} for one-tap approval.`
          : "Summary saved to the deal timeline.",
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not summarize call", message: errorText(e), tone: "waiting" });
    } finally {
      setBusySummary(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Pre-call Brief Viewer (L3) */}
        <div className="lg:col-span-6 space-y-4">
          <Panel
            title="Pre-call briefs (L3)"
            subtitle="Auto-generated when a call is booked, or built on demand from website facts and deal history."
            actions={
              <Button size="sm" icon={Sparkles} disabled={busyBrief || !selectedDealId} onClick={() => void buildBrief()}>
                {busyBrief ? "Building..." : "Build brief"}
              </Button>
            }
          >
            <div className="space-y-4">
              <div className="space-y-1.5">
                <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Deal for brief or summary</label>
                <select
                  className={SELECT_CLASS}
                  value={selectedDealId || ""}
                  onChange={(e) => setSelectedDealId(Number(e.target.value))}
                >
                  {deals.length === 0 && <option value="">No deals yet</option>}
                  {deals.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.company_name || `Deal #${d.id}`} ({d.stage})
                    </option>
                  ))}
                </select>
              </div>

              {briefs.length === 0 ? (
                <EmptyState
                  icon={BookOpen}
                  title="No pre-call briefs yet"
                  description="Bookings from Cal.com or Google Calendar create a brief automatically, or select a deal and click Build brief."
                />
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap gap-2">
                    {briefs.slice(0, 6).map((b) => (
                      <button
                        key={b.activity_id}
                        type="button"
                        onClick={() => setSelectedBrief(b)}
                        className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                          selectedBrief?.activity_id === b.activity_id
                            ? "border-[var(--gtm-ink)] bg-[var(--gtm-ink)] text-white dark:bg-white dark:text-slate-950"
                            : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] text-[var(--gtm-ink)]"
                        }`}
                      >
                        {b.company_name || `Deal #${b.deal_id}`}
                      </button>
                    ))}
                  </div>

                  {selectedBrief && (
                    <div className="rounded-[24px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="text-sm font-semibold text-[var(--gtm-ink)]">{selectedBrief.subject || "Pre-call brief"}</p>
                          <p className="text-[11px] text-[var(--gtm-muted)]">
                            {selectedBrief.company_name} · {timeAgo(selectedBrief.occurred_at)}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <StatusPill tone={selectedBrief.facts_origin === "live" ? "done" : "waiting"} size="sm">
                            {selectedBrief.facts_origin === "live" ? "Live site facts" : "Practice sample facts"}
                          </StatusPill>
                          <Button
                            size="sm"
                            variant="ghost"
                            icon={Copy}
                            onClick={() =>
                              void copyToClipboard(selectedBrief.summary).then((ok) =>
                                toast({ title: ok ? "Brief copied" : "Copy failed", tone: ok ? "done" : "waiting" }),
                              )
                            }
                          >
                            Copy
                          </Button>
                        </div>
                      </div>

                      <p className="whitespace-pre-line text-xs leading-relaxed text-[var(--gtm-ink)]">{selectedBrief.summary}</p>

                      {selectedBrief.facts.length > 0 && (
                        <div className="border-t border-[var(--gtm-hairline)] pt-3 space-y-1.5">
                          <p className="text-xs font-semibold text-[var(--gtm-ink)]">Source-backed website facts</p>
                          <ul className="space-y-1 text-xs text-[var(--gtm-muted)]">
                            {selectedBrief.facts.map((f, idx) => (
                              <li key={idx} className="flex flex-wrap items-center justify-between gap-2">
                                <span>{f.fact}</span>
                                {f.source_url && (
                                  <a
                                    href={f.source_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center gap-1 font-medium text-[var(--gtm-ink)] underline"
                                  >
                                    Source <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                  </a>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          </Panel>
        </div>

        {/* Right: Transcript-to-Call Summary & Follow-up Draft Studio (L2) */}
        <div className="lg:col-span-6 space-y-4">
          <Panel
            title="Call summary & follow-up draft (L2)"
            subtitle="Paste a call transcript or Google Meet notes. Next steps and a follow-up email draft go to Inbox at L2 (never auto-sent)."
            actions={
              <StatusPill tone="neutral" size="sm">
                L2 one-tap approval
              </StatusPill>
            }
          >
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Notes source</label>
                  <select
                    className={SELECT_CLASS}
                    value={noteSource}
                    onChange={(e) => setNoteSource(e.target.value as "transcript" | "meet_doc")}
                  >
                    <option value="transcript">Call transcript</option>
                    <option value="meet_doc">Google Meet notes</option>
                  </select>
                </div>
                <div className="flex items-end">
                  <Button
                    icon={PhoneCall}
                    disabled={busySummary || !selectedDealId || transcript.trim().length < 20}
                    onClick={() => void runSummary()}
                    className="w-full"
                  >
                    {busySummary ? "Summarizing..." : "Summarize & draft follow-up"}
                  </Button>
                </div>
              </div>

              <TextField
                label="Call transcript or notes"
                multiline
                rows={7}
                value={transcript}
                onChange={(e) => setTranscript(e.target.value)}
                placeholder="Paste at least a few sentences from the call..."
                hint="Only stated facts, owners, and next steps are extracted. Nothing is invented."
              />

              {latestSummary && (
                <div className="rounded-[24px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-[var(--gtm-ink)]">Generated summary & follow-up draft</p>
                    <StatusPill tone={latestSummary.inbox_item_id ? "waiting" : "neutral"} size="sm">
                      {latestSummary.inbox_item_id ? `Inbox #${latestSummary.inbox_item_id} (L2)` : "Timeline saved"}
                    </StatusPill>
                  </div>
                  <p className="text-xs leading-relaxed text-[var(--gtm-ink)]">{latestSummary.summary}</p>
                  {latestSummary.next_steps.length > 0 && (
                    <div className="space-y-1 text-xs">
                      <p className="font-semibold text-[var(--gtm-ink)]">Next steps</p>
                      <ul className="list-disc pl-4 text-[var(--gtm-muted)]">
                        {latestSummary.next_steps.map((s, idx) => (
                          <li key={idx}>
                            {s.text} ({s.owner || "owner not stated"}, {s.due || "date not stated"})
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {latestSummary.follow_up_body && (
                    <div className="rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs space-y-1.5">
                      <p className="font-semibold text-[var(--gtm-ink)]">Subject: {latestSummary.follow_up_subject}</p>
                      <p className="whitespace-pre-line text-[var(--gtm-ink)]">{latestSummary.follow_up_body}</p>
                    </div>
                  )}
                </div>
              )}

              {summaries.length > 0 && (
                <div className="space-y-2 pt-2">
                  <p className="text-xs font-semibold text-[var(--gtm-muted)]">Recent call summaries ({summaries.length})</p>
                  <div className="space-y-2">
                    {summaries.slice(0, 4).map((c) => (
                      <div
                        key={c.activity_id}
                        className="rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--gtm-ink)]">
                            <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                            {c.company_name || `Deal #${c.deal_id}`}
                          </span>
                          <span className="text-[var(--gtm-muted)]">{timeAgo(c.occurred_at)}</span>
                        </div>
                        <p className="line-clamp-2 text-[var(--gtm-muted)]">{c.summary}</p>
                        {c.inbox_item_id && (
                          <p className="text-[11px] text-[var(--gtm-ink)]">
                            Follow-up email in Inbox #{c.inbox_item_id} (status: {c.inbox_status || "pending"})
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
