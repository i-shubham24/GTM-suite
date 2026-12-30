import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { LucideIcon } from "lucide-react";
import { cx, FOCUS_RING, MOTION, OBSIDIAN_FILL } from "./utils";

export type IconCircleVariant = "outline" | "filled" | "solid";
export type IconCircleSize = "sm" | "md" | "lg";

export interface IconCircleButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  icon: LucideIcon;
  /** Required accessible name (also used as the tooltip). */
  label: string;
  /** Show a small coral dot (new mail, alerts). */
  badgeDot?: boolean;
  /**
   * outline: thin ring, transparent fill (panel corners).
   * filled: frosted white orb (page header).
   * solid: black pill fill (active state).
   */
  variant?: IconCircleVariant;
  /** sm 36px, md 44px (default), lg 50px. */
  size?: IconCircleSize;
}

const SIZE: Record<IconCircleSize, string> = {
  sm: "h-9 w-9",
  md: "h-11 w-11",
  lg: "h-[50px] w-[50px]",
};
const ICON: Record<IconCircleSize, string> = { sm: "h-4 w-4", md: "h-[18px] w-[18px]", lg: "h-5 w-5" };

const VARIANT: Record<IconCircleVariant, string> = {
  outline:
    "border border-slate-300/80 dark:border-slate-700 bg-transparent text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
  filled: "icon-orb text-[var(--gtm-ink)] hover:brightness-[1.03]",
  solid: `${OBSIDIAN_FILL} shadow-md hover:opacity-90`,
};

const IconCircleButton = forwardRef<HTMLButtonElement, IconCircleButtonProps>(function IconCircleButton(
  { icon: Icon, label, badgeDot = false, variant = "outline", size = "md", className, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={label}
      className={cx(
        "relative inline-flex shrink-0 items-center justify-center rounded-full disabled:opacity-50",
        SIZE[size],
        VARIANT[variant],
        MOTION,
        FOCUS_RING,
        className,
      )}
      {...rest}
    >
      <Icon aria-hidden="true" className={ICON[size]} />
      {badgeDot && (
        <span
          aria-hidden="true"
          className="absolute right-[22%] top-[22%] h-2 w-2 rounded-full bg-[var(--gtm-coral)] ring-2 ring-white dark:ring-slate-900"
        />
      )}
    </button>
  );
});

export default IconCircleButton;
