"use client";

import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ExternalLink, Inbox, Mail, PenLine, RotateCw, Search, Settings } from "lucide-react";
import { Button, EmptyState, ModalForm, Panel, PillTabs, SelectField, StatusPill, TextField, cx } from "@/components/ui";
import jobsApi, { type JobItem, type JobsSettings } from "./jobsApi";
import { errorText, Notice, PlatformAvatar, ScorePill, timeAgo, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onDrafted: () => void;
  onChanged: () => void;
}

const STATUS_TABS = [
  { id: "open", label: "Good fits" },
  { id: "skipped", label: "Skipped & traps" },
  { id: "sent", label: "Submitted" },
  { id: "all", label: "All" },
];

const STATUS_TEXT: Record<string, string> = {
  found: "Not scored",
  skipped: "Skipped",
  qualified: "Ready to draft",
  drafted: "Drafting",
  in_inbox: "Proposal ready",
  approved: "Approved, submit it",
  rejected: "Skipped",
  handed_off: "Waiting for submit",
  sent: "Submitted",
  replied: "Client replied",
  won: "Hired",
  lost: "Lost",
};

export default function FoundJobsTab({ clientId, toast, refreshKey, onDrafted, onChanged }: Props) {
  const [statusTab, setStatusTab] = useState("open");
  const [platform, setPlatform] = useState("all");
  const [minScore, setMinScore] = useState("");
  const [jobs, setJobs] = useState<JobItem[] | null>(null);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [total, setTotal] = useState(0);
  const [openId, setOpenId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [busyAction, setBusyAction] = useState(false);
  const [error, setError] = useState("");

  const [alertModalOpen, setAlertModalOpen] = useState(false);
  const [rawEmail, setRawEmail] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<JobsSettings | null>(null);
  const [queriesInput, setQueriesInput] = useState("");
  const [regionsInput, setRegionsInput] = useState("");
  const [minScoreInput, setMinScoreInput] = useState("7");
  const [maxDraftsInput, setMaxDraftsInput] = useState("10");

  const load = useCallback(async () => {
    try {
      const res = await jobsApi.listJobs(clientId, {
        platform,
        min_score: minScore ? Number(minScore) : undefined,
      });
      setJobs(res.jobs);
      setCounts(res.counts);
      setTotal(res.total);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, platform, minScore]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const openSettings = async () => {
    try {
      const s = settings ?? (await jobsApi.getSettings(clientId));
      setSettings(s);
      setMinScoreInput(String(s.min_score));
      setMaxDraftsInput(String(s.max_drafts_per_run));
      setQueriesInput(s.freelancer_queries.join(", "));
      setRegionsInput(s.target_regions.join(", "));
      setSettingsOpen(true);
    } catch (e) {
      toast({ title: "Could not load settings", message: errorText(e), tone: "waiting" });
    }
  };

  const saveSettings = async () => {
    setBusyAction(true);
    try {
      const updated = await jobsApi.updateSettings(clientId, {
        min_score: Number(minScoreInput),
        max_drafts_per_run: Number(maxDraftsInput),
        freelancer_queries: queriesInput,
        target_regions: regionsInput,
      });
      setSettings(updated);
      setSettingsOpen(false);
      toast({ title: "Job scan settings saved", tone: "done" });
      onChanged();
    } catch (e) {
      toast({ title: "Could not save settings", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyAction(false);
    }
  };

  const draft = async (job: JobItem, force = false) => {
    if (!job.opportunity_id) return;
    setBusyId(job.find_id);
    try {
      await jobsApi.draftProposal(clientId, job.opportunity_id, { force });
      toast({ title: "Proposal drafted", message: "Open Proposals to review, copy, and submit.", tone: "done" });
      await load();
      onDrafted();
    } catch (e) {
      toast({ title: "Could not draft proposal", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyId(null);
    }
  };

  const ingestRawEml = async () => {
    if (!rawEmail.trim()) return;
    setBusyAction(true);
    try {
      const res = await jobsApi.ingestAlerts(clientId, { raw_emls: [rawEmail] });
      toast({
        title: "Alert email processed",
        message: res.summary,
        tone: Number(res.counts.new_finds ?? 0) > 0 ? "done" : "info",
      });
      setRawEmail("");
      setAlertModalOpen(false);
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not parse email", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyAction(false);
    }
  };

  const pullGmail = async () => {
    setBusyAction(true);
    try {
      const res = await jobsApi.pullGmailAlerts(clientId);
      toast({
        title: "Gmail alert buffer checked",
        message: res.summary,
        tone: Number(res.counts.new_finds ?? 0) > 0 ? "done" : "info",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not check Gmail alerts", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyAction(false);
    }
  };

  const filteredJobs = (jobs ?? []).filter((j) => {
    if (statusTab === "open") return ["qualified", "drafted", "in_inbox", "approved", "handed_off"].includes(j.status);
    if (statusTab === "skipped") return ["skipped", "rejected"].includes(j.status);
    if (statusTab === "sent") return ["sent", "replied", "won", "lost"].includes(j.status);
    return true;
  });

  const openCount =
    (counts.qualified ?? 0) +
    (counts.drafted ?? 0) +
    (counts.in_inbox ?? 0) +
    (counts.approved ?? 0) +
    (counts.handed_off ?? 0);
  const skippedCount = (counts.skipped ?? 0) + (counts.rejected ?? 0);
  const sentCount = (counts.sent ?? 0) + (counts.replied ?? 0) + (counts.won ?? 0) + (counts.lost ?? 0);

  return (
    <Panel
      title="Found jobs and scores"
      subtitle={`${total} jobs recorded. Payroll, unpaid, and tiny-budget work is capped at score 3.`}
      center={
        <PillTabs
          label="Job status filter"
          size="sm"
          active={statusTab}
          onChange={setStatusTab}
          tabs={STATUS_TABS.map((t) => ({
            ...t,
            count: t.id === "open" ? openCount : t.id === "skipped" ? skippedCount : t.id === "sent" ? sentCount : total,
          }))}
        />
      }
      actions={
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" icon={Mail} disabled={busyAction} onClick={() => setAlertModalOpen(true)}>
            Paste alert email
          </Button>
          <Button size="sm" variant="secondary" icon={Inbox} disabled={busyAction} onClick={() => void pullGmail()}>
            Pull Gmail alerts
          </Button>
          <Button size="sm" variant="ghost" icon={Settings} onClick={() => void openSettings()}>
            Scan settings
          </Button>
        </div>
      }
    >
      <div className="mb-4 flex flex-wrap items-end gap-3 rounded-[22px] border border-[var(--gtm-tint-sand-line)] bg-[var(--gtm-tint-sand)] p-3.5">
        <div className="w-full sm:w-52">
          <SelectField
            label="Platform"
            value={platform}
            onChange={setPlatform}
            options={[
              { value: "all", label: "All platforms" },
              { value: "upwork", label: "Upwork" },
              { value: "fiverr", label: "Fiverr" },
              { value: "freelancer", label: "Freelancer.com" },
              { value: "job_board", label: "Job board" },
            ]}
          />
        </div>
        <div className="w-full sm:w-44">
          <SelectField
            label="Lowest score"
            value={minScore}
            onChange={setMinScore}
            options={[
              { value: "", label: "Any" },
              ...[4, 6, 7, 8, 9].map((s) => ({ value: String(s), label: `${s}+` })),
            ]}
          />
        </div>
      </div>

      {error && <Notice tone="warning">{error}</Notice>}

      {jobs && filteredJobs.length === 0 ? (
        <EmptyState
          icon={Search}
          title={total === 0 ? "No jobs found yet" : "No jobs match this filter"}
          description={
            total === 0
              ? "Run a scan for Freelancer.com and job boards, pull Gmail alert emails, or paste an Upwork or Fiverr alert email."
              : "Try another status tab or lower the minimum score filter."
          }
          steps={
            total === 0
              ? [
                  "Press 'Scan jobs now' at the top to fetch Freelancer.com and public job boards",
                  "Use 'Paste alert email' or 'Pull Gmail alerts' to import Upwork and Fiverr alerts",
                  "Review good fits (score 7+) and open their L2 proposal drafts",
                ]
              : undefined
          }
        />
      ) : (
        <ul className="space-y-2.5">
          {filteredJobs.map((j) => {
            const expanded = openId === j.find_id;
            const canDraft = Boolean(j.opportunity_id && ["qualified", "skipped", "rejected"].includes(j.status));
            return (
              <li key={j.find_id} className="glass-card rounded-[24px] p-3">
                <div className="flex items-center gap-3">
                  <PlatformAvatar platform={j.platform} label={j.platform_label} />
                  <button
                    type="button"
                    onClick={() => setOpenId(expanded ? null : j.find_id)}
                    aria-expanded={expanded}
                    className="min-w-0 flex-1 rounded-lg text-left"
                  >
                    <span className="line-clamp-2 text-sm font-semibold text-[var(--gtm-ink)]">{j.title}</span>
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--gtm-muted)]">
                      {j.platform_label}
                      {j.budget_label ? ` · ${j.budget_label}` : ""}
                      {j.client_region ? ` · ${j.client_region}` : ""}
                      {j.found_at ? ` · ${timeAgo(j.found_at)}` : ""}
                      {` · ${STATUS_TEXT[j.status] ?? j.status}`}
                    </span>
                  </button>
                  <div className="hidden shrink-0 items-center gap-2 sm:flex">
                    {j.trap && <StatusPill tone="danger" size="sm">Trap</StatusPill>}
                    <ScorePill score={j.score} />
                  </div>
                  <ChevronDown
                    aria-hidden="true"
                    className={cx("h-4 w-4 shrink-0 text-[var(--gtm-muted)] transition-transform motion-reduce:transition-none", expanded && "rotate-180")}
                  />
                </div>

                {expanded && (
                  <div className="mt-3 space-y-3 px-1 pb-1 sm:pl-14">
                    <div className="flex flex-wrap items-center gap-2 sm:hidden">
                      {j.trap && <StatusPill tone="danger" size="sm">Trap</StatusPill>}
                      <ScorePill score={j.score} />
                    </div>
                    {j.snippet && <p className="whitespace-pre-line break-words text-sm text-[var(--gtm-ink)]">{j.snippet}</p>}

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <p className="text-xs font-semibold text-[var(--gtm-ink)]">{j.trap ? "Why it was filtered" : "Why this score"}</p>
                        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-[var(--gtm-muted)]">
                          {j.reasons.map((r) => (
                            <li key={r}>{r}</li>
                          ))}
                        </ul>
                      </div>
                      {j.red_flags.length > 0 && (
                        <div className="rounded-[16px] border border-[var(--gtm-tint-peach-line)] bg-[var(--gtm-tint-peach)] p-3">
                          <p className="text-xs font-semibold text-[var(--gtm-ink)]">Watch outs</p>
                          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-[var(--gtm-muted)]">
                            {j.red_flags.map((rf) => (
                              <li key={rf}>{rf}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>

                    <p className="text-[11px] text-[var(--gtm-muted)]">
                      {j.matched_service && j.matched_service !== "none" ? `Service: ${j.matched_service} · ` : ""}
                      {j.budget_band_label ? `Budget band: ${j.budget_band_label} · ` : ""}
                      {j.client_payment_verified === true ? "Payment verified · " : j.client_payment_verified === false ? "Payment unverified · " : ""}
                      {j.client_hires != null ? `${j.client_hires} prior hires · ` : ""}
                      {j.tier ? `Tier ${j.tier}` : ""}
                      {j.confidence != null ? ` · confidence ${Math.round(j.confidence * 100)}%` : ""}
                    </p>

                    {j.parse_warnings.length > 0 && (
                      <div className="space-y-1 text-xs text-[var(--gtm-muted)]">
                        {j.parse_warnings.map((w) => (
                          <p key={w}>{w}</p>
                        ))}
                      </div>
                    )}

                    <TruthChips origin={j.origin} aiMode={j.ai_mode} sendMode={j.send_mode} />

                    <div className="flex flex-wrap gap-2">
                      {canDraft && (
                        <Button size="sm" icon={PenLine} disabled={busyId === j.find_id} onClick={() => void draft(j, j.status !== "qualified")}>
                          {j.status === "qualified" ? "Draft proposal" : "Draft anyway"}
                        </Button>
                      )}
                      {j.inbox_id && !canDraft && j.ai_mode === "practice" && ["drafted", "in_inbox", "approved"].includes(j.status) && (
                        <Button size="sm" variant="ghost" icon={RotateCw} disabled={busyId === j.find_id} onClick={() => void draft(j, true)}>
                          Regenerate with AI
                        </Button>
                      )}
                      {j.inbox_id && !canDraft && (
                        <Button size="sm" variant="secondary" onClick={onDrafted}>
                          Open proposal
                        </Button>
                      )}
                      {j.url && (
                        <a
                          href={j.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
                        >
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open job
                        </a>
                      )}
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <ModalForm
        open={alertModalOpen}
        onClose={() => setAlertModalOpen(false)}
        title="Paste an Upwork or Fiverr alert email"
        description="Paste the raw email source (Show original in Gmail) to parse jobs, dedupe them, and score them."
        submitLabel="Parse and ingest"
        submitDisabled={busyAction || rawEmail.trim().length < 20}
        onSubmit={() => void ingestRawEml()}
        width={580}
      >
        <TextField
          label="Raw email (.eml text)"
          multiline
          rows={10}
          value={rawEmail}
          onChange={(e) => setRawEmail(e.target.value)}
          placeholder="From: Upwork <donotreply@upwork.com>&#10;Subject: New jobs for your saved search&#10;..."
        />
      </ModalForm>

      <ModalForm
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        title="Job scan settings"
        description="Controls minimum score for drafting, Freelancer.com search queries, and target regions."
        submitLabel="Save settings"
        submitDisabled={busyAction}
        onSubmit={() => void saveSettings()}
      >
        <div className="space-y-4">
          <TextField
            label="Minimum fit score (1 to 10)"
            type="number"
            min={1}
            max={10}
            value={minScoreInput}
            onChange={(e) => setMinScoreInput(e.target.value)}
            hint="Default is 7. Only jobs at or above this score get an automatic proposal draft."
          />
          <TextField
            label="Max drafts per scan"
            type="number"
            min={1}
            max={50}
            value={maxDraftsInput}
            onChange={(e) => setMaxDraftsInput(e.target.value)}
          />
          <TextField
            label="Freelancer search queries (comma separated)"
            value={queriesInput}
            onChange={(e) => setQueriesInput(e.target.value)}
            placeholder="shopify speed, wordpress maintenance, nextjs developer"
            hint="Leave empty to derive queries from the Business Profile services."
          />
          <TextField
            label="Target client regions (comma separated)"
            value={regionsInput}
            onChange={(e) => setRegionsInput(e.target.value)}
            placeholder="US, UK, CA, AU, EU"
          />
        </div>
      </ModalForm>
    </Panel>
  );
}
