"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarDays, Inbox, Mail, Send, UserPlus, Users } from "lucide-react";
import {
  Avatar,
  AvatarSelect,
  Button,
  EmptyState,
  ModalForm,
  Panel,
  PillNav,
  RowCard,
  StatusPill,
  TaskCard,
  ToastViewport,
  useToasts,
  type AvatarSelectOption,
} from "@/components/ui";

export interface TeamTodayPanelProps {
  clientId: string;
  onNavigate?: (tab: string) => void;
}

interface RoleDef {
  value: string;
  label: string;
}

interface Teammate {
  id: number;
  name: string;
  email: string;
  team_role: string;
  team_role_label: string;
  active: boolean;
  telegram_chat_id: string;
  telegram_user_id: string;
  gmail_address: string;
  timezone: string;
}

interface TodayTask {
  id: string;
  title: string;
  pillar: string;
  origin: string;
  score: number;
  priority: number;
  due_at: string | null;
  owner_id?: number | null;
  owner_name: string;
  overdue?: boolean;
  action_label: string;
  target_tab: string;
}

interface PersonalTodayResponse {
  entity_id: string;
  user_id: number | null;
  user_name: string;
  role: string;
  role_label: string;
  count: number;
  total_waiting: number;
  tasks: TodayTask[];
  people: Array<{ id: number; name: string; team_role: string }>;
}

interface TelegramLogItem {
  id: number;
  user_id: number | null;
  user_name: string;
  chat_id: string;
  kind: string;
  item_ref: string;
  text_preview: string;
  delivered_via: string;
  error: string;
  has_buttons: boolean;
  created_at: string | null;
}

type SectionId = "today" | "team" | "telegram";

const SECTION_ITEMS = [
  { id: "today", label: "Personal Today" },
  { id: "team", label: "Team & Mailboxes" },
  { id: "telegram", label: "Telegram Log" },
];

const DEFAULT_ROLES: RoleDef[] = [
  { value: "founder", label: "Founder / Lead" },
  { value: "sales", label: "Sales (Outbound + calls)" },
  { value: "freelance", label: "Freelance platforms" },
  { value: "content_communities", label: "Content & Communities" },
  { value: "ops_inbound", label: "Ops & Inbound" },
];

const FIELD_CLASS =
  "w-full rounded-full border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-4 py-2.5 text-sm text-[var(--gtm-ink)] placeholder:text-[var(--gtm-muted)] focus:outline-none focus:ring-2 focus:ring-[var(--gtm-ink)]/20";

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

function messageText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

function deliveryTone(via: string): "done" | "waiting" | "neutral" | "danger" {
  if (via === "telegram") return "done";
  if (via === "practice_log") return "neutral";
  if (via === "no_chat") return "waiting";
  return "danger";
}

function deliveryLabel(via: string): string {
  if (via === "telegram") return "Sent on Telegram";
  if (via === "practice_log") return "Practice log";
  if (via === "no_chat") return "Missing chat id";
  return "Send failed";
}

