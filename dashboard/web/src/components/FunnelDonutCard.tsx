"use client";

import { Plus } from "lucide-react";
import { HalfDonutGauge, IconCircleButton, Panel } from "@/components/ui";

interface FunnelDonutCardProps {
  executedCount: number;
  activeCount: number;
  geminiCalls: number;
  claudeCalls: number;
  totalUsd: number;
  onGenerateDigest: () => void;
}

export default function FunnelDonutCard({
  executedCount,
  activeCount,
  geminiCalls,
  claudeCalls,
  totalUsd,
  onGenerateDigest,
}: FunnelDonutCardProps) {
  const total = executedCount + activeCount;

  return (
    <Panel
      title="Sent and waiting"
      as="h3"
      subtitle={`Gemini ${geminiCalls} calls, Claude ${claudeCalls} calls, $${totalUsd.toFixed(4)} spent`}
      actions={<IconCircleButton icon={Plus} label="Compile the weekly Substack digest" onClick={onGenerateDigest} />}
    >
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
        <HalfDonutGauge
          value={executedCount}
          max={total || undefined}
          label="Sent or ready to post"
          tone="periwinkle"
          caption="Copy ready or posted"
        />
        <HalfDonutGauge
          value={activeCount}
          max={total || undefined}
          label="Waiting for review"
          tone="coral"
          caption="Pending review"
        />
      </div>

      <div className="mt-5 flex flex-wrap items-center justify-center gap-6 text-sm font-medium text-[var(--gtm-ink)]">
        <span className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-[var(--gtm-periwinkle)]" />
          Copy ready or posted ({executedCount})
        </span>
        <span className="inline-flex items-center gap-2">
          <span aria-hidden="true" className="h-2.5 w-2.5 rounded-full bg-[var(--gtm-coral)]" />
          Pending review ({activeCount})
        </span>
      </div>
    </Panel>
  );
}
