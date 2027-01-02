"use client";

import { CheckCircle2, KeyRound, RefreshCw, ShieldAlert, Wrench } from "lucide-react";
import type { ConnectionItem, ConnectionsBanner } from "@/lib/types";
import { Avatar, Button, EmptyState, IconCircleButton, Panel, StatusPill } from "@/components/ui";

interface ConnectionsWorkbenchProps {
  items: ConnectionItem[];
  banner: ConnectionsBanner | null;
  busy: boolean;
  onToggle: (service: string, mode: "real" | "practice", apiKey?: string) => Promise<void>;
  onCheckHealth: (service: string) => Promise<void>;
}

export default function ConnectionsWorkbench({
  items,
  banner,
  busy,
  onToggle,
  onCheckHealth,
}: ConnectionsWorkbenchProps) {
  return (
    <div className="space-y-6">
      <Panel
        title="Service connections"
        subtitle="Server-managed keys (.env). Use the refresh icon to run a live check or switch Practice/Real."
        actions={
          banner ? (
            <StatusPill tone={banner.in_practice ? "waiting" : "done"}>
              {banner.real_services.length} real · {banner.practice_services.length} practice
            </StatusPill>
          ) : undefined
        }
      >
        {items.length === 0 ? (
          <EmptyState
            icon={KeyRound}
            title="No services found"
            description="Connection details will appear here when services are available."
          />
        ) : (
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
            {items.map((item) => {
              const isReal = item.mode === "real";
              const isHealthy = item.health_status === "healthy";
              const missingKey = item.health_status === "missing_key";
              const statusLabel = isHealthy ? "Real" : missingKey ? "Missing key" : "Practice";

              return (
                <Panel
                  key={item.service}
                  dense
                  as="h3"
                  title={
                    <span className="flex min-w-0 items-center gap-3">
                      <Avatar name={item.display_name} size="md" decorative />
                      <span className="min-w-0">
                        <span className="block truncate text-base font-semibold">{item.display_name}</span>
                        <span className="mt-0.5 block text-xs font-normal text-[var(--gtm-muted)]">
                          {item.category}
                        </span>
                      </span>
                    </span>
                  }
                  actions={
                    <div className="flex items-center gap-2">
                      <StatusPill tone={isHealthy ? "done" : "waiting"} size="sm">
                        {statusLabel}
                      </StatusPill>
                      <IconCircleButton
                        icon={RefreshCw}
                        label={`Check ${item.display_name} connection`}
                        disabled={busy}
                        onClick={() => void onCheckHealth(item.service)}
                      />
                    </div>
                  }
                >
                  <p className="text-sm text-[var(--gtm-muted)]">
                    {item.health_detail || item.notes}
                  </p>

                  {item.requires_env_vars.length > 0 && (
                    <p className="mt-3 text-xs font-mono text-[var(--gtm-muted)]">
                      Env: {item.requires_env_vars.join(", ")}
                    </p>
                  )}
                  {(item.optional_env_vars ?? []).length > 0 && (
                    <p className="mt-3 text-xs font-mono text-[var(--gtm-muted)]">
                      Optional: {(item.optional_env_vars ?? []).join(", ")}
                    </p>
                  )}

                  <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[var(--gtm-hairline)] pt-4">
                    <Button
                      size="sm"
                      variant={isReal ? "secondary" : "primary"}
                      icon={isReal ? Wrench : CheckCircle2}
                      disabled={busy}
                      onClick={() => void onToggle(item.service, "practice")}
                    >
                      Practice
                    </Button>
                    <Button
                      size="sm"
                      variant={isReal ? "primary" : "secondary"}
                      icon={missingKey ? ShieldAlert : CheckCircle2}
                      disabled={busy}
                      onClick={() => void onToggle(item.service, "real")}
                    >
                      Real
                    </Button>
                  </div>
                </Panel>
              );
            })}
          </div>
        )}
      </Panel>
    </div>
  );
}
