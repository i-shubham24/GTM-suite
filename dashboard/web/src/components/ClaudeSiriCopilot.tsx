"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, CheckCircle2, Loader2, Mic, MicOff, Send, Sparkles, Volume2, X, Zap } from "lucide-react";
import type { SwarmEventItem } from "./AgentChoreographyOverlay";

export interface AgentStepExecution {
  tool: string;
  status: "ok" | "skipped" | "error";
  summary: string;
}

export interface NavigationHint {
  domain: string;
  subOption: string;
}

export interface AgentCommandResponse {
  reply: string;
  mode: "claude_live" | "mock_agent";
  steps_executed: AgentStepExecution[];
  swarm_events: SwarmEventItem[];
  navigation_hint?: NavigationHint | null;
}

export interface ClaudeSiriCopilotProps {
  currentDomain: string;
  currentSubOption: string;
  activeClientName?: string;
  swarmActive?: boolean;
  onToggleSwarm?: () => void;
  onExecuteCommand: (payload: { message: string; voice_input: boolean }) => Promise<AgentCommandResponse>;
  onRunAutopilot: () => Promise<AgentCommandResponse>;
  onNavigate: (domain: string, subOption?: string) => void;
  onReloadAll: () => Promise<void>;
  onTriggerSwarm: (events: SwarmEventItem[]) => void;
}

interface ChatEntry {
  id: string;
  role: "user" | "assistant";
  text: string;
  voice?: boolean;
  toolsSummary?: string;
  steps?: AgentStepExecution[];
  navHint?: NavigationHint | null;
  swarmEvents?: SwarmEventItem[];
}

const AGENTIC_QUICK_ACTIONS: Array<{ id: string; label: string; prompt: string; isAutopilot?: boolean }> = [
  { id: "autopilot", label: "Full Autopilot", prompt: "autopilot", isAutopilot: true },
  { id: "find_buyers", label: "Find Live Buyers", prompt: "Auto find live buyers for web agency and Shopify SEO" },
  { id: "daily_plan", label: "Daily AI Plan", prompt: "Give me the daily strategy plan and keyword suggestions" },
  { id: "spy_hooks", label: "Spy & Hooks", prompt: "Decode competitor viral outliers and generate 3 YouTube hooks" },
  { id: "outbound", label: "Leads + GeM", prompt: "Enrich outbound prospects and evaluate GeM government tenders" },
  { id: "upwork", label: "Draft Upwork Bid", prompt: "Score Upwork Next.js and Shopify AMC listing and draft bid" },
  { id: "approve3", label: "Approve Top 3", prompt: "Approve top 3 pending items safely" },
];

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

