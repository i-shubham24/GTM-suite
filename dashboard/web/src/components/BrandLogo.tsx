"use client";

import { useId } from "react";
import { Activity, Building2, Globe, Landmark, Layers, Mail } from "lucide-react";
import {
  siCaldotcom,
  siClaude,
  siCloudflare,
  siDiscord,
  siFacebook,
  siFiverr,
  siFreelancer,
  siGmail,
  siGooglegemini,
  siHubspot,
  siInstagram,
  siN8n,
  siQuora,
  siReddit,
  siSubstack,
  siTiktok,
  siToptal,
  siUpwork,
  siX,
  siYoutube,
  type SimpleIcon,
} from "simple-icons";

export interface BrandLogoProps {
  brand: string;
  size?: number;
  className?: string;
  bare?: boolean;
  label?: string;
}

function normalizeBrand(raw: string): string {
  const b = (raw || "").toLowerCase().trim();
  if (b.includes("instagram") || b === "ig") return "instagram";
  if (b.includes("reddit") || b === "rd") return "reddit";
  if (b.includes("youtube") || b === "yt") return "youtube";
  if (b.includes("tiktok") || b === "tt") return "tiktok";
  if (b.includes("linkedin") || b === "li") return "linkedin";
  if (b === "x" || b.includes("twitter")) return "x";
  if (b.includes("discord") || b === "dc") return "discord";
  if (b.includes("substack") || b === "ss") return "substack";
  if (b.includes("quora") || b === "qr") return "quora";
  if (b.includes("facebook") || b === "fb") return "facebook";
  if (b.includes("upwork") || b === "uw") return "upwork";
  if (b.includes("fiverr") || b === "fi") return "fiverr";
  if (b.includes("freelancer")) return "freelancer";
  if (b.includes("toptal")) return "toptal";
  if (b.includes("gemini")) return "gemini";
  if (b.includes("claude") || b.includes("anthropic")) return "claude";
  if (b.includes("cal")) return "calcom";
  if (b.includes("hubspot")) return "hubspot";
  if (b.includes("cloudflare")) return "cloudflare";
  if (b.includes("n8n")) return "n8n";
  if (b.includes("gem")) return "gem_portal";
  if (b.includes("hackernews") || b === "hn") return "hackernews";
  if (b.includes("stackexchange") || b.includes("stackoverflow")) return "stackexchange";
  if (b.includes("job_board") || b.includes("remotive")) return "job_board";
  if (b.includes("news")) return "news";
  if (b.includes("email") || b.includes("gmail") || b.includes("cold_email") || b === "assignx") return "email";
  if (b.includes("twenty")) return "twenty";
  if (b.includes("gtm") || b.includes("humble")) return "gtm_suite";
  return b || "web";
}

interface IconSpec {
  icon?: SimpleIcon;
  bgStyle?: React.CSSProperties;
  bgClass?: string;
  fg?: string;
  scale?: number;
}

