"use client";

import { useCallback, useEffect, useState } from "react";
import { BadgeDollarSign, Banknote, RefreshCw } from "lucide-react";
import { Button, DataTable, EmptyState, Panel, PillTabs, StatusPill, TextField, type DataColumn } from "@/components/ui";
import { errorText, Notice, TruthChips, type PushToast } from "../jobs/shared";
import moneyApi, { usd, type CommissionRow, type DealOption, type Ledger } from "./moneyApi";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

const SELECT_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)]";

function statusTone(s: CommissionRow["status"]): "done" | "waiting" | "neutral" {
  if (s === "Paid") return "done";
  if (s === "Ready for Payout") return "waiting";
  return "neutral";
}

export default function CommissionsTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [filter, setFilter] = useState("all");
  const [ledger, setLedger] = useState<Ledger | null>(null);
  const [deals, setDeals] = useState<DealOption[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<number | string | null>(null);
  const [cashDeal, setCashDeal] = useState("");
  const [cashAmount, setCashAmount] = useState("");
  const [cashKind, setCashKind] = useState<"one_time" | "monthly">("one_time");
  const [cashPeriod, setCashPeriod] = useState("");
  const [reminder, setReminder] = useState("");

  const load = useCallback(async () => {
    try {
      const [l, d] = await Promise.all([moneyApi.commissions(clientId, filter), moneyApi.deals(clientId)]);
      setLedger(l);
      setDeals(d);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId, filter]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const act = async (key: number | string, fn: () => Promise<string>) => {
    setBusy(key);
    try {
      toast({ title: await fn(), tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "That did not work", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(null);
    }
  };

  const columns: DataColumn<CommissionRow>[] = [
    {
      key: "partner",
      header: "Partner / deal",
      render: (r) => (
        <div className="min-w-0">
          <p className="truncate font-semibold">{r.partner_name}</p>
          <p className="truncate text-xs text-[var(--gtm-muted)]">{r.deal_name}</p>
        </div>
      ),
    },
    { key: "type", header: "Type", render: (r) => `${r.invoice_type}${r.period && r.period !== "one-time" ? ` ${r.period}` : ""}`, hideOnMobile: true },
    { key: "invoice", header: "Invoice", render: (r) => usd(r.invoice_amount, 2), hideOnMobile: true },
    { key: "amount", header: "Commission", render: (r) => `${usd(r.commission_amount, 2)} (${Math.round(r.commission_rate * 100)}%)` },
    {
      key: "status",
      header: "Status",
      render: (r) => (
        <div className="flex flex-col items-start gap-1">
          <StatusPill tone={statusTone(r.status)} size="sm">
            {r.status}
          </StatusPill>
          {r.origin === "sample" && <TruthChips origin="sample" />}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Action",
      render: (r) =>
        r.status === "Pending" ? (
          <Button size="sm" variant="secondary" disabled={busy === r.id} onClick={() => void act(r.id, async () => (await moneyApi.commissionCash(clientId, r.id), "Cash marked received: ready for payout"))}>
            Cash received
          </Button>
        ) : r.status === "Ready for Payout" ? (
          <Button size="sm" disabled={busy === r.id} onClick={() => void act(r.id, async () => (await moneyApi.commissionStatus(clientId, r.id, "Paid"), "Marked paid"))}>
            Mark paid
          </Button>
        ) : (
          <span className="text-xs text-[var(--gtm-muted)]">{r.paid_at ? `Paid ${r.paid_at.slice(0, 10)}` : "Paid"}</span>
        ),
    },
  ];

  const t = ledger?.totals;
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <Panel
        className="xl:col-span-2"
        as="h3"
        title="Partner commission ledger"
        subtitle={`Rows are added when a partner deal is won and every month for monthly deals, at the partner's rate (default ${Math.round((ledger?.default_rate ?? 0.2) * 100)}%). Pending, then Ready for Payout once the client pays, then Paid.`}
        actions={
          <Button size="sm" variant="secondary" icon={RefreshCw} disabled={busy === "sync"} onClick={() => void act("sync", async () => `${(await moneyApi.syncCommissions(clientId)).created} new row(s) for this month`)}>
            Add this month&apos;s rows
          </Button>
        }
      >
        {error && <Notice tone="warning">{error}</Notice>}
        <div className="mb-3 flex flex-wrap gap-2 text-xs">
          <StatusPill tone="neutral" size="sm">Waiting for client cash {usd(t?.pending_usd, 2)}</StatusPill>
          <StatusPill tone="waiting" size="sm">Ready to pay {usd(t?.ready_usd, 2)}</StatusPill>
          <StatusPill tone="done" size="sm">Paid {usd(t?.paid_usd, 2)}</StatusPill>
        </div>
        <div className="mb-4 overflow-x-auto">
          <PillTabs
            size="sm"
            label="Commission status"
            idBase="money-cm"
            active={filter}
            onChange={setFilter}
            tabs={[
              { id: "all", label: "All" },
              { id: "Pending", label: "Pending" },
              { id: "Ready for Payout", label: "Ready for payout" },
              { id: "Paid", label: "Paid" },
            ]}
          />
        </div>
        {ledger && ledger.rows.length === 0 ? (
          <EmptyState icon={BadgeDollarSign} title="No commission rows yet" description="When a deal with a partner agency is marked Won in Deals, its 20% rows appear here." />
        ) : (
          <DataTable columns={columns} rows={ledger?.rows ?? []} getRowId={(r) => String(r.id)} caption="Partner commission ledger" />
        )}
        {(ledger?.sample_rows ?? 0) > 0 && <p className="mt-3 text-xs text-[var(--gtm-muted)]">Rows on practice sample deals are shown but never counted in the totals.</p>}
      </Panel>

      <div className="space-y-5">
        <Panel as="h3" title="Mark cash received" subtitle="Logs the payment on the deal and frees its matching commissions for payout." dense>
          <div className="space-y-3">
            <label className="block text-xs font-semibold text-[var(--gtm-muted)]">
              Deal
              <select className={`${SELECT_CLASS} mt-1`} value={cashDeal} onChange={(e) => setCashDeal(e.target.value)}>
                <option value="">Pick a won deal</option>
                {deals
                  .filter((d) => d.stage === "Won")
                  .map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.company} ({usd(d.deal_value)} + {usd(d.mrr)}/mo)
                    </option>
                  ))}
              </select>
            </label>
            <label className="block text-xs font-semibold text-[var(--gtm-muted)]">
              Payment for
              <select className={`${SELECT_CLASS} mt-1`} value={cashKind} onChange={(e) => setCashKind(e.target.value as "one_time" | "monthly")}>
                <option value="one_time">One-time invoice</option>
                <option value="monthly">Monthly invoice</option>
              </select>
            </label>
            {cashKind === "monthly" && <TextField label="Month" type="month" value={cashPeriod} onChange={(e) => setCashPeriod(e.target.value)} />}
            <TextField label="Amount received (USD)" type="number" min={0} value={cashAmount} onChange={(e) => setCashAmount(e.target.value)} />
            <Button
              size="sm"
              icon={Banknote}
              disabled={busy === "cash" || !cashDeal || !Number(cashAmount)}
              onClick={() =>
                void act("cash", async () => {
                  const r = await moneyApi.cashReceived(clientId, Number(cashDeal), {
                    amount: Number(cashAmount),
                    kind: cashKind,
                    period: cashKind === "monthly" ? cashPeriod || undefined : undefined,
                  });
                  setCashAmount("");
                  return `Payment logged. ${r.commissions_ready.length} commission row(s) ready for payout.`;
                })
              }
            >
              Log payment
            </Button>
          </div>
        </Panel>
        <Panel as="h3" title="Payout reminder" subtitle="Ops gets this on Telegram on the 1st of each month at 09:00 their time." dense>
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              void moneyApi
                .payoutPreview(clientId)
                .then((r) => setReminder(r.text.replace(/<[^>]+>/g, "")))
                .catch((e) => toast({ title: "Preview failed", message: errorText(e), tone: "waiting" }))
            }
          >
            Preview this month&apos;s reminder
          </Button>
          {reminder && <pre className="mt-3 whitespace-pre-wrap text-xs text-[var(--gtm-ink)]">{reminder}</pre>}
        </Panel>
      </div>
    </div>
  );
}
