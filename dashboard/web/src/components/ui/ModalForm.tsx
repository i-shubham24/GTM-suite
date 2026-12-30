"use client";

import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import Button from "./Button";
import IconCircleButton from "./IconCircleButton";
import { cx } from "./utils";
import "./ui-kit.css";

export interface ModalFormProps {
  open: boolean;
  onClose: () => void;
  title: string;
  /** Short helper line under the title. */
  description?: string;
  children: ReactNode;
  /** Called on submit. The form's default submit is prevented. */
  onSubmit?: () => void;
  submitLabel?: string;
  cancelLabel?: string;
  submitDisabled?: boolean;
  /** Max width in px. */
  width?: number;
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Centered rounded modal form over a blurred backdrop.
 * Esc closes, focus is trapped inside, focus returns to the opener on close.
 */
export default function ModalForm({
  open,
  onClose,
  title,
  description,
  children,
  onSubmit,
  submitLabel = "Save",
  cancelLabel = "Cancel",
  submitDisabled = false,
  width = 480,
}: ModalFormProps) {
  const titleId = useId();
  const descId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const [mounted, setMounted] = useState(false);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => setMounted(true), []);

  useEffect(() => {
    if (!open) return;
    openerRef.current = document.activeElement as HTMLElement | null;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const focusFirst = requestAnimationFrame(() => {
      const root = dialogRef.current;
      if (!root) return;
      const first = root.querySelector<HTMLElement>("[data-autofocus]") ?? root.querySelector<HTMLElement>(FOCUSABLE);
      (first ?? root).focus();
    });

    const onKey = (e: KeyboardEvent) => {
      const root = dialogRef.current;
      if (!root) return;
      if (e.key === "Escape") {
        // Let an open listbox or menu inside the modal handle Esc first.
        if (e.defaultPrevented) return;
        e.preventDefault();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const nodes = Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
        (n) => n.offsetParent !== null || n === document.activeElement,
      );
      if (nodes.length === 0) {
        e.preventDefault();
        root.focus();
        return;
      }
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      const active = document.activeElement as HTMLElement | null;
      if (e.shiftKey && (active === first || !root.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !root.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);

    return () => {
      cancelAnimationFrame(focusFirst);
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      openerRef.current?.focus?.();
    };
  }, [open]);

  if (!open || !mounted) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit?.();
  };

  return createPortal(
    <div className="fixed inset-0 z-[80] flex items-center justify-center p-4">
      <div
        aria-hidden="true"
        onClick={onClose}
        className="gtm-ui-backdrop gtm-ui-fade-in absolute inset-0 bg-slate-950/25 dark:bg-slate-950/60"
      />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
        style={{ maxWidth: width }}
        className={cx(
          "glass-shell gtm-ui-scale-in relative flex max-h-[calc(100vh-2rem)] w-full flex-col overflow-hidden rounded-[var(--gtm-radius-modal,32px)] !bg-[var(--gtm-glass-strong)] text-[var(--gtm-ink)] outline-none",
        )}
      >
        <form onSubmit={handleSubmit} className="flex min-h-0 flex-1 flex-col">
          <header className="flex items-start gap-4 px-7 pb-2 pt-7">
            <div className="min-w-0 flex-1">
              <h2 id={titleId} className="text-lg font-semibold tracking-tight">
                {title}
              </h2>
              {description && (
                <p id={descId} className="mt-1 text-sm text-[var(--gtm-muted)]">
                  {description}
                </p>
              )}
            </div>
            <IconCircleButton icon={X} label="Close" onClick={onClose} />
          </header>
          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-7 py-4">{children}</div>
          <footer className="flex items-center justify-end gap-2 border-t border-[var(--gtm-hairline)] px-7 py-5">
            <Button variant="ghost" onClick={onClose}>
              {cancelLabel}
            </Button>
            <Button type="submit" disabled={submitDisabled}>
              {submitLabel}
            </Button>
          </footer>
        </form>
      </div>
    </div>,
    document.body,
  );
}
