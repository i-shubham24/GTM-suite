"use client";

import { useState } from "react";
import { CheckCircle2, KeyRound, RefreshCw, ShieldAlert, Wrench } from "lucide-react";
import type { ConnectionItem, ConnectionsBanner } from "@/lib/types";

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
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});

  return (
    <div className="space-y-5">
      <div className="glass-shell rounded-[26px] p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-base text-slate-900 dark:text-slate-100">
            Service Connections (Real / Practice per Service)
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Add an API key to switch any single service to Real with zero code changes. Practice services use recorded sample fixtures.
          </p>
        </div>
        {banner && (
          <span
            className={`px-3 py-1 rounded-full text-xs font-semibold ${
              banner.in_practice
                ? "bg-amber-500/20 text-amber-800 dark:text-amber-200"
                : "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
            }`}
          >
            {banner.real_services.length} real · {banner.practice_services.length} practice
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {items.map((item) => {
          const isReal = item.mode === "real";
          const isHealthy = item.health_status === "healthy";
          const missingKey = item.health_status === "missing_key";

          return (
            <div key={item.service} className="glass-shell rounded-[22px] p-4 space-y-3 flex flex-col justify-between">
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-sm text-slate-900 dark:text-slate-100">{item.display_name}</h3>
                    <p className="text-[11px] uppercase tracking-wider text-slate-400">{item.category}</p>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                      isHealthy
                        ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                        : missingKey
                          ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                          : "bg-amber-500/15 text-amber-800 dark:text-amber-200"
                    }`}
                  >
                    {isHealthy ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" /> Real
                      </>
                    ) : missingKey ? (
                      <>
                        <ShieldAlert className="h-3 w-3" /> Missing key
                      </>
                    ) : (
                      <>
                        <Wrench className="h-3 w-3" /> Practice
                      </>
                    )}
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-300">{item.health_detail || item.notes}</p>
              </div>

              <div className="space-y-2.5 pt-2 border-t border-slate-200/60 dark:border-white/10">
                {item.requires_env_vars.length > 0 && (
                  <div className="flex items-center gap-1.5">
                    <KeyRound className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                    <input
                      type="password"
                      value={keyDrafts[item.service] ?? ""}
                      onChange={(e) => setKeyDrafts({ ...keyDrafts, [item.service]: e.target.value })}
                      placeholder={
                        item.has_saved_key
                          ? "Key saved (enter new to replace)"
                          : `Paste ${item.requires_env_vars[0]}`
                      }
                      className="flex-1 h-8 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-2.5 text-xs"
                    />
                  </div>
                )}

                <div className="flex items-center justify-between gap-2">
                  <div className="inline-flex rounded-full p-0.5 glass-card">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onToggle(item.service, "practice")}
                      className={`h-7 px-3 rounded-full text-[11px] font-semibold ${
                        !isReal
                          ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                          : "text-slate-600 dark:text-slate-300"
                      }`}
                    >
                      Practice
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onToggle(item.service, "real", keyDrafts[item.service])}
                      className={`h-7 px-3 rounded-full text-[11px] font-semibold ${
                        isReal
                          ? "bg-emerald-600 text-white"
                          : "text-slate-600 dark:text-slate-300"
                      }`}
                    >
                      Real
                    </button>
                  </div>

                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onCheckHealth(item.service)}
                    className="h-7 px-3 rounded-full icon-orb text-[11px] font-semibold inline-flex items-center gap-1"
                  >
                    <RefreshCw className="h-3 w-3" /> Check
                  </button>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
