"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Check, Loader2, Mic, MicOff, Send, Sparkles, Volume2, X } from "lucide-react";
import { Button, IconCircleButton, StatusPill } from "@/components/ui";
import {
  agentApi,
  storedClientId,
  type AgentCommandResponse,
  type AgentStepExecution,
  type NavigationHint,
  type PendingAction,
} from "./assistant/agentApi";

export type { AgentCommandResponse, AgentStepExecution, NavigationHint, PendingAction } from "./assistant/agentApi";

export interface AssistantDrawerProps {
  currentDomain: string;
  currentSubOption: string;
  activeClientName?: string;
  /** Active client id, used for the Claude / Practice mode pill. */
  activeClientId?: string;
  onExecuteCommand: (payload: {
    message: string;
    voice_input: boolean;
    history: Array<{ role: "user" | "assistant"; text: string }>;
  }) => Promise<AgentCommandResponse>;
  /** Read-only daily briefing (Inbox, today, inbound, safety switches). */
  onRunAutopilot: () => Promise<AgentCommandResponse>;
  onNavigate: (domain: string, subOption?: string) => void;
  onReloadAll: () => Promise<void>;
}

type PendingState = "open" | "confirmed" | "cancelled" | "failed";

interface ChatEntry {
  id: string;
  role: "user" | "assistant";
  text: string;
  voice?: boolean;
  steps?: AgentStepExecution[];
  navHint?: NavigationHint | null;
  pending?: PendingAction | null;
  pendingState?: PendingState;
}

const QUICK_ACTIONS: Array<{ id: string; label: string; prompt: string; briefing?: boolean }> = [
  { id: "briefing", label: "Briefing", prompt: "Daily briefing", briefing: true },
  { id: "inbox", label: "Inbox", prompt: "Give me the inbox summary" },
  { id: "today", label: "My tasks", prompt: "What are my tasks today?" },
  { id: "inbound", label: "Inbound", prompt: "Any new inbound leads or late replies?" },
  { id: "jobs", label: "Scan jobs", prompt: "Scan jobs" },
  { id: "threads", label: "Find threads", prompt: "Find new community threads" },
  { id: "topics", label: "Topics", prompt: "Rank this week's content topics" },
  { id: "money", label: "Money", prompt: "Money overview" },
  { id: "followups", label: "Follow-ups", prompt: "Show stale deals and renewals" },
  { id: "tenders", label: "Tenders", prompt: "Which tenders are due soon?" },
];

