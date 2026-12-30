"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Bold, ImagePlus, Smile, Trash2 } from "lucide-react";
import CharCounter, { countChars } from "./CharCounter";
import { PLATFORM_LABELS, PLATFORM_LIMITS, type Platform } from "./platforms";
import { cx, FOCUS_RING, MOTION } from "./utils";
import "./ui-kit.css";

export interface ComposerBlockProps {
  value: string;
  onChange: (value: string) => void;
  /** Platforms of the selected accounts. One counter is shown per platform that has a limit. */
  platforms: Platform[];
  label?: string;
  placeholder?: string;
  onInsertMedia?: () => void;
  /** Show a remove button (for thread or variant blocks). */
  onRemove?: () => void;
  rows?: number;
  className?: string;
}

const EMOJIS = ["🙂", "🎉", "👍", "🚀", "💡", "🙏"];

const TOOL_BTN = cx(
  "inline-flex h-9 w-9 items-center justify-center rounded-full border border-[var(--gtm-hairline)] text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
  MOTION,
  FOCUS_RING,
);

/** Text block with toolbar (insert media, bold, emoji) and a character counter per selected platform. */
export default function ComposerBlock({
  value,
  onChange,
  platforms,
  label = "Post text",
  placeholder = "Write once. We adapt it for each account.",
  onInsertMedia,
  onRemove,
  rows = 6,
  className,
}: ComposerBlockProps) {
  const id = useId();
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const emojiWrapRef = useRef<HTMLDivElement>(null);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const count = countChars(value);

  const unique = Array.from(new Set(platforms)).filter((p) => PLATFORM_LIMITS[p]);
  const over = unique.filter((p) => count > (PLATFORM_LIMITS[p] ?? Infinity));

  useEffect(() => {
    if (!emojiOpen) return;
    const onDoc = (e: MouseEvent) => {
      if (!emojiWrapRef.current?.contains(e.target as Node)) setEmojiOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [emojiOpen]);

  const replaceSelection = (make: (selected: string) => string) => {
    const el = areaRef.current;
    const start = el?.selectionStart ?? value.length;
    const end = el?.selectionEnd ?? value.length;
    const inserted = make(value.slice(start, end));
    onChange(value.slice(0, start) + inserted + value.slice(end));
    requestAnimationFrame(() => {
      if (!el) return;
      el.focus();
      const caret = start + inserted.length;
      el.setSelectionRange(caret, caret);
    });
  };

  return (
    <div
      className={cx(
        "glass-card rounded-[var(--gtm-radius-card,24px)] p-4 focus-within:outline-solid focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-[color:var(--gtm-ink)]",
        over.length > 0 && "!border-[var(--gtm-coral)]",
        className,
      )}
    >
      <label htmlFor={id} className="sr-only">
        {label}
      </label>
      <textarea
        ref={areaRef}
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        rows={rows}
        aria-describedby={`${id}-counts`}
        className="w-full resize-y bg-transparent px-1 text-sm leading-relaxed text-[var(--gtm-ink)] outline-none placeholder:text-[var(--gtm-muted)]"
      />

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onInsertMedia}
          className={cx(
            "inline-flex h-9 items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 text-xs font-semibold text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]",
            MOTION,
            FOCUS_RING,
          )}
        >
          <ImagePlus aria-hidden="true" className="h-4 w-4" />
          Insert media
        </button>
        <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-[var(--gtm-hairline)]" />
        <button
          type="button"
          aria-label="Bold selected text"
          title="Bold"
          onClick={() => replaceSelection((s) => `**${s || "bold text"}**`)}
          className={TOOL_BTN}
        >
          <Bold aria-hidden="true" className="h-4 w-4" />
        </button>
        <div ref={emojiWrapRef} className="relative">
          <button
            type="button"
            aria-label="Add emoji"
            title="Emoji"
            aria-haspopup="true"
            aria-expanded={emojiOpen}
            onClick={() => setEmojiOpen((v) => !v)}
            onKeyDown={(e) => {
              if (e.key === "Escape") setEmojiOpen(false);
            }}
            className={TOOL_BTN}
          >
            <Smile aria-hidden="true" className="h-4 w-4" />
          </button>
          {emojiOpen && (
            <div
              role="group"
              aria-label="Emoji"
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  setEmojiOpen(false);
                }
              }}
              className="glass-shell gtm-ui-drop-in absolute left-0 top-full z-30 mt-1.5 flex gap-1 rounded-full !bg-[var(--gtm-glass-strong)] p-1.5"
            >
              {EMOJIS.map((em) => (
                <button
                  key={em}
                  type="button"
                  aria-label={`Insert ${em}`}
                  onClick={() => {
                    replaceSelection(() => em);
                    setEmojiOpen(false);
                  }}
                  className={cx("h-8 w-8 rounded-full text-base hover:bg-slate-100 dark:hover:bg-slate-800", FOCUS_RING)}
                >
                  {em}
                </button>
              ))}
            </div>
          )}
        </div>

        <div id={`${id}-counts`} className="ml-auto flex flex-wrap items-center justify-end gap-1.5">
          {unique.length === 0 ? (
            <span className="text-xs text-[var(--gtm-muted)]">{count} characters</span>
          ) : (
            unique.map((p) => <CharCounter key={p} platform={p} count={count} />)
          )}
        </div>
        {onRemove && (
          <button
            type="button"
            aria-label="Remove this block"
            title="Remove"
            onClick={onRemove}
            className={cx(TOOL_BTN, "hover:border-[var(--gtm-coral)]")}
          >
            <Trash2 aria-hidden="true" className="h-4 w-4" />
          </button>
        )}
      </div>

      <p className="sr-only" aria-live="polite">
        {over.length > 0 ? `Too long for ${over.map((p) => PLATFORM_LABELS[p]).join(", ")}.` : ""}
      </p>
    </div>
  );
}