export default function ClaudeSiriCopilot({
  activeClientName,
  swarmActive,
  onToggleSwarm,
  onExecuteCommand,
  onRunAutopilot,
  onNavigate,
  onReloadAll,
  onTriggerSwarm,
}: ClaudeSiriCopilotProps) {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [interimText, setInterimText] = useState("");
  const [voiceNote, setVoiceNote] = useState("");
  const [history, setHistory] = useState<ChatEntry[]>([
    {
      id: "welcome",
      role: "assistant",
      text: "Speak or type any command to operate the suite automatically.",
    },
  ]);

  const containerRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaChunksRef = useRef<Blob[]>([]);
  const transcriptBufferRef = useRef("");
  const scrollRef = useRef<HTMLDivElement>(null);

  // Close chatbot cleanly when clicking anywhere outside containerRef
  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent | TouchEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("touchstart", handleOutside);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("touchstart", handleOutside);
    };
  }, [open]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [history, open, busy]);

  async function dispatchCommand(text: string, voiceInput: boolean) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;

    setBusy(true);
    setVoiceNote("");
    setHistory((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", text: trimmed, voice: voiceInput },
    ]);
    setInput("");

    try {
      const lower = trimmed.toLowerCase();
      const res =
        lower === "autopilot" || lower === "run autopilot"
          ? await onRunAutopilot()
          : await onExecuteCommand({ message: trimmed, voice_input: voiceInput });

      if (res.swarm_events && res.swarm_events.length > 0) {
        onTriggerSwarm(res.swarm_events);
      } else if (res.navigation_hint) {
        onNavigate(res.navigation_hint.domain, res.navigation_hint.subOption);
      }

      const okTools = (res.steps_executed || [])
        .filter((s) => s.status === "ok")
        .map((s) => s.tool);

      setHistory((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: res.reply,
          toolsSummary: okTools.length > 0 ? `Executed: ${okTools.join(", ")}` : undefined,
          steps: res.steps_executed,
          navHint: res.navigation_hint,
          swarmEvents: res.swarm_events,
        },
      ]);
      await onReloadAll();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to run command";
      setHistory((prev) => [
        ...prev,
        { id: `err-${Date.now()}`, role: "assistant", text: `Error: ${msg}` },
      ]);
    } finally {
      setBusy(false);
    }
  }

  async function uploadAudioFallback(blob: Blob) {
    try {
      const form = new FormData();
      form.append("file", blob, "voice.webm");
      const res = await fetch("/api/agent/transcribe", {
        method: "POST",
        credentials: "include",
        body: form,
      });
      if (!res.ok) {
        setVoiceNote("Voice upload unavailable; type your command.");
        return;
      }
      const data = (await res.json()) as { text?: string; detail?: string };
      const transcript = (data.text || "").trim();
      if (transcript) {
        await dispatchCommand(transcript, true);
      } else if (data.detail) {
        setVoiceNote(data.detail);
      }
    } catch {
      setVoiceNote("Audio transcription unavailable; please type your command.");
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
          for (let i = 0; i < event.results.length; i += 1) {
            combined += event.results[i][0].transcript;
          }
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
          if (finalTranscript) {
            void dispatchCommand(finalTranscript, true);
          }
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
          if (blob.size > 0) {
            void uploadAudioFallback(blob);
          }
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
    <>
      <style>{`
        @keyframes gtmSiriSpinSlow {
          0% { transform: rotate(0deg) scale(1.04); }
          50% { transform: rotate(180deg) scale(1.12); }
          100% { transform: rotate(360deg) scale(1.04); }
        }
        @keyframes gtmSiriSpinReverse {
          0% { transform: rotate(360deg) scale(1.08); }
          50% { transform: rotate(180deg) scale(0.98); }
          100% { transform: rotate(0deg) scale(1.08); }
        }
        @keyframes gtmSiriVoiceRing {
          0% { transform: scale(0.94); opacity: 0.85; }
          100% { transform: scale(1.85); opacity: 0; }
        }
        @keyframes gtmSiriWaveBar {
          0%, 100% { transform: scaleY(0.35); opacity: 0.7; }
          50% { transform: scaleY(1); opacity: 1; }
        }
      `}</style>

      <div ref={containerRef} className="fixed bottom-5 right-5 z-50 flex flex-col items-end gap-3">
        {listening && (
          <div className="max-w-[300px] rounded-full border border-cyan-300/60 dark:border-fuchsia-400/50 bg-white/90 dark:bg-slate-900/90 backdrop-blur-2xl px-4 py-1.5 shadow-lg text-xs text-slate-800 dark:text-slate-100 flex items-center gap-2">
            <Volume2 className="h-3.5 w-3.5 text-cyan-500 animate-pulse shrink-0" />
            <span className="truncate">{interimText || "Listening..."}</span>
          </div>
        )}

        {/* Agentic AI & Swarm Chatbot Popup (Antigravity Charcoal in Dark Mode) */}
        {open && (
          <div className="w-[355px] sm:w-[404px] max-h-[540px] flex flex-col rounded-[26px] border border-white/75 dark:border-white/10 bg-white/95 dark:bg-[#141416]/96 backdrop-blur-2xl shadow-[0_24px_75px_-16px_rgba(15,23,42,0.22)] dark:shadow-[0_24px_70px_-14px_rgba(0,0,0,0.88)] overflow-hidden ios-sheet-enter">
            {/* Header with Client Badge + Swarm Control Button */}
            <div className="px-4 py-3 border-b border-slate-200/70 dark:border-white/10 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5 min-w-0">
                <span className="relative h-5 w-5 rounded-full overflow-hidden shrink-0 shadow-sm">
                  <span
                    className="absolute inset-0 bg-[conic-gradient(from_0deg,#22d3ee,#3b82f6,#ec4899,#8b5cf6,#34d399,#22d3ee)]"
                    style={{ animation: "gtmSiriSpinSlow 5s linear infinite" }}
                  />
                </span>
                <div className="min-w-0">
                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100 block leading-tight">
                    Agentic AI
                  </span>
                  {activeClientName && (
                    <span className="text-[10px] text-slate-500 dark:text-slate-400 truncate block">
                      {activeClientName}
                    </span>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (onToggleSwarm) {
                      onToggleSwarm();
                    }
                    if (!swarmActive) {
                      void dispatchCommand("autopilot", false);
                    }
                  }}
                  title="Run & Watch Page-Hopping AI Swarm"
                  className={`h-7 px-2.5 rounded-full text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer transition ${
                    swarmActive
                      ? "bg-gradient-to-r from-indigo-500 via-fuchsia-500 to-amber-500 text-white shadow-sm"
                      : "bg-slate-100 dark:bg-[#222226] text-slate-700 dark:text-slate-200 hover:brightness-110 border border-slate-200/70 dark:border-white/10"
                  }`}
                >
                  <Sparkles className="h-3 w-3" />
                  <span>{swarmActive ? "Swarm Live" : "Swarm"}</span>
                </button>
                <button
                  type="button"
                  aria-label="Close chat"
                  onClick={() => setOpen(false)}
                  className="h-7 w-7 rounded-full inline-flex items-center justify-center text-slate-500 hover:bg-slate-200/70 dark:hover:bg-[#222226] cursor-pointer"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* 1-Click Agentic AI Quick Actions */}
            <div className="px-3 py-2 border-b border-slate-200/50 dark:border-white/10 flex items-center gap-1.5 overflow-x-auto [&::-webkit-scrollbar]:hidden">
              {AGENTIC_QUICK_ACTIONS.map((act) => (
                <button
                  key={act.id}
                  type="button"
                  disabled={busy}
                  onClick={() => void dispatchCommand(act.prompt, false)}
                  className={`h-7 px-2.5 rounded-full text-[11px] font-semibold whitespace-nowrap inline-flex items-center gap-1 shrink-0 transition ${
                    act.isAutopilot
                      ? "bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950"
                      : "bg-slate-100 dark:bg-[#1e1e22] text-slate-700 dark:text-slate-200 border border-slate-200/60 dark:border-white/10 hover:brightness-105"
                  }`}
                >
                  {act.isAutopilot && <Zap className="h-3 w-3 text-amber-400 dark:text-amber-600" />}
                  <span>{act.label}</span>
                </button>
              ))}
            </div>

            {/* Message Thread */}
            <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-3 space-y-3 min-h-[200px] max-h-[320px]">
              {history.map((entry) => (
                <div
                  key={entry.id}
                  className={`flex flex-col gap-1.5 ${entry.role === "user" ? "items-end" : "items-start"}`}
                >
                  <div
                    className={`max-w-[90%] rounded-2xl px-3.5 py-2 text-xs leading-relaxed ${
                      entry.role === "user"
                        ? "bg-gradient-to-r from-indigo-600 to-violet-600 text-white"
                        : "bg-slate-100/90 dark:bg-[#1c1c20] text-slate-800 dark:text-slate-100 border border-transparent dark:border-white/5"
                    }`}
                  >
                    {entry.voice && <Mic className="inline h-3 w-3 mr-1 opacity-80" />}
                    <span>{entry.text}</span>
                  </div>

                  {entry.steps && entry.steps.length > 0 && (
                    <div className="flex flex-wrap gap-1 max-w-[92%]">
                      {entry.steps.map((st, idx) => (
                        <span
                          key={`${entry.id}-st-${idx}`}
                          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                            st.status === "ok"
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                          }`}
                        >
                          <CheckCircle2 className="h-2.5 w-2.5" />
                          <span>{st.tool.replace(/_/g, " ")}</span>
                        </span>
                      ))}
                    </div>
                  )}

                  {entry.role === "assistant" && (entry.navHint || (entry.swarmEvents && entry.swarmEvents.length > 0)) && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {entry.navHint && (
                        <button
                          type="button"
                          onClick={() => onNavigate(entry.navHint!.domain, entry.navHint!.subOption)}
                          className="h-6 px-2.5 rounded-full bg-slate-100 dark:bg-[#222226] text-[10px] font-semibold text-slate-700 dark:text-slate-200 inline-flex items-center gap-1 border border-slate-200/70 dark:border-white/10"
                        >
                          <span>Open Result</span>
                          <ArrowUpRight className="h-3 w-3" />
                        </button>
                      )}
                      {entry.swarmEvents && entry.swarmEvents.length > 0 && (
                        <button
                          type="button"
                          onClick={() => onTriggerSwarm(entry.swarmEvents!)}
                          className="h-6 px-2.5 rounded-full bg-indigo-500/15 text-[10px] font-semibold text-indigo-700 dark:text-indigo-300 inline-flex items-center gap-1"
                        >
                          <Sparkles className="h-3 w-3" />
                          <span>Replay Swarm</span>
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))}

              {busy && (
                <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 px-1">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-500" />
                  <span>Agentic AI running workflow...</span>
                </div>
              )}

              {voiceNote && (
                <p className="text-[11px] text-amber-700 dark:text-amber-300 px-1">{voiceNote}</p>
              )}
            </div>

            {/* Clean Composer: Input + Mic + Send */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void dispatchCommand(input, false);
              }}
              className="p-2.5 border-t border-slate-200/60 dark:border-white/10 flex items-center gap-1.5"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask AI or click a quick workflow above..."
                className="flex-1 h-9 rounded-full bg-slate-100/90 dark:bg-[#1e1e22] px-3.5 text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-cyan-400/50 border border-transparent dark:border-white/5"
              />
              <button
                type="button"
                onClick={() => void startListening()}
                aria-label={listening ? "Stop voice input" : "Speak command"}
                className={`h-9 w-9 rounded-full inline-flex items-center justify-center shrink-0 cursor-pointer ${
                  listening
                    ? "bg-gradient-to-tr from-rose-500 to-fuchsia-600 text-white"
                    : "bg-slate-100 dark:bg-[#222226] text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-[#2c2c31]"
                }`}
              >
                {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
              <button
                type="submit"
                disabled={busy || !input.trim()}
                aria-label="Send command"
                className="h-9 w-9 rounded-full bg-gradient-to-tr from-cyan-500 via-indigo-500 to-fuchsia-500 text-white inline-flex items-center justify-center disabled:opacity-45 cursor-pointer shrink-0 shadow-sm"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </form>
          </div>
        )}

        {/* Exact Apple Siri Glowing Iridescent Sphere Orb */}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-label="Open Siri AI Copilot"
          title="Siri AI Copilot"
          className="group relative h-14 w-14 sm:h-16 sm:w-16 rounded-full flex items-center justify-center cursor-pointer transition-transform duration-300 hover:scale-105 active:scale-95 focus:outline-none"
        >
          <span
            aria-hidden="true"
            className="pointer-events-none absolute -inset-1.5 rounded-full blur-md opacity-75 group-hover:opacity-100 transition-opacity bg-[conic-gradient(from_0deg,#22d3ee,#3b82f6,#ec4899,#8b5cf6,#34d399,#22d3ee)]"
            style={{ animation: "gtmSiriSpinSlow 6s linear infinite" }}
          />

          {(listening || busy) && (
            <>
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 rounded-full border-2 border-cyan-400"
                style={{ animation: "gtmSiriVoiceRing 1.2s ease-out infinite" }}
              />
              <span
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 rounded-full border-2 border-fuchsia-400"
                style={{ animation: "gtmSiriVoiceRing 1.2s ease-out 0.45s infinite" }}
              />
            </>
          )}

          <span className="relative h-14 w-14 rounded-full overflow-hidden backdrop-blur-2xl border border-white/60 shadow-[inset_0_2px_10px_rgba(255,255,255,0.65),0_10px_28px_-6px_rgba(79,70,229,0.55)] bg-slate-950/35">
            <span
              className="absolute -inset-2 rounded-full bg-[conic-gradient(from_45deg,rgba(34,211,238,0.92),rgba(59,130,246,0.85),rgba(236,72,153,0.92),rgba(139,92,246,0.85),rgba(34,211,238,0.92))] blur-[3px]"
              style={{ animation: `gtmSiriSpinSlow ${listening || busy ? "1.8s" : "5.5s"} linear infinite` }}
            />
            <span
              className="absolute -inset-1 rounded-full mix-blend-screen bg-[radial-gradient(circle_at_30%_30%,rgba(52,211,153,0.85),transparent_58%),radial-gradient(circle_at_72%_70%,rgba(244,63,94,0.85),transparent_55%),radial-gradient(circle_at_50%_50%,rgba(56,189,248,0.7),transparent_68%)] blur-[2px]"
              style={{ animation: `gtmSiriSpinReverse ${listening || busy ? "1.5s" : "4.2s"} ease-in-out infinite` }}
            />
            <span
              className="absolute inset-0 rounded-full"
              style={{
                background:
                  "radial-gradient(circle at 32% 24%, rgba(255,255,255,0.72) 0%, rgba(255,255,255,0.16) 28%, rgba(255,255,255,0) 62%)",
              }}
            />

            {(listening || busy) && (
              <span className="relative z-10 h-full w-full flex items-center justify-center gap-[3px]">
                {[0, 140, 280, 90].map((delay, idx) => (
                  <span
                    key={idx}
                    className="w-[3px] h-5 rounded-full bg-white shadow-[0_0_8px_rgba(255,255,255,0.9)]"
                    style={{ animation: `gtmSiriWaveBar 0.7s ease-in-out ${delay}ms infinite` }}
                  />
                ))}
              </span>
            )}
          </span>
        </button>
      </div>
    </>
  );
}
