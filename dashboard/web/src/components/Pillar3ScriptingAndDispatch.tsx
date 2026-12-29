"use client";

import { useEffect, useState } from "react";
import { ClipboardCopy, Link2, MessageSquarePlus, RefreshCw, Save, Send, ShieldCheck, Wand2 } from "lucide-react";
import type { ApprovalItem, EntityProfile, QAOpportunity, QAOutcomeItem, SubstackDigest } from "@/lib/types";
import BrandLogo from "./BrandLogo";
import GlassSelect from "./GlassSelect";

interface Pillar3ScriptingAndDispatchProps {
  mode: "scripting" | "dispatch";
  approvals: ApprovalItem[];
  opportunities: QAOpportunity[];
  entities: EntityProfile[];
  digests: SubstackDigest[];
  outcomes: QAOutcomeItem[];
  busy: boolean;
  onRegenerateDraft: (
    approvalId: number,
    payload: { platform_preset?: string; angle: string; case_study_id?: string; cta_mode: string; tone_modifier: string }
  ) => Promise<void>;
  onSaveDraft: (approvalId: number, text: string) => Promise<void>;
  onGenerateVariations: (oppId: number) => Promise<Array<{ label: string; hook_style: string; reply_text: string }>>;
  onGenerateFollowup: (approvalId: number, opReply: string, bookingUrl: string) => Promise<{ followup_text: string }>;
  onApproveItem: (item: ApprovalItem, opts: { publishNow?: boolean; markPosted?: boolean }) => Promise<void>;
  onLogOutcome: (payload: {
    approval_id?: number;
    opportunity_id?: number | null;
    platform: string;
    outcome_stage: string;
    utm_link: string;
    notes: string;
  }) => Promise<void>;
  onGenerateDigest: (approvalIds: number[]) => Promise<void>;
  onCheckOpportunityReplies?: (oppId: number) => Promise<{ reachable: boolean; excerpt: string; note: string }>;
  onNotify: (kind: "ok" | "err", text: string) => void;
}