export default function TeamTodayPanel({ clientId, onNavigate }: TeamTodayPanelProps) {
  const [section, setSection] = useState<SectionId>("today");
  const [selectedPerson, setSelectedPerson] = useState<string>("all");
  const [today, setToday] = useState<PersonalTodayResponse | null>(null);
  const [members, setMembers] = useState<Teammate[]>([]);
  const [roles, setRoles] = useState<RoleDef[]>(DEFAULT_ROLES);
  const [telegramLog, setTelegramLog] = useState<TelegramLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  const [addOpen, setAddOpen] = useState(false);
  const [formName, setFormName] = useState("");
  const [formEmail, setFormEmail] = useState("");
  const [formRole, setFormRole] = useState("sales");
  const [formGmail, setFormGmail] = useState("");
  const [formChatId, setFormChatId] = useState("");
  const [formTimezone, setFormTimezone] = useState("Asia/Kolkata");

  const { toasts, push, dismiss } = useToasts(4500);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const userParam = selectedPerson !== "all" ? `&user_id=${encodeURIComponent(selectedPerson)}` : "";
      const [membersRes, todayRes, logRes] = await Promise.all([
        apiJson<{ roles: RoleDef[]; items: Teammate[] }>(`/api/team/members?entity_id=${encodeURIComponent(clientId)}`),
        apiJson<PersonalTodayResponse>(`/api/team/today?entity_id=${encodeURIComponent(clientId)}${userParam}`),
        apiJson<{ items: TelegramLogItem[] }>(`/api/team/telegram-log?entity_id=${encodeURIComponent(clientId)}&limit=25`),
      ]);
      setRoles(membersRes.roles.length ? membersRes.roles : DEFAULT_ROLES);
      setMembers(membersRes.items);
      setToday(todayRes);
      setTelegramLog(logRes.items);
    } catch (err) {
      push({ title: "Could not load team view", message: messageText(err), tone: "waiting" });
    } finally {
      setLoading(false);
    }
  }, [clientId, selectedPerson, push]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const personOptions: AvatarSelectOption[] = useMemo(() => {
    const activePeople = members.filter((m) => m.active);
    const allOption: AvatarSelectOption = {
      kind: "team",
      id: "all",
      name: "Whole team",
      subtitle: `${activePeople.length} active teammates`,
      members: activePeople.map((m) => ({ name: m.name })),
    };
    const peopleOptions: AvatarSelectOption[] = activePeople.map((m) => ({
      kind: "person",
      id: String(m.id),
      name: m.name,
      role: m.team_role_label || m.team_role,
    }));
    return [allOption, ...peopleOptions];
  }, [members]);

  const runJob = async (key: string, url: string, doneTitle: string, summaryFrom: (data: Record<string, unknown>) => string) => {
    setBusyAction(key);
    try {
      const res = await apiJson<Record<string, unknown>>(url, { method: "POST" });
      push({ title: doneTitle, message: summaryFrom(res), tone: "done" });
      await loadAll();
    } catch (err) {
      push({ title: "Action did not finish", message: messageText(err), tone: "waiting" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSeedPractice = () =>
    runJob("seed", "/api/team/seed-practice", "Practice team ready", (res) => {
      const items = Array.isArray(res.items) ? res.items.length : 5;
      return `Added ${items} practice teammates with mailboxes and Telegram chat ids.`;
    });

  const handleGmailIngest = () =>
    runJob(
      "gmail",
      `/api/team/gmail-ingest/run?entity_id=${encodeURIComponent(clientId)}`,
      "Gmail check finished",
      (res) => String(res.summary || "Checked teammate mailboxes."),
    );

  const handleCalendarSync = () =>
    runJob(
      "calendar",
      `/api/team/calendar-sync/run?entity_id=${encodeURIComponent(clientId)}`,
      "Calendar sync finished",
      (res) => String(res.summary || "Synced upcoming meetings."),
    );

  const handleSendDigests = () =>
    runJob(
      "digests",
      `/api/team/digests/run?entity_id=${encodeURIComponent(clientId)}`,
      "Morning digests sent",
      (res) => `Sent ${Number(res.sent ?? 0)} digest message(s).`,
    );

  const handleCreateMember = async () => {
    setBusyAction("save_member");
    try {
      await apiJson("/api/team/members", {
        method: "POST",
        body: JSON.stringify({
          name: formName.trim(),
          email: formEmail.trim(),
          team_role: formRole,
          gmail_address: (formGmail || formEmail).trim(),
          telegram_chat_id: formChatId.trim() || undefined,
          telegram_user_id: formChatId.trim() || undefined,
          mailbox_client_id: clientId,
          timezone: formTimezone.trim() || "Asia/Kolkata",
        }),
      });
      push({ title: "Teammate saved", message: `${formName.trim()} is ready for Today lists and Telegram alerts.`, tone: "done" });
      setAddOpen(false);
      setFormName("");
      setFormEmail("");
      setFormGmail("");
      setFormChatId("");
      await loadAll();
    } catch (err) {
      push({ title: "Could not save teammate", message: messageText(err), tone: "waiting" });
    } finally {
      setBusyAction(null);
    }
  };

  const toggleActive = async (member: Teammate) => {
    setBusyAction(`toggle-${member.id}`);
    try {
      await apiJson(`/api/team/members/${member.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !member.active }),
      });
      push({
        title: member.active ? "Teammate paused" : "Teammate active",
        message: `${member.name} updated.`,
        tone: "info",
      });
      await loadAll();
    } catch (err) {
      push({ title: "Update failed", message: messageText(err), tone: "waiting" });
    } finally {
      setBusyAction(null);
    }
  };

  const tasks = today?.tasks ?? [];
  const totalWaiting = today?.total_waiting ?? 0;

  return (
    <div className="space-y-5">
      <Panel
        title="Team Today"
        subtitle="Personal priority lists (max 15 items), mailbox ingestion, and Telegram approvals."
        center={
          <PillNav
            label="Team views"
            items={SECTION_ITEMS}
            active={section}
            onChange={(id) => setSection(id as SectionId)}
          />
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              icon={Mail}
              disabled={busyAction !== null || members.length === 0}
              onClick={() => void handleGmailIngest()}
            >
              {busyAction === "gmail" ? "Checking mail..." : "Check Gmail"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              icon={CalendarDays}
              disabled={busyAction !== null || members.length === 0}
              onClick={() => void handleCalendarSync()}
            >
              {busyAction === "calendar" ? "Syncing..." : "Sync calendar"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              icon={Send}
              disabled={busyAction !== null || members.length === 0}
              onClick={() => void handleSendDigests()}
            >
              {busyAction === "digests" ? "Sending..." : "Send digests"}
            </Button>
            <Button size="sm" icon={UserPlus} onClick={() => setAddOpen(true)}>
              Add teammate
            </Button>
          </div>
        }
      >
        {members.length === 0 && !loading ? (
          <EmptyState
            icon={Users}
            title="No teammates set up yet"
            description="Add your team so incoming leads, Gmail threads, and Telegram approval buttons route to the right person."
            steps={[
              "Load the 5 practice teammates or add your real team",
              "Run Check Gmail to sort alerts, replies, and new leads",
              "Review each person's top 15 Today items below",
            ]}
            action={{ label: "Load practice team", onClick: () => void handleSeedPractice() }}
            secondary={
              <Button variant="secondary" onClick={() => setAddOpen(true)}>
                Add teammate
              </Button>
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-[minmax(240px,320px)_1fr] sm:items-center">
            <AvatarSelect
              label="Viewing Today list for"
              options={personOptions}
              value={selectedPerson}
              onChange={setSelectedPerson}
            />
            <div className="flex flex-wrap items-center gap-2 sm:justify-end">
              <StatusPill tone={totalWaiting > 0 ? "waiting" : "done"}>
                {totalWaiting > 0 ? `${tasks.length} shown of ${totalWaiting} waiting` : "All caught up"}
              </StatusPill>
              {today?.role_label && <StatusPill tone="neutral">{today.role_label}</StatusPill>}
            </div>
          </div>
        )}
      </Panel>

      {section === "today" && members.length > 0 && (
        <Panel
          title={selectedPerson === "all" ? "Team priority list" : `${today?.user_name || "Personal"} Today list`}
          subtitle="Ordered by urgency and reply window, capped at 15 items per person."
          dense
          actions={
            onNavigate ? (
              <Button size="sm" variant="ghost" icon={Inbox} onClick={() => onNavigate("inbox")}>
                Open full Inbox
              </Button>
            ) : undefined
          }
        >
          {tasks.length === 0 ? (
            <EmptyState
              icon={Inbox}
              title="Nothing waiting right now"
              description="Pending approvals and open inbound leads assigned to this view will appear here."
              action={{ label: "Check Gmail now", onClick: () => void handleGmailIngest() }}
            />
          ) : (
            <div className="divide-y divide-[var(--gtm-hairline)]">
              {tasks.map((task) => (
                <TaskCard
                  key={task.id}
                  id={task.id}
                  title={task.title}
                  owner={{ name: task.owner_name || "Unassigned" }}
                  status="waiting"
                  emphasis={Boolean(task.overdue) || task.priority >= 9}
                  onOpen={() => onNavigate?.(task.target_tab)}
                  onMore={() => onNavigate?.(task.target_tab)}
                />
              ))}
            </div>
          )}
        </Panel>
      )}

      {section === "team" && members.length > 0 && (
        <Panel
          title="Teammates and connected mailboxes"
          subtitle="Each teammate gets their own Gmail check, Telegram approval buttons, and 08:30 local morning digest."
          dense
        >
          <ul className="space-y-2.5">
            {members.map((m) => (
              <RowCard
                key={m.id}
                id={String(m.id)}
                title={`${m.name} (${m.team_role_label || m.team_role})`}
                subLine={`${m.gmail_address || m.email} | ${m.telegram_chat_id ? `Telegram ${m.telegram_chat_id}` : "No Telegram chat"} | ${m.timezone}`}
                avatar={{ name: m.name }}
                overdue={!m.active || !m.telegram_chat_id}
                onOpen={() => setSelectedPerson(String(m.id))}
                menuItems={[
                  {
                    id: "view",
                    label: "View Today list",
                    onSelect: () => {
                      setSelectedPerson(String(m.id));
                      setSection("today");
                    },
                  },
                  {
                    id: "toggle",
                    label: m.active ? "Pause teammate" : "Activate teammate",
                    onSelect: () => void toggleActive(m),
                  },
                ]}
              />
            ))}
          </ul>
        </Panel>
      )}

      {section === "telegram" && (
        <Panel
          title="Telegram activity"
          subtitle="Signed approval cards, fix prompts, and 08:30 morning digests sent per person."
          dense
        >
          {telegramLog.length === 0 ? (
            <EmptyState
              icon={Send}
              title="No Telegram messages logged yet"
              description="Send morning digests or route an L2 item to see signed Telegram cards here."
              action={members.length > 0 ? { label: "Send digests now", onClick: () => void handleSendDigests() } : undefined}
            />
          ) : (
            <ul className="space-y-2.5">
              {telegramLog.map((entry) => (
                <li
                  key={entry.id}
                  className="glass-card flex flex-wrap items-start justify-between gap-3 rounded-[24px] p-4"
                >
                  <div className="flex min-w-0 flex-1 items-start gap-3">
                    <Avatar name={entry.user_name || "Team"} size="md" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-semibold text-[var(--gtm-ink)]">
                        {entry.user_name || "Teammate"} ({entry.kind})
                      </p>
                      <p className="mt-1 line-clamp-2 text-xs text-[var(--gtm-muted)]">
                        {entry.text_preview || entry.error || entry.item_ref}
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {entry.has_buttons && <StatusPill tone="neutral" size="sm">Signed buttons</StatusPill>}
                    <StatusPill tone={deliveryTone(entry.delivered_via)} size="sm">
                      {deliveryLabel(entry.delivered_via)}
                    </StatusPill>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}

      <ModalForm
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add teammate"
        description="Assign a role, mailbox, and Telegram chat id for personal Today lists and mobile approvals."
        submitLabel={busyAction === "save_member" ? "Saving..." : "Save teammate"}
        submitDisabled={busyAction === "save_member" || !formName.trim() || !formEmail.trim()}
        onSubmit={() => void handleCreateMember()}
      >
        <div className="space-y-1.5">
          <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]" htmlFor="team-name">
            Full name
          </label>
          <input
            id="team-name"
            data-autofocus
            className={FIELD_CLASS}
            value={formName}
            onChange={(e) => setFormName(e.target.value)}
            placeholder="Ravi Sharma"
          />
        </div>

        <div className="space-y-1.5">
          <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]" htmlFor="team-email">
            Work email
          </label>
          <input
            id="team-email"
            type="email"
            className={FIELD_CLASS}
            value={formEmail}
            onChange={(e) => setFormEmail(e.target.value)}
            placeholder="ravi@humblesolutions.com"
          />
        </div>

        <div className="space-y-1.5">
          <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]" htmlFor="team-role">
            Role
          </label>
          <select
            id="team-role"
            className={FIELD_CLASS}
            value={formRole}
            onChange={(e) => setFormRole(e.target.value)}
          >
            {roles.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1.5">
          <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]" htmlFor="team-gmail">
            Gmail address (optional, defaults to work email)
          </label>
          <input
            id="team-gmail"
            type="email"
            className={FIELD_CLASS}
            value={formGmail}
            onChange={(e) => setFormGmail(e.target.value)}
            placeholder="ravi@humblesolutions.com"
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]" htmlFor="team-tg">
              Telegram chat id
            </label>
            <input
              id="team-tg"
              className={FIELD_CLASS}
              value={formChatId}
              onChange={(e) => setFormChatId(e.target.value)}
              placeholder="900002"
            />
          </div>
          <div className="space-y-1.5">
            <label className="block px-1 text-xs font-medium text-[var(--gtm-muted)]" htmlFor="team-tz">
              Time zone
            </label>
            <input
              id="team-tz"
              className={FIELD_CLASS}
              value={formTimezone}
              onChange={(e) => setFormTimezone(e.target.value)}
              placeholder="Asia/Kolkata"
            />
          </div>
        </div>
      </ModalForm>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
