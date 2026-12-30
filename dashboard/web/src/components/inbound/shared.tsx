"use client";

import type { ReactNode } from "react";
import { StatusPill, cx, type AvatarData, type StatusTone } from "@/components/ui";
import type { InboundLeadItem } from "./inboundApi";

export type PushToast = (t: { title: string; message?: string; tone?: "done" | "waiting" | "info" }) => void;

export const SELECT_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)]";

export const SOURCE_LABELS: Record<string, string> = {
  form: "Website form",
  gmail: "Gmail",
  calcom: "Cal.com",
  whatsapp: "WhatsApp",
  manual: "Manual",
};

export const INQUIRY_LABELS: Record<string, string> = {
  pricing: "Pricing",
  book_a_call: "Book a call",
  partnership: "Partnership",
  support: "Support",
  other: "Other",
};

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

export function leadAvatar(lead: Pick<InboundLeadItem, "contact_name" | "contact_email" | "company" | "phone">): AvatarData {
  const name = lead.contact_name || lead.company || lead.contact_email || lead.phone || "Lead";
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const initials = parts.length >= 2 ? `${parts[0][0]}${parts[1][0]}`.toUpperCase() : name.slice(0, 2).toUpperCase();
  return { name, initials };
}

export function waLinkUrl(phone: string, text = ""): string {
  const digits = (phone || "").replace(/\D/g, "");
  if (digits.length < 8) return "";
  const cleanText = text.slice(0, 200).trim();
  return `https://wa.me/${digits}${cleanText ? `?text=${encodeURIComponent(cleanText)}` : ""}`;
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const mins = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

export function formatReplySpeed(minutes: number | null | undefined): string {
  if (minutes == null) return "No reply yet";
  const secs = Math.round(minutes * 60);
  if (secs < 60) return `${Math.max(1, secs)} s`;
  if (minutes < 60) return `${minutes.toFixed(1)} min`;
  return `${(minutes / 60).toFixed(1)} h`;
}

export function SlaBadge({ lead }: { lead: InboundLeadItem }) {
  if (lead.status === "booked") {
    return <StatusPill tone="done" size="sm">Call booked</StatusPill>;
  }
  if (lead.human_reply_at) {
    return <StatusPill tone="done" size="sm">Person replied ({formatReplySpeed(lead.human_reply_minutes)})</StatusPill>;
  }
  if (lead.escalation_stage === "backup_escalated") {
    return <StatusPill tone="danger" size="sm">Escalated to backup</StatusPill>;
  }
  if (lead.escalation_stage === "owner_alerted" || lead.breached) {
    return <StatusPill tone="danger" size="sm">SLA missed ({lead.waiting_minutes ?? 0} min)</StatusPill>;
  }
  if (lead.sla_remaining_minutes != null && lead.sla_remaining_minutes <= 10) {
    return <StatusPill tone="waiting" size="sm">{Math.max(0, lead.sla_remaining_minutes)} min left</StatusPill>;
  }
  const rem = lead.sla_remaining_minutes ?? lead.reply_window_minutes;
  return <StatusPill tone="neutral" size="sm">Window: {rem} min left</StatusPill>;
}

export function TierBadge({ tier, mayAiSpeak }: { tier: number; mayAiSpeak: boolean }) {
  if (tier === 1) {
    return <StatusPill tone="danger" size="sm">Tier 1: Human only</StatusPill>;
  }
  const tone: StatusTone = mayAiSpeak ? "done" : "waiting";
  return (
    <StatusPill tone={tone} size="sm">
      Tier {tier}: {mayAiSpeak ? "Fast reply ready" : "Person required"}
    </StatusPill>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warning"; children: ReactNode }) {
  return (
    <div
      role={tone === "warning" ? "alert" : "status"}
      className={cx(
        "rounded-2xl border px-4 py-3 text-sm text-[var(--gtm-ink)]",
        tone === "warning" ? "border-[var(--gtm-coral)] bg-[var(--gtm-coral)]/10" : "border-[var(--gtm-hairline)] bg-[var(--gtm-glass)]",
      )}
    >
      {children}
    </div>
  );
}

export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}