export default function Pillar3ScriptingAndDispatch({
  mode,
  approvals,
  entities,
  digests,
  outcomes,
  busy,
  onRegenerateDraft,
  onSaveDraft,
  onGenerateVariations,
  onGenerateFollowup,
  onApproveItem,
  onLogOutcome,
  onGenerateDigest,
  onCheckOpportunityReplies,
  onNotify,
}: Pillar3ScriptingAndDispatchProps) {
  const p3Items = approvals.filter((a) => a.pillar === "communities" || a.pillar === "pillar3_qa");
  const [selectedId, setSelectedId] = useState<number | null>(p3Items[0]?.id ?? null);
  const activeItem = p3Items.find((i) => i.id === selectedId) ?? p3Items[0] ?? null;

  const humble = entities.find((e) => e.id === "humble_solutions");
  const caseStudies = humble?.case_studies ?? [];

  const [angle, setAngle] = useState("Diagnostic Checklist");
  const [caseStudyId, setCaseStudyId] = useState(activeItem?.matched_case_study_id || "");
  const [platformPreset, setPlatformPreset] = useState(activeItem?.platform || "reddit");
  const [toneModifier, setToneModifier] = useState("default");
  const [ctaMode, setCtaMode] = useState("no_link");
  const [draftText, setDraftText] = useState("");
  const [variations, setVariations] = useState<Array<{ label: string; hook_style: string; reply_text: string }>>([]);

  const [opReply, setOpReply] = useState("Appreciate this breakdown. What does your staging audit look like?");
  const [utmSource, setUtmSource] = useState("reddit");
  const [utmEvent, setUtmEvent] = useState("humble-tech-amc-discovery");
  const [followupOut, setFollowupOut] = useState("");

  // Dispatch + Outcomes + Substack selection
  const [selectedDigestIds, setSelectedDigestIds] = useState<number[]>([]);
  const [outcomeNotes, setOutcomeNotes] = useState("");
  const [outcomeStage, setOutcomeStage] = useState("op_replied");

  useEffect(() => {
    if (activeItem) {
      setDraftText(activeItem.edited_text || activeItem.draft_text);
      setCaseStudyId(activeItem.matched_case_study_id || "");
      setPlatformPreset(activeItem.platform || "reddit");
      setUtmSource(activeItem.platform || "reddit");
    }
  }, [activeItem?.id, activeItem?.edited_text, activeItem?.draft_text]); // eslint-disable-line react-hooks/exhaustive-deps

  const baseHubUrl = humble?.website_url || "https://humblesolutions.example.com";
  const builtUtmUrl = `${baseHubUrl.replace(/\/$/, "")}/book/${utmEvent}?utm_source=${utmSource}&utm_medium=community&utm_pillar=pillar3&utm_campaign=qa_followup`;

  if (mode === "scripting") {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: Thread Selector */}
        <div className="lg:col-span-4 glass-shell rounded-[26px] p-4 space-y-3 max-h-[760px] overflow-y-auto">
          <div className="flex items-center justify-between px-1">
            <h2 className="font-semibold text-sm">Pick a Buyer Post ({p3Items.length})</h2>
            <BrandLogo brand="claude" size={16} bare />
          </div>
          {p3Items.length === 0 ? (
            <p className="text-xs text-slate-500 p-4 text-center">No drafts yet. Click Auto-Find Buyers in Step 2 to generate replies automatically.</p>
          ) : (
            p3Items.map((item) => {
              const selected = activeItem?.id === item.id;
              return (
                <div
                  key={item.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    setSelectedId(item.id);
                    setVariations([]);
                  }}
                  onKeyDown={(e) => e.key === "Enter" && setSelectedId(item.id)}
                  className={`cursor-pointer glass-card rounded-2xl p-3 space-y-1.5 transition ${
                    selected ? "ring-2 ring-[#0d0e12] dark:ring-white shadow-sm" : "hover:scale-[1.01]"
                  }`}
                >
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="inline-flex items-center gap-1.5 font-semibold">
                      <BrandLogo brand={item.platform} size={18} />
                      {item.channel_label || item.platform}
                    </span>
                    <span className="text-slate-500 dark:text-slate-400">{item.intent_score}/10</span>
                  </div>
                  <p className="text-xs font-semibold line-clamp-2">{item.title}</p>
                </div>
              );
            })
          )}
        </div>

        {/* Right: Claude Scripting Workbench */}
        <div className="lg:col-span-8 space-y-5">
          {!activeItem ? (
            <div className="glass-shell rounded-[26px] p-10 text-center text-xs text-slate-500">
              Select a qualified opportunity on the left to script or refine the reply.
            </div>
          ) : (
            <>
              <div className="glass-shell rounded-[26px] p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <BrandLogo brand={activeItem.platform} size={28} />
                    <div>
                      <h3 className="font-semibold text-sm">{activeItem.title}</h3>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        {activeItem.channel_label} · Status: {activeItem.status}
                      </p>
                    </div>
                  </div>
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                    <ShieldCheck className="h-3.5 w-3.5" /> {activeItem.safety_flags_json.join(" · ") || "Safety OK"}
                  </span>
                </div>

                <div className="glass-card rounded-2xl p-3.5 text-xs text-slate-600 dark:text-slate-300 leading-relaxed max-h-28 overflow-y-auto">
                  {activeItem.context_preview}
                </div>

                {/* Scripting Controls Grid */}
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
                  <GlassSelect
                    value={platformPreset}
                    onChange={setPlatformPreset}
                    ariaLabel="Platform preset"
                    options={[
                      { value: "reddit", label: "Reddit Peer Style", brand: "reddit" },
                      { value: "discord", label: "Discord 3-Line", brand: "discord" },
                      { value: "linkedin", label: "LinkedIn Value", brand: "linkedin" },
                      { value: "quora", label: "Quora Authority", brand: "quora" },
                      { value: "facebook", label: "FB Group Helper", brand: "facebook" },
                    ]}
                  />
                  <GlassSelect
                    value={angle}
                    onChange={setAngle}
                    ariaLabel="Value angle"
                    options={[
                      { value: "Diagnostic Checklist", label: "Angle: Diagnostic Steps" },
                      { value: "Tech AMC Stability", label: "Angle: Tech AMC SLA" },
                      { value: "Agency 20% Partner", label: "Angle: 20% Overflow Pod" },
                      { value: "SEO & CRO Conversion", label: "Angle: SEO & Speed" },
                    ]}
                  />
                  <GlassSelect
                    value={toneModifier}
                    onChange={setToneModifier}
                    ariaLabel="Tone modifier"
                    options={[
                      { value: "default", label: "Tone: Peer Founder" },
                      { value: "concise", label: "Tone: Concise" },
                      { value: "technical", label: "Tone: Deep Technical" },
                      { value: "conversational", label: "Tone: Conversational" },
                    ]}
                  />
                  <GlassSelect
                    value={caseStudyId}
                    onChange={setCaseStudyId}
                    ariaLabel="Case study proof"
                    options={[
                      { value: "", label: "Proof: Auto-Match KB" },
                      ...caseStudies.map((cs) => ({ value: cs.id, label: cs.title.slice(0, 32) })),
                    ]}
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <GlassSelect
                    value={ctaMode}
                    onChange={setCtaMode}
                    className="w-56"
                    options={[
                      { value: "no_link", label: "Links: Zero Links (Safest)" },
                      { value: "checklist_offer", label: "Links: Offer Free Checklist" },
                      { value: "soft_profile", label: "Links: Invite Reply Below" },
                    ]}
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    {activeItem.opportunity_id && (
                      <button
                        disabled={busy}
                        onClick={async () => setVariations(await onGenerateVariations(activeItem.opportunity_id!))}
                        className="h-10 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                      >
                        <Wand2 className="h-3.5 w-3.5 text-indigo-600" /> Try 3 Reply Styles
                      </button>
                    )}
                    <button
                      disabled={busy}
                      onClick={() =>
                        onRegenerateDraft(activeItem.id, {
                          platform_preset: platformPreset,
                          angle,
                          case_study_id: caseStudyId,
                          cta_mode: ctaMode,
                          tone_modifier: toneModifier,
                        })
                      }
                      className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} /> Rewrite Reply with AI
                    </button>
                  </div>
                </div>

                {variations.length > 0 && (
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    {variations.map((v) => (
                      <div key={v.label} className="glass-card rounded-2xl p-3 text-xs space-y-2 flex flex-col justify-between">
                        <div className="space-y-1">
                          <p className="font-semibold text-indigo-700 dark:text-indigo-300">{v.label}</p>
                          <p className="text-[11px] text-slate-600 dark:text-slate-300 whitespace-pre-wrap">{v.reply_text}</p>
                        </div>
                        <button
                          onClick={() => setDraftText(v.reply_text)}
                          className="h-8 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 text-[11px] font-semibold"
                        >
                          Use This Draft
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                <textarea
                  rows={7}
                  value={draftText}
                  onChange={(e) => setDraftText(e.target.value)}
                  className="w-full rounded-2xl border border-slate-200 dark:border-slate-700 bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100 p-3.5 text-sm leading-relaxed focus:outline-none"
                />

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] text-slate-500 dark:text-slate-400">
                    {draftText.trim().split(/\s+/).filter(Boolean).length} words · {draftText.length} chars
                  </span>
                  <div className="flex flex-wrap gap-2">
                    <button
                      disabled={busy}
                      onClick={() => onSaveDraft(activeItem.id, draftText)}
                      className="h-10 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                    >
                      <Save className="h-3.5 w-3.5" /> Save Edit
                    </button>
                    <button
                      disabled={busy}
                      onClick={() => {
                        navigator.clipboard?.writeText(draftText);
                        onApproveItem(activeItem, { publishNow: false });
                      }}
                      className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
                    >
                      <ClipboardCopy className="h-3.5 w-3.5" /> Approve & Copy
                    </button>
                  </div>
                </div>
              </div>

              {/* Step-2 Prospect Follow-Up Thread Scripter */}
              <div className="glass-shell rounded-[26px] p-5 space-y-3">
                <h3 className="font-semibold text-sm flex items-center gap-2">
                  <MessageSquarePlus className="h-4 w-4 text-indigo-500" /> Step-2 OP Follow-Up Scripter (After Prospect Replies)
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input
                    value={opReply}
                    onChange={(e) => setOpReply(e.target.value)}
                    placeholder="What did the OP reply?"
                    className="h-10 rounded-xl glass-card px-3 text-xs"
                  />
                  <GlassSelect
                    value={utmEvent}
                    onChange={setUtmEvent}
                    options={[
                      { value: "humble-tech-amc-discovery", label: "Booking: Tech / AMC Discovery" },
                      { value: "humble-marketing-growth-audit", label: "Booking: SEO / Marketing Audit" },
                    ]}
                  />
                </div>
                <div className="flex justify-end">
                  <button
                    disabled={busy}
                    onClick={async () => {
                      const res = await onGenerateFollowup(activeItem.id, opReply, builtUtmUrl);
                      setFollowupOut(res.followup_text);
                    }}
                    className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
                  >
                    Draft Step-2 Follow-Up
                  </button>
                </div>
                {followupOut && (
                  <div className="glass-card rounded-2xl p-3.5 text-xs space-y-2">
                    <p className="whitespace-pre-wrap">{followupOut}</p>
                    <button
                      onClick={() => {
                        navigator.clipboard?.writeText(followupOut);
                        onNotify("ok", "Copied Step-2 follow-up reply.");
                      }}
                      className="h-8 rounded-full glass-card px-3 text-[11px] font-semibold inline-flex items-center gap-1"
                    >
                      <ClipboardCopy className="h-3 w-3" /> Copy Follow-Up
                    </button>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    );
  }

  // mode === "dispatch" -> UTM Link Builder, Dispatch & Outcome Logger, Curated Weekly Substack
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: UTM Link Builder + Outcome Attribution Logger */}
        <div className="lg:col-span-5 space-y-5">
          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h2 className="font-semibold text-base flex items-center gap-2">
              <Link2 className="h-4 w-4 text-indigo-500" /> Community Bio & DM UTM Builder
            </h2>
            <div className="grid grid-cols-2 gap-2">
              <GlassSelect
                value={utmSource}
                onChange={setUtmSource}
                options={[
                  { value: "reddit", label: "Reddit", brand: "reddit" },
                  { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                  { value: "discord", label: "Discord", brand: "discord" },
                  { value: "quora", label: "Quora", brand: "quora" },
                  { value: "facebook", label: "FB Group", brand: "facebook" },
                  { value: "substack", label: "Substack", brand: "substack" },
                ]}
              />
              <GlassSelect
                value={utmEvent}
                onChange={setUtmEvent}
                options={[
                  { value: "humble-tech-amc-discovery", label: "Tech / AMC Discovery" },
                  { value: "humble-marketing-growth-audit", label: "SEO / Growth Audit" },
                ]}
              />
            </div>
            <div className="glass-card rounded-xl p-2.5 text-[11px] font-mono break-all text-indigo-700 dark:text-indigo-300">
              {builtUtmUrl}
            </div>
            <div className="flex justify-end">
              <button
                onClick={() => {
                  navigator.clipboard?.writeText(builtUtmUrl);
                  onNotify("ok", "Copied attributed Cal.com UTM link.");
                }}
                className="h-9 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-4 text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <ClipboardCopy className="h-3.5 w-3.5" /> Copy UTM Link
              </button>
            </div>
          </div>

          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <h3 className="font-semibold text-sm">Log Post-Publish Outcome</h3>
            <div className="grid grid-cols-2 gap-2">
              <GlassSelect
                value={outcomeStage}
                onChange={setOutcomeStage}
                options={[
                  { value: "posted", label: "Posted Live" },
                  { value: "op_replied", label: "OP Replied" },
                  { value: "dm_started", label: "DM Opened" },
                  { value: "call_booked", label: "Call Booked" },
                  { value: "won", label: "Deal Won" },
                ]}
              />
              <GlassSelect
                value={utmSource}
                onChange={setUtmSource}
                options={[
                  { value: "reddit", label: "Reddit", brand: "reddit" },
                  { value: "linkedin", label: "LinkedIn", brand: "linkedin" },
                  { value: "discord", label: "Discord", brand: "discord" },
                  { value: "quora", label: "Quora", brand: "quora" },
                ]}
              />
            </div>
            <input
              value={outcomeNotes}
              onChange={(e) => setOutcomeNotes(e.target.value)}
              placeholder="Outcome note (e.g. Agency founder asked for SLA PDF)"
              className="w-full h-10 rounded-xl glass-card px-3 text-xs"
            />
            <div className="flex flex-wrap items-center justify-end gap-2">
              {onCheckOpportunityReplies && activeItem?.opportunity_id && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    const res = await onCheckOpportunityReplies(activeItem.opportunity_id!);
                    onNotify("ok", res.note);
                  }}
                  className="h-10 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Check Thread Replies
                </button>
              )}
              <button
                disabled={busy}
                onClick={async () => {
                  await onLogOutcome({
                    approval_id: activeItem?.id,
                    opportunity_id: activeItem?.opportunity_id,
                    platform: utmSource,
                    outcome_stage: outcomeStage,
                    utm_link: builtUtmUrl,
                    notes: outcomeNotes || activeItem?.title || "",
                  });
                  setOutcomeNotes("");
                }}
                className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold inline-flex items-center gap-1.5"
              >
                <Send className="h-3.5 w-3.5" /> Record Outcome
              </button>
            </div>

            <div className="space-y-1.5 pt-1 max-h-48 overflow-y-auto">
              {outcomes.map((o) => (
                <div key={o.id} className="glass-card rounded-xl px-3 py-2 text-xs flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <BrandLogo brand={o.platform} size={18} />
                    <span className="truncate">{o.notes || o.outcome_stage}</span>
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 text-[10px] font-semibold shrink-0">
                    {o.outcome_stage}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Curated Weekly Substack Repurposer */}
        <div className="lg:col-span-7 space-y-5">
          <div className="glass-shell rounded-[26px] p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <BrandLogo brand="substack" size={28} />
                <div>
                  <h2 className="font-semibold text-base">Curated Weekly Substack Repurposer</h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Select winning Q/A answers below or compile automatically into a weekly newsletter issue.
                  </p>
                </div>
              </div>
              <button
                disabled={busy}
                onClick={() => onGenerateDigest(selectedDigestIds)}
                className="h-10 rounded-full bg-[#0d0e12] text-white dark:bg-white dark:text-slate-950 px-5 text-xs font-semibold"
              >
                {selectedDigestIds.length > 0 ? `Compile ${selectedDigestIds.length} Selected` : "Compile Top Answers"}
              </button>
            </div>

            <div className="space-y-1.5 max-h-44 overflow-y-auto pr-1">
              {p3Items.slice(0, 8).map((item) => {
                const checked = selectedDigestIds.includes(item.id);
                return (
                  <label key={item.id} className="glass-card rounded-xl px-3 py-2 text-xs flex items-center gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        setSelectedDigestIds((prev) =>
                          prev.includes(item.id) ? prev.filter((x) => x !== item.id) : [...prev, item.id]
                        )
                      }
                    />
                    <BrandLogo brand={item.platform} size={18} />
                    <span className="font-medium truncate flex-1">{item.title}</span>
                    <span className="text-[11px] text-slate-500">{item.intent_score}/10</span>
                  </label>
                );
              })}
            </div>
          </div>

          {digests.map((d) => (
            <div key={d.id} className="glass-shell rounded-[26px] p-5 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="font-semibold text-sm">{d.title}</h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Week {d.week_label} · {d.source_approval_ids.length} threads
                  </p>
                </div>
                <button
                  onClick={() => {
                    navigator.clipboard?.writeText(d.markdown_draft);
                    onNotify("ok", "Digest Markdown copied.");
                  }}
                  className="h-9 rounded-full glass-card px-4 text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <ClipboardCopy className="h-3.5 w-3.5" /> Copy Markdown
                </button>
              </div>
              <pre className="glass-card rounded-2xl p-4 text-xs whitespace-pre-wrap font-mono max-h-64 overflow-y-auto">
                {d.markdown_draft}
              </pre>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