const ICON_SPECS: Record<string, IconSpec> = {
  instagram: {
    icon: siInstagram,
    bgStyle: {
      background:
        "radial-gradient(circle at 30% 107%, #fdf497 0%, #fdf497 5%, #fd5949 45%, #d6249f 60%, #285AEB 90%)",
    },
    fg: "#ffffff",
    scale: 0.58,
  },
  reddit: {
    icon: siReddit,
    bgClass: "bg-white ring-1 ring-orange-200/80 dark:ring-slate-700",
    fg: "#FF4500",
    scale: 0.72,
  },
  youtube: {
    icon: siYoutube,
    bgClass: "bg-white ring-1 ring-red-200/80 dark:ring-slate-700",
    fg: "#FF0000",
    scale: 0.66,
  },
  tiktok: {
    icon: siTiktok,
    bgClass: "bg-[#010101] ring-1 ring-slate-700/60",
    fg: "#ffffff",
    scale: 0.56,
  },
  x: {
    icon: siX,
    bgClass: "bg-[#0f172a] ring-1 ring-slate-700/60",
    fg: "#ffffff",
    scale: 0.54,
  },
  discord: {
    icon: siDiscord,
    bgClass: "bg-[#5865F2]",
    fg: "#ffffff",
    scale: 0.6,
  },
  substack: {
    icon: siSubstack,
    bgClass: "bg-white ring-1 ring-orange-200/80 dark:ring-slate-700",
    fg: "#FF6719",
    scale: 0.54,
  },
  quora: {
    icon: siQuora,
    bgClass: "bg-white ring-1 ring-rose-200/80 dark:ring-slate-700",
    fg: "#B92B27",
    scale: 0.64,
  },
  facebook: {
    icon: siFacebook,
    bgClass: "bg-[#0866FF]",
    fg: "#ffffff",
    scale: 0.62,
  },
  upwork: {
    icon: siUpwork,
    bgClass: "bg-white ring-1 ring-emerald-200/80 dark:ring-slate-700",
    fg: "#14A800",
    scale: 0.68,
  },
  fiverr: {
    icon: siFiverr,
    bgClass: "bg-[#1DBF73]",
    fg: "#ffffff",
    scale: 0.7,
  },
  freelancer: {
    icon: siFreelancer,
    bgClass: "bg-white ring-1 ring-sky-200/80 dark:ring-slate-700",
    fg: "#29B2FE",
    scale: 0.64,
  },
  toptal: {
    icon: siToptal,
    bgClass: "bg-white ring-1 ring-blue-200/80 dark:ring-slate-700",
    fg: "#204ECF",
    scale: 0.6,
  },
  claude: {
    icon: siClaude,
    bgClass: "bg-[#FAF6F0] ring-1 ring-orange-200/80 dark:bg-slate-900 dark:ring-slate-700",
    fg: "#D97757",
    scale: 0.64,
  },
  calcom: {
    icon: siCaldotcom,
    bgClass: "bg-[#111827] ring-1 ring-slate-700/50",
    fg: "#ffffff",
    scale: 0.58,
  },
  hubspot: {
    icon: siHubspot,
    bgClass: "bg-white ring-1 ring-orange-200/80 dark:ring-slate-700",
    fg: "#FF7A59",
    scale: 0.62,
  },
  cloudflare: {
    icon: siCloudflare,
    bgClass: "bg-white ring-1 ring-amber-200/80 dark:ring-slate-700",
    fg: "#F38020",
    scale: 0.68,
  },
  n8n: {
    icon: siN8n,
    bgClass: "bg-white ring-1 ring-rose-200/80 dark:ring-slate-700",
    fg: "#EA4B71",
    scale: 0.64,
  },
  email: {
    icon: siGmail,
    bgClass: "bg-white ring-1 ring-red-200/80 dark:ring-slate-700",
    fg: "#EA4335",
    scale: 0.62,
  },
};

