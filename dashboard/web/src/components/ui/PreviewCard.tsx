import Avatar from "./Avatar";
import { countChars } from "./CharCounter";
import { PLATFORM_LABELS, PLATFORM_LIMITS, PlatformGlyph, type Platform } from "./platforms";
import { cx } from "./utils";

export interface PreviewCardProps {
  platform: Platform;
  accountName: string;
  /** Handle or sub line, e.g. "@humblesolutions". */
  handle?: string;
  src?: string;
  initials?: string;
  text: string;
  /** e.g. "Today, 6:00 PM" or "Draft". */
  timeLabel?: string;
  /** Number of attached media items. */
  mediaCount?: number;
  className?: string;
}

/** Live preview of a post for one account. Flags text that is over the platform limit. */
export default function PreviewCard({
  platform,
  accountName,
  handle,
  src,
  initials,
  text,
  timeLabel,
  mediaCount = 0,
  className,
}: PreviewCardProps) {
  const limit = PLATFORM_LIMITS[platform];
  const count = countChars(text);
  const over = limit !== undefined && count > limit;

  return (
    <article
      aria-label={`${PLATFORM_LABELS[platform]} preview for ${accountName}`}
      className={cx("glass-card rounded-[var(--gtm-radius-card,24px)] p-4", className)}
    >
      <header className="flex items-center gap-3">
        <Avatar name={accountName} src={src} initials={initials} platformBadge={platform} size="md" decorative />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-[var(--gtm-ink)]">{accountName}</p>
          <p className="truncate text-[11px] text-[var(--gtm-muted)]">
            {[handle, timeLabel].filter(Boolean).join(" · ")}
          </p>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full border border-[var(--gtm-hairline)] px-2 py-0.5 text-[11px] font-medium text-[var(--gtm-ink)]">
          <PlatformGlyph platform={platform} size={10} />
          {PLATFORM_LABELS[platform]}
        </span>
      </header>

      <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-relaxed text-[var(--gtm-ink)]">
        {text || <span className="text-[var(--gtm-muted)]">Your post will show here.</span>}
      </p>

      {mediaCount > 0 && (
        <div className={cx("mt-3 grid gap-1.5", mediaCount > 1 ? "grid-cols-2" : "grid-cols-1")}>
          {Array.from({ length: Math.min(mediaCount, 4) }).map((_, i) => (
            <div
              key={i}
              className="aspect-video rounded-[16px] bg-gradient-to-br from-[var(--gtm-periwinkle)]/30 to-slate-200 dark:to-slate-800"
              aria-hidden="true"
            />
          ))}
        </div>
      )}

      {over && limit !== undefined && (
        <p className="mt-3 flex items-center gap-1.5 text-xs font-medium text-[var(--gtm-ink)]">
          <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[var(--gtm-coral)]" />
          {count - limit} characters over the {PLATFORM_LABELS[platform]} limit of {limit}. Shorten before scheduling.
        </p>
      )}
    </article>
  );
}
