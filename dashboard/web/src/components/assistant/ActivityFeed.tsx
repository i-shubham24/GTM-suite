"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Avatar, EmptyState, IconCircleButton, Panel, StatusPill } from "@/components/ui";
import { agentApi, timeAgo, type ActivityEvent, type ActivityFeedResponse } from "./agentApi";

export interface ActivityFeedProps {
  clientId: string;
  limit?: number;
  /** Change this value to force a reload (for example after a workflow run). */
  refreshKey?: unknown;
  title?: string;
  className?: string;
}

const KIND_LABEL: Record<ActivityEvent["kind"], string> = {
  run: "Run",
  ai_call: "AI",
  alert: "Alert",
  send: "Send",
};

/** Plain-language activity feed: helper avatar, one line, time and truth chips. Phone friendly. */
export default function ActivityFeed({ clientId, limit = 40, refreshKey, title = "Activity", className }: ActivityFeedProps) {
  const [data, setData] = useState<ActivityFeedResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!clientId) return;
    setLoading(true);
    setError("");
    try {
      setData(await agentApi.activity(clientId, limit));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load activity");
    } finally {
      setLoading(false);
    }
  }, [clientId, limit]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const totals = data?.totals;
  const subtitle = totals
    ? `${totals.runs} runs, ${totals.ai_calls} AI calls, ${totals.alerts} alerts, ${totals.sends} sends in this view`
    : "What the helpers did, newest first";

  return (
    <Panel
      title={title}
      subtitle={subtitle}
      as="h3"
      dense
      className={className}
      actions={
        <IconCircleButton icon={RefreshCw} label="Reload activity" size="sm" onClick={() => void load()} disabled={loading} />
      }
    >
      {error && <p className="mb-3 text-xs text-[var(--gtm-coral)]">{error}</p>}
      {data && data.events.length === 0 ? (
        <EmptyState
          title="Nothing yet"
          description="No runs, AI calls, alerts or sends for this client yet. Run a workflow to see activity here."
        />
      ) : (
        <ul className="space-y-2" aria-busy={loading}>
          {(data?.events ?? []).map((ev) => (
            <li key={ev.id} className="glass-card flex items-start gap-3 rounded-[22px] px-3 py-2.5">
              <Avatar name={ev.helper} size="sm" decorative />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                  <span className="text-xs font-semibold text-[var(--gtm-ink)]">{ev.helper}</span>
                  <span className="text-[11px] text-[var(--gtm-muted)]">{timeAgo(ev.at)}</span>
                </div>
                <p className="mt-0.5 text-[13px] leading-snug text-[var(--gtm-ink)] break-words">{ev.text}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  <StatusPill tone={ev.tone} size="sm">
                    {KIND_LABEL[ev.kind]}
                  </StatusPill>
                  {ev.chips.map((chip) => (
                    <StatusPill key={`${ev.id}-${chip}`} tone="neutral" size="sm">
                      {chip}
                    </StatusPill>
                  ))}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
