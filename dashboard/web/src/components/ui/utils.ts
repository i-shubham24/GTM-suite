/** Join class names, skipping falsy values. */
export function cx(...classes: Array<string | false | null | undefined>): string {
  return classes.filter(Boolean).join(" ");
}

/**
 * Keyboard focus ring used by every interactive element in the kit.
 * Uses --gtm-ink so it is dark on light mode and light on dark mode (frozen tokens).
 */
export const FOCUS_RING =
  "outline-none focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[color:var(--gtm-ink)]";

/** Black pill used for the active nav item, selected tiles and primary buttons. */
export const OBSIDIAN_FILL = "bg-[var(--gtm-obsidian)] text-white dark:text-slate-950";

/** Plain frosted surface helpers that map to the existing globals.css classes. */
export const SURFACE_PANEL = "glass-shell";
export const SURFACE_CARD = "glass-card";
export const SURFACE_ORB = "icon-orb";

/** Text helpers bound to existing tokens. */
export const TEXT_INK = "text-[var(--gtm-ink)]";
export const TEXT_MUTED = "text-[var(--gtm-muted)]";

/** Motion: short, eased, and off for reduced motion. */
export const MOTION = "transition duration-200 ease-out motion-reduce:transition-none";


/** Soft section tints (light pastel in light mode, faint glow in dark mode). */
export type Tint = "blue" | "violet" | "mint" | "peach" | "rose" | "sand";

export const TINT_BG: Record<Tint, string> = {
  blue: "bg-[var(--gtm-tint-blue)] border border-[var(--gtm-tint-blue-line)]",
  violet: "bg-[var(--gtm-tint-violet)] border border-[var(--gtm-tint-violet-line)]",
  mint: "bg-[var(--gtm-tint-mint)] border border-[var(--gtm-tint-mint-line)]",
  peach: "bg-[var(--gtm-tint-peach)] border border-[var(--gtm-tint-peach-line)]",
  rose: "bg-[var(--gtm-tint-rose)] border border-[var(--gtm-tint-rose-line)]",
  sand: "bg-[var(--gtm-tint-sand)] border border-[var(--gtm-tint-sand-line)]",
};

/** Each main pillar keeps one colour everywhere (menu, header panel, tabs). */
export const PILLAR_TINT: Record<string, Tint> = {
  jobs: "blue",
  content: "violet",
  communities: "mint",
  outbound: "peach",
};

/** Colour rhythm for tab rows: each tab gets its own soft tint so they are easy to tell apart. */
export const TAB_TINTS: Tint[] = ["blue", "violet", "mint", "peach", "sand", "rose"];
