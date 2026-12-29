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
import GlassSelect from "./GlassSelect";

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
    return <div className="min-h-screen flex items-center justify-center text-slate-500">Loading Partner Portal...</div>;
  }

  if (!authenticated) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4">
        <form onSubmit={handleLogin} className="glass-shell w-full max-w-sm rounded-[28px] p-7 space-y-4">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 flex items-center justify-center">
              <Handshake className="h-4 w-4" />
            </div>
            <div>
              <h1 className="font-semibold text-base">Humble Solutions Partner</h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">20% Agency Tech-Partner Portal</p>
            </div>
          </div>
          <input
            required
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            placeholder="Partner code (e.g. AGENCYX) or email"
            className="w-full rounded-xl glass-card px-3.5 py-2.5 text-sm focus:outline-none"
          />
          <input
            required
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Partner password"
            className="w-full rounded-xl glass-card px-3.5 py-2.5 text-sm focus:outline-none"
          />
          {authError && <p className="text-xs text-rose-500">{authError}</p>}
          <div className="flex flex-col items-stretch sm:items-center pt-1 gap-2">
            <button
              type="submit"
              className="h-11 inline-flex items-center justify-center gap-2 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-6 text-sm font-semibold hover:opacity-90 whitespace-nowrap"
            >
              <Lock className="h-4 w-4" /> Sign In to Partner Portal
            </button>
          </div>
          <div className="text-center">
            <Link href="/" className="text-xs text-slate-500 hover:text-slate-900">
              Back to Admin Desk
            </Link>
          </div>
        </form>
      </div>
    );
  }

  return (
    <div className="min-h-screen px-4 sm:px-6 py-5 max-w-6xl mx-auto space-y-6">
      <header className="glass-shell rounded-[24px] px-5 py-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 flex items-center justify-center">
            <Handshake className="h-4 w-4" />
          </div>
          <div>
            <h1 className="font-semibold text-base">
              {data?.partner.agency_name ?? "Agency Partner"} · 20% Tech Partner Portal
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Code: <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">{data?.partner.partner_code}</span>
            </p>
          </div>
        </div>
          <div className="flex items-center gap-2">
            <button
              title={darkMode ? "Switch to Light Frosted" : "Switch to Dark Mode"}
              onClick={toggleTheme}
              className="h-9 w-9 rounded-full icon-orb flex items-center justify-center text-slate-700 dark:text-slate-200"
            >
              {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button
              onClick={async () => {
                await api.partnerLogout();
                setAuthenticated(false);
              }}
              className="inline-flex items-center gap-1.5 rounded-full glass-card px-3.5 py-1.5 text-xs font-semibold text-slate-700 dark:text-slate-200"
            >
              <LogOut className="h-3.5 w-3.5" /> Sign Out
            </button>
          </div>
      </header>

      {notice && (
        <div className="glass-card rounded-2xl border-emerald-500/40 px-4 py-2.5 text-xs font-medium text-emerald-800">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="md:col-span-2 glass-shell rounded-[24px] p-4 space-y-2">
          <p className="text-xs text-slate-500 dark:text-slate-400">Your Attributed Referral Link (30-day cookie)</p>
          <div className="flex flex-col sm:flex-row sm:items-center gap-2">
            <code className="flex-1 rounded-xl glass-card px-3 py-2 text-xs text-indigo-700 dark:text-indigo-300 truncate">
              {data?.partner.tracking_link}
            </code>
            <button
              onClick={() => {
                if (data?.partner.tracking_link) {
                  navigator.clipboard?.writeText(data.partner.tracking_link);
                  setNotice("Tracking link copied to clipboard.");
                }
              }}
              className="h-9 self-start sm:self-auto inline-flex items-center justify-center gap-1.5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold whitespace-nowrap"
            >
              <ClipboardCopy className="h-3.5 w-3.5" /> Copy
            </button>
          </div>
        </div>

        <div className="glass-shell rounded-[24px] p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Ready for Payout (20%)</p>
          <p className="text-2xl font-bold text-indigo-600 dark:text-indigo-400 mt-1">${data?.totals.ready_usd.toFixed(2) ?? "0.00"}</p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">Pending: ${data?.totals.pending_usd.toFixed(2) ?? "0.00"}</p>
        </div>

        <div className="glass-shell rounded-[24px] p-4">
          <p className="text-xs text-slate-500 dark:text-slate-400">Total Paid Out</p>
          <p className="text-2xl font-bold mt-1">${data?.totals.paid_usd.toFixed(2) ?? "0.00"}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 space-y-5">
          <form onSubmit={handleSubmitLead} className="glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-sm flex items-center gap-2">
              <Send className="h-4 w-4 text-indigo-500" /> Submit Referral Lead (20% Share)
            </h2>
            <input
              required
              value={leadForm.company_name}
              onChange={(e) => setLeadForm({ ...leadForm, company_name: e.target.value })}
              placeholder="Client company name"
              className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 px-3 py-2 text-xs"
            />
            <input
              required
              value={leadForm.contact_name}
              onChange={(e) => setLeadForm({ ...leadForm, contact_name: e.target.value })}
              placeholder="Client contact name"
              className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 px-3 py-2 text-xs"
            />
            <input
              required
              type="email"
              value={leadForm.contact_email}
              onChange={(e) => setLeadForm({ ...leadForm, contact_email: e.target.value })}
              placeholder="Client email"
              className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 px-3 py-2 text-xs"
            />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <GlassSelect
                value={leadForm.service_interest}
                onChange={(v) => setLeadForm({ ...leadForm, service_interest: v })}
                ariaLabel="Service interest"
                options={[
                  { value: "Tech AMC & Maintenance Retainer", label: "Tech AMC & Maintenance Retainer" },
                  { value: "Website / App Build", label: "Website / App Build" },
                  { value: "White-Label Overflow Pod", label: "White-Label Overflow Pod" },
                  { value: "SEO & Performance Retainer", label: "SEO & Performance Retainer" },
                ]}
              />
              <GlassSelect
                value={leadForm.region}
                onChange={(v) => setLeadForm({ ...leadForm, region: v })}
                ariaLabel="Client region"
                options={[
                  { value: "US", label: "US" },
                  { value: "CA", label: "CA" },
                  { value: "UK", label: "UK" },
                  { value: "EU", label: "EU" },
                  { value: "AU", label: "AU" },
                ]}
              />
            </div>
            <div className="pt-1 flex justify-end">
              <button
                type="submit"
                className="h-10 inline-flex items-center justify-center rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-6 text-xs font-semibold hover:opacity-90 whitespace-nowrap"
              >
                Register Attributed Lead
              </button>
            </div>
          </form>

          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-sm flex items-center gap-2">
              <Briefcase className="h-4 w-4 text-indigo-500" /> Co-Sell Kit
            </h2>
            <div className="space-y-2">
              {(data?.cosell_kit ?? []).map((item) => (
                <a
                  key={item.filename}
                  href={item.download_url}
                  className="glass-card rounded-xl px-3.5 py-2.5 flex items-center justify-between text-xs hover:scale-[1.01] transition"
                >
                  <span className="font-medium">{item.title}</span>
                  <Download className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                </a>
              ))}
            </div>
          </div>
        </div>

        <div className="lg:col-span-7 space-y-5">
          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-sm">Client-Safe Referral Pipeline</h2>
            {(data?.pipeline ?? []).length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">No attributed referrals yet.</p>
            ) : (
              data?.pipeline.map((deal) => (
                <div key={deal.id} className="glass-card rounded-2xl px-4 py-3 flex items-center justify-between text-xs">
                  <div>
                    <p className="font-semibold">{deal.client_name}</p>
                    <p className="text-slate-500 dark:text-slate-400">{deal.service_track}</p>
                  </div>
                  <span className="rounded-full bg-[#8ea9f8]/25 px-3 py-1 text-indigo-800 dark:text-indigo-200 font-semibold">
                    {deal.milestone}
                  </span>
                </div>
              ))
            )}
          </div>

          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-sm">20% Commission Ledger</h2>
            <table className="w-full text-xs text-left">
              <thead className="text-slate-400 border-b border-slate-200/70 dark:border-slate-800">
                <tr>
                  <th className="py-2">Invoice Type</th>
                  <th>Invoice Amt</th>
                  <th>20% Share</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {(data?.commissions ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={4} className="py-4 text-slate-500 dark:text-slate-400">
                      No commission invoices recorded yet.
                    </td>
                  </tr>
                ) : (
                  data?.commissions.map((c) => (
                    <tr key={c.id} className="border-b border-slate-200/40 dark:border-slate-800/40">
                      <td className="py-2.5 font-medium">{c.invoice_type}</td>
                      <td>${c.invoice_amount.toFixed(2)}</td>
                      <td className="font-semibold text-indigo-700 dark:text-indigo-300">${c.commission_amount.toFixed(2)}</td>
                      <td>{c.status}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
