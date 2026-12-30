import Avatar, { type AvatarData, type AvatarSize } from "./Avatar";
import { cx } from "./utils";

export interface AvatarStackProps {
  people: AvatarData[];
  /** How many avatars to show before the "+N" bubble. */
  max?: number;
  size?: AvatarSize;
  className?: string;
  /** Accessible label for the whole group. Defaults to the list of names. */
  label?: string;
}

const OVERLAP: Record<AvatarSize, string> = {
  xs: "-ml-1.5",
  sm: "-ml-2",
  md: "-ml-2.5",
  lg: "-ml-3",
  xl: "-ml-3.5",
};
const BUBBLE: Record<AvatarSize, string> = {
  xs: "h-6 min-w-6 text-[9px]",
  sm: "h-8 min-w-8 text-[11px]",
  md: "h-10 min-w-10 text-xs",
  lg: "h-12 min-w-12 text-sm",
  xl: "h-14 min-w-14 text-sm",
};

export default function AvatarStack({ people, max = 3, size = "sm", className, label }: AvatarStackProps) {
  const shown = people.slice(0, max);
  const rest = people.length - shown.length;
  const groupLabel = label ?? people.map((p) => p.name).join(", ");

  return (
    <span role="img" aria-label={groupLabel} className={cx("inline-flex items-center", className)}>
      {shown.map((p, i) => (
        <Avatar key={`${p.name}-${i}`} {...p} size={size} decorative className={i === 0 ? undefined : OVERLAP[size]} />
      ))}
      {rest > 0 && (
        <span
          aria-hidden="true"
          className={cx(
            "inline-flex items-center justify-center rounded-full px-1.5 font-semibold ring-2 ring-white dark:ring-slate-900",
            "bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)]",
            OVERLAP[size],
            BUBBLE[size],
          )}
        >
          +{rest}
        </span>
      )}
    </span>
  );
}
