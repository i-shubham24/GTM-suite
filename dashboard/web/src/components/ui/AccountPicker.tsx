"use client";

import { Check } from "lucide-react";
import Avatar from "./Avatar";
import { PLATFORM_LABELS, type Platform } from "./platforms";
import { cx, FOCUS_RING, MOTION } from "./utils";

export interface ComposerAccount {
  id: string;
  /** Account or client name, e.g. "Humble Solutions". */
  name: string;
  platform: Platform;
  src?: string;
  initials?: string;
  /** Optional group, e.g. the client name. */
  group?: string;
}

export interface AccountPickerProps {
  accounts: ComposerAccount[];
  selected: string[];
  onChange: (ids: string[]) => void;
  label?: string;
  className?: string;
}

/** Row of account avatars with platform badges. Click or press Space to add or remove. */
export default function AccountPicker({
  accounts,
  selected,
  onChange,
  label = "Post to these accounts",
  className,
}: AccountPickerProps) {
  const toggle = (id: string) =>
    onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  const groups = accounts.reduce<Array<{ name: string; items: ComposerAccount[] }>>((acc, a) => {
    const key = a.group ?? "";
    const found = acc.find((g) => g.name === key);
    if (found) found.items.push(a);
    else acc.push({ name: key, items: [a] });
    return acc;
  }, []);

  return (
    <fieldset className={cx("min-w-0", className)}>
      <legend className="mb-2 px-1 text-xs font-medium text-[var(--gtm-muted)]">
        {label} <span className="font-normal">({selected.length} selected)</span>
      </legend>
      <div className="flex flex-wrap items-start gap-x-5 gap-y-3">
        {groups.map((g) => (
          <div key={g.name || "all"} className="min-w-0">
            {g.name && <p className="mb-1.5 px-1 text-[11px] font-medium text-[var(--gtm-muted)]">{g.name}</p>}
            <ul className="flex flex-wrap gap-2">
              {g.items.map((a) => {
                const isOn = selected.includes(a.id);
                return (
                  <li key={a.id}>
                    <button
                      type="button"
                      aria-pressed={isOn}
                      aria-label={`${a.name} on ${PLATFORM_LABELS[a.platform]}`}
                      title={`${a.name} on ${PLATFORM_LABELS[a.platform]}`}
                      onClick={() => toggle(a.id)}
                      className={cx(
                        "relative rounded-full p-0.5",
                        isOn ? "opacity-100" : "opacity-75 hover:opacity-100",
                        MOTION,
                        FOCUS_RING,
                      )}
                    >
                      <Avatar
                        name={a.name}
                        src={a.src}
                        initials={a.initials}
                        platformBadge={a.platform}
                        selected={isOn}
                        size="md"
                        decorative
                      />
                      {isOn && (
                        <span
                          aria-hidden="true"
                          className="absolute -right-0.5 -top-0.5 inline-flex h-4 w-4 items-center justify-center rounded-full bg-[var(--gtm-periwinkle)] text-slate-950 ring-2 ring-white dark:ring-slate-900"
                        >
                          <Check className="h-2.5 w-2.5" strokeWidth={3} />
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
    </fieldset>
  );
}
