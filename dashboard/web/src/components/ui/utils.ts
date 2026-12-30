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
