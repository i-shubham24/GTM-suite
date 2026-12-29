"use client";

import Link from "next/link";
import {
  Briefcase,
  ChevronRight,
  Globe,
  Handshake,
  Inbox,
  Landmark,
  Layers,
  LayoutDashboard,
  Megaphone,
  MessageSquareText,
  Moon,
  Send,
  Settings,
  Store,
  Sun,
  Wallet,
} from "lucide-react";
import { NAV_DOMAINS, type DomainId } from "@/lib/navigation";
import BrandLogo from "./BrandLogo";

export type NavTabId = DomainId;

interface LeftRailProps {
  activeDomain: DomainId;
  activeSubOption: string;
  onSelectDomain: (domain: DomainId, subOptionId?: string) => void;
  pendingCount: number;
  darkMode: boolean;
  onToggleTheme: () => void;
  expanded: boolean;
  onToggleExpanded: () => void;
  activeClientName?: string;
}

const DOMAIN_ICONS: Record<DomainId, typeof LayoutDashboard> = {
  command: LayoutDashboard,
  inbox: Inbox,
  platform_listing: Briefcase,
  content: Megaphone,
  qa_websites: MessageSquareText,
  outbound: Send,
  gem_portal: Landmark,
  offline: Store,
  deals: Wallet,
  foundation: Globe,
  clients: Settings,
};

