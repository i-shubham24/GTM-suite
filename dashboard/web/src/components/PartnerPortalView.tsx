"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Briefcase,
  ClipboardCopy,
  Download,
  Handshake,
  Lock,
  LogOut,
  Moon,
  Send,
  Sun,
} from "lucide-react";
import { api } from "@/lib/api";
import { useThemeMode } from "@/lib/useTheme";
import type { PartnerPortalDashboard } from "@/lib/types";
import {
  Button,
  DataTable,
  IconCircleButton,
  Panel,
  StatusPill,
  TextField,
  type DataColumn,
} from "@/components/ui";

type Commission = PartnerPortalDashboard["commissions"][number];

const COMMISSION_COLUMNS: DataColumn<Commission>[] = [
  {
    key: "invoice_type",
    header: "Invoice type",
    className: "font-medium",
  },
  {
    key: "invoice_amount",
    header: "Invoice amount",
    render: (commission) => `$${commission.invoice_amount.toFixed(2)}`,
  },
  {
    key: "commission_amount",
    header: "20% share",
    render: (commission) => `$${commission.commission_amount.toFixed(2)}`,
  },
  {
    key: "status",
    header: "Status",
    render: (commission) => <StatusPill tone="neutral" size="sm">{commission.status}</StatusPill>,
  },
];

