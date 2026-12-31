"use client";

import { useId, useRef, type InputHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { Pencil } from "lucide-react";
import { cx, FOCUS_RING, MOTION } from "./utils";

interface BaseProps {
  label: string;
  /** Helper line under the field. */
  hint?: string;
  /** Error line under the field (coral marker). */
  error?: string;
  /** Hide the visible label (still read by screen readers). */
  hideLabel?: boolean;
  className?: string;
}

export interface TextFieldProps extends BaseProps, Omit<InputHTMLAttributes<HTMLInputElement>, "className"> {
  /** Show a small pencil icon on the right that focuses the field. */
  editIcon?: boolean;
  multiline?: false;
}

export interface TextAreaFieldProps extends BaseProps, Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "className"> {
  multiline: true;
  editIcon?: never;
}

export const FIELD_SURFACE =
  "w-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] text-sm text-[var(--gtm-ink)] placeholder:text-[var(--gtm-muted)] hover:border-slate-300 dark:hover:border-slate-600";

/** Pill input (or rounded textarea) with a label above, as in the create forms. */
export default function TextField(props: TextFieldProps | TextAreaFieldProps) {
  const autoId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const { label, hint, error, hideLabel, className } = props;
  const id = props.id ?? autoId;
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={cx("relative space-y-1.5", className)}>
      <label htmlFor={id} className={cx("block px-1 text-xs font-medium text-[var(--gtm-muted)]", hideLabel && "sr-only")}>
        {label}
      </label>

      {props.multiline ? (
        (() => {
          // eslint-disable-next-line @typescript-eslint/no-unused-vars
          const { label: _l, hint: _h, error: _e, hideLabel: _hl, className: _c, multiline: _m, editIcon: _ei, ...rest } = props;
          return (
            <textarea
              {...rest}
              id={id}
              aria-invalid={error ? true : undefined}
              aria-describedby={describedBy}
              rows={rest.rows ?? 4}
              className={cx(FIELD_SURFACE, "rounded-[var(--gtm-radius-area,24px)] px-5 py-4 leading-relaxed", MOTION, FOCUS_RING)}
            />
          );
        })()
      ) : (
        (() => {
          // eslint-disable-next-line @typescript-eslint/no-unused-vars
          const { label: _l, hint: _h, error: _e, hideLabel: _hl, className: _c, multiline: _m, editIcon, ...rest } = props;
          return (
            <div className="relative">
              <input
                {...rest}
                ref={inputRef}
                id={id}
                aria-invalid={error ? true : undefined}
                aria-describedby={describedBy}
                className={cx(FIELD_SURFACE, "h-12 rounded-full px-5", editIcon && "pr-12", MOTION, FOCUS_RING)}
              />
              {editIcon && (
                <button
                  type="button"
                  tabIndex={-1}
                  aria-hidden="true"
                  onClick={() => inputRef.current?.focus()}
                  className="absolute right-4 top-1/2 -translate-y-1/2 text-[var(--gtm-muted)] hover:text-[var(--gtm-ink)]"
                >
                  <Pencil className="h-4 w-4" />
                </button>
              )}
            </div>
          );
        })()
      )}

      {hint && !error && (
        <p id={hintId} className="px-1 text-xs text-[var(--gtm-muted)]">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="flex items-center gap-1.5 px-1 text-xs font-medium text-[var(--gtm-ink)]">
          <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[var(--gtm-coral)]" />
          {error}
        </p>
      )}
    </div>
  );
}
