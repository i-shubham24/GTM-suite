import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { LucideIcon } from "lucide-react";
import { cx, FOCUS_RING, MOTION, OBSIDIAN_FILL } from "./utils";

export type ButtonVariant = "primary" | "secondary" | "ghost";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary: black pill. secondary: frosted outline pill. ghost: text only. */
  variant?: ButtonVariant;
  size?: "sm" | "md";
  icon?: LucideIcon;
}

const VARIANT: Record<ButtonVariant, string> = {
  primary: cx(OBSIDIAN_FILL, "shadow-md hover:opacity-90"),
  secondary:
    "bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)] border border-[var(--gtm-hairline)] hover:border-slate-300 dark:hover:border-slate-600",
  ghost: "text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
};

/** Pill button. The primary action is always the black pill. */
const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", icon: Icon, className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={cx(
        "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full font-semibold disabled:opacity-50",
        size === "sm" ? "h-9 px-4 text-xs" : "h-11 px-5 text-sm",
        VARIANT[variant],
        MOTION,
        FOCUS_RING,
        className,
      )}
      {...rest}
    >
      {Icon && <Icon aria-hidden="true" className="h-4 w-4" />}
      {children}
    </button>
  );
});

export default Button;
