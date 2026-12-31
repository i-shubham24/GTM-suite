import { PLATFORM_LABELS, PlatformGlyph, type Platform } from "./platforms";
import { cx } from "./utils";

export type AvatarSize = "xs" | "sm" | "md" | "lg" | "xl";
export type BadgeTone = "periwinkle" | "coral" | "neutral";

export interface AvatarData {
  name: string;
  /** Optional photo URL. Falls back to initials. */
  src?: string;
  /** Optional explicit initials. Derived from name when omitted. */
  initials?: string;
}

export interface AvatarProps extends AvatarData {
  size?: AvatarSize;
  /** Small number badge under the avatar (pending items). */
  countBadge?: number | string;
  countTone?: BadgeTone;
  /** Small platform glyph badge on the bottom right. */
  platformBadge?: Platform;
  /** Black ring for a selected avatar. */
  selected?: boolean;
  /** Hide from assistive tech when the name is already printed next to it. */
  decorative?: boolean;
  className?: string;
}

const SIZE_PX: Record<AvatarSize, number> = { xs: 24, sm: 32, md: 40, lg: 48, xl: 56 };
const TEXT_SIZE: Record<AvatarSize, string> = {
  xs: "text-[9px]",
  sm: "text-[11px]",
  md: "text-xs",
  lg: "text-sm",
  xl: "text-base",
};

// Token based fills for initials. All keep AA contrast with --gtm-ink in both modes.
const INITIAL_FILLS = [
  "bg-[var(--gtm-periwinkle)]/30",
  "bg-[var(--gtm-coral)]/25",
  "bg-slate-200 dark:bg-slate-700",
  "bg-[var(--gtm-periwinkle)]/15",
];

export function initialsFrom(name: string): string {
  // Guard: callers sometimes pass numbers or null from the API; never crash the whole screen.
  const parts = String(name ?? "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function fillFor(raw: string): string {
  const name = String(raw ?? "");
  let hash = 0;
  for (let i = 0; i < name.length; i += 1) hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  return INITIAL_FILLS[hash % INITIAL_FILLS.length];
}

export const BADGE_TONE: Record<BadgeTone, string> = {
  // Dark text on periwinkle and coral keeps WCAG AA (white text would not).
  periwinkle: "bg-[var(--gtm-periwinkle)] text-slate-950",
  coral: "bg-[var(--gtm-coral)] text-slate-950",
  neutral: "bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)] border border-[var(--gtm-hairline)]",
};

export default function Avatar({
  name,
  src,
  initials,
  size = "md",
  countBadge,
  countTone = "periwinkle",
  platformBadge,
  selected = false,
  decorative = false,
  className,
}: AvatarProps) {
  const px = SIZE_PX[size];
  const badgePx = Math.max(14, Math.round(px * 0.38));
  const label = platformBadge ? `${name}, ${PLATFORM_LABELS[platformBadge]}` : name;

  return (
    <span
      className={cx("relative inline-flex shrink-0", className)}
      style={{ width: px, height: px }}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : label}
      aria-hidden={decorative ? true : undefined}
    >
      <span
        className={cx(
          "inline-flex h-full w-full items-center justify-center overflow-hidden rounded-full ring-2 ring-white dark:ring-slate-900",
          selected && "outline-solid outline-2 outline-offset-2 outline-[color:var(--gtm-obsidian)]",
          !src && fillFor(name),
        )}
      >
        {src ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt="" className="h-full w-full object-cover" draggable={false} />
        ) : (
          <span className={cx("font-semibold text-[var(--gtm-ink)] select-none", TEXT_SIZE[size])}>
            {(initials ?? initialsFrom(name)).slice(0, 2)}
          </span>
        )}
      </span>

      {platformBadge && (
        <span
          aria-hidden="true"
          className="absolute -bottom-0.5 -right-0.5 inline-flex items-center justify-center rounded-full bg-[var(--gtm-obsidian)] text-white dark:text-slate-950 ring-2 ring-white dark:ring-slate-900"
          style={{ width: badgePx, height: badgePx }}
        >
          <PlatformGlyph platform={platformBadge} size={Math.round(badgePx * 0.58)} />
        </span>
      )}

      {countBadge !== undefined && countBadge !== null && countBadge !== "" && (
        <span
          aria-label={typeof countBadge === "number" ? `${countBadge} pending` : String(countBadge)}
          className={cx(
            "absolute left-1/2 -bottom-2 -translate-x-1/2 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1 text-[10px] font-bold leading-none ring-2 ring-white dark:ring-slate-900",
            BADGE_TONE[countTone],
          )}
        >
          {countBadge}
        </span>
      )}
    </span>
  );
}