export default function BrandLogo({ brand, size = 32, className = "", bare = false, label }: BrandLogoProps) {
  const gradId = useId().replace(/:/g, "");
  const key = normalizeBrand(brand);
  const titleText = label || brand;
  const pxSize = `${size}px`;
  const innerPx = Math.max(10, Math.round(size * (ICON_SPECS[key]?.scale ?? 0.62)));

  // Official LinkedIn "in" emblem (clean geometric mark)
  if (key === "linkedin") {
    const svg = (
      <svg
        width={bare ? size : innerPx}
        height={bare ? size : innerPx}
        viewBox="0 0 24 24"
        fill={bare ? "#0A66C2" : "#ffffff"}
        aria-label={titleText}
      >
        <path d="M19 3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h14m-.5 15.5v-5.3a3.26 3.26 0 0 0-3.26-3.26c-.85 0-1.84.52-2.28 1.3v-1.11h-2.79v8.37h2.79v-4.93c0-.77.62-1.4 1.39-1.4a1.4 1.4 0 0 1 1.4 1.4v4.93h2.75M6.88 8.56a1.68 1.68 0 0 0 1.68-1.68c0-.93-.75-1.69-1.68-1.69a1.69 1.69 0 0 0-1.69 1.69c0 .93.76 1.68 1.69 1.68m1.39 9.94v-8.37H5.5v8.37h2.77z" />
      </svg>
    );
    if (bare) return <span className={`inline-flex items-center justify-center shrink-0 ${className}`}>{svg}</span>;
    return (
      <span
        title={titleText}
        style={{ width: pxSize, height: pxSize }}
        className={`inline-flex items-center justify-center rounded-xl bg-[#0A66C2] shrink-0 shadow-xs ${className}`}
      >
        {svg}
      </span>
    );
  }

  // Official Google Gemini 4-point star with gradient
  if (key === "gemini") {
    const gId = `gemini-grad-${gradId}`;
    const svg = (
      <svg
        width={bare ? size : Math.round(size * 0.64)}
        height={bare ? size : Math.round(size * 0.64)}
        viewBox="0 0 24 24"
        aria-label={titleText}
      >
        <defs>
          <linearGradient id={gId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#4285F4" />
            <stop offset="55%" stopColor="#9B72CB" />
            <stop offset="100%" stopColor="#D96570" />
          </linearGradient>
        </defs>
        <path d={siGooglegemini.path} fill={`url(#${gId})`} />
      </svg>
    );
    if (bare) return <span className={`inline-flex items-center justify-center shrink-0 ${className}`}>{svg}</span>;
    return (
      <span
        title={titleText}
        style={{ width: pxSize, height: pxSize }}
        className={`inline-flex items-center justify-center rounded-full bg-white ring-1 ring-indigo-200/80 dark:bg-slate-900 dark:ring-slate-700 shrink-0 shadow-xs ${className}`}
      >
        {svg}
      </span>
    );
  }

  const spec = ICON_SPECS[key];
  if (spec?.icon) {
    const iconSvg = (
      <svg
        width={bare ? size : innerPx}
        height={bare ? size : innerPx}
        viewBox="0 0 24 24"
        fill={bare ? `#${spec.icon.hex}` : spec.fg || "#ffffff"}
        aria-label={titleText}
      >
        <path d={spec.icon.path} />
      </svg>
    );
    if (bare) {
      return <span className={`inline-flex items-center justify-center shrink-0 ${className}`}>{iconSvg}</span>;
    }
    return (
      <span
        title={titleText}
        style={{ width: pxSize, height: pxSize, ...spec.bgStyle }}
        className={`inline-flex items-center justify-center rounded-full shrink-0 shadow-xs ${spec.bgClass ?? ""} ${className}`}
      >
        {iconSvg}
      </span>
    );
  }

  // Fallback real service glyphs (never Sparkles/Bot)
  const fallbackIconSize = Math.max(12, Math.round(size * 0.52));
  if (key === "gem_portal") {
    return (
      <span
        title={titleText}
        style={{ width: pxSize, height: pxSize }}
        className={`inline-flex items-center justify-center rounded-full bg-indigo-600 text-white shrink-0 shadow-xs ${className}`}
      >
        <Landmark style={{ width: fallbackIconSize, height: fallbackIconSize }} />
      </span>
    );
  }

  if (key === "worker") {
    return (
      <span
        title={titleText}
        style={{ width: pxSize, height: pxSize }}
        className={`inline-flex items-center justify-center rounded-full bg-emerald-600 text-white shrink-0 shadow-xs ${className}`}
      >
        <Activity style={{ width: fallbackIconSize, height: fallbackIconSize }} />
      </span>
    );
  }

  if (key === "twenty") {
    return (
      <span
        title={titleText}
        style={{ width: pxSize, height: pxSize }}
        className={`inline-flex items-center justify-center rounded-full bg-slate-900 text-white shrink-0 shadow-xs ${className}`}
      >
        <Building2 style={{ width: fallbackIconSize, height: fallbackIconSize }} />
      </span>
    );
  }

  if (key === "gtm_suite") {
    return (
      <span
        title="Humble Solutions & AssignXperts"
        style={{ width: pxSize, height: pxSize }}
        className={`inline-flex items-center justify-center rounded-xl bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 shrink-0 shadow-xs ${className}`}
      >
        <Layers style={{ width: fallbackIconSize, height: fallbackIconSize }} />
      </span>
    );
  }

  return (
    <span
      title={titleText}
      style={{ width: pxSize, height: pxSize }}
      className={`inline-flex items-center justify-center rounded-full bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-200 shrink-0 ${className}`}
    >
      {key.includes("mail") ? (
        <Mail style={{ width: fallbackIconSize, height: fallbackIconSize }} />
      ) : (
        <Globe style={{ width: fallbackIconSize, height: fallbackIconSize }} />
      )}
    </span>
  );
}
