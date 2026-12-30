"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, Clock3 } from "lucide-react";
import { Button, HalfDonutGauge, Panel, StatusPill } from "@/components/ui";
import inboundApi, { type InboundMetrics } from "./inboundApi";
import { formatReplySpeed } from "./shared";

export interface InboundMetricsBadgeProps {
  clientId: string;
  days?: number;
  refreshKey?: number;
  /** Compact inline strip for Today view, or full card with half-donut gauges. */
  compact?: boolean;
  onOpenInbound?: () => void;
}

/**
 * Compact Inbound SLA and first-reply metrics summary usable from Today,
 * Settings, or the Inbound Workspace header.
 */
export function InboundMetricsBadge({
  clientId,
  days = 30,
  refreshKey = 0,
  compact = false,
  onOpenInbound,
}: InboundMetricsBadgeProps) {
  const [metrics, setMetrics] = useState<InboundMetrics | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setMetrics(await inboundApi.metrics(clientId, days));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load inbound metrics.");
    }
  }, [clientId, days]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  if (error) {
    return (
      <div className="rounded-2xl border border-[var(--gtm-coral)] bg-[var(--gtm-coral)]/10 px-3.5 py-2 text-xs text-[var(--gtm-ink)]">
        Inbound metrics unavailable: {error}
      </div>
    );
  }

  const breaches = metrics?.sla_breaches ?? metrics?.breaches ?? 0;
  const escalations = metrics?.escalation_count ?? metrics?.escalations ?? 0;
  const medianReply = formatReplySpeed(metrics?.median_first_reply_minutes);
  const waiting = metrics?.waiting_now ?? 0;
  const leads = metrics?.leads ?? 0;

  if (compact) {
    return (
      <div className="glass-card flex flex-wrap items-center justify-between gap-3 rounded-[24px] px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--gtm-ink)]">
            <Clock3 className="h-3.5 w-3.5" aria-hidden="true" />
            Inbound Desk ({days}d)
          </span>
          <StatusPill tone="neutral" size="sm">
            Median first reply: {medianReply}
          </StatusPill>
          <StatusPill tone={breaches > 0 ? "danger" : "done"} size="sm">
            SLA breaches: {breaches}
          </StatusPill>
          <StatusPill tone={escalations > 0 ? "waiting" : "neutral"} size="sm">
            Escalations: {escalations}
          </StatusPill>
          <StatusPill tone={waiting > 0 ? "waiting" : "neutral"} size="sm">
            Waiting: {waiting}
          </StatusPill>
        </div>
        {onOpenInbound && (
          <Button size="sm" variant="ghost" icon={ArrowUpRight} onClick={onOpenInbound}>
            Open Inbound Desk
          </Button>
        )}
      </div>
    );
  }

  return (
    <Panel
      dense
      title="Inbound response health"
      subtitle={`Last ${days} days across website form, Gmail, Cal.com, and WhatsApp.`}
      actions={
        onOpenInbound ? (
          <Button size="sm" variant="secondary" icon={ArrowUpRight} onClick={onOpenInbound}>
            Open Inbound Desk
          </Button>
        ) : undefined
      }
    >
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="glass-card rounded-[24px] p-4">
          <HalfDonutGauge
            value={metrics?.under_60s_count ?? 0}
            max={Math.max(1, leads)}
            tone="periwinkle"
            label="Replies under 60 s"
            caption={`Median first reply: ${medianReply}`}
          />
        </div>
        <div className="glass-card rounded-[24px] p-4">
          <HalfDonutGauge
            value={breaches}
            max={Math.max(1, leads)}
            tone={breaches > 0 ? "coral" : "periwinkle"}
            label="SLA breaches"
            caption={`${waiting} waiting on a person right now`}
          />
        </div>
        <div className="glass-card rounded-[24px] p-4">
          <HalfDonutGauge
            value={escalations}
            max={Math.max(1, leads)}
            tone={escalations > 0 ? "coral" : "periwinkle"}
            label="Backup escalations"
            caption={`${metrics?.tier1_leads ?? 0} Tier 1 strategic leads`}
          />
        </div>
      </div>
    </Panel>
  );
}

export default InboundMetricsBadge;