export default function PartnerPortalView() {
  const { darkMode, toggleTheme } = useThemeMode();
  const [loading, setLoading] = useState(true);
  const [authenticated, setAuthenticated] = useState(false);
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState("");

  const [data, setData] = useState<PartnerPortalDashboard | null>(null);
  const [notice, setNotice] = useState<string>("");
  const [leadForm, setLeadForm] = useState({
    company_name: "",
    contact_name: "",
    contact_email: "",
    service_interest: "Tech AMC & Maintenance Retainer",
    region: "US",
  });

  const loadPortal = useCallback(async () => {
    try {
      const dash = await api.partnerDashboard();
      setData(dash);
    } catch {
      setAuthenticated(false);
    }
  }, []);

  useEffect(() => {
    api
      .partnerMe()
      .then((res) => {
        setAuthenticated(res.authenticated);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (authenticated) {
      void loadPortal();
    }
  }, [authenticated, loadPortal]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError("");
    try {
      await api.partnerLogin(identifier, password);
      setAuthenticated(true);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Invalid partner login");
    }
  };

  const handleSubmitLead = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api.partnerSubmitLead(leadForm);
      setNotice(`Lead submitted (#${res.deal_id}) | Milestone: ${res.milestone}`);
      setLeadForm({
        company_name: "",
        contact_name: "",
        contact_email: "",
        service_interest: "Tech AMC & Maintenance Retainer",
        region: "US",
      });
      await loadPortal();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Lead submission failed");
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--gtm-canvas)] px-4 text-sm text-[var(--gtm-muted)]">
        <p role="status">Loading Partner Portal...</p>
      </div>
    );
  }

  if (!authenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--gtm-canvas)] px-4 py-10 text-[var(--gtm-ink)]">
        <form
          onSubmit={handleLogin}
          className="glass-shell w-full max-w-md space-y-6 rounded-[var(--gtm-radius-panel,30px)] border border-[var(--gtm-hairline)] p-6 sm:p-8"
        >
          <div className="flex items-center gap-4">
            <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[var(--gtm-obsidian)] text-[var(--gtm-glass-strong)]">
              <Handshake aria-hidden="true" className="h-5 w-5" />
            </span>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--gtm-muted)]">
                Humble Solutions
              </p>
              <h1 className="mt-1 text-xl font-bold tracking-tight">Partner portal</h1>
            </div>
          </div>
          <p className="text-sm text-[var(--gtm-muted)]">
            Sign in to register leads and review your partner activity.
          </p>
          <div className="space-y-4">
            <TextField
              id="partner-identifier"
              label="Partner code or email"
              autoComplete="username"
              required
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
            />
            <TextField
              id="partner-password"
              label="Password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          {authError && (
            <p role="alert" className="rounded-2xl border border-[var(--gtm-coral)] bg-[var(--gtm-glass-strong)] px-4 py-3 text-sm text-[var(--gtm-ink)]">
              {authError}
            </p>
          )}
          <div className="flex flex-col gap-3">
            <Button type="submit" icon={Lock} className="w-full">
              Sign in to partner portal
            </Button>
            <Link
              href="/"
              className="rounded-full px-4 py-2 text-center text-sm font-medium text-[var(--gtm-muted)] transition hover:text-[var(--gtm-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--gtm-periwinkle)]"
            >
              Back to Admin Desk
            </Link>
          </div>
        </form>
      </div>
    );
  }

  return (
    <main className="min-h-screen bg-[var(--gtm-canvas)] px-4 py-5 text-[var(--gtm-ink)] sm:px-6 sm:py-8">
      <div className="mx-auto max-w-[1440px] space-y-6 sm:space-y-8">
        <header className="glass-shell flex flex-wrap items-center justify-between gap-4 rounded-[var(--gtm-radius-panel,30px)] border border-[var(--gtm-hairline)] px-5 py-4 sm:px-7">
          <div className="flex min-w-0 items-center gap-4">
            <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[var(--gtm-obsidian)] text-[var(--gtm-glass-strong)]">
              <Handshake aria-hidden="true" className="h-5 w-5" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-base font-semibold tracking-tight sm:text-lg">
                {data?.partner.agency_name ?? "Agency Partner"}
              </p>
              <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">
                Partner code{" "}
                <span className="font-mono font-semibold text-[var(--gtm-ink)]">
                  {data?.partner.partner_code}
                </span>
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <IconCircleButton
              icon={darkMode ? Sun : Moon}
              label={darkMode ? "Switch to light mode" : "Switch to dark mode"}
              variant="filled"
              size="sm"
              onClick={toggleTheme}
            />
            <Button
              variant="secondary"
              size="sm"
              icon={LogOut}
              onClick={async () => {
                await api.partnerLogout();
                setAuthenticated(false);
              }}
            >
              Sign out
            </Button>
          </div>
        </header>

        {notice && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-5 py-4 text-sm text-[var(--gtm-ink)]"
          >
            {notice}
          </div>
        )}

        <section className="space-y-4">
          <div className="px-1">
            <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Partner dashboard</h1>
            <p className="mt-2 max-w-2xl text-sm text-[var(--gtm-muted)]">
              Your referrals, commissions, and co-sell resources.
            </p>
          </div>

          <div className="grid gap-4 lg:grid-cols-12">
            <Panel title="Your referral link" dense className="lg:col-span-6">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                <code className="min-w-0 flex-1 truncate rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-3 text-xs text-[var(--gtm-ink)]">
                  {data?.partner.tracking_link}
                </code>
                <Button
                  variant="primary"
                  size="sm"
                  icon={ClipboardCopy}
                  className="self-start sm:self-auto"
                  onClick={() => {
                    if (data?.partner.tracking_link) {
                      navigator.clipboard?.writeText(data.partner.tracking_link);
                      setNotice("Tracking link copied to clipboard.");
                    }
                  }}
                >
                  Copy link
                </Button>
              </div>
            </Panel>

            <Panel title="Ready for payout (20%)" dense className="lg:col-span-3">
              <p className="text-2xl font-bold tracking-tight">
                ${data?.totals.ready_usd.toFixed(2) ?? "0.00"}
              </p>
              <p className="mt-1 text-xs text-[var(--gtm-muted)]">
                Pending: ${data?.totals.pending_usd.toFixed(2) ?? "0.00"}
              </p>
            </Panel>

            <Panel title="Total paid out" dense className="lg:col-span-3">
              <p className="text-2xl font-bold tracking-tight">
                ${data?.totals.paid_usd.toFixed(2) ?? "0.00"}
              </p>
            </Panel>
          </div>
        </section>

        <div className="grid gap-5 lg:grid-cols-12">
          <div className="space-y-5 lg:col-span-5">
            <Panel
              title={
                <span className="flex items-center gap-2">
                  <Send aria-hidden="true" className="h-4 w-4 text-[var(--gtm-periwinkle)]" />
                  Submit referral lead (20% share)
                </span>
              }
            >
              <form onSubmit={handleSubmitLead} className="space-y-4">
                <TextField
                  id="lead-company-name"
                  label="Client company name"
                  required
                  value={leadForm.company_name}
                  onChange={(e) => setLeadForm({ ...leadForm, company_name: e.target.value })}
                />
                <TextField
                  id="lead-contact-name"
                  label="Client contact name"
                  required
                  value={leadForm.contact_name}
                  onChange={(e) => setLeadForm({ ...leadForm, contact_name: e.target.value })}
                />
                <TextField
                  id="lead-contact-email"
                  label="Client email"
                  type="email"
                  required
                  value={leadForm.contact_email}
                  onChange={(e) => setLeadForm({ ...leadForm, contact_email: e.target.value })}
                />
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block space-y-1.5">
                    <span className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">
                      Service interest
                    </span>
                    <select
                      value={leadForm.service_interest}
                      onChange={(e) => setLeadForm({ ...leadForm, service_interest: e.target.value })}
                      className="h-12 w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-5 text-sm text-[var(--gtm-ink)] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--gtm-periwinkle)]"
                    >
                      <option value="Tech AMC & Maintenance Retainer">Tech AMC &amp; Maintenance Retainer</option>
                      <option value="Website / App Build">Website / App Build</option>
                      <option value="White-Label Overflow Pod">White-Label Overflow Pod</option>
                      <option value="SEO & Performance Retainer">SEO &amp; Performance Retainer</option>
                    </select>
                  </label>
                  <label className="block space-y-1.5">
                    <span className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">
                      Client region
                    </span>
                    <select
                      value={leadForm.region}
                      onChange={(e) => setLeadForm({ ...leadForm, region: e.target.value })}
                      className="h-12 w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-5 text-sm text-[var(--gtm-ink)] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--gtm-periwinkle)]"
                    >
                      <option value="US">US</option>
                      <option value="CA">CA</option>
                      <option value="UK">UK</option>
                      <option value="EU">EU</option>
                      <option value="AU">AU</option>
                    </select>
                  </label>
                </div>
                <div className="flex justify-end pt-1">
                  <Button type="submit" icon={Send}>
                    Register attributed lead
                  </Button>
                </div>
              </form>
            </Panel>

            <Panel
              title={
                <span className="flex items-center gap-2">
                  <Briefcase aria-hidden="true" className="h-4 w-4 text-[var(--gtm-periwinkle)]" />
                  Co-sell kit
                </span>
              }
            >
              {(data?.cosell_kit ?? []).length === 0 ? (
                <p className="text-sm text-[var(--gtm-muted)]">No co-sell materials are available.</p>
              ) : (
                <div className="space-y-2">
                  {(data?.cosell_kit ?? []).map((item) => (
                    <a
                      key={item.filename}
                      href={item.download_url}
                      className="flex min-h-12 items-center justify-between gap-3 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-3 text-sm font-medium text-[var(--gtm-ink)] transition hover:border-[var(--gtm-periwinkle)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--gtm-periwinkle)]"
                    >
                      <span>{item.title}</span>
                      <Download aria-hidden="true" className="h-4 w-4 shrink-0 text-[var(--gtm-muted)]" />
                    </a>
                  ))}
                </div>
              )}
            </Panel>
          </div>

          <div className="space-y-5 lg:col-span-7">
            <Panel title="Client-safe referral pipeline">
              {(data?.pipeline ?? []).length === 0 ? (
                <p className="text-sm text-[var(--gtm-muted)]">No attributed referrals yet.</p>
              ) : (
                <div className="space-y-3">
                  {(data?.pipeline ?? []).map((deal) => (
                    <article
                      key={deal.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-4"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold">{deal.client_name}</p>
                        <p className="mt-1 text-xs text-[var(--gtm-muted)]">{deal.service_track}</p>
                      </div>
                      <StatusPill tone="neutral" size="sm">{deal.milestone}</StatusPill>
                    </article>
                  ))}
                </div>
              )}
            </Panel>

            <Panel title="20% commission ledger">
              <DataTable
                caption="Commission invoices and statuses"
                columns={COMMISSION_COLUMNS}
                rows={data?.commissions ?? []}
                getRowId={(commission) => String(commission.id)}
                emptyText="No commission invoices recorded yet."
              />
            </Panel>
          </div>
        </div>
      </div>
    </main>
  );
}
