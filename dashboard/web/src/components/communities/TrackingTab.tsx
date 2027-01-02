"use client";

import { useCallback, useEffect, useState } from "react";
import { BarChart3, Briefcase, ExternalLink, FileText, RefreshCw, Radar } from "lucide-react";
import { Button, Card, EmptyState, HalfDonutGauge, ModalForm, Panel, StatusPill, TextField } from "@/components/ui";
import communitiesApi, { type CommunitiesMetrics, type DigestResult, type TrackedReply, type TrackerResponse } from "@/lib/communitiesApi";
import { copyToClipboard, errorText, Notice, PlatformAvatar, timeAgo, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

function pct(n: number): string {
  return `${Math.round(n * 100)}%`;
}

export default function TrackingTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [data, setData] = useState<TrackerResponse | null>(null);
  const [metrics, setMetrics] = useState<CommunitiesMetrics | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [dealFor, setDealFor] = useState<TrackedReply | null>(null);
  const [deal, setDeal] = useState({ contact_name: "", company_name: "", notes: "" });
  const [digest, setDigest] = useState<DigestResult | null>(null);

  const load = useCallback(async () => {
    try {
      const [t, m] = await Promise.all([communitiesApi.tracker(clientId), communitiesApi.metrics(clientId, 7)]);
      setData(t);
      setMetrics(m);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const runTracker = async (force: boolean) => {
    setBusy(true);
    try {
      const res = await communitiesApi.runTracker(clientId, force);
      const c = res.counts;
      toast({
        title: c.new_replies ? `${c.new_replies} new replies` : "No new replies",
        message: `${c.checked} checked${c.check_by_hand ? `, ${c.check_by_hand} need a look by hand` : ""}.`,
        tone: c.new_replies ? "done" : "info",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Check failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const tracked = data?.tracked ?? [];

  return (
    <div className="grid gap-6 2xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <Panel
        title="Posted replies"
        subtitle="Checked at 24 h and 72 h; new replies also land in the Inbox."
        actions={
          <>
            <Button size="sm" variant="secondary" icon={RefreshCw} disabled={busy} onClick={() => void runTracker(false)}>Check due now</Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void runTracker(true)}>Check all now</Button>
          </>
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}
        {data && tracked.length === 0 ? (
          <EmptyState icon={Radar} title="Nothing to track yet" description="When you mark a reply as posted with its live link, it shows up here and gets checked for replies." />
        ) : (
          <ul className="space-y-3">
            {tracked.map((t) => (
              <li key={t.tracker_id} className="glass-card rounded-[24px] p-3.5">
                <div className="flex flex-wrap items-start gap-3">
                  <PlatformAvatar platform={t.platform} label={t.platform_label} />
                  <div className="min-w-0 flex-[1_1_12rem]">
                    <p className="line-clamp-2 text-sm font-semibold text-[var(--gtm-ink)]">{t.title}</p>
                    <p className="mt-0.5 text-[11px] text-[var(--gtm-muted)]">
                      Posted by {t.posted_by || "a teammate"} {timeAgo(t.posted_at)} ·{" "}
                      {t.next_check ? `${t.next_check.label} check ${t.check_due_now ? "due now" : `at ${new Date(t.next_check.at ?? "").toLocaleString()}`}` : "all checks done"}
                    </p>
                  </div>
                  {t.replied ? <StatusPill tone="good" size="sm">They replied</StatusPill> : t.check_by_hand ? <StatusPill tone="waiting" size="sm">Check by hand</StatusPill> : <StatusPill tone="info" size="sm">Waiting</StatusPill>}
                </div>
                {t.new_replies.length > 0 && (
                  <ul className="mt-3 space-y-2 sm:pl-14">
                    {t.new_replies.slice(-3).map((nr, i) => (
                      <li key={nr.id ?? i} className="rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-sm text-[var(--gtm-ink)]">
                        <b className="text-xs">{nr.author || "Someone"}</b>
                        <p className="mt-0.5 whitespace-pre-line break-words">{nr.text}</p>
                      </li>
                    ))}
                  </ul>
                )}
                {t.check_by_hand && !t.replied && (
                  <p className="mt-2 text-xs text-[var(--gtm-muted)] sm:pl-14">{t.platform_label} cannot be read automatically. Open your comment and look for replies.</p>
                )}
                <div className="mt-3 flex flex-wrap items-center gap-2 sm:pl-14">
                  {t.comment_url && (
                    <a href={t.comment_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]">
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open your comment
                    </a>
                  )}
                  {t.deal_id ? (
                    <StatusPill tone="soft" size="sm">Deal #{t.deal_id}</StatusPill>
                  ) : (
                    <Button size="sm" icon={Briefcase} onClick={() => { setDeal({ contact_name: t.new_replies[0]?.author ?? "", company_name: "", notes: "" }); setDealFor(t); }}>Convert to deal</Button>
                  )}
                  <TruthChips origin={t.origin} sendMode="manual" />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <div className="min-w-0 space-y-6">
        <Panel title="This week" subtitle="Last 7 days for this client." actions={<BarChart3 aria-hidden="true" className="h-5 w-5 text-[var(--gtm-muted)]" />}>
          {metrics ? (
            <>
              <div className="grid grid-cols-2 gap-3">
                <HalfDonutGauge label="Worth answering" value={metrics.qualified} max={Math.max(1, metrics.threads_found)} tone="periwinkle" />
                <HalfDonutGauge label="Turned into a talk" value={metrics.conversations} max={Math.max(1, metrics.replies_posted)} tone="coral" />
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-2 text-xs">
                {[
                  ["Threads found", String(metrics.threads_found)],
                  ["Worth answering", pct(metrics.pct_qualified)],
                  ["Traps skipped", String(metrics.traps_rejected)],
                  ["Replies posted", `${metrics.replies_posted} (${metrics.replies_per_day}/day)`],
                  ["Reply to conversation", pct(metrics.reply_to_conversation_rate)],
                  ["Conversation to deal", pct(metrics.conversation_to_deal_rate)],
                ].map(([k, v], i) => (
                  <Card key={k} padding="sm" compact tone={(["blue", "violet", "mint", "peach"] as const)[i % 4]}>
                    <dt className="text-[var(--gtm-muted)]">{k}</dt>
                    <dd className="mt-0.5 text-base font-semibold text-[var(--gtm-ink)]">{v}</dd>
                  </Card>
                ))}
              </dl>
              {metrics.per_teammate.length > 0 && (
                <table className="mt-4 w-full break-words text-left text-xs">
                  <caption className="sr-only">Replies per teammate</caption>
                  <thead className="text-[var(--gtm-muted)]">
                    <tr><th className="py-1 font-medium">Teammate</th><th className="font-medium">Posted</th><th className="font-medium">Talks</th><th className="font-medium">Deals</th></tr>
                  </thead>
                  <tbody className="text-[var(--gtm-ink)]">
                    {metrics.per_teammate.map((p) => (
                      <tr key={p.teammate} className="border-t border-[var(--gtm-hairline)]"><td className="py-1.5">{p.teammate}</td><td>{p.posted}</td><td>{p.conversations}</td><td>{p.deals}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
              {metrics.threads_sample > 0 && <p className="mt-3 text-[11px] text-[var(--gtm-muted)]">{metrics.threads_sample} of these threads are practice samples, not live.</p>}
            </>
          ) : (
            <p className="text-sm text-[var(--gtm-muted)]">Loading numbers…</p>
          )}
        </Panel>

        <Panel tone="sand" title="Weekly digest" subtitle="Best posted answers as a Substack draft. You publish it by hand." actions={<FileText aria-hidden="true" className="h-5 w-5 text-[var(--gtm-muted)]" />}>
          <Button size="sm" disabled={busy} onClick={async () => {
            setBusy(true);
            try {
              const d = await communitiesApi.digest(clientId, 7);
              setDigest(d);
              toast({ title: d.digest_id ? "Digest draft ready" : "Nothing to compile", message: d.topics.count ? `${d.topics.count} questions sent to Content as topics.` : d.message, tone: d.digest_id ? "done" : "info" });
            } catch (e) {
              toast({ title: "Digest failed", message: errorText(e), tone: "waiting" });
            } finally {
              setBusy(false);
            }
          }}>Build this week&apos;s digest</Button>
          {digest && (
            <div className="mt-3">
              {digest.markdown ? (
                <>
                  <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-[18px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-3 text-xs text-[var(--gtm-ink)]">{digest.markdown}</pre>
                  <Button className="mt-2" size="sm" variant="secondary" onClick={async () => toast((await copyToClipboard(digest.markdown)) ? { title: "Digest copied", tone: "done" } : { title: "Could not copy", tone: "waiting" })}>Copy digest</Button>
                </>
              ) : (
                <p className="text-sm text-[var(--gtm-muted)]">{digest.message}</p>
              )}
            </div>
          )}
        </Panel>
      </div>

      <ModalForm
        open={dealFor !== null}
        onClose={() => setDealFor(null)}
        title="Convert to deal"
        description="Creates a deal in Deals with the thread, your comment and their reply attached."
        submitLabel="Create deal"
        submitDisabled={busy}
        onSubmit={async () => {
          if (!dealFor) return;
          setBusy(true);
          try {
            const res = await communitiesApi.convertToDeal(clientId, dealFor.tracker_id, deal);
            toast({ title: res.duplicate ? "Deal already exists" : "Deal created", message: `Deal #${res.deal_id} (${res.stage}).`, tone: "done" });
            setDealFor(null);
            await load();
            onChanged();
          } catch (e) {
            toast({ title: "Could not create the deal", message: errorText(e), tone: "waiting" });
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-4">
          <TextField label="Contact name" value={deal.contact_name} onChange={(e) => setDeal({ ...deal, contact_name: e.target.value })} placeholder="u/username or their name" />
          <TextField label="Company (if known)" value={deal.company_name} onChange={(e) => setDeal({ ...deal, company_name: e.target.value })} />
          <TextField label="Notes" multiline rows={3} value={deal.notes} onChange={(e) => setDeal({ ...deal, notes: e.target.value })} placeholder="They asked for a call next week." />
        </div>
      </ModalForm>
    </div>
  );
}
