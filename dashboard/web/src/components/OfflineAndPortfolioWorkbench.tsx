"use client";

import { useState } from "react";
import Link from "next/link";
import { ClipboardCopy, QrCode, Store } from "lucide-react";
import type { EntityProfile, PartnerSummary } from "@/lib/types";

interface OfflineAndPortfolioWorkbenchProps {
  mode: "agencies" | "local" | "services";
  partners: PartnerSummary[];
  entities: EntityProfile[];
  onNotify: (kind: "ok" | "err", text: string) => void;
}

export default function OfflineAndPortfolioWorkbench({
  mode,
  partners,
  entities,
  onNotify,
}: OfflineAndPortfolioWorkbenchProps) {
  const [qrBatchLabel, setQrBatchLabel] = useState("chandigarh_retail_cards");
  const [storeOfferCity, setStoreOfferCity] = useState("Local Stores");

  // Services & Cash Flow 12-month simulator
  const [oneTimeClientsPerMo, setOneTimeClientsPerMo] = useState(3);
  const [avgOneTimeUsd, setAvgOneTimeUsd] = useState(2500);
  const [amcRetainerClients, setAmcRetainerClients] = useState(8);
  const [avgMrrUsd, setAvgMrrUsd] = useState(750);

  if (mode === "services") {
    const monthlyOneTime = oneTimeClientsPerMo * avgOneTimeUsd;
    const monthlyRecurring = amcRetainerClients * avgMrrUsd;
    const annualRunRate = (monthlyOneTime + monthlyRecurring) * 12;

    return (
      <div className="space-y-5">
        <div className="glass-shell rounded-[26px] p-5 space-y-4">
          <div>
            <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
              Cash Flow Modeler: One-Time Projects vs Monthly Recurring Revenue (AMC / SEO / SMM)
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Business is nothing without Cash Flow: model Humble Solutions Tech AMC + Outsourcing Partner + Marketing retainers
            </p>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <label className="space-y-1">
              <span className="font-semibold text-slate-600 dark:text-slate-300">One-Time Builds / mo</span>
              <input
                type="number"
                min={0}
                value={oneTimeClientsPerMo}
                onChange={(e) => setOneTimeClientsPerMo(Number(e.target.value) || 0)}
                className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
            <label className="space-y-1">
              <span className="font-semibold text-slate-600 dark:text-slate-300">Avg Build Ticket ($)</span>
              <input
                type="number"
                min={0}
                value={avgOneTimeUsd}
                onChange={(e) => setAvgOneTimeUsd(Number(e.target.value) || 0)}
                className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
            <label className="space-y-1">
              <span className="font-semibold text-slate-600 dark:text-slate-300">Active MRR / AMC Clients</span>
              <input
                type="number"
                min={0}
                value={amcRetainerClients}
                onChange={(e) => setAmcRetainerClients(Number(e.target.value) || 0)}
                className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
            <label className="space-y-1">
              <span className="font-semibold text-slate-600 dark:text-slate-300">Avg Monthly Retainer ($)</span>
              <input
                type="number"
                min={0}
                value={avgMrrUsd}
                onChange={(e) => setAvgMrrUsd(Number(e.target.value) || 0)}
                className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="glass-card rounded-2xl p-3.5">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Monthly Project Revenue</p>
              <p className="text-xl font-bold text-slate-900 dark:text-slate-100">${monthlyOneTime.toLocaleString()}</p>
            </div>
            <div className="glass-card rounded-2xl p-3.5">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Compounding MRR / AMC</p>
              <p className="text-xl font-bold text-indigo-600 dark:text-indigo-400">${monthlyRecurring.toLocaleString()}/mo</p>
            </div>
            <div className="glass-card rounded-2xl p-3.5">
              <p className="text-[11px] text-slate-500 dark:text-slate-400">Projected Annual Cash Flow</p>
              <p className="text-xl font-bold text-emerald-600 dark:text-emerald-400">${annualRunRate.toLocaleString()}</p>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {entities.map((ent) => (
            <div key={ent.id} className="glass-shell rounded-[26px] p-5 space-y-3">
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                {ent.name} · Service Catalog &amp; Delivery
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">{ent.tagline}</p>
              <div className="space-y-2">
                {ent.service_lines.map((svc) => (
                  <div key={svc.id} className="glass-card rounded-2xl p-3 text-xs space-y-1">
                    <div className="flex justify-between font-semibold">
                      <span>{svc.name}</span>
                      <span className="text-indigo-600 dark:text-indigo-300">{svc.billing_model}</span>
                    </div>
                    <p className="text-slate-600 dark:text-slate-300">{svc.description}</p>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  const qrTargetUrl = `https://humblesolutions.example.com/?utm_source=visiting_card&utm_medium=offline&utm_campaign=${encodeURIComponent(
    qrBatchLabel || "local_batch"
  )}`;

  if (mode === "local") {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Visiting Cards &amp; QR Attribution Generator
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Track physical visiting cards &amp; walk-in store referrals straight into Cal.com + Central CRM
              </p>
            </div>
            <QrCode className="h-5 w-5 text-indigo-600 dark:text-indigo-300" />
          </div>
          <input
            value={qrBatchLabel}
            onChange={(e) => setQrBatchLabel(e.target.value)}
            placeholder="Campaign batch label"
            className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs"
          />
          <code className="block glass-card rounded-xl p-3 text-xs text-indigo-700 dark:text-indigo-300 break-all">
            {qrTargetUrl}
          </code>
          <div className="flex flex-wrap items-center gap-4">
            <div className="rounded-2xl bg-white p-2.5 border border-slate-200 shadow-xs inline-block">
              <img
                src={`/api/tools/qr?url=${encodeURIComponent(qrTargetUrl)}`}
                alt={`QR code for ${qrBatchLabel}`}
                width={132}
                height={132}
                className="block rounded-lg"
              />
            </div>
            <div className="flex flex-col gap-2">
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(qrTargetUrl).catch(() => undefined);
                  onNotify("ok", "Copied offline QR attribution link.");
                }}
                className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <ClipboardCopy className="h-3.5 w-3.5" /> Copy QR Attribution URL
              </button>
              <a
                href={`/api/tools/qr?url=${encodeURIComponent(qrTargetUrl)}`}
                download={`${qrBatchLabel || "visiting_card"}_qr.svg`}
                className="h-9 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center justify-center gap-1.5"
              >
                <QrCode className="h-3.5 w-3.5" /> Download SVG QR
              </a>
            </div>
          </div>
        </div>

        <div className="lg:col-span-6 glass-shell rounded-[26px] p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
                Grocery Stores &amp; Local Retail Pitch Pack
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Ready 1-page offline pitch for grocery stores, clinics, and neighborhood shops
              </p>
            </div>
            <Store className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
          </div>
          <input
            value={storeOfferCity}
            onChange={(e) => setStoreOfferCity(e.target.value)}
            placeholder="Target area or store type"
            className="w-full h-9 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3 text-xs"
          />
          <div className="glass-card rounded-2xl p-4 text-xs space-y-2">
            <p className="font-semibold text-slate-900 dark:text-slate-100">
              {storeOfferCity} Digital Footfall Bundle (Website + Google Maps + WhatsApp Order Link)
            </p>
            <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
              Hi! We set up mobile ordering catalogs, Google Business Profile SEO, and local Meta ads for neighborhood stores so walk-in &amp; home-delivery orders double within 30 days. Want a quick 5-minute demo on WhatsApp?
            </p>
            <button
              type="button"
              onClick={() => {
                navigator.clipboard
                  ?.writeText(
                    `${storeOfferCity} Digital Footfall Bundle: mobile catalog + Google Maps SEO + WhatsApp ordering link.`
                  )
                  .catch(() => undefined);
                onNotify("ok", "Copied local store pitch script.");
              }}
              className="h-8 rounded-full glass-card px-3.5 text-[11px] font-semibold inline-flex items-center gap-1"
            >
              <ClipboardCopy className="h-3 w-3" /> Copy Store Pitch
            </button>
          </div>
        </div>
      </div>
    );
  }

  // mode === "agencies"
  const agencyPitch =
    "Hey! We run Humble Solutions as an overflow white-label engineering & Tech AMC pod for marketing agencies across UK/US/AU/CA. Whenever your clients need Next.js/Shopify builds or ongoing maintenance retainers, we deliver under your brand and pay a flat 20% recurring revenue share.";

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      <div className="lg:col-span-5 glass-shell rounded-[26px] p-5 space-y-4">
        <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
          White-Label Marketing Agency Co-Sell Kit (20% Revenue)
        </h2>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Turn SEO, PPC, and branding agencies into recurring tech partner channels
        </p>
        <div className="glass-card rounded-2xl p-4 text-xs space-y-2.5">
          <p className="font-semibold text-indigo-700 dark:text-indigo-300">Agency Founder DM / Email Script</p>
          <p className="text-slate-700 dark:text-slate-200 leading-relaxed">{agencyPitch}</p>
          <button
            type="button"
            onClick={() => {
              navigator.clipboard?.writeText(agencyPitch).catch(() => undefined);
              onNotify("ok", "Copied agency 20% partner script.");
            }}
            className="h-9 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <ClipboardCopy className="h-3.5 w-3.5" /> Copy Partner Outreach Script
          </button>
        </div>
        <Link
          href="/partner"
          className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center"
        >
          Open Scoped /partner Portal
        </Link>
      </div>

      <div className="lg:col-span-7 glass-shell rounded-[26px] p-5 space-y-3">
        <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
          Active Marketing Agency Partners ({partners.length})
        </h2>
        <div className="space-y-2.5">
          {partners.map((p) => (
            <div key={p.id} className="glass-card rounded-2xl p-4 text-xs flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-1">
                <p className="font-semibold text-sm text-slate-900 dark:text-slate-100">
                  {p.agency_name} ({p.partner_code})
                </p>
                <p className="text-slate-500 dark:text-slate-400">{p.tracking_link}</p>
              </div>
              <div className="text-right">
                <span className="font-bold text-base text-emerald-600 dark:text-emerald-400">
                  ${p.total_commission_usd.toFixed(2)}
                </span>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">20% Partner Commission</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
