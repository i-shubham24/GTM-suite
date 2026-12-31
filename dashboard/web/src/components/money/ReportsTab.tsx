"use client";

import { useCallback, useEffect, useState } from "react";
import { FileText, Send } from "lucide-react";
import { Button, EmptyState, Panel, StatusPill } from "@/components/ui";
import { errorText, Notice, type PushToast } from "../jobs/shared";
import moneyApi, { usd, type ReportRun, type ReportsResponse } from "./moneyApi";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
}

export default function ReportsTab({ clientId, toast, refreshKey }: Props) {
  const [data, setData] = useState<ReportsResponse | null>(null);
  const [preview, setPreview] = useState<ReportRun | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"preview" | "send" | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await moneyApi.reports(clientId));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const run = async (send: boolean) => {
    setBusy(send ? "send" : "preview");
    try {
      const res = await moneyApi.runReport(clientId, send);
      setPreview(res);
      toast({
        title: send ? `Report sent to ${res.delivered.length} person(s)` : "Preview ready",
        message: send && res.delivered.length === 0 ? "Everyone already has this week's report, or no founder / sales teammate is set up." : undefined,
        tone: "done",
      });
      await load();
    } catch (e) {
      toast({ title: "Report failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-5">
      <Panel
        className="xl:col-span-3"
        as="h3"
        title={`Monday report${data ? ` (${data.last_full_week})` : ""}`}
        subtitle="Sent every Monday at 09:00 in each person's time zone to the founder and sales. Numbers come straight from the database."
        actions={
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" icon={FileText} disabled={busy !== null} onClick={() => void run(false)}>
              Preview
            </Button>
            <Button size="sm" icon={Send} disabled={busy !== null} onClick={() => void run(true)}>
              Send this week&apos;s report now
            </Button>
          </div>
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}
        {preview ? (
          <>
            <pre className="whitespace-pre-wrap rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4 text-sm text-[var(--gtm-ink)]">{preview.text}</pre>
            {preview.delivered.length > 0 && (
              <p className="mt-2 text-xs text-[var(--gtm-muted)]">
                Delivered: {preview.delivered.map((d) => `${d.name} (${d.delivered_via === "practice_log" ? "practice log, not sent" : d.delivered_via})`).join(", ")}
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-[var(--gtm-muted)]">Press Preview to see last week&apos;s report before it goes out.</p>
        )}
      </Panel>
      <Panel className="xl:col-span-2" as="h3" title="Report history" subtitle="One stored report per week.">
        {data && data.reports.length === 0 ? (
          <EmptyState icon={FileText} title="No reports yet" description="The first one is stored on Monday, or when you press Preview." />
        ) : (
          <ul className="space-y-3">
            {(data?.reports ?? []).map((r) => (
              <li key={r.id} className="glass-card rounded-[24px] p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <button type="button" className="text-left text-sm font-semibold text-[var(--gtm-ink)] underline-offset-2 hover:underline" onClick={() => setPreview({ id: r.id, week: r.week, text: r.text, delivered: [], recipients: 0 })}>
                    {r.week}
                  </button>
                  {r.sample_only ? (
                    <StatusPill tone="waiting" size="sm">Practice sample</StatusPill>
                  ) : (
                    <StatusPill tone={r.sent_to.length ? "done" : "neutral"} size="sm">
                      {r.sent_to.length ? `Sent to ${r.sent_to.length}` : "Not sent"}
                    </StatusPill>
                  )}
                </div>
                <p className="mt-1 text-xs text-[var(--gtm-muted)]">
                  {r.headline.wins} win(s) · MRR {usd(r.headline.mrr_end_usd)} ({r.headline.mrr_change_usd >= 0 ? "+" : ""}
                  {usd(r.headline.mrr_change_usd)}) · one-time {usd(r.headline.one_time_revenue_usd)}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
