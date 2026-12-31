"use client";

import { useCallback, useEffect, useState } from "react";
import { BellRing, CalendarClock, Mail, Search } from "lucide-react";
import { Button, EmptyState, Panel, PillTabs, StatusPill, TextField } from "@/components/ui";
import { errorText, Notice, TruthChips, type PushToast } from "../jobs/shared";
import moneyApi, { usd, type DealOption, type FollowUp, type FollowUpsResponse, type MoneyRules } from "./moneyApi";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

const SELECT_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)]";

export default function FollowUpsTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [status, setStatus] = useState<"open" | "done" | "all">("open");
  const [data, setData] = useState<FollowUpsResponse | null>(null);
  const [deals, setDeals] = useState<DealOption[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<number | "check" | "rules" | "renewal" | null>(null);
  const [rules, setRules] = useState<MoneyRules | null>(null);
  const [tools, setTools] = useState("");
  const [renewDeal, setRenewDeal] = useState("");
  const [renewDate, setRenewDate] = useState("");

  const load = useCallback(async () => {
    try {
      const [f, d] = await Promise.all([moneyApi.followups(clientId, status), moneyApi.deals(clientId)]);
      setData(f);
      setDeals(d);
      setRules(f.rules);
      setTools(Object.entries(f.rules.tool_costs_monthly_usd).map(([k, v]) => `${k}=${v}`).join(", "));
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, status]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const act = async (key: number | "check" | "rules" | "renewal", fn: () => Promise<string>) => {
    setBusy(key);
    try {
      const msg = await fn();
      toast({ title: msg, tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "That did not work", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(null);
    }
  };

  const runCheck = () =>
    act("check", async () => {
      const r = await moneyApi.runCheck(clientId);
      return r.summary;
    });

  const saveRules = () =>
    act("rules", async () => {
      if (!rules) return "Nothing to save";
      const costs: Record<string, number> = {};
      for (const part of tools.split(",")) {
        const [k, v] = part.split("=");
        if (k?.trim() && v && !Number.isNaN(Number(v))) costs[k.trim()] = Number(v);
      }
      await moneyApi.saveRules(clientId, { ...rules, tool_costs_monthly_usd: costs });
      return "Rules saved";
    });

  const saveRenewal = () =>
    act("renewal", async () => {
      if (!renewDeal) throw new Error("Pick a won deal first.");
      await moneyApi.setRenewal(clientId, Number(renewDeal), renewDate ? new Date(`${renewDate}T09:00:00Z`).toISOString() : null);
      return renewDate ? "Renewal date saved" : "Renewal date cleared";
    });

  const rows = data?.followups ?? [];
  const wonDeals = deals.filter((d) => d.stage === "Won");

  const card = (f: FollowUp) => {
    const tone = f.reason === "amc_renewal" ? "waiting" : f.reason === "proposal_no_reply" ? "neutral" : "danger";
    return (
      <li key={f.id} className="glass-card rounded-[24px] p-4">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-[var(--gtm-ink)]">{f.company || `Deal ${f.deal_id}`}</p>
            <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">{f.detail}</p>
            <p className="mt-1 text-[11px] text-[var(--gtm-muted)]">
              Owner: {f.owner_name || "not set"} · Stage: {f.stage}
              {f.mrr_usd ? ` · ${usd(f.mrr_usd)}/mo` : ""}
            </p>
          </div>
          <div className="flex flex-col items-end gap-1">
            <StatusPill tone={tone} size="sm">
              {f.reason_label}
            </StatusPill>
            <TruthChips origin={f.origin} />
          </div>
        </div>
        {f.draft_text && (
          <pre className="mt-3 whitespace-pre-wrap rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs text-[var(--gtm-ink)]">
            {f.draft_text}
          </pre>
        )}
        {f.draft_violations.length > 0 && (
          <p className="mt-2 text-xs text-[var(--gtm-ink)]">Checks to fix: {f.draft_violations.map((v) => v.message).join(" ")}</p>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {f.inbox_item_id ? (
            <StatusPill tone={f.draft_status === "pending" ? "waiting" : "done"} size="sm">
              {f.draft_status === "pending" ? "Draft waiting in Inbox (approve to send)" : `Draft ${f.draft_status}`}
            </StatusPill>
          ) : (
            <Button
              size="sm"
              icon={Mail}
              disabled={busy === f.id || !f.contact_email}
              title={f.contact_email ? "" : "Add a contact email on the deal first"}
              onClick={() =>
                void act(f.id, async () => {
                  await moneyApi.draftFollowUp(clientId, f.id);
                  return "Follow-up drafted. It is waiting in the Inbox.";
                })
              }
            >
              Draft follow-up
            </Button>
          )}
          {f.status === "open" ? (
            <>
              <Button size="sm" variant="secondary" disabled={busy === f.id} onClick={() => void act(f.id, async () => (await moneyApi.setFollowUpStatus(clientId, f.id, "done"), "Marked done"))}>
                Done
              </Button>
              <Button size="sm" variant="ghost" disabled={busy === f.id} onClick={() => void act(f.id, async () => (await moneyApi.setFollowUpStatus(clientId, f.id, "dismissed"), "Dismissed"))}>
                Dismiss
              </Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" disabled={busy === f.id} onClick={() => void act(f.id, async () => (await moneyApi.setFollowUpStatus(clientId, f.id, "open"), "Reopened"))}>
              Reopen
            </Button>
          )}
        </div>
      </li>
    );
  };

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <Panel
        className="xl:col-span-2"
        as="h3"
        title="Stale deals, proposals and renewals"
        subtitle="Checked every day. Each one goes on the owner's Today list with a follow-up draft in the Inbox. Nothing is sent until a person approves it."
        actions={
          <Button size="sm" icon={Search} disabled={busy === "check"} onClick={() => void runCheck()}>
            {busy === "check" ? "Checking..." : "Check now"}
          </Button>
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}
        <div className="mb-4 overflow-x-auto">
          <PillTabs
            size="sm"
            label="Follow-up status"
            idBase="money-fu"
            active={status}
            onChange={(id) => setStatus(id as "open" | "done" | "all")}
            tabs={[
              { id: "open", label: "Open" },
              { id: "done", label: "Done" },
              { id: "all", label: "All" },
            ]}
          />
        </div>
        {rows.length === 0 ? (
          <EmptyState
            icon={BellRing}
            title={status === "open" ? "Nothing needs a follow-up" : "No follow-ups here"}
            description="Deals with no movement, proposals with no reply and AMC renewals due show up here after the daily check."
          />
        ) : (
          <ul className="space-y-3">{rows.map(card)}</ul>
        )}
      </Panel>

      <div className="space-y-5">
        <Panel as="h3" title="AMC renewal dates" subtitle="Set the renewal date on a won deal. Without one, monthly deals renew 12 months after the win." dense>
          <div className="space-y-3">
            <label className="block text-xs font-semibold text-[var(--gtm-muted)]">
              Won deal
              <select className={`${SELECT_CLASS} mt-1`} value={renewDeal} onChange={(e) => setRenewDeal(e.target.value)}>
                <option value="">Pick a deal</option>
                {wonDeals.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.company} {d.amc_renewal_date ? `(renews ${d.amc_renewal_date.slice(0, 10)})` : ""}
                  </option>
                ))}
              </select>
            </label>
            <TextField label="Renewal date" type="date" value={renewDate} onChange={(e) => setRenewDate(e.target.value)} />
            <Button size="sm" icon={CalendarClock} disabled={busy === "renewal"} onClick={() => void saveRenewal()}>
              Save renewal date
            </Button>
          </div>
          <ul className="mt-4 space-y-1 text-xs text-[var(--gtm-muted)]">
            {(data?.renewals ?? []).map((r) => (
              <li key={r.deal_id}>
                {r.company}: {r.days_left >= 0 ? `in ${r.days_left} days` : `${-r.days_left} days late`}
                {r.source === "12_months_after_win" ? " (estimated)" : ""}
              </li>
            ))}
          </ul>
        </Panel>

        {rules && (
          <Panel as="h3" title="Rules for this client" subtitle="When a deal counts as stale, and how long to wait before alerting again." dense>
            <div className="grid grid-cols-2 gap-3">
              <TextField label="No movement (days)" type="number" min={1} value={String(rules.stale_days)} onChange={(e) => setRules({ ...rules, stale_days: Number(e.target.value) })} />
              <TextField label="Proposal no reply (days)" type="number" min={1} value={String(rules.proposal_no_reply_days)} onChange={(e) => setRules({ ...rules, proposal_no_reply_days: Number(e.target.value) })} />
              <TextField label="Renewal window (days)" type="number" min={1} value={String(rules.renewal_window_days)} onChange={(e) => setRules({ ...rules, renewal_window_days: Number(e.target.value) })} />
              <TextField label="Do not repeat for (days)" type="number" min={1} value={String(rules.cooldown_days)} onChange={(e) => setRules({ ...rules, cooldown_days: Number(e.target.value) })} />
            </div>
            <div className="mt-3">
              <TextField label="Tool costs per month" hint="Example: Instantly=37, Apollo=49" value={tools} onChange={(e) => setTools(e.target.value)} />
            </div>
            <Button className="mt-3" size="sm" variant="secondary" disabled={busy === "rules"} onClick={() => void saveRules()}>
              Save rules
            </Button>
          </Panel>
        )}
      </div>
    </div>
  );
}
