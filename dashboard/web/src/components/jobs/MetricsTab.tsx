"use client";

import { useCallback, useEffect, useState } from "react";
import { BarChart3, CheckCircle2, ExternalLink, TrendingUp } from "lucide-react";
import { Button, Card, DataTable, EmptyState, HalfDonutGauge, ModalForm, Panel, StatusPill, TextField, type DataColumn } from "@/components/ui";
import jobsApi, { type JobsMetricsResponse, type TrackedProposal, type WinRateBucket } from "./jobsApi";
import { errorText, Notice, PlatformAvatar, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

// Ordered so neighbouring tiles differ in both the 2 and 4 column grids.
const STAT_TONES = ["blue", "violet", "mint", "peach", "violet", "mint", "peach", "blue"] as const;

function pct(n: number | undefined): string {
  return `${Math.round((n ?? 0) * 100)}%`;
}

function statusPillTone(status: string): "done" | "good" | "waiting" | "danger" | "info" {
  if (status === "hired") return "good";
  if (status === "replied" || status === "interview") return "done";
  if (status === "lost") return "danger";
  if (status === "viewed") return "waiting";
  return "info";
}

export default function MetricsTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [tracked, setTracked] = useState<TrackedProposal[] | null>(null);
  const [metrics, setMetrics] = useState<JobsMetricsResponse | null>(null);
  const [error, setError] = useState("");
  const [busyOpp, setBusyOpp] = useState<number | null>(null);
  const [hireTarget, setHireTarget] = useState<TrackedProposal | null>(null);
  const [wonValue, setWonValue] = useState("");
  const [hireNote, setHireNote] = useState("");

  const load = useCallback(async () => {
    try {
      const [tr, met] = await Promise.all([jobsApi.tracking(clientId), jobsApi.metrics(clientId)]);
      setTracked(tr.proposals);
      setMetrics(met);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const updateStatus = async (
    t: TrackedProposal,
    status: "viewed" | "replied" | "interview" | "hired" | "lost",
    val = 0,
    note = "",
  ) => {
    setBusyOpp(t.opportunity_id);
    try {
      const res = await jobsApi.updateTrackingStatus(clientId, t.opportunity_id, {
        status,
        won_value: val,
        note,
      });
      toast({
        title: `Marked as ${status}`,
        message: res.review_task_id ? "A follow-up review request task was created in Profiles & health." : undefined,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not update status", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyOpp(null);
    }
  };

  const wr = metrics?.win_rates;
  const total = wr?.total;
  const funnel = metrics?.funnel;

  const serviceCols: DataColumn<({ service: string } & WinRateBucket)>[] = [
    { key: "service", header: "Service line", render: (r) => <span className="block min-w-[8rem] max-w-[16rem] whitespace-normal break-words font-semibold">{r.service}</span> },
    { key: "submitted", header: "Sent" },
    { key: "viewed", header: "Viewed", hideOnMobile: true },
    { key: "replied", header: "Replied" },
    { key: "hired", header: "Hired" },
    { key: "win_rate", header: "Win rate", render: (r) => pct(r.win_rate) },
    { key: "won_value", header: "Won ($)", render: (r) => `$${r.won_value.toLocaleString()}` },
  ];

  const bandCols: DataColumn<({ band: string; band_label: string } & WinRateBucket)>[] = [
    { key: "band_label", header: "Budget band", render: (r) => <span className="font-semibold">{r.band_label}</span> },
    { key: "submitted", header: "Sent" },
    { key: "replied", header: "Replied" },
    { key: "hired", header: "Hired" },
    { key: "win_rate", header: "Win rate", render: (r) => pct(r.win_rate) },
    { key: "won_value", header: "Won ($)", render: (r) => `$${r.won_value.toLocaleString()}` },
  ];

  const platformCols: DataColumn<({ platform: string; platform_label: string } & WinRateBucket)>[] = [
    { key: "platform_label", header: "Platform", render: (r) => <span className="font-semibold">{r.platform_label}</span> },
    { key: "submitted", header: "Sent" },
    { key: "replied", header: "Replied" },
    { key: "hired", header: "Hired" },
    { key: "win_rate", header: "Win rate", render: (r) => pct(r.win_rate) },
  ];

  return (
    <div className="space-y-6">
      {error && <Notice tone="warning">{error}</Notice>}

      <div className="grid gap-6 2xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <Panel
          title="Submitted proposals tracker"
          subtitle="Marking hired opens a review-request task."
        >
          {tracked && tracked.length === 0 ? (
            <EmptyState
              icon={TrendingUp}
              title="No submitted proposals tracked yet"
              description="After you copy a proposal, submit it on Upwork, Fiverr, or Freelancer.com, and mark it submitted with its link, it appears here."
            />
          ) : (
            <ul className="space-y-3">
              {(tracked ?? []).map((t) => {
                const closed = t.status === "hired" || t.status === "lost";
                const busy = busyOpp === t.opportunity_id;
                return (
                  <li key={t.tracker_id} className="glass-card rounded-[24px] p-3.5">
                    <div className="flex items-start gap-3">
                      <PlatformAvatar platform={t.platform} label={t.platform_label} />
                      <div className="min-w-0 flex-1">
                        <p className="line-clamp-2 text-sm font-semibold text-[var(--gtm-ink)]">{t.title}</p>
                        <p className="mt-0.5 truncate text-[11px] text-[var(--gtm-muted)]">
                          {t.platform_label}
                          {t.service ? ` · ${t.service}` : ""}
                          {t.submitted_by ? ` · submitted by ${t.submitted_by}` : ""}
                          {t.won_value > 0 ? ` · $${t.won_value.toLocaleString()} won` : ""}
                        </p>
                      </div>
                      <StatusPill tone={statusPillTone(t.status)} size="sm">
                        {t.status}
                      </StatusPill>
                    </div>

                    {t.history.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5 sm:pl-14">
                        {t.history.map((h, idx) => (
                          <span
                            key={`${h.status}-${idx}`}
                            className="rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-2 py-0.5 text-[10px] text-[var(--gtm-muted)]"
                          >
                            {h.status}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="mt-3 flex flex-wrap items-center gap-2 sm:pl-14">
                      {!closed && (
                        <>
                          {t.status === "submitted" && (
                            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void updateStatus(t, "viewed")}>
                              Viewed
                            </Button>
                          )}
                          {(t.status === "submitted" || t.status === "viewed") && (
                            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void updateStatus(t, "replied")}>
                              Replied
                            </Button>
                          )}
                          {t.status !== "interview" && (
                            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void updateStatus(t, "interview")}>
                              Interview
                            </Button>
                          )}
                          <Button
                            size="sm"
                            icon={CheckCircle2}
                            disabled={busy}
                            onClick={() => {
                              setWonValue("");
                              setHireNote("");
                              setHireTarget(t);
                            }}
                          >
                            Hired
                          </Button>
                          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void updateStatus(t, "lost")}>
                            Lost
                          </Button>
                        </>
                      )}
                      {t.proposal_url && (
                        <a
                          href={t.proposal_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
                        >
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Proposal link
                        </a>
                      )}
                      <TruthChips origin={t.origin} aiMode={t.ai_mode} sendMode={t.send_mode} />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>

        <Panel
          title="Conversion summary"
          subtitle="Overall proposal funnel and bad-fit filtering."
          actions={<BarChart3 aria-hidden="true" className="h-5 w-5 text-[var(--gtm-muted)]" />}
        >
          {total && funnel ? (
            <>
              <div className="grid grid-cols-2 gap-3">
                <HalfDonutGauge label="Good fits kept" value={funnel.qualified} max={Math.max(1, funnel.found)} tone="periwinkle" />
                <HalfDonutGauge label="Hired" value={total.hired} max={Math.max(1, total.submitted)} tone="coral" />
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4 2xl:grid-cols-2">
                {[
                  ["Jobs found", String(funnel.found)],
                  ["Bad fits filtered", `${funnel.skipped} (${pct(funnel.bad_fit_rejected_rate)})`],
                  ["Submitted", String(total.submitted)],
                  ["Viewed", `${total.viewed} (${pct(total.view_rate)})`],
                  ["Reply rate", pct(total.reply_rate)],
                  ["Win rate", pct(total.win_rate)],
                  ["Won value", `$${total.won_value.toLocaleString()}`],
                  ["Light/no-edit rate", pct(funnel.light_or_no_edit_rate)],
                ].map(([k, v], i) => (
                  <Card key={k} padding="sm" compact tone={STAT_TONES[i % STAT_TONES.length]}>
                    <dt className="text-[var(--gtm-muted)]">{k}</dt>
                    <dd className="mt-0.5 text-base font-semibold text-[var(--gtm-ink)]">{v}</dd>
                  </Card>
                ))}
              </dl>
            </>
          ) : (
            <p className="text-sm text-[var(--gtm-muted)]">Loading metrics...</p>
          )}
        </Panel>
      </div>

      <div className="grid gap-6 2xl:grid-cols-2">
        <Panel title="Win rate by service line" subtitle="Which services convert best from submitted proposals.">
          <DataTable
            columns={serviceCols}
            rows={wr?.by_service ?? []}
            getRowId={(r) => r.service}
            caption="Win rate by service line"
            emptyText="No submitted proposals yet."
          />
        </Panel>

        <Panel title="Win rate by budget band" subtitle="Performance across fixed and hourly project sizes.">
          <DataTable
            columns={bandCols}
            rows={wr?.by_budget_band ?? []}
            getRowId={(r) => r.band}
            caption="Win rate by budget band"
            emptyText="No submitted proposals yet."
          />
        </Panel>
      </div>

      <Panel title="Win rate by platform" subtitle="Comparison across Upwork, Fiverr, Freelancer.com, and job boards.">
        <DataTable
          columns={platformCols}
          rows={wr?.by_platform ?? []}
          getRowId={(r) => r.platform}
          caption="Win rate by platform"
          emptyText="No submitted proposals yet."
        />
      </Panel>

      <ModalForm
        open={hireTarget !== null}
        onClose={() => setHireTarget(null)}
        title="Mark proposal as hired"
        description="Record the contract value and automatically queue a post-job review request task."
        submitLabel="Confirm hired"
        submitDisabled={busyOpp !== null}
        onSubmit={async () => {
          if (!hireTarget) return;
          const val = Number(wonValue) || 0;
          await updateStatus(hireTarget, "hired", val, hireNote);
          setHireTarget(null);
        }}
      >
        <div className="space-y-4">
          <TextField
            label="Contract value (USD, optional)"
            type="number"
            min={0}
            value={wonValue}
            onChange={(e) => setWonValue(e.target.value)}
            placeholder="1200"
          />
          <TextField
            label="Note (optional)"
            multiline
            rows={3}
            value={hireNote}
            onChange={(e) => setHireNote(e.target.value)}
            placeholder="Initial audit signed, discussed monthly AMC after launch."
          />
        </div>
      </ModalForm>
    </div>
  );
}