const STEP_TONE: Record<AgentStepExecution["status"], "done" | "waiting" | "neutral" | "danger"> = {
  ok: "done",
  pending: "waiting",
  skipped: "neutral",
  error: "danger",
};

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}
interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}
interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}
interface SpeechRecognitionLike {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

function ToolResultCard({ step }: { step: AgentStepExecution }) {
  const items = step.items ?? [];
  return (
    <div className="glass-card w-full rounded-[20px] px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-xs font-semibold text-[var(--gtm-ink)]">
          {step.title || step.tool.replace(/_/g, " ")}
        </span>
        <StatusPill tone={STEP_TONE[step.status]} size="sm">
          {step.status === "ok" ? "done" : step.status}
        </StatusPill>
      </div>
      {items.length > 0 && (
        <ul className="mt-2 space-y-1.5">
          {items.map((it, idx) => (
            <li key={`${step.tool}-${it.id ?? idx}`} className="rounded-2xl bg-[var(--gtm-glass-strong)] px-2.5 py-1.5">
              <p className="line-clamp-2 text-[12px] font-medium text-[var(--gtm-ink)]">{it.title}</p>
              {it.sub && <p className="truncate text-[11px] text-[var(--gtm-muted)]">{it.sub}</p>}
              {it.chips && it.chips.filter(Boolean).length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1">
                  {it.chips.filter(Boolean).map((c) => (
                    <StatusPill key={c} tone="neutral" size="sm">
                      {c}
                    </StatusPill>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {step.chips && step.chips.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {step.chips.map((c) => (
            <StatusPill key={c} tone="neutral" size="sm">
              {c}
            </StatusPill>
          ))}
        </div>
      )}
    </div>
  );
}

function PendingCard({
  pending,
  state,
  busy,
  onConfirm,
  onCancel,
}: {
  pending: PendingAction;
  state: PendingState;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <div className="w-full rounded-[20px] border border-[var(--gtm-coral)] bg-[var(--gtm-glass-strong)] px-3 py-2.5" role="group" aria-label="Action waiting for confirmation">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-[var(--gtm-ink)]">{pending.summary}</span>
        <StatusPill tone={state === "open" ? "waiting" : state === "confirmed" ? "done" : "neutral"} size="sm">
          {state === "open" ? "needs your OK" : state}
        </StatusPill>
      </div>
      <p className="mt-1 text-[12px] leading-snug text-[var(--gtm-ink)]">{pending.effect}</p>
      {pending.warnings.length > 0 && (
        <ul className="mt-1 space-y-0.5">
          {pending.warnings.map((w) => (
            <li key={w} className="text-[11px] font-semibold text-[var(--gtm-coral)]">
              {w}
            </li>
          ))}
        </ul>
      )}
      {state === "open" && (
        <div className="mt-2 flex gap-2">
          <Button size="sm" icon={Check} disabled={busy} onClick={onConfirm}>
            Confirm
          </Button>
          <Button size="sm" variant="secondary" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
        </div>
      )}
      {state === "open" && <p className="mt-1.5 text-[10px] text-[var(--gtm-muted)]">Expires in 10 minutes. Nothing happens until you confirm.</p>}
    </div>
  );
}

export default function AssistantDrawer({
  activeClientName,
  activeClientId,
  onExecuteCommand,
  onRunAutopilot,
  onNavigate,
  onReloadAll,
}: AssistantDrawerProps) {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [interimText, setInterimText] = useState("");
  const [voiceNote, setVoiceNote] = useState("");
  const [mode, setMode] = useState<"real" | "practice" | null>(null);
  const [history, setHistory] = useState<ChatEntry[]>([
    {
      id: "welcome",
      role: "assistant",
      text: "Ask in plain words, by text or voice. Anything that sends, approves or changes a switch waits for your Confirm.",
    },
  ]);

  const containerRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaChunksRef = useRef<Blob[]>([]);
  const transcriptBufferRef = useRef("");
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    agentApi
      .mode(activeClientId || storedClientId())
      .then((res) => {
        if (!cancelled) setMode(res.mode);
      })
      .catch(() => undefined);
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", handleKey);
    return () => {
      cancelled = true;
      document.removeEventListener("keydown", handleKey);
    };
  }, [open, activeClientId]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [history, open, busy]);

  function pushAssistant(res: AgentCommandResponse) {
    setMode(res.mode);
    setHistory((prev) => [
      ...prev,
      {
        id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role: "assistant",
        text: res.reply,
        steps: res.steps_executed,
        navHint: res.navigation_hint,
        pending: res.pending_action ?? null,
        pendingState: res.pending_action ? "open" : undefined,
      },
    ]);
  }

  function pushError(err: unknown, fallback: string) {
    const msg = err instanceof Error ? err.message : fallback;
    setHistory((prev) => [...prev, { id: `err-${Date.now()}`, role: "assistant", text: msg }]);
  }

  async function dispatchCommand(text: string, voiceInput: boolean, briefing = false) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setVoiceNote("");
    // Earlier turns (not the welcome note), so follow-ups like "approve that one" make sense.
    const prior = history
      .filter((e) => e.id !== "welcome" && e.text.trim())
      .slice(-10)
      .map((e) => ({ role: e.role, text: e.text.slice(0, 1500) }));
    setHistory((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: trimmed, voice: voiceInput }]);
    setInput("");
    try {
      const res = briefing
        ? await onRunAutopilot()
        : await onExecuteCommand({ message: trimmed, voice_input: voiceInput, history: prior });
      pushAssistant(res);
      if (!res.pending_action) await onReloadAll();
    } catch (err) {
      pushError(err, "The assistant could not run that.");
    } finally {
      setBusy(false);
    }
  }

  async function resolvePending(entryId: string, pending: PendingAction, confirm: boolean) {
    if (busy) return;
    setBusy(true);
    try {
      const res = confirm
        ? await agentApi.confirm(pending.token, pending.client_id)
        : await agentApi.cancel(pending.token, pending.client_id);
      const failed = confirm && res.steps_executed.some((s) => s.status === "error");
      setHistory((prev) =>
        prev.map((e) =>
          e.id === entryId ? { ...e, pendingState: confirm ? (failed ? "failed" : "confirmed") : "cancelled" } : e,
        ),
      );
      pushAssistant(res);
      if (confirm) await onReloadAll();
    } catch (err) {
      setHistory((prev) => prev.map((e) => (e.id === entryId ? { ...e, pendingState: "failed" } : e)));
      pushError(err, "Could not finish that action.");
    } finally {
      setBusy(false);
    }
  }

  async function uploadAudioFallback(blob: Blob) {
    try {
      const form = new FormData();
      form.append("file", blob, "voice.webm");
      const res = await fetch("/api/agent/transcribe", { method: "POST", credentials: "include", body: form });
      if (!res.ok) {
        setVoiceNote("Voice upload unavailable; type your request.");
        return;
      }
      const data = (await res.json()) as { text?: string; detail?: string };
      const transcript = (data.text || "").trim();
      if (transcript) await dispatchCommand(transcript, true);
      else if (data.detail) setVoiceNote(data.detail);
    } catch {
      setVoiceNote("Audio transcription unavailable; please type your request.");
    }
  }

  function stopListening() {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore stop errors
      }
      recognitionRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      try {
        mediaRecorderRef.current.stop();
      } catch {
        // ignore stop errors
      }
    }
    setListening(false);
  }

  async function startListening() {
    if (listening) {
      stopListening();
      return;
    }
    setVoiceNote("");
    transcriptBufferRef.current = "";
    setInterimText("");

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const SpeechRec = win.SpeechRecognition || win.webkitSpeechRecognition;

    if (SpeechRec) {
      try {
        const rec = new SpeechRec();
        rec.continuous = false;
        rec.interimResults = true;
        rec.lang = "en-US";
        rec.onresult = (event: SpeechRecognitionEventLike) => {
          let combined = "";
          for (let i = 0; i < event.results.length; i += 1) combined += event.results[i][0].transcript;
          const clean = combined.trim();
          transcriptBufferRef.current = clean;
          setInterimText(clean);
          setInput(clean);
        };
        rec.onerror = (event) => {
          setVoiceNote(`Mic notice: ${event.error || "unavailable"}`);
          setListening(false);
        };
        rec.onend = () => {
          setListening(false);
          const finalTranscript = transcriptBufferRef.current.trim();
          setInterimText("");
          if (finalTranscript) void dispatchCommand(finalTranscript, true);
        };
        recognitionRef.current = rec;
        setListening(true);
        rec.start();
        return;
      } catch {
        setListening(false);
      }
    }

    if (typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const recorder = new MediaRecorder(stream);
        mediaChunksRef.current = [];
        recorder.ondataavailable = (ev) => {
          if (ev.data.size > 0) mediaChunksRef.current.push(ev.data);
        };
        recorder.onstop = () => {
          stream.getTracks().forEach((t) => t.stop());
          const blob = new Blob(mediaChunksRef.current, { type: "audio/webm" });
          if (blob.size > 0) void uploadAudioFallback(blob);
        };
        mediaRecorderRef.current = recorder;
        setListening(true);
        recorder.start();
        return;
      } catch {
        setVoiceNote("Microphone permission denied or unavailable.");
        setListening(false);
        return;
      }
    }

    setVoiceNote("Speech input unavailable in this browser; type below.");
  }

  return (
    <div ref={containerRef} className="fixed bottom-4 right-4 z-50 flex flex-col items-end gap-3 sm:bottom-5 sm:right-5">
      {listening && (
        <div className="glass-card flex max-w-[300px] items-center gap-2 rounded-full px-4 py-1.5 text-xs text-[var(--gtm-ink)] shadow-lg">
          <Volume2 aria-hidden="true" className="h-3.5 w-3.5 shrink-0 animate-pulse" />
          <span className="truncate">{interimText || "Listening..."}</span>
        </div>
      )}

      {open && (
        <section
          aria-label="Assistant"
          className="glass-shell flex max-h-[min(640px,calc(100dvh-6rem))] w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-[var(--gtm-radius-panel,30px)] text-[var(--gtm-ink)] shadow-2xl sm:w-[420px]"
        >
          <header className="flex items-center justify-between gap-2 border-b border-[var(--gtm-hairline)] px-4 py-3">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[var(--gtm-obsidian)] text-white dark:text-slate-950">
                <Sparkles aria-hidden="true" className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold leading-tight">Assistant</p>
                {activeClientName && <p className="truncate text-[11px] text-[var(--gtm-muted)]">{activeClientName}</p>}
              </div>
              {mode && (
                <StatusPill tone={mode === "real" ? "done" : "waiting"} size="sm">
                  {mode === "real" ? "Claude" : "Practice mode"}
                </StatusPill>
              )}
            </div>
            <IconCircleButton icon={X} label="Close assistant" size="sm" onClick={() => setOpen(false)} />
          </header>

          <div className="flex items-center gap-1.5 overflow-x-auto border-b border-[var(--gtm-hairline)] px-3 py-2 [&::-webkit-scrollbar]:hidden">
            {QUICK_ACTIONS.map((act) => (
              <Button
                key={act.id}
                size="sm"
                variant={act.briefing ? "primary" : "secondary"}
                className="h-8 shrink-0 px-3"
                disabled={busy}
                onClick={() => void dispatchCommand(act.prompt, false, act.briefing)}
              >
                {act.label}
              </Button>
            ))}
          </div>

          <div ref={scrollRef} className="min-h-[220px] flex-1 space-y-3 overflow-y-auto px-4 py-3" aria-live="polite">
            {history.map((entry) => (
              <div key={entry.id} className={`flex flex-col gap-1.5 ${entry.role === "user" ? "items-end" : "items-start"}`}>
                <div
                  className={
                    entry.role === "user"
                      ? "max-w-[85%] rounded-[20px] rounded-br-md bg-[var(--gtm-obsidian)] px-3.5 py-2 text-[13px] leading-relaxed text-white dark:text-slate-950"
                      : "glass-card max-w-[92%] rounded-[20px] rounded-bl-md px-3.5 py-2 text-[13px] leading-relaxed text-[var(--gtm-ink)]"
                  }
                >
                  {entry.voice && <Mic aria-label="Voice" className="mr-1 inline h-3 w-3 opacity-80" />}
                  <span className="whitespace-pre-line">{entry.text}</span>
                </div>

                {entry.steps
                  ?.filter((st) => st.status !== "pending")
                  .map((st, idx) => (
                    <div key={`${entry.id}-st-${idx}`} className="w-[92%]">
                      <ToolResultCard step={st} />
                    </div>
                  ))}

                {entry.pending && (
                  <div className="w-[92%]">
                    <PendingCard
                      pending={entry.pending}
                      state={entry.pendingState ?? "open"}
                      busy={busy}
                      onConfirm={() => void resolvePending(entry.id, entry.pending!, true)}
                      onCancel={() => void resolvePending(entry.id, entry.pending!, false)}
                    />
                  </div>
                )}

                {entry.role === "assistant" && entry.navHint && (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-7 px-2.5 text-[11px]"
                    onClick={() => onNavigate(entry.navHint!.domain, entry.navHint!.subOption)}
                  >
                    Open in dashboard
                    <ArrowUpRight aria-hidden="true" className="h-3.5 w-3.5" />
                  </Button>
                )}
              </div>
            ))}

            {busy && (
              <div className="flex items-center gap-2 px-1 text-xs text-[var(--gtm-muted)]">
                <Loader2 aria-hidden="true" className="h-3.5 w-3.5 animate-spin" />
                <span>Working...</span>
              </div>
            )}
            {voiceNote && <p className="px-1 text-[11px] text-[var(--gtm-coral)]">{voiceNote}</p>}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void dispatchCommand(input, false);
            }}
            className="flex items-center gap-2 border-t border-[var(--gtm-hairline)] p-3"
          >
            <label htmlFor="assistant-input" className="sr-only">
              Ask the assistant
            </label>
            <input
              id="assistant-input"
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="e.g. approve item 12, pause jobs, my tasks today"
              className="h-11 min-w-0 flex-1 rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 text-[13px] text-[var(--gtm-ink)] placeholder:text-[var(--gtm-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--gtm-periwinkle)]"
            />
            <IconCircleButton
              icon={listening ? MicOff : Mic}
              label={listening ? "Stop voice input" : "Speak"}
              variant={listening ? "solid" : "outline"}
              onClick={() => void startListening()}
            />
            <IconCircleButton type="submit" icon={Send} label="Send" variant="solid" disabled={busy || !input.trim()} />
          </form>
        </section>
      )}

      <IconCircleButton
        icon={open ? X : Sparkles}
        label={open ? "Close assistant" : "Open assistant"}
        variant="solid"
        size="lg"
        badgeDot={history.some((e) => e.pending && e.pendingState === "open")}
        className="h-14 w-14 shadow-xl"
        onClick={() => setOpen((v) => !v)}
      />
    </div>
  );
}
