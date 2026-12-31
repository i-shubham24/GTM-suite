"use client";

import { useState } from "react";
import Link from "next/link";
import { ClipboardCopy, QrCode, Store } from "lucide-react";
import type { EntityProfile, PartnerSummary } from "@/lib/types";
import {
  Avatar,
  Button,
  FIELD_SURFACE,
  FOCUS_RING,
  MOTION,
  OBSIDIAN_FILL,
  Panel,
  StatusPill,
  cx,
} from "@/components/ui";

const INPUT = cx(FIELD_SURFACE, "h-11 rounded-full px-4 text-sm", MOTION, FOCUS_RING);
const LINK_PILL = "inline-flex h-11 items-center justify-center gap-2 whitespace-nowrap rounded-full px-5 text-sm font-semibold";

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

    const fields: Array<{ label: string; value: number; set: (n: number) => void }> = [
      { label: "One-time builds a month", value: oneTimeClientsPerMo, set: setOneTimeClientsPerMo },
      { label: "Average build price ($)", value: avgOneTimeUsd, set: setAvgOneTimeUsd },
      { label: "Monthly retainer clients", value: amcRetainerClients, set: setAmcRetainerClients },
      { label: "Average monthly retainer ($)", value: avgMrrUsd, set: setAvgMrrUsd },
    ];

    return (
      <div className="space-y-6">
        <Panel
          title="Cash flow planner"
          subtitle="Compare one-time projects with monthly retainers (AMC, SEO, social media) for Humble Solutions."
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {fields.map((f) => (
              <label key={f.label} className="space-y-1.5">
                <span className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">{f.label}</span>
                <input
                  type="number"
                  min={0}
                  value={f.value}
                  onChange={(e) => f.set(Number(e.target.value) || 0)}
                  className={INPUT}
                />
              </label>
            ))}
          </div>
          <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
            {[
              { label: "Project income a month", value: `$${monthlyOneTime.toLocaleString()}` },
              { label: "Monthly retainers", value: `$${monthlyRecurring.toLocaleString()}/mo` },
              { label: "Expected cash in a year", value: `$${annualRunRate.toLocaleString()}` },
            ].map((k) => (
              <div key={k.label} className="glass-card rounded-[22px] px-4 py-3">
                <p className="text-xs font-medium text-[var(--gtm-muted)]">{k.label}</p>
                <p className="mt-0.5 text-2xl font-bold tabular-nums text-[var(--gtm-ink)]">{k.value}</p>
              </div>
            ))}
          </div>
        </Panel>

        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          {entities.map((ent) => (
            <Panel key={ent.id} title={`${ent.name} services`} subtitle={ent.tagline}>
              <ul className="space-y-2.5">
                {ent.service_lines.map((svc) => (
                  <li key={svc.id} className="glass-card flex items-start gap-3 rounded-[22px] p-3.5">
                    <Avatar name={svc.name} size="md" decorative />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-[var(--gtm-ink)]">{svc.name}</span>
                        <StatusPill tone="neutral" size="sm">
                          {svc.billing_model}
                        </StatusPill>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs text-[var(--gtm-muted)]">{svc.description}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>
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
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Panel
          className="lg:col-span-6"
          title="Visiting card QR codes"
          subtitle="Track visiting cards and walk-in referrals into bookings and deals."
          actions={
            <span className="icon-orb inline-flex h-11 w-11 items-center justify-center rounded-full text-[var(--gtm-ink)]">
              <QrCode aria-hidden="true" className="h-[18px] w-[18px]" />
            </span>
          }
        >
          <div className="space-y-4">
            <input
              value={qrBatchLabel}
              onChange={(e) => setQrBatchLabel(e.target.value)}
              placeholder="Campaign batch label"
              aria-label="Campaign batch label"
              className={INPUT}
            />
            <code className="glass-card block break-all rounded-[22px] p-3.5 text-xs text-[var(--gtm-ink)]">{qrTargetUrl}</code>
            <div className="flex flex-wrap items-center gap-4">
              <div className="inline-block rounded-[22px] border border-[var(--gtm-hairline)] bg-white p-2.5 shadow-xs">
                <img
                  src={`/api/tools/qr?url=${encodeURIComponent(qrTargetUrl)}`}
                  alt={`QR code for ${qrBatchLabel}`}
                  width={132}
                  height={132}
                  className="block rounded-lg"
                />
              </div>
              <div className="flex flex-col gap-2">
                <Button
                  icon={ClipboardCopy}
                  onClick={() => {
                    navigator.clipboard?.writeText(qrTargetUrl).catch(() => undefined);
                    onNotify("ok", "Copied offline QR attribution link.");
                  }}
                >
                  Copy QR link
                </Button>
                <a
                  href={`/api/tools/qr?url=${encodeURIComponent(qrTargetUrl)}`}
                  download={`${qrBatchLabel || "visiting_card"}_qr.svg`}
                  className={cx(
                    LINK_PILL,
                    "border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)]",
                    MOTION,
                    FOCUS_RING,
                  )}
                >
                  <QrCode aria-hidden="true" className="h-4 w-4" /> Download QR (SVG)
                </a>
              </div>
            </div>
          </div>
        </Panel>

        <Panel
          className="lg:col-span-6"
          title="Local shop pitch"
          subtitle="A ready one-page pitch for grocery stores, clinics and neighbourhood shops."
          actions={
            <span className="icon-orb inline-flex h-11 w-11 items-center justify-center rounded-full text-[var(--gtm-ink)]">
              <Store aria-hidden="true" className="h-[18px] w-[18px]" />
            </span>
          }
        >
          <div className="space-y-4">
            <input
              value={storeOfferCity}
              onChange={(e) => setStoreOfferCity(e.target.value)}
              placeholder="Target area or store type"
              aria-label="Target area or store type"
              className={INPUT}
            />
            <div className="glass-card space-y-2.5 rounded-[22px] p-4 text-sm">
              <p className="font-semibold text-[var(--gtm-ink)]">
                {storeOfferCity} Digital Footfall Bundle (Website + Google Maps + WhatsApp Order Link)
              </p>
              <p className="text-xs leading-relaxed text-[var(--gtm-muted)]">
                Hi! We set up mobile ordering catalogs, Google Business Profile SEO, and local Meta ads for neighborhood stores so walk-in &amp; home-delivery orders double within 30 days. Want a quick 5-minute demo on WhatsApp?
              </p>
              <Button
                variant="secondary"
                size="sm"
                icon={ClipboardCopy}
                onClick={() => {
                  navigator.clipboard
                    ?.writeText(
                      `${storeOfferCity} Digital Footfall Bundle: mobile catalog + Google Maps SEO + WhatsApp ordering link.`
                    )
                    .catch(() => undefined);
                  onNotify("ok", "Copied local store pitch script.");
                }}
              >
                Copy shop pitch
              </Button>
            </div>
          </div>
        </Panel>
      </div>
    );
  }

  // mode === "agencies"
  const agencyPitch =
    "Hey! We run Humble Solutions as an overflow white-label engineering & Tech AMC pod for marketing agencies across UK/US/AU/CA. Whenever your clients need Next.js/Shopify builds or ongoing maintenance retainers, we deliver under your brand and pay a flat 20% recurring revenue share.";

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
      <Panel
        className="lg:col-span-5"
        title="Agency partner kit (20% share)"
        subtitle="Turn SEO, ads and branding agencies into steady tech partners."
      >
        <div className="space-y-4">
          <div className="glass-card space-y-2.5 rounded-[22px] p-4 text-sm">
            <p className="font-semibold text-[var(--gtm-ink)]">Message for agency founders</p>
            <p className="text-xs leading-relaxed text-[var(--gtm-muted)]">{agencyPitch}</p>
            <Button
              variant="secondary"
              size="sm"
              icon={ClipboardCopy}
              onClick={() => {
                navigator.clipboard?.writeText(agencyPitch).catch(() => undefined);
                onNotify("ok", "Copied agency 20% partner script.");
              }}
            >
              Copy partner message
            </Button>
          </div>
          <Link href="/partner" className={cx(LINK_PILL, OBSIDIAN_FILL, "shadow-md hover:opacity-90", MOTION, FOCUS_RING)}>
            Open partner portal
          </Link>
        </div>
      </Panel>

      <Panel className="lg:col-span-7" title="Agency partners" subtitle={`${partners.length} active`}>
        {partners.length === 0 ? (
          <p className="text-sm text-[var(--gtm-muted)]">No partners yet.</p>
        ) : (
          <ul className="space-y-2.5">
            {partners.map((p) => (
              <li key={p.id} className="glass-card flex items-center gap-3 rounded-[22px] p-3.5">
                <Avatar name={p.agency_name} size="md" decorative />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">
                    {p.agency_name} ({p.partner_code})
                  </p>
                  <p className="truncate text-xs text-[var(--gtm-muted)]">{p.tracking_link}</p>
                </div>
                <div className="shrink-0 text-right">
                  <StatusPill tone="done" size="sm">
                    ${p.total_commission_usd.toFixed(2)}
                  </StatusPill>
                  <p className="mt-1 text-[11px] text-[var(--gtm-muted)]">20% share earned</p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