export default function LeftRail({
  activeDomain,
  activeSubOption,
  onSelectDomain,
  pendingCount,
  darkMode,
  onToggleTheme,
  expanded,
  onToggleExpanded,
  activeClientName,
}: LeftRailProps) {
  const labelMotion = `whitespace-nowrap transition-[opacity,transform] duration-[320ms] ios-spring ${
    expanded ? "opacity-100 translate-x-0" : "opacity-0 -translate-x-2 pointer-events-none"
  }`;

  return (
    <>
      <div
        aria-hidden="true"
        onClick={() => expanded && onToggleExpanded()}
        className={`fixed inset-0 z-30 bg-slate-950/20 backdrop-blur-[2px] transition-opacity duration-[380ms] ios-spring ${
          expanded ? "opacity-100 pointer-events-auto" : "opacity-0 pointer-events-none"
        }`}
      />

      <aside
        aria-label="Workspace Side Controls"
        className={`fixed left-2 sm:left-3 top-2 sm:top-3 bottom-2 sm:bottom-3 z-40 overflow-hidden will-change-[width] transition-[width,box-shadow] duration-[420ms] ios-spring rounded-[24px] glass-shell ${
          expanded
            ? "w-64 shadow-2xl !bg-white/95 dark:!bg-[#141416]/96"
            : "w-14 shadow-lg"
        }`}
      >
        <div className="h-full w-full p-2 flex flex-col justify-between gap-2">
          {/* Fixed-anchor Top Brand & Rotating Chevron */}
          <div className="space-y-1.5 shrink-0">
            <div className="h-10 w-full flex items-center gap-2.5 px-0.5 overflow-hidden">
              <div className="w-9 h-9 shrink-0 flex items-center justify-center">
                <BrandLogo brand="gtm_suite" size={32} label="Humble Solutions & AssignXperts" />
              </div>
              <div className={`leading-tight min-w-0 ${labelMotion}`}>
                <span className="font-bold text-xs tracking-tight block">GTM: Go To Market</span>
                <span className="text-[10px] text-slate-500 dark:text-slate-400 block truncate">
                  {activeClientName || "Multi-Client Suite"}
                </span>
              </div>
            </div>

            <button
              type="button"
              onClick={onToggleExpanded}
              aria-expanded={expanded}
              title={expanded ? "Collapse Left Control Bar" : "Slide Open Left Control Bar"}
              className="h-10 w-full rounded-full icon-orb text-slate-700 dark:text-slate-200 flex items-center gap-2.5 px-0.5 overflow-hidden hover:brightness-105"
            >
              <span className="w-9 h-9 shrink-0 flex items-center justify-center">
                <ChevronRight
                  className={`h-4 w-4 transition-transform duration-[420ms] ios-spring ${
                    expanded ? "rotate-180" : "rotate-0"
                  }`}
                />
              </span>
              <span className={`text-xs font-semibold ${labelMotion}`}>Collapse Pillars</span>
            </button>
          </div>

          {/* Primary Domains + Nested Sub-Options when Expanded */}
          <nav className="flex-1 flex flex-col gap-1 overflow-y-auto overflow-x-hidden pt-1.5 pb-1 [&::-webkit-scrollbar]:hidden">
            {NAV_DOMAINS.map((domain) => {
              const Icon = DOMAIN_ICONS[domain.id] ?? Layers;
              const isActive = activeDomain === domain.id;
              const badge = domain.id === "inbox" ? pendingCount : 0;

              return (
                <div key={domain.id} className="relative space-y-1 shrink-0">
                  <button
                    type="button"
                    title={`${domain.label} (${domain.subtitle})`}
                    onClick={() => onSelectDomain(domain.id)}
                    className={`relative h-10 w-full rounded-full flex items-center gap-2.5 px-0.5 shrink-0 ${
                      isActive
                        ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shadow-md"
                        : "text-slate-700 dark:text-slate-200 hover:bg-white/80 hover:text-slate-950 dark:hover:bg-slate-800 dark:hover:text-white"
                    }`}
                  >
                    <span className="w-9 h-9 shrink-0 flex items-center justify-center">
                      <Icon className="h-4 w-4" />
                    </span>
                    <span className={`flex-1 flex items-center justify-between pr-3 text-xs font-semibold min-w-0 overflow-hidden ${labelMotion}`}>
                      <span className="truncate">{domain.label}</span>
                      {badge > 0 && domain.id === "inbox" && (
                        <span className="h-5 min-w-5 px-1.5 rounded-full bg-[#e17066] text-white text-[10px] font-bold flex items-center justify-center shrink-0">
                          {badge}
                        </span>
                      )}
                    </span>
                  </button>

                  {badge > 0 && domain.id === "inbox" && !expanded && (
                    <span
                      aria-label={`${badge} pending approvals`}
                      className="pointer-events-none absolute -top-1 -right-0.5 h-[18px] min-w-[18px] px-1 rounded-full bg-[#e17066] text-white text-[10px] leading-none font-bold flex items-center justify-center shadow-sm ring-2 ring-[#eef0fa] dark:ring-slate-950 z-10"
                    >
                      {badge}
                    </span>
                  )}

                  {/* Nested Sub-Options visible inside Expanded Sidebar when pillar has sub-pages */}
                  {expanded && isActive && domain.subOptions.length > 1 && (
                    <div className="pl-11 pr-1.5 pb-1 space-y-0.5 ios-panel-enter">
                      {domain.subOptions.map((sub) => {
                        const subActive = activeSubOption === sub.id;
                        return (
                          <button
                            key={sub.id}
                            type="button"
                            onClick={() => onSelectDomain(domain.id, sub.id)}
                            className={`w-full text-left rounded-xl px-2.5 py-1.5 text-[11px] transition flex items-center gap-2 ${
                              subActive
                                ? "bg-[#8ea9f8]/25 text-indigo-950 dark:bg-white/10 dark:text-white font-semibold"
                                : "text-slate-600 dark:text-slate-400 hover:text-slate-950 dark:hover:text-white hover:bg-white/60 dark:hover:bg-slate-800/60"
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                                subActive ? "bg-indigo-600 dark:bg-indigo-300" : "bg-slate-300 dark:bg-slate-700"
                              }`}
                            />
                            <span className="truncate">{sub.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}

            <Link
              href="/partner"
              title="Partner Portal (/partner)"
              className="h-10 w-full rounded-full flex items-center gap-2.5 px-0.5 overflow-hidden text-emerald-700 dark:text-emerald-300 hover:bg-white/80 dark:hover:bg-slate-800 shrink-0"
            >
              <span className="w-9 h-9 shrink-0 flex items-center justify-center">
                <Handshake className="h-4 w-4" />
              </span>
              <span className={`text-xs font-semibold pr-3 ${labelMotion}`}>20% Partner Portal</span>
            </Link>
          </nav>

          {/* Bottom Unified Theme Toggle */}
          <div className="shrink-0 pt-1 border-t border-slate-200/50 dark:border-slate-800/70">
            <button
              type="button"
              onClick={onToggleTheme}
              title={darkMode ? "Switch to Light Frosted Mode" : "Switch to Dark Mode"}
              className="h-10 w-full rounded-full icon-orb text-slate-700 dark:text-slate-200 flex items-center gap-2.5 px-0.5 overflow-hidden hover:brightness-105"
            >
              <span className="w-9 h-9 shrink-0 flex items-center justify-center">
                {darkMode ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-indigo-600" />}
              </span>
              <span className={`text-xs font-semibold pr-3 ${labelMotion}`}>
                {darkMode ? "Light Frosted" : "Dark Mode"}
              </span>
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
