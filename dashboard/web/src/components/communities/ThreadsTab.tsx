"use client";

import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ExternalLink, PenLine, RotateCw, Search } from "lucide-react";
import { Button, EmptyState, Panel, PillTabs, SelectField, cx, TINT_BG } from "@/components/ui";
import communitiesApi, { type Thread } from "@/lib/communitiesApi";
import { ageText, errorText, Notice, PlatformAvatar, ScorePill, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onTotalChange?: (total: number) => void;
  onDrafted: () => void;
  onSetup: () => void;
}

const STATUS_TABS = [
  { id: "open", label: "Worth answering" },
  { id: "skipped", label: "Skipped" },
  { id: "sent", label: "Posted" },
  { id: "all", label: "All" },
];

const STATUS_TEXT: Record<string, string> = {
  found: "Not checked",
  skipped: "Skipped",
  qualified: "Needs a draft",
  drafted: "Drafting",
  in_inbox: "Reply ready",
  approved: "Approved, post it",
  rejected: "Not answering",
  handed_off: "Waiting for post",
  sent: "Posted",
  replied: "They replied",
  won: "Won",
  lost: "Lost",
};

export default function ThreadsTab({ clientId, toast, refreshKey, onTotalChange, onDrafted, onSetup }: Props) {
  const [status, setStatus] = useState("open");
  const [platform, setPlatform] = useState("all");
  const [minScore, setMinScore] = useState("");
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [total, setTotal] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await communitiesApi.threads(clientId, { status, platform, min_score: minScore ? Number(minScore) : undefined });
      setThreads(res.threads);
      setCounts(res.counts);
      setTotal(res.total);
      onTotalChange?.(res.total);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, status, platform, minScore, onTotalChange]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const draft = async (t: Thread, force = false) => {
    if (!t.opportunity_id) return;
    setBusyId(t.find_id);
    try {
      await communitiesApi.draft(clientId, t.opportunity_id, { force });
      toast({ title: "Reply drafted", message: "Open the Replies tab to copy and post it.", tone: "done" });
      await load();
      onDrafted();
    } catch (e) {
      toast({ title: "Could not draft", message: errorText(e), tone: "waiting" });
    } finally {
      setBusyId(null);
    }
  };

  const platforms = Array.from(new Set((threads ?? []).map((t) => t.platform)));
  const openCount = (counts.qualified ?? 0) + (counts.drafted ?? 0) + (counts.in_inbox ?? 0) + (counts.approved ?? 0);

  return (
    <Panel
      title="Found threads"
      subtitle={`${total} threads found. Skipped ones show the reason.`}
      center={
        <PillTabs
          label="Thread filter"
          size="sm"
          active={status}
          onChange={setStatus}
          tabs={STATUS_TABS.map((t) => ({ ...t, count: t.id === "open" ? openCount : t.id === "all" ? total : counts[t.id] ?? 0 }))}
        />
      }
    >
      <div className={cx("mb-4 grid gap-3 rounded-[24px] p-3 sm:grid-cols-[200px_160px]", TINT_BG.sand)}>
        <SelectField
          label="Platform"
          value={platform}
          onChange={setPlatform}
          options={[
            { value: "all", label: "All platforms" },
            ...["reddit", "x", "quora", "linkedin", "indiehackers", "hackernews", "stackoverflow", "substack", "facebook", "discord", "news", "web", "manual"]
              .filter((p) => platform === p || platforms.includes(p) || threads === null)
              .map((p) => ({ value: p, label: p })),
          ]}
        />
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

      {error && <Notice tone="warning">{error}</Notice>}

      {threads && threads.length === 0 ? (
        <EmptyState
          icon={Search}
          title={total === 0 ? "No threads found yet" : "Nothing in this view"}
          description={total === 0 ? "Add a watchlist and run the Finder. Until web search is connected, you will see recorded sample threads." : "Try another filter, or run the Finder again."}
          steps={total === 0 ? ["Add a watchlist with buyer phrases", "Add the communities to search", "Press 'Find threads now' at the top"] : undefined}
          action={total === 0 ? { label: "Set up watchlists", onClick: onSetup } : undefined}
        />
      ) : (
        <ul className="space-y-2.5">
          {(threads ?? []).map((t) => {
            const expanded = open === t.find_id;
            const canDraft = t.opportunity_id && ["qualified", "skipped", "rejected"].includes(t.status);
            return (
              <li key={t.find_id} className="glass-card rounded-[24px] p-2.5">
                <div className="flex items-center gap-3">
                  <PlatformAvatar platform={t.platform} label={t.platform_label} />
                  <button
                    type="button"
                    onClick={() => setOpen(expanded ? null : t.find_id)}
                    aria-expanded={expanded}
                    className="min-w-0 flex-1 rounded-lg text-left"
                  >
                    <span className="line-clamp-2 text-sm font-semibold text-[var(--gtm-ink)]">{t.title}</span>
                    <span className="mt-0.5 block truncate text-[11px] text-[var(--gtm-muted)]">
                      {t.platform_label}{t.community ? ` · ${t.community}` : ""} · {ageText(t.age_hours)} · {STATUS_TEXT[t.status] ?? t.status}
                    </span>
                  </button>
                  <div className="hidden shrink-0 sm:block"><ScorePill score={t.score} /></div>
                  <ChevronDown aria-hidden="true" className={cx("h-4 w-4 shrink-0 text-[var(--gtm-muted)] transition-transform motion-reduce:transition-none", expanded && "rotate-180")} />
                </div>
                {expanded && (
                  <div className="mt-3 space-y-3 px-1 pb-1 sm:pl-14">
                    <div className="sm:hidden"><ScorePill score={t.score} /></div>
                    {t.snippet && <p className="whitespace-pre-line break-words text-sm text-[var(--gtm-ink)]">{t.snippet}</p>}
                    <div className={cx("rounded-[18px] p-3", TINT_BG.blue)}>
                      <p className="text-xs font-semibold text-[var(--gtm-ink)]">{t.trap ? "Why it was skipped" : "Why this score"}</p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-xs text-[var(--gtm-muted)]">
                        {t.reasons.map((r) => (
                          <li key={r}>{r}</li>
                        ))}
                      </ul>
                      <p className="mt-1 text-[11px] text-[var(--gtm-muted)]">
                        {t.matched_service && t.matched_service !== "none" ? `Service: ${t.matched_service} · ` : ""}
                        {t.region && t.region !== "global" ? `Region: ${t.region} · ` : ""}
                        {t.tier ? `Tier ${t.tier}` : ""}
                        {t.confidence != null ? ` · confidence ${Math.round(t.confidence * 100)}%` : ""}
                        {t.keyword ? ` · matched "${t.keyword}"` : ""}
                      </p>
                    </div>
                    <TruthChips origin={t.origin} aiMode={t.ai_mode} sendMode={t.send_mode} />
                    <div className="flex flex-wrap gap-2">
                      {canDraft && (
                        <Button size="sm" icon={PenLine} disabled={busyId === t.find_id} onClick={() => void draft(t, t.status !== "qualified")}>
                          {t.status === "qualified" ? "Draft reply" : "Draft anyway"}
                        </Button>
                      )}
                      {t.inbox_id && !canDraft && t.ai_mode === "practice" && ["drafted", "in_inbox", "approved"].includes(t.status) && (
                        <Button size="sm" variant="ghost" icon={RotateCw} disabled={busyId === t.find_id} onClick={() => void draft(t, true)}>
                          Regenerate with AI
                        </Button>
                      )}
                      {t.inbox_id && !canDraft && (
                        <Button size="sm" variant="secondary" onClick={onDrafted}>Go to reply</Button>
                      )}
                      {t.url && (
                        <a
                          href={t.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 py-1.5 text-xs font-semibold text-[var(--gtm-ink)]"
                        >
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open thread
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
    </Panel>
  );
}
