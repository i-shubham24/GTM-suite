"use client";

import { useState } from "react";
import { CheckCircle2, Sparkles, X } from "lucide-react";
import GlassSelect from "./GlassSelect";

interface ClientSetupWizardModalProps {
  busy: boolean;
  onClose: () => void;
  onFinish: (payload: {
    name: string;
    tagline: string;
    website_url: string;
    primary_service: string;
    brand_tone: string;
    initial_handles: Array<{ platform: string; account_label: string; handle_or_url: string; publish_mode: string }>;
  }) => Promise<void>;
  onOpenConnections: () => void;
}

const STEPS = [
  "1. Profile",
  "2. Services & Pricing",
  "3. ICP & Regions",
  "4. Primary Account",
  "5. Connections",
];

export default function ClientSetupWizardModal({
  busy,
  onClose,
  onFinish,
  onOpenConnections,
}: ClientSetupWizardModalProps) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [website, setWebsite] = useState("https://");
  const [tagline, setTagline] = useState("");
  const [service, setService] = useState("Web Engineering, Tech AMC & Marketing Retainers");
  const [regions, setRegions] = useState("US, UK, CA, AU, EU");
  const [tone, setTone] = useState("Helpful, peer-to-peer, practical, zero-spam");
  const [platform, setPlatform] = useState("linkedin");
  const [handle, setHandle] = useState("");

  const handleSubmit = async () => {
    if (!name.trim()) return;
    await onFinish({
      name: name.trim(),
      tagline: `${tagline.trim() || service} (${regions})`,
      website_url: website.trim(),
      primary_service: service.trim(),
      brand_tone: tone.trim(),
      initial_handles: handle.trim()
        ? [{ platform, account_label: "Primary Handle", handle_or_url: handle.trim(), publish_mode: "copy_only" }]
        : [],
    });
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="glass-shell w-full max-w-xl rounded-[28px] p-6 space-y-5 shadow-2xl">
        <div className="flex items-center justify-between gap-2">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-300">
              Guided Client Setup Wizard
            </p>
            <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100">{STEPS[step]}</h2>
          </div>
          <button type="button" onClick={onClose} className="h-8 w-8 rounded-full icon-orb flex items-center justify-center">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex gap-1.5">
          {STEPS.map((lbl, idx) => (
            <button
              key={lbl}
              type="button"
              onClick={() => setStep(idx)}
              className={`flex-1 h-2 rounded-full transition ${
                idx <= step ? "bg-indigo-600 dark:bg-indigo-400" : "bg-slate-200 dark:bg-slate-800"
              }`}
              title={lbl}
            />
          ))}
        </div>

        {step === 0 && (
          <div className="space-y-3 text-xs">
            <label className="block space-y-1">
              <span className="font-semibold">Business / Client Name</span>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Humble Solutions"
                className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-semibold">Website URL</span>
              <input
                value={website}
                onChange={(e) => setWebsite(e.target.value)}
                className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-semibold">One-Line Tagline</span>
              <input
                value={tagline}
                onChange={(e) => setTagline(e.target.value)}
                placeholder="What do you help clients fix?"
                className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-3 text-xs">
            <label className="block space-y-1">
              <span className="font-semibold">Primary Services &amp; Pricing Model</span>
              <textarea
                rows={4}
                value={service}
                onChange={(e) => setService(e.target.value)}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-3"
              />
            </label>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-3 text-xs">
            <label className="block space-y-1">
              <span className="font-semibold">Target Regions</span>
              <input
                value={regions}
                onChange={(e) => setRegions(e.target.value)}
                className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
              />
            </label>
            <label className="block space-y-1">
              <span className="font-semibold">Brand Voice &amp; Reply Guardrails</span>
              <textarea
                rows={3}
                value={tone}
                onChange={(e) => setTone(e.target.value)}
                className="w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 p-3"
              />
            </label>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-3 text-xs">
            <p className="text-slate-600 dark:text-slate-300">Connect the first channel account for this workspace:</p>
            <GlassSelect
              value={platform}
              onChange={setPlatform}
              ariaLabel="Wizard primary channel"
              options={[
                { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                { value: "youtube", label: "YouTube", brand: "youtube" },
                { value: "upwork", label: "Upwork", brand: "upwork" },
                { value: "email", label: "Outbound Email", brand: "email" },
              ]}
            />
            <input
              value={handle}
              onChange={(e) => setHandle(e.target.value)}
              placeholder="@handle or URL"
              className="w-full h-10 rounded-xl border border-slate-200 dark:border-slate-700 bg-white/80 dark:bg-slate-900 px-3"
            />
          </div>
        )}

        {step === 4 && (
          <div className="glass-card rounded-2xl p-4 space-y-2 text-xs">
            <p className="font-semibold flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="h-4 w-4" /> Ready to create isolated workspace for {name || "Client"}
            </p>
            <p className="text-slate-600 dark:text-slate-300">
              Everything starts safely in Practice Mode. After saving, you can open Settings -&gt; Connections to plug in API keys one service at a time.
            </p>
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenConnections();
              }}
              className="h-8 px-3 rounded-full icon-orb text-xs font-semibold inline-flex items-center gap-1"
            >
              <Sparkles className="h-3.5 w-3.5" /> View Connections After
            </button>
          </div>
        )}

        <div className="flex items-center justify-between pt-2">
          <button
            type="button"
            disabled={step === 0}
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            className="h-9 px-4 rounded-full icon-orb text-xs font-semibold disabled:opacity-40"
          >
            Back
          </button>
          {step < STEPS.length - 1 ? (
            <button
              type="button"
              onClick={() => setStep((s) => Math.min(STEPS.length - 1, s + 1))}
              className="h-9 px-5 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-xs font-semibold"
            >
              Next Step
            </button>
          ) : (
            <button
              type="button"
              disabled={busy || !name.trim()}
              onClick={() => void handleSubmit()}
              className="h-9 px-5 rounded-full bg-emerald-600 text-white text-xs font-semibold disabled:opacity-50"
            >
              Create Isolated Client
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
