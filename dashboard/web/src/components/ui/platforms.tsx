import { Mail } from "lucide-react";
import {
  siFacebook,
  siInstagram,
  siReddit,
  siTiktok,
  siUpwork,
  siWhatsapp,
  siX,
  siYoutube,
  type SimpleIcon,
} from "simple-icons";

export type Platform =
  | "linkedin"
  | "instagram"
  | "youtube"
  | "x"
  | "tiktok"
  | "facebook"
  | "reddit"
  | "upwork"
  | "email"
  | "whatsapp";

export const PLATFORM_LABELS: Record<Platform, string> = {
  linkedin: "LinkedIn",
  instagram: "Instagram",
  youtube: "YouTube",
  x: "X",
  tiktok: "TikTok",
  facebook: "Facebook",
  reddit: "Reddit",
  upwork: "Upwork",
  email: "Email",
  whatsapp: "WhatsApp",
};

/** Post length limits in characters, per platform. */
export const PLATFORM_LIMITS: Partial<Record<Platform, number>> = {
  x: 280,
  linkedin: 3000,
  instagram: 2200,
  facebook: 63206,
  youtube: 5000,
  tiktok: 2200,
};

const LINKEDIN_PATH =
  "M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 1 1 0-4.125 2.062 2.062 0 0 1 0 4.125zM7.119 20.452H3.555V9h3.564v11.452z";

const SIMPLE: Partial<Record<Platform, SimpleIcon>> = {
  instagram: siInstagram,
  youtube: siYoutube,
  x: siX,
  tiktok: siTiktok,
  facebook: siFacebook,
  reddit: siReddit,
  upwork: siUpwork,
  whatsapp: siWhatsapp,
};

export interface PlatformGlyphProps {
  platform: Platform;
  size?: number;
  className?: string;
}

/** Monochrome platform glyph. Inherits colour from currentColor. */
export function PlatformGlyph({ platform, size = 12, className }: PlatformGlyphProps) {
  if (platform === "email") {
    return <Mail aria-hidden="true" style={{ width: size, height: size }} className={className} />;
  }
  const path = platform === "linkedin" ? LINKEDIN_PATH : SIMPLE[platform]?.path;
  if (!path) return null;
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="currentColor"
      className={className}
      focusable="false"
    >
      <path d={path} />
    </svg>
  );
}
