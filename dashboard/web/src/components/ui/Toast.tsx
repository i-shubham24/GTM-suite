"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { cx, FOCUS_RING } from "./utils";
import "./ui-kit.css";

export type ToastTone = "done" | "waiting" | "info";

export interface ToastData {
  id: string;
  title: string;
  message?: string;
  tone?: ToastTone;
}

export interface ToastProps extends ToastData {
  onDismiss: (id: string) => void;
}

const ICON = { done: CheckCircle2, waiting: AlertCircle, info: Info } as const;
const DOT: Record<ToastTone, string> = {
  done: "text-[var(--gtm-periwinkle)]",
  waiting: "text-[var(--gtm-coral)]",
  info: "text-[var(--gtm-ink)]",
};

/** One toast: frosted pill card with icon, title, message and a close button. */
export function Toast({ id, title, message, tone = "info", onDismiss }: ToastProps) {
  const Icon = ICON[tone];
  return (
    <div
      role={tone === "waiting" ? "alert" : undefined}
      className="glass-shell gtm-ui-toast-in pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-[24px] !bg-[var(--gtm-glass-strong)] p-4 text-[var(--gtm-ink)]"
    >
      <Icon aria-hidden="true" className={cx("mt-0.5 h-5 w-5 shrink-0", DOT[tone])} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold">{title}</p>
        {message && <p className="mt-0.5 text-xs text-[var(--gtm-muted)]">{message}</p>}
      </div>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={() => onDismiss(id)}
        className={cx("inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full hover:bg-slate-100 dark:hover:bg-slate-800", FOCUS_RING)}
      >
        <X aria-hidden="true" className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

export interface ToastViewportProps {
  toasts: ToastData[];
  onDismiss: (id: string) => void;
  className?: string;
}

/** Fixed stack of toasts, bottom right (bottom centre on phones). */
export function ToastViewport({ toasts, onDismiss, className }: ToastViewportProps) {
  return (
    <div
      aria-live="polite"
      aria-relevant="additions"
      className={cx(
        "pointer-events-none fixed inset-x-3 bottom-4 z-[90] flex flex-col items-center gap-2 sm:inset-x-auto sm:right-6 sm:items-end",
        className,
      )}
    >
      {toasts.map((t) => (
        <Toast key={t.id} {...t} onDismiss={onDismiss} />
      ))}
    </div>
  );
}

/** Small toast store with auto dismiss. */
export function useToasts(autoDismissMs = 4000) {
  const [toasts, setToasts] = useState<ToastData[]>([]);
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: string) => {
    setToasts((list) => list.filter((t) => t.id !== id));
    const timer = timers.current.get(id);
    if (timer) clearTimeout(timer);
    timers.current.delete(id);
  }, []);

  const push = useCallback(
    (toast: Omit<ToastData, "id">) => {
      const id = `t-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((list) => [...list.slice(-3), { ...toast, id }]);
      if (autoDismissMs > 0) timers.current.set(id, setTimeout(() => dismiss(id), autoDismissMs));
      return id;
    },
    [autoDismissMs, dismiss],
  );

  useEffect(() => {
    const map = timers.current;
    return () => map.forEach((t) => clearTimeout(t));
  }, []);

  return { toasts, push, dismiss };
}

export default Toast;
