"use client";

import { useState } from "react";
import { CheckCircle2, Sparkles } from "lucide-react";
import { Button, ModalForm, PillTabs, StatusPill, TextField, FIELD_SURFACE } from "@/components/ui";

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
  "Profile",
  "Services and pricing",
  "Target regions",
  "Primary account",
  "Connections",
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
    <ModalForm
      open
      onClose={onClose}
      title={STEPS[step]}
      description="Set up an isolated client workspace and its first channel."
      width={640}
      cancelLabel="Close setup"
      submitLabel={step < STEPS.length - 1 ? "Next step" : "Create isolated client"}
      submitDisabled={step === STEPS.length - 1 && (busy || !name.trim())}
      onSubmit={() => {
        if (step < STEPS.length - 1) setStep((s) => Math.min(STEPS.length - 1, s + 1));
        else void handleSubmit();
      }}
    >
      <div
        className="space-y-4"
        onKeyDown={(event) => {
          if (event.key === "Enter" && event.target instanceof HTMLInputElement) event.preventDefault();
        }}
      >
        <PillTabs
          label="Client setup steps"
          active={String(step)}
          onChange={(value) => setStep(Number(value))}
          size="sm"
          className="max-w-full overflow-x-auto"
          tabs={STEPS.map((label, index) => ({ id: String(index), label }))}
        />

        {step > 0 && (
          <Button size="sm" variant="secondary" onClick={() => setStep((s) => Math.max(0, s - 1))}>
            Back
          </Button>
        )}

        {step === 0 && (
          <div className="space-y-4">
            <TextField
              label="Business or client name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Humble Solutions"
            />
            <TextField label="Website URL" value={website} onChange={(e) => setWebsite(e.target.value)} />
            <TextField
              label="One-line tagline"
              value={tagline}
              onChange={(e) => setTagline(e.target.value)}
              placeholder="What do you help clients fix?"
            />
          </div>
        )}

        {step === 1 && (
          <TextField
            multiline
            label="Primary services and pricing model"
            rows={4}
            value={service}
            onChange={(e) => setService(e.target.value)}
          />
        )}

        {step === 2 && (
          <div className="space-y-4">
            <TextField label="Target regions" value={regions} onChange={(e) => setRegions(e.target.value)} />
            <TextField
              multiline
              label="Brand voice and reply guardrails"
              rows={3}
              value={tone}
              onChange={(e) => setTone(e.target.value)}
            />
          </div>
        )}

        {step === 3 && (
          <div className="space-y-4">
            <p className="text-sm text-[var(--gtm-muted)]">Connect the first channel account for this workspace:</p>
            <label className="space-y-1.5 text-xs text-[var(--gtm-muted)]">
              <span className="block px-1 font-medium">Primary channel</span>
              <select
                value={platform}
                onChange={(e) => setPlatform(e.target.value)}
                aria-label="Wizard primary channel"
                className={`${FIELD_SURFACE} h-12 rounded-full px-5`}
              >
                <option value="linkedin">LinkedIn</option>
                <option value="youtube">YouTube</option>
                <option value="upwork">Upwork</option>
                <option value="email">Outbound Email</option>
              </select>
            </label>
            <TextField
              label="Handle or URL"
              value={handle}
              onChange={(e) => setHandle(e.target.value)}
              placeholder="@handle or URL"
            />
          </div>
        )}

        {step === 4 && (
          <div className="rounded-[var(--gtm-radius-card,24px)] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-5">
            <div className="flex items-start gap-3">
              <StatusPill tone="done"><CheckCircle2 className="h-3.5 w-3.5" /> Ready</StatusPill>
              <p className="text-sm font-semibold text-[var(--gtm-ink)]">
                Ready to create an isolated workspace for {name || "Client"}
              </p>
            </div>
            <p className="mt-4 text-sm text-[var(--gtm-muted)]">
              Everything starts safely in Practice Mode. After saving, open Settings and Connections to add API keys one service at a time.
            </p>
            <Button
              className="mt-5"
              variant="secondary"
              icon={Sparkles}
              onClick={() => {
                onClose();
                onOpenConnections();
              }}
            >
              View connections after setup
            </Button>
          </div>
        )}
      </div>
    </ModalForm>
  );
}
