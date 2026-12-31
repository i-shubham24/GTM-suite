"use client";

import { useCallback, useEffect, useState } from "react";
import { BookOpenCheck, CheckCircle2, Link2, PenLine } from "lucide-react";
import { Button, EmptyState, Panel, StatusPill, TextField } from "@/components/ui";
import { errorText, Notice, TruthChips, type PushToast } from "../jobs/shared";
import moneyApi, { type CaseStudy, type DealOption } from "./moneyApi";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

const SELECT_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)]";

const STATUS_TEXT: Record<CaseStudy["status"], string> = {
  draft: "Draft: needs your OK",
  ready_to_publish: "Ready to publish (by hand)",
  published: "Published",
  rejected: "Rejected",
};

export default function CaseStudiesTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [items, setItems] = useState<CaseStudy[] | null>(null);
  const [deals, setDeals] = useState<DealOption[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<number | "draft" | null>(null);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [urls, setUrls] = useState<Record<number, string>>({});
  const [pickDeal, setPickDeal] = useState("");

  const load = useCallback(async () => {
    try {
      const [cs, d] = await Promise.all([moneyApi.caseStudies(clientId), moneyApi.deals(clientId)]);
      setItems(cs);
      setDeals(d);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const act = async (key: number | "draft", fn: () => Promise<string>) => {
    setBusy(key);
    try {
      toast({ title: await fn(), tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Not done", message: errorText(e), tone: "waiting" });
      await load();
    } finally {
      setBusy(null);
    }
  };

  const covered = new Set((items ?? []).map((i) => i.deal_id));
  const wonWithout = deals.filter((d) => d.stage === "Won" && !covered.has(d.id));

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <Panel
        className="xl:col-span-2"
        as="h3"
        title="Case-study drafts"
        subtitle="Drafted when a deal is won, using only facts and numbers written on the deal. Approve to mark it ready; publishing on the website and profiles stays a manual step."
      >
        {error && <Notice tone="warning">{error}</Notice>}
        {items && items.length === 0 ? (
          <EmptyState icon={BookOpenCheck} title="No case studies yet" description="Mark a deal as Won in Deals (with result notes) and a draft appears here." />
        ) : (
          <ul className="space-y-4">
            {(items ?? []).map((c) => (
              <li key={c.id} className="glass-card rounded-[24px] p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="text-sm font-semibold text-[var(--gtm-ink)]">{c.title}</p>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusPill tone={c.status === "published" ? "done" : c.blocked ? "danger" : c.status === "draft" ? "waiting" : "neutral"} size="sm">
                      {c.blocked ? "Blocked: fix the checks" : STATUS_TEXT[c.status]}
                    </StatusPill>
                    <TruthChips origin={c.origin} aiMode={c.ai_mode as "real" | "practice" | "none"} />
                  </div>
                </div>
                {c.status === "draft" ? (
                  <div className="mt-3">
                    <TextField
                      label="Draft"
                      multiline
                      rows={9}
                      value={edits[c.id] ?? c.text}
                      onChange={(e) => setEdits({ ...edits, [c.id]: e.target.value })}
                    />
                  </div>
                ) : (
                  <pre className="mt-3 whitespace-pre-wrap rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs text-[var(--gtm-ink)]">{c.text}</pre>
                )}
                <p className="mt-2 text-[11px] text-[var(--gtm-muted)]">
                  Numbers used: {c.numbers_used.length ? c.numbers_used.join(", ") : "none (result told without numbers)"}
                </p>
                {c.violations.length > 0 && (
                  <ul className="mt-2 list-disc pl-5 text-xs text-[var(--gtm-ink)]">
                    {c.violations.map((v, i) => (
                      <li key={`${v.code}-${i}`}>{v.message}</li>
                    ))}
                  </ul>
                )}
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {c.status === "draft" && (
                    <Button
                      size="sm"
                      icon={CheckCircle2}
                      disabled={busy === c.id}
                      onClick={() =>
                        void act(c.id, async () => {
                          await moneyApi.approveCaseStudy(clientId, c.id, edits[c.id] && edits[c.id] !== c.text ? edits[c.id] : undefined);
                          return "Approved: ready to publish by hand";
                        })
                      }
                    >
                      Approve
                    </Button>
                  )}
                  {c.status === "ready_to_publish" && (
                    <>
                      <div className="min-w-[220px] flex-1">
                        <TextField label="Live link after you publish" hideLabel placeholder="https://..." value={urls[c.id] ?? ""} onChange={(e) => setUrls({ ...urls, [c.id]: e.target.value })} />
                      </div>
                      <Button
                        size="sm"
                        variant="secondary"
                        icon={Link2}
                        disabled={busy === c.id || !(urls[c.id] ?? "").startsWith("http")}
                        onClick={() =>
                          void act(c.id, async () => {
                            await moneyApi.markPublished(clientId, c.id, urls[c.id] ?? "");
                            return "Marked published";
                          })
                        }
                      >
                        Mark published
                      </Button>
                    </>
                  )}
                  {c.status === "published" && c.live_url && (
                    <a href={c.live_url} target="_blank" rel="noopener noreferrer" className="text-xs font-semibold text-[var(--gtm-ink)] underline">
                      Open live page
                    </a>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel as="h3" title="Draft from a won deal" subtitle="For deals won before this was switched on." dense>
        <label className="block text-xs font-semibold text-[var(--gtm-muted)]">
          Won deal without a case study
          <select className={`${SELECT_CLASS} mt-1`} value={pickDeal} onChange={(e) => setPickDeal(e.target.value)}>
            <option value="">Pick a deal</option>
            {wonWithout.map((d) => (
              <option key={d.id} value={d.id}>
                {d.company}
              </option>
            ))}
          </select>
        </label>
        <Button
          className="mt-3"
          size="sm"
          icon={PenLine}
          disabled={!pickDeal || busy === "draft"}
          onClick={() =>
            void act("draft", async () => {
              await moneyApi.draftCaseStudy(clientId, Number(pickDeal));
              setPickDeal("");
              return "Case study drafted";
            })
          }
        >
          Draft case study
        </Button>
      </Panel>
    </div>
  );
}
