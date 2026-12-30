"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarCheck2, Check, Copy, ExternalLink, Inbox, MessageCircle, Plus, Send, TimerReset } from "lucide-react";
import {
  Button,
  DataTable,
  EmptyState,
  KanbanColumn,
  ModalForm,
  Panel,
  PillTabs,
  RowCard,
  StatusPill,
  TextField,
  type DataColumn,
} from "@/components/ui";
import inboundApi, { type InboundLeadItem, type LeadBoardColumn, type ServiceOption } from "./inboundApi";
import {
  INQUIRY_LABELS,
  Notice,
  SELECT_CLASS,
  SOURCE_LABELS,
  SlaBadge,
  TierBadge,
  copyToClipboard,
  errorText,
  formatReplySpeed,
  leadAvatar,
  timeAgo,
  waLinkUrl,
  type PushToast,
} from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
}

export default function InboundDeskTab({ clientId, toast, refreshKey, onChanged }: Props) {
  const [columns, setColumns] = useState<LeadBoardColumn[]>([]);
  const [services, setServices] = useState<ServiceOption[]>([]);
  const [viewMode, setViewMode] = useState<"board" | "table">("board");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [replyDraft, setReplyDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // WhatsApp lead logging modal
  const [waModalOpen, setWaModalOpen] = useState(false);
  const [waName, setWaName] = useState("");
  const [waPhone, setWaPhone] = useState("");
  const [waEmail, setWaEmail] = useState("");
  const [waCompany, setWaCompany] = useState("");
  const [waService, setWaService] = useState("");
  const [waInquiry, setWaInquiry] = useState("other");
  const [waMessage, setWaMessage] = useState("");

  // WhatsApp click-to-chat quick link helper modal
  const [waHelperOpen, setWaHelperOpen] = useState(false);
  const [helperPhone, setHelperPhone] = useState("");
  const [helperText, setHelperText] = useState("Hi, thanks for reaching out. A person on our team is reviewing your note now.");

  const load = useCallback(async () => {
    try {
      const [boardRes, settingsRes] = await Promise.all([
        inboundApi.board(clientId),
        inboundApi.settings(clientId).catch(() => null),
      ]);
      setColumns(boardRes.columns);
      if (settingsRes) {
        setServices(settingsRes.form_options.services);
      }
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const allLeads = useMemo(() => columns.flatMap((c) => c.items), [columns]);
  const filteredLeads = useMemo(
    () => (statusFilter === "all" ? allLeads : allLeads.filter((l) => l.status === statusFilter)),
    [allLeads, statusFilter],
  );

  const selectedLead = useMemo(() => {
    if (selectedId != null) {
      const hit = allLeads.find((l) => l.id === selectedId);
      if (hit) return hit;
    }
    return allLeads[0] ?? null;
  }, [allLeads, selectedId]);

  useEffect(() => {
    if (!selectedLead) {
      setReplyDraft("");
      return;
    }
    const rawDraft = selectedLead.draft_text || selectedLead.first_reply_text || "";
    if (rawDraft.startsWith("[HUMAN HANDOFF REQUIRED]")) {
      setReplyDraft("");
    } else {
      setReplyDraft(rawDraft);
    }
  }, [selectedLead]);

  const runAction = async (fn: () => Promise<unknown>, title: string, message?: string) => {
    setBusy(true);
    try {
      await fn();
      toast({ title, message, tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Action did not finish", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const handleLogWhatsApp = async () => {
    await runAction(async () => {
      const created = await inboundApi.logWhatsAppLead({
        entity_id: clientId,
        name: waName.trim(),
        phone: waPhone.trim(),
        email: waEmail.trim(),
        company: waCompany.trim(),
        service: waService,
        inquiry_type: waInquiry,
        message: waMessage.trim(),
      });
      setSelectedId(created.id);
      setWaModalOpen(false);
      setWaName("");
      setWaPhone("");
      setWaEmail("");
      setWaCompany("");
      setWaService("");
      setWaInquiry("other");
      setWaMessage("");
    }, "WhatsApp lead logged", "Gates and safety checks ran automatically.");
  };

  const helperUrl = waLinkUrl(helperPhone, helperText);
  const selectedWaUrl = selectedLead ? waLinkUrl(selectedLead.phone, replyDraft || selectedLead.wa_link) || selectedLead.wa_link : "";

  const tableColumns: DataColumn<InboundLeadItem>[] = [
    {
      key: "contact",
      header: "Lead",
      render: (l) => (
        <div>
          <p className="font-semibold text-[var(--gtm-ink)]">{l.contact_name || l.contact_email || l.phone || `Lead #${l.id}`}</p>
          <p className="text-[11px] text-[var(--gtm-muted)]">
            {l.company || "No company"} · {SOURCE_LABELS[l.source] ?? l.source}
          </p>
        </div>
      ),
    },
    {
      key: "tier",
      header: "Gate & Tier",
      render: (l) => <TierBadge tier={l.tier} mayAiSpeak={l.may_ai_speak} />,
    },
    {
      key: "sla",
      header: "Reply window",
      render: (l) => <SlaBadge lead={l} />,
    },
    {
      key: "owner",
      header: "Owner",
      hideOnMobile: true,
      render: (l) => (
        <span className="text-xs text-[var(--gtm-muted)]">
          {l.owner_name || "Unassigned"}
          {l.backup_name ? ` (backup: ${l.backup_name})` : ""}
        </span>
      ),
    },
    {
      key: "received",
      header: "Arrived",
      hideOnMobile: true,
      render: (l) => <span className="text-xs text-[var(--gtm-muted)]">{timeAgo(l.received_at)}</span>,
    },
  ];

  return (
    <div className="space-y-5">
      <Panel
        title="Inbound Desk"
        subtitle="Every website form, Gmail enquiry, Cal.com booking, and WhatsApp lead runs through the 3 gates first."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="ghost"
              icon={TimerReset}
              disabled={busy}
              onClick={() =>
                void runAction(async () => {
                  const res = await inboundApi.checkReplyWindows(clientId);
                  toast({
                    title: "Reply windows checked",
                    message: `Checked ${res.checked} lead(s): ${res.owner_alerts} owner alert(s), ${res.backup_alerts} backup escalation(s).`,
                    tone: res.owner_alerts || res.backup_alerts ? "waiting" : "done",
                  });
                }, "Timers updated")
              }
            >
              Check SLA timers
            </Button>
            <Button size="sm" variant="secondary" icon={MessageCircle} onClick={() => setWaHelperOpen(true)}>
              WhatsApp link helper
            </Button>
            <Button size="sm" icon={Plus} onClick={() => setWaModalOpen(true)}>
              Log WhatsApp lead
            </Button>
          </div>
        }
        center={
          <PillTabs
            label="Queue view"
            size="sm"
            active={viewMode}
            onChange={(id) => setViewMode(id as "board" | "table")}
            tabs={[
              { id: "board", label: "Board" },
              { id: "table", label: "List", count: allLeads.length },
            ]}
          />
        }
      >
        {error && <div className="mb-4"><Notice tone="warning">{error}</Notice></div>}

        {allLeads.length === 0 ? (
          <EmptyState
            icon={Inbox}
            title="No inbound leads yet"
            description="Leads from your website form, Gmail, Cal.com, and WhatsApp appear here with their gate results, draft replies, and reply timers."
            action={{ label: "Log a WhatsApp lead", onClick: () => setWaModalOpen(true) }}
          />
        ) : (
          <div className="space-y-5">
            {viewMode === "board" ? (
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
                {columns.map((col) => (
                  <KanbanColumn key={col.key} title={col.label} count={col.items.length} emptyText="No leads in this column">
                    {col.items.map((l) => {
                      const isOverdue = l.breached || l.escalation_stage === "backup_escalated";
                      const subParts = [
                        SOURCE_LABELS[l.source] ?? l.source,
                        l.tier === 1 ? "Tier 1 human only" : `Tier ${l.tier}`,
                        l.human_reply_at
                          ? `Replied ${formatReplySpeed(l.human_reply_minutes)}`
                          : l.waiting_minutes != null
                            ? `Waiting ${l.waiting_minutes}m / ${l.reply_window_minutes}m`
                            : "",
                      ].filter(Boolean);
                      return (
                        <RowCard
                          key={l.id}
                          id={String(l.id)}
                          title={`${l.contact_name || l.company || l.contact_email || l.phone}`}
                          subLine={subParts.join(" · ")}
                          avatar={leadAvatar(l)}
                          overdue={isOverdue}
                          onOpen={() => setSelectedId(l.id)}
                          className={selectedLead?.id === l.id ? "ring-2 ring-[var(--gtm-ink)]" : undefined}
                        />
                      );
                    })}
                  </KanbanColumn>
                ))}
              </div>
            ) : (
              <div className="space-y-3">
                <PillTabs
                  label="Status filter"
                  size="sm"
                  active={statusFilter}
                  onChange={setStatusFilter}
                  tabs={[
                    { id: "all", label: "All", count: allLeads.length },
                    { id: "new", label: "New" },
                    { id: "waiting", label: "Waiting on us" },
                    { id: "replied", label: "Replied" },
                    { id: "booked", label: "Booked" },
                  ]}
                />
                <DataTable
                  caption="Inbound leads queue"
                  columns={tableColumns}
                  rows={filteredLeads}
                  getRowId={(l) => String(l.id)}
                  onRowClick={(l) => setSelectedId(l.id)}
                />
              </div>
            )}
          </div>
        )}
      </Panel>

      {selectedLead && (
        <Panel
          dense
          title={selectedLead.contact_name || selectedLead.company || selectedLead.contact_email || `Lead #${selectedLead.id}`}
          subtitle={[
            selectedLead.company || "No company",
            SOURCE_LABELS[selectedLead.source] ?? selectedLead.source,
            selectedLead.service || "Service not chosen",
            INQUIRY_LABELS[selectedLead.inquiry_type] ?? selectedLead.inquiry_type,
            timeAgo(selectedLead.received_at),
          ].join(" · ")}
          actions={
            <div className="flex flex-wrap items-center gap-2">
              <TierBadge tier={selectedLead.tier} mayAiSpeak={selectedLead.may_ai_speak} />
              <SlaBadge lead={selectedLead} />
              {selectedLead.after_hours && <StatusPill tone="neutral" size="sm">After hours</StatusPill>}
            </div>
          }
        >
          <div className="grid gap-5 lg:grid-cols-12">
            {/* Left column: lead message + 3 gates */}
            <div className="space-y-4 lg:col-span-5">
              <div className="rounded-[22px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] p-4">
                <p className="text-xs font-semibold text-[var(--gtm-muted)]">Inbound message</p>
                <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-[var(--gtm-ink)]">
                  {selectedLead.message || "No message body recorded."}
                </p>
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--gtm-muted)]">
                  {selectedLead.contact_email && <span>Email: {selectedLead.contact_email}</span>}
                  {selectedLead.phone && <span>Phone: {selectedLead.phone}</span>}
                  {selectedLead.owner_name && <span>Owner: {selectedLead.owner_name}</span>}
                  {selectedLead.backup_name && <span>Backup: {selectedLead.backup_name}</span>}
                </div>
              </div>

              <div className="rounded-[22px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-4 space-y-2 text-xs">
                <p className="font-semibold text-[var(--gtm-ink)]">Gate 1 to 3 checks</p>
                {selectedLead.tier === 1 && (
                  <Notice tone="warning">
                    Tier 1 strategic lead. AI replies are blocked so a teammate answers personally.
                  </Notice>
                )}
                {!selectedLead.may_ai_speak && selectedLead.tier !== 1 && (
                  <Notice tone="warning">
                    Human-only rule triggered: {selectedLead.gate?.ai_block_reason || selectedLead.handoff_reason || "Person must reply."}
                  </Notice>
                )}
                {selectedLead.escalated_from_name && (
                  <Notice tone="warning">
                    Escalated from {selectedLead.escalated_from_name} to {selectedLead.owner_name} after missing two reply windows.
                  </Notice>
                )}
                <ul className="space-y-1 text-[var(--gtm-muted)]">
                  <li>
                    Dedup (Gate 1):{" "}
                    {selectedLead.gate?.dedup_matched
                      ? `Matched ${selectedLead.gate.matched_account || "existing account"} (${selectedLead.gate.audit_note || "kept owner"})`
                      : "New account"}
                  </li>
                  <li>
                    Tier signals (Gate 2):{" "}
                    {(selectedLead.gate?.tier_signals ?? []).join("; ") || `Tier ${selectedLead.tier}`}
                  </li>
                  <li>
                    First reply speed:{" "}
                    {selectedLead.first_reply_at
                      ? `${formatReplySpeed(selectedLead.first_reply_minutes)} (by ${selectedLead.first_reply_by || "team"})`
                      : "Waiting"}
                  </li>
                </ul>
              </div>
            </div>

            {/* Right column: draft preview + reply actions + WhatsApp helper */}
            <div className="space-y-4 lg:col-span-7">
              {selectedLead.held_because && selectedLead.held_because.length > 0 && (
                <div className="rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] px-4 py-2.5 text-xs text-[var(--gtm-muted)]">
                  <strong className="text-[var(--gtm-ink)]">Held in Inbox because:</strong>{" "}
                  {selectedLead.held_because.join(" · ")}
                </div>
              )}

              {(selectedLead.violations ?? []).length > 0 && (
                <div className="space-y-1">
                  {(selectedLead.violations ?? []).map((v, i) => (
                    <p key={`${v.code}-${i}`} className="text-xs text-[var(--gtm-ink)]">
                      <span className="font-semibold text-[var(--gtm-coral)]">Check:</span> {v.message}
                    </p>
                  ))}
                </div>
              )}

              <TextField
                label={selectedLead.may_ai_speak ? "First reply draft (safe rules checked)" : "Write a personal reply (AI blocked for this lead)"}
                multiline
                rows={6}
                value={replyDraft}
                onChange={(e) => setReplyDraft(e.target.value)}
                placeholder={
                  selectedLead.may_ai_speak
                    ? "Edit the safe draft before sending..."
                    : "Write a personal reply here (zero prices or dates are invented by AI)..."
                }
                hint={`Inbox status: ${selectedLead.inbox_status || "none"} · Automation level: ${selectedLead.automation_level || "L2"}`}
              />

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  icon={Send}
                  disabled={busy || (!replyDraft.trim() && !selectedLead.may_ai_speak)}
                  onClick={() =>
                    void runAction(
                      () => inboundApi.replyToLead(clientId, selectedLead.id, replyDraft, true, !selectedLead.may_ai_speak),
                      "Reply sent",
                      "Recorded human reply and updated the SLA timer.",
                    )
                  }
                >
                  Approve & send reply
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  icon={Check}
                  disabled={busy || Boolean(selectedLead.human_reply_at)}
                  onClick={() =>
                    void runAction(
                      () => inboundApi.markHumanReply(clientId, selectedLead.id),
                      "Marked replied by hand",
                    )
                  }
                >
                  Mark replied by hand
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  icon={CalendarCheck2}
                  disabled={busy || selectedLead.status === "booked"}
                  onClick={() =>
                    void runAction(
                      () => inboundApi.markBooked(clientId, selectedLead.id),
                      "Lead marked booked",
                    )
                  }
                >
                  Mark booked
                </Button>
                {selectedWaUrl && (
                  <a
                    href={selectedWaUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--gtm-hairline)] px-3.5 text-xs font-semibold text-[var(--gtm-ink)] hover:bg-[var(--gtm-glass-strong)]"
                  >
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                    Open WhatsApp chat
                  </a>
                )}
              </div>
            </div>
          </div>
        </Panel>
      )}

      {/* Modal: Log WhatsApp click-to-chat lead */}
      <ModalForm
        open={waModalOpen}
        onClose={() => setWaModalOpen(false)}
        title="Log WhatsApp lead"
        description="Log a WhatsApp enquiry by hand. It enters the same 3 gates, owner assignment, and reply-window timer."
        submitLabel="Log lead"
        submitDisabled={busy || !waName.trim() || waPhone.trim().length < 6 || !waMessage.trim()}
        onSubmit={() => void handleLogWhatsApp()}
      >
        <div className="space-y-3">
          <TextField label="Contact name" value={waName} onChange={(e) => setWaName(e.target.value)} placeholder="Maya Patel" />
          <TextField label="WhatsApp phone" value={waPhone} onChange={(e) => setWaPhone(e.target.value)} placeholder="+1 415 555 0192" />
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField label="Work email (optional)" value={waEmail} onChange={(e) => setWaEmail(e.target.value)} placeholder="maya@company.com" />
            <TextField label="Company (optional)" value={waCompany} onChange={(e) => setWaCompany(e.target.value)} placeholder="NorthStar Retail" />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">Service</label>
              <select className={SELECT_CLASS} value={waService} onChange={(e) => setWaService(e.target.value)}>
                <option value="">Choose service</option>
                {services.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]">What is this about?</label>
              <select className={SELECT_CLASS} value={waInquiry} onChange={(e) => setWaInquiry(e.target.value)}>
                {Object.entries(INQUIRY_LABELS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <TextField label="Message" multiline rows={3} value={waMessage} onChange={(e) => setWaMessage(e.target.value)} placeholder="What did they write on WhatsApp?" />
        </div>
      </ModalForm>

      {/* Modal: WhatsApp Click-to-Chat Link Helper */}
      <ModalForm
        open={waHelperOpen}
        onClose={() => setWaHelperOpen(false)}
        title="WhatsApp click-to-chat helper"
        description="Build a wa.me link with a pre-filled safe greeting for your website or quick handoff."
        submitLabel="Copy link"
        submitDisabled={!helperUrl}
        onSubmit={async () => {
          if (!helperUrl) return;
          const ok = await copyToClipboard(helperUrl);
          toast(ok ? { title: "WhatsApp link copied", tone: "done" } : { title: "Copy failed", tone: "waiting" });
          if (ok) setWaHelperOpen(false);
        }}
      >
        <div className="space-y-3">
          <TextField
            label="Phone number with country code"
            value={helperPhone}
            onChange={(e) => setHelperPhone(e.target.value)}
            placeholder="+1 415 555 0192"
          />
          <TextField
            label="Pre-filled message"
            multiline
            rows={3}
            value={helperText}
            onChange={(e) => setHelperText(e.target.value)}
          />
          {helperUrl && (
            <div className="rounded-2xl border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3 text-xs break-all">
              <p className="font-semibold text-[var(--gtm-ink)]">Generated link</p>
              <p className="mt-1 text-[var(--gtm-muted)]">{helperUrl}</p>
              <div className="mt-2 flex gap-2">
                <Button
                  size="sm"
                  variant="ghost"
                  icon={Copy}
                  onClick={() => void copyToClipboard(helperUrl).then((ok) => toast({ title: ok ? "Link copied" : "Could not copy", tone: ok ? "done" : "waiting" }))}
                >
                  Copy
                </Button>
                <a
                  href={helperUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-8 items-center gap-1 rounded-full border border-[var(--gtm-hairline)] px-3 text-xs font-semibold text-[var(--gtm-ink)]"
                >
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  Test in WhatsApp
                </a>
              </div>
            </div>
          )}
        </div>
      </ModalForm>
    </div>
  );
}
