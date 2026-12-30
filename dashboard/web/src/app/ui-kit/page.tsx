"use client";

import { useMemo, useState } from "react";
import {
  Bell,
  CalendarDays,
  Eye,
  Mail,
  Moon,
  Plus,
  Search,
  Share,
  Sun,
  Telescope,
} from "lucide-react";
import "@/styles/theme-light.css";
import LeftRail from "@/components/LeftRail";
import BrandLogo from "@/components/BrandLogo";
import type { DomainId } from "@/lib/navigation";
import { useThemeMode } from "@/lib/useTheme";
import {
  AccountPicker,
  AppHeader,
  Avatar,
  AvatarSelect,
  AvatarStack,
  Button,
  Card,
  ComposerBlock,
  DataTable,
  EmptyState,
  HalfDonutGauge,
  IconCircleButton,
  KanbanColumn,
  ModalForm,
  Panel,
  PillTabs,
  PreviewCard,
  RowCard,
  StatusPill,
  TextField,
  ToastViewport,
  WorkflowBoard,
  useToasts,
  type AvatarSelectOption,
  type ComposerAccount,
  type ConnectorLink,
  type DataColumn,
  type Platform,
  type TeamMember,
  type Tile,
  type WorkflowStep,
} from "@/components/ui";

/* ------------------------------------------------------------------ */
/* Sample content (no network calls)                                    */
/* ------------------------------------------------------------------ */

const PEOPLE = {
  aarav: { name: "Aarav Mehta" },
  priya: { name: "Priya Shah" },
  rohan: { name: "Rohan Das" },
  neha: { name: "Neha Kapoor" },
  vikram: { name: "Vikram Rao" },
  finder: { name: "Finder helper", initials: "FH" },
  scorer: { name: "Scoring helper", initials: "SH" },
  writer: { name: "Writing helper", initials: "WH" },
};

const TEAM: TeamMember[] = [
  { ...PEOPLE.aarav, count: 2, tone: "periwinkle" },
  { ...PEOPLE.priya, count: 3, tone: "periwinkle" },
  { ...PEOPLE.rohan, count: 2, tone: "coral" },
  { ...PEOPLE.neha, count: 1, tone: "coral" },
  { ...PEOPLE.vikram },
  { ...PEOPLE.finder, count: 1, tone: "coral" },
  { ...PEOPLE.scorer },
  { ...PEOPLE.writer },
];

const STEPS: WorkflowStep[] = [
  {
    id: "find",
    label: "Find",
    tasks: [
      { id: "t1", title: "Scan Reddit for buyer questions", owner: PEOPLE.finder, status: "done", showCalendar: true },
      { id: "t2", title: "Pull new Quora threads", owner: PEOPLE.finder, status: "done", showCalendar: true },
      { id: "t3", title: "Watch founder Discord channels", owner: PEOPLE.aarav, status: "waiting" },
    ],
  },
  {
    id: "check",
    label: "Check",
    tasks: [
      { id: "t1", title: "Score buyer intent from 1 to 10", owner: PEOPLE.scorer, status: "done" },
      { id: "t2", title: "Drop pure coding questions", owner: PEOPLE.scorer, status: "done" },
      { id: "t3", title: "Check the do not offer list", owner: PEOPLE.priya, status: "scheduled" },
    ],
  },
  {
    id: "write",
    label: "Write",
    tasks: [
      { id: "t1", title: "Draft a helpful answer in brand voice", owner: PEOPLE.writer, status: "waiting", emphasis: true },
      { id: "t2", title: "Add one matching case study", owner: PEOPLE.neha, status: "waiting", emphasis: true },
      { id: "t3", title: "Write a short follow up reply", status: "todo" },
    ],
  },
  {
    id: "approve",
    label: "Approve",
    tasks: [
      { id: "t1", title: "Review 7 answers in the Inbox", owner: PEOPLE.rohan, status: "waiting", emphasis: true },
      { id: "t2", title: "Approve the r/startups reply", status: "todo" },
    ],
  },
  {
    id: "send",
    label: "Send",
    tasks: [
      { id: "t1", title: "Post answer on Reddit", owner: PEOPLE.priya, status: "scheduled" },
      { id: "t2", title: "Reply on the Quora thread", owner: PEOPLE.priya, status: "scheduled" },
    ],
  },
  {
    id: "track",
    label: "Track",
    tasks: [
      { id: "t1", title: "Watch replies and upvotes", status: "todo" },
      { id: "t2", title: "Log new leads to Deals", status: "todo" },
    ],
  },
  {
    id: "learn",
    label: "Learn",
    tasks: [{ id: "t1", title: "Weekly note: what got replies", owner: PEOPLE.vikram, status: "scheduled" }],
  },
];

const CONNECTORS: ConnectorLink[] = [
  { from: "find:t1", to: "check:t1", tone: "done" },
  { from: "find:t2", to: "check:t2", tone: "done" },
  { from: "find:t3", to: "check:t3", tone: "blocked" },
  { from: "check:t1", to: "write:t1", tone: "done" },
  { from: "check:t2", to: "write:t2", tone: "done" },
  { from: "write:t1", to: "approve:t1", tone: "blocked" },
  { from: "write:t2", to: "approve:t1", tone: "blocked" },
  { from: "approve:t1", to: "send:t1", tone: "blocked" },
  { from: "approve:t1", to: "send:t2", tone: "blocked" },
  { from: "send:t1", to: "track:t1", tone: "blocked" },
  { from: "send:t2", to: "track:t2", tone: "blocked" },
  { from: "track:t1", to: "learn:t1", tone: "blocked" },
  { from: "learn:t1", to: "tile:review", tone: "done" },
];

const TILES: Tile[] = [
  { id: "review", label: "Review answers" },
  { id: "scores", label: "Fix low scores" },
  { id: "source", label: "Add a new source" },
  { id: "comments", label: "Reply to comments" },
  { id: "watchlist", label: "Update watchlist" },
  { id: "report", label: "Weekly report" },
];

interface InboxRow {
  id: string;
  subject: string;
  status: "Sent" | "Scheduled";
  scheduled: string;
  sent: string;
  assignee: string;
}

const INBOX_ROWS: InboxRow[] = [
  { id: "r1", subject: "Answer: best CRM for a 5 person agency", status: "Sent", scheduled: "Dec 29, 10:00", sent: "Dec 29, 10:02", assignee: "Priya Shah" },
  { id: "r2", subject: "Reply: how to find Upwork clients", status: "Scheduled", scheduled: "Dec 30, 18:00", sent: "Not yet", assignee: "Rohan Das" },
  { id: "r3", subject: "Answer: outsourcing QA for a SaaS", status: "Sent", scheduled: "Dec 28, 16:30", sent: "Dec 28, 16:31", assignee: "Neha Kapoor" },
  { id: "r4", subject: "Reply: cold email that gets replies", status: "Scheduled", scheduled: "Dec 31, 09:15", sent: "Not yet", assignee: "Aarav Mehta" },
];

const INBOX_COLUMNS: DataColumn<InboxRow>[] = [
  { key: "subject", header: "Item", render: (r) => <span className="font-medium">{r.subject}</span> },
  {
    key: "status",
    header: "Status",
    render: (r) => <StatusPill tone={r.status === "Sent" ? "done" : "waiting"}>{r.status}</StatusPill>,
  },
  { key: "scheduled", header: "Scheduled for", hideOnMobile: true },
  { key: "sent", header: "Sent at", hideOnMobile: true },
  {
    key: "assignee",
    header: "Assigned to",
    hideOnMobile: true,
    render: (r) => (
      <span className="inline-flex items-center gap-2">
        <Avatar name={r.assignee} size="xs" decorative />
        {r.assignee}
      </span>
    ),
  },
];

const KANBAN = {
  new: [
    { id: "k1", title: "Northwind Studio", subLine: "waiting 22 min", avatar: { name: "Northwind Studio" } },
    { id: "k2", title: "Brightpath Tutors", subLine: "waiting 10 min", avatar: { name: "Brightpath Tutors" } },
    { id: "k3", title: "Kestrel Labs", subLine: "waiting 2 h 5 min", avatar: { name: "Kestrel Labs" }, overdue: true },
  ],
  progress: [
    { id: "k4", title: "Orbit Retail", subLine: "in stage 3 days", avatar: { name: "Orbit Retail" } },
    { id: "k5", title: "Lumen Health", subLine: "first reply in 28 min", avatar: { name: "Lumen Health" } },
  ],
  done: [{ id: "k6", title: "Harbor Logistics", subLine: "won on Dec 27", avatar: { name: "Harbor Logistics" } }],
};

const OWNER_OPTIONS: AvatarSelectOption[] = [
  { kind: "person", id: "aarav", name: "Aarav Mehta", role: "Communities lead" },
  { kind: "person", id: "priya", name: "Priya Shah", role: "Content writer" },
  { kind: "person", id: "rohan", name: "Rohan Das", role: "Reviewer" },
];

const TEAM_OPTIONS: AvatarSelectOption[] = [
  { kind: "team", id: "a", name: "Team A", subtitle: "Communities team", members: [PEOPLE.aarav, PEOPLE.priya, PEOPLE.rohan] },
  { kind: "team", id: "b", name: "Team B", subtitle: "Outbound team", members: [PEOPLE.neha, PEOPLE.vikram] },
  {
    kind: "team",
    id: "c",
    name: "Team C",
    subtitle: "Content team",
    members: [PEOPLE.priya, PEOPLE.neha, PEOPLE.vikram, PEOPLE.aarav, PEOPLE.rohan],
  },
];

const ACCOUNTS: ComposerAccount[] = [
  { id: "hs-li", name: "Humble Solutions", platform: "linkedin", group: "Humble Solutions" },
  { id: "hs-x", name: "Humble Solutions", platform: "x", group: "Humble Solutions" },
  { id: "hs-ig", name: "Humble Solutions", platform: "instagram", group: "Humble Solutions" },
  { id: "ax-li", name: "AssignXperts", platform: "linkedin", group: "AssignXperts" },
  { id: "ax-x", name: "AssignXperts", platform: "x", group: "AssignXperts" },
  { id: "ax-ig", name: "AssignXperts", platform: "instagram", group: "AssignXperts" },
];

const PILLAR_NAV = [
  { id: "today", label: "Today" },
  { id: "inbox", label: "Inbox" },
  { id: "pillars", label: "Pillars" },
  { id: "deals", label: "Deals" },
  { id: "content", label: "Content" },
  { id: "reports", label: "Reports" },
  { id: "settings", label: "Settings" },
];

/* ------------------------------------------------------------------ */

function SectionLabel({ children }: { children: string }) {
  return <h2 className="px-1 pt-4 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--gtm-muted)]">{children}</h2>;
}

function SubLabel({ children }: { children: string }) {
  return <p className="mb-2 text-xs font-medium text-[var(--gtm-muted)]">{children}</p>;
}

export default function UiKitPage() {
  const { darkMode, toggleTheme } = useThemeMode();
  const [railExpanded, setRailExpanded] = useState(false);
  const [domain, setDomain] = useState<DomainId>("qa_websites");
  const [subOption, setSubOption] = useState("");
  const [nav, setNav] = useState("pillars");
  const [tile, setTile] = useState("review");
  const [starred, setStarred] = useState<Set<string>>(() => new Set(["r1"]));
  const [dealTab, setDealTab] = useState("all");
  const [modalOpen, setModalOpen] = useState(false);
  const [watchName, setWatchName] = useState("Agency owners asking for CRM help");
  const [owner, setOwner] = useState<string | null>("aarav");
  const [team, setTeam] = useState<string | null>("a");
  const [keywords, setKeywords] = useState("crm for agency, outsource qa, find clients");
  const [notes, setNotes] = useState("");
  const [picked, setPicked] = useState<string[]>(["hs-li", "hs-x", "hs-ig"]);
  const [post, setPost] = useState(
    "Most small agencies lose leads in the gap between the first reply and the first call.\n\nHere is the 3 step follow up we use: reply within an hour, share one relevant case study, then offer two time slots.",
  );
  const [thread, setThread] = useState("Want the template? Comment below and we will send it over.");
  const { toasts, push, dismiss } = useToasts();

  const pickedAccounts = useMemo(() => ACCOUNTS.filter((a) => picked.includes(a.id)), [picked]);
  const pickedPlatforms = useMemo<Platform[]>(() => pickedAccounts.map((a) => a.platform), [pickedAccounts]);

  const toggleStar = (id: string) =>
    setStarred((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const panelActions = (what: string) => (
    <>
      <IconCircleButton icon={Plus} label={`Add to ${what}`} onClick={() => push({ title: `Add to ${what}`, message: "Sample only. Nothing was saved.", tone: "info" })} />
      <IconCircleButton icon={Share} label={`Share ${what}`} />
      <IconCircleButton icon={CalendarDays} label={`Open ${what} calendar`} />
    </>
  );

  return (
    <>
      <LeftRail
        activeDomain={domain}
        activeSubOption={subOption}
        onSelectDomain={(d, s) => {
          setDomain(d);
          setSubOption(s ?? "");
        }}
        pendingCount={7}
        darkMode={darkMode}
        onToggleTheme={toggleTheme}
        expanded={railExpanded}
        onToggleExpanded={() => setRailExpanded((v) => !v)}
        activeClientName="UI kit preview"
      />

      <div className="min-h-screen pl-[72px] pr-2.5 py-4 pb-32 sm:pl-[82px] sm:pr-6">
        <div className="mx-auto max-w-[1440px] space-y-7">
          {/* Header */}
          <AppHeader
            brand={
              <>
                <BrandLogo brand="gtm_suite" size={34} label="GTM Suite" />
                <span className="text-xl font-semibold tracking-tight text-[var(--gtm-ink)]">gtm suite</span>
              </>
            }
            nav={{ items: PILLAR_NAV, active: nav, onChange: setNav, label: "Sections" }}
            actions={
              <>
                <IconCircleButton icon={Search} label="Search" variant="filled" size="lg" />
                <IconCircleButton icon={Mail} label="Messages, 2 new" variant="filled" size="lg" badgeDot />
                <IconCircleButton icon={Bell} label="Alerts, 3 new" variant="filled" size="lg" badgeDot />
                <IconCircleButton
                  icon={darkMode ? Sun : Moon}
                  label={darkMode ? "Switch to light mode" : "Switch to dark mode"}
                  variant={darkMode ? "solid" : "filled"}
                  size="lg"
                  onClick={toggleTheme}
                />
                <Avatar name="Aarav Mehta" size="lg" />
              </>
            }
          />

          <div className="flex flex-wrap items-end justify-between gap-3 px-1">
            <div>
              <h1 className="text-[34px] font-bold leading-tight tracking-tight text-[var(--gtm-ink)]">Pillar workflows</h1>
              <p className="mt-1 text-sm text-[var(--gtm-muted)]">
                UI kit preview. Every block below uses sample data and makes no network calls.
              </p>
            </div>
            <Button variant="secondary" icon={Eye} onClick={() => setModalOpen(true)}>
              Try the create form
            </Button>
          </div>

          {/* 1. Workflow board */}
          <WorkflowBoard
            title="3. Communities"
            subtitle="Find, check, write, approve, send, track, learn"
            team={TEAM}
            steps={STEPS}
            connectors={CONNECTORS}
            tiles={TILES}
            selectedTile={tile}
            onSelectTile={setTile}
            tilesLabel="Next up"
            actions={panelActions("Communities")}
            onOpenTask={(id) => push({ title: "Opened task", message: `Task ${id}`, tone: "info" })}
          />

          {/* 2. Today + Inbox */}
          <div className="grid gap-7 xl:grid-cols-[1.35fr_1fr]">
            <Panel title="Inbox" actions={panelActions("Inbox")}>
              <DataTable
                caption="Inbox items with status and dates"
                columns={INBOX_COLUMNS}
                rows={INBOX_ROWS}
                getRowId={(r) => r.id}
                getRowLabel={(r) => r.subject}
                starred={starred}
                onToggleStar={toggleStar}
              />
            </Panel>
            <Panel title="Today" actions={panelActions("Today")}>
              <div className="grid grid-cols-2 gap-6 pt-2">
                <HalfDonutGauge value={5} max={12} label="Sent" tone="periwinkle" caption="of 12 today" />
                <HalfDonutGauge value={7} max={12} label="Waiting" tone="coral" caption="need a person" />
              </div>
            </Panel>
          </div>

          {/* 3. Kanban */}
          <Panel
            title="Deals pipeline"
            actions={
              <PillTabs
                label="Deal filters"
                active={dealTab}
                onChange={setDealTab}
                tabs={[
                  { id: "all", label: "Pipelines" },
                  { id: "mine", label: "In progress" },
                  { id: "done", label: "Completed" },
                ]}
              />
            }
          >
            <div className="flex gap-5 overflow-x-auto pb-2">
              <KanbanColumn title="New" count={KANBAN.new.length}>
                {KANBAN.new.map((c) => (
                  <RowCard
                    key={c.id}
                    {...c}
                    menuItems={[
                      { id: "open", label: "Open deal", onSelect: () => push({ title: `Opened ${c.title}`, tone: "info" }) },
                      { id: "move", label: "Move to In progress", onSelect: () => push({ title: `${c.title} moved`, tone: "done" }) },
                      { id: "remove", label: "Remove", danger: true, onSelect: () => push({ title: `${c.title} removed`, tone: "waiting" }) },
                    ]}
                  />
                ))}
              </KanbanColumn>
              <KanbanColumn title="In progress" count={KANBAN.progress.length}>
                {KANBAN.progress.map((c) => (
                  <RowCard key={c.id} {...c} menuItems={[{ id: "open", label: "Open deal", onSelect: () => undefined }]} />
                ))}
              </KanbanColumn>
              <KanbanColumn title="Done" count={KANBAN.done.length}>
                {KANBAN.done.map((c) => (
                  <RowCard key={c.id} {...c} menuItems={[{ id: "open", label: "Open deal", onSelect: () => undefined }]} />
                ))}
              </KanbanColumn>
            </div>
          </Panel>

          {/* 4. Composer */}
          <div className="grid gap-7 xl:grid-cols-[260px_1fr_340px]">
            <Panel title="Accounts" dense>
              <ul className="space-y-1">
                {ACCOUNTS.map((a, i) => (
                  <li key={a.id}>
                    {(i === 0 || ACCOUNTS[i - 1].group !== a.group) && (
                      <p className="mb-1 mt-3 px-1 text-[11px] font-medium text-[var(--gtm-muted)] first:mt-0">{a.group}</p>
                    )}
                    <div className="flex items-center gap-3 rounded-full px-1 py-1.5">
                      <Avatar name={a.name} platformBadge={a.platform} size="sm" />
                      <span className="truncate text-sm font-medium text-[var(--gtm-ink)]">{a.name}</span>
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel title="Create post">
              <div className="space-y-4">
                <AccountPicker accounts={ACCOUNTS} selected={picked} onChange={setPicked} />
                <ComposerBlock
                  value={post}
                  onChange={setPost}
                  platforms={pickedPlatforms}
                  onInsertMedia={() => push({ title: "Media picker", message: "Sample only.", tone: "info" })}
                />
                <div className="ml-6 border-l border-[var(--gtm-hairline)] pl-4">
                  <ComposerBlock
                    label="Thread reply"
                    value={thread}
                    onChange={setThread}
                    platforms={pickedPlatforms}
                    rows={3}
                    onRemove={() => setThread("")}
                  />
                </div>
                <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                  <Button variant="secondary" onClick={() => push({ title: "Draft saved", tone: "done" })}>
                    Save draft
                  </Button>
                  <Button
                    icon={CalendarDays}
                    onClick={() =>
                      push({ title: "Scheduled", message: `Going out on ${pickedAccounts.length} accounts at 6:00 PM.`, tone: "done" })
                    }
                    disabled={pickedAccounts.length === 0}
                  >
                    Schedule
                  </Button>
                </div>
              </div>
            </Panel>

            <Panel title="Post preview">
              <div className="space-y-3">
                {pickedAccounts.length === 0 ? (
                  <EmptyState
                    title="No accounts picked"
                    description="Pick at least one account above to see how the post will look."
                  />
                ) : (
                  pickedAccounts
                    .slice(0, 3)
                    .map((a) => (
                      <PreviewCard
                        key={a.id}
                        platform={a.platform}
                        accountName={a.name}
                        handle={`@${a.name.toLowerCase().replace(/\s+/g, "")}`}
                        timeLabel="Today, 6:00 PM"
                        text={post}
                        mediaCount={a.platform === "instagram" ? 1 : 0}
                      />
                    ))
                )}
              </div>
            </Panel>
          </div>

          {/* 5. Building blocks */}
          <SectionLabel>Building blocks</SectionLabel>
          <div className="grid gap-7 lg:grid-cols-2">
            <Panel title="Buttons and icons" as="h3">
              <div className="space-y-5">
                <div>
                  <SubLabel>Pill buttons</SubLabel>
                  <div className="flex flex-wrap gap-2">
                    <Button>Schedule</Button>
                    <Button variant="secondary">Save draft</Button>
                    <Button variant="ghost">Cancel</Button>
                    <Button disabled>Disabled</Button>
                  </div>
                </div>
                <div>
                  <SubLabel>Round icon buttons</SubLabel>
                  <div className="flex flex-wrap items-center gap-2">
                    <IconCircleButton icon={Plus} label="Add" />
                    <IconCircleButton icon={Share} label="Share" />
                    <IconCircleButton icon={CalendarDays} label="Calendar" />
                    <IconCircleButton icon={Search} label="Search" variant="filled" />
                    <IconCircleButton icon={Bell} label="Alerts" variant="filled" badgeDot />
                    <IconCircleButton icon={Sun} label="Light mode" variant="solid" />
                  </div>
                </div>
                <div>
                  <SubLabel>Status pills</SubLabel>
                  <div className="flex flex-wrap gap-2">
                    <StatusPill tone="done">Sent</StatusPill>
                    <StatusPill tone="waiting">Scheduled</StatusPill>
                    <StatusPill tone="neutral">Draft</StatusPill>
                    <StatusPill tone="danger">Overdue</StatusPill>
                  </div>
                </div>
              </div>
            </Panel>

            <Panel title="Avatars" as="h3">
              <div className="space-y-6">
                <div>
                  <SubLabel>Sizes, count badges and platform badges</SubLabel>
                  <div className="flex flex-wrap items-center gap-4 pb-2">
                    <Avatar name="Aarav Mehta" size="xs" />
                    <Avatar name="Priya Shah" size="sm" />
                    <Avatar name="Rohan Das" size="md" countBadge={2} />
                    <Avatar name="Neha Kapoor" size="lg" countBadge={1} countTone="coral" />
                    <Avatar name="Vikram Rao" size="xl" platformBadge="linkedin" />
                  </div>
                </div>
                <div>
                  <SubLabel>Every platform badge</SubLabel>
                  <div className="flex flex-wrap gap-3">
                    {(["linkedin", "instagram", "youtube", "x", "tiktok", "facebook", "reddit", "upwork", "email", "whatsapp"] as Platform[]).map(
                      (p) => (
                        <Avatar key={p} name="Humble Solutions" platformBadge={p} size="md" />
                      ),
                    )}
                  </div>
                </div>
                <div>
                  <SubLabel>Avatar stack</SubLabel>
                  <AvatarStack people={[PEOPLE.aarav, PEOPLE.priya, PEOPLE.rohan, PEOPLE.neha, PEOPLE.vikram]} max={3} size="md" />
                </div>
              </div>
            </Panel>

            <Panel title="Fields" as="h3">
              <div className="space-y-4">
                <TextField label="Watchlist name" value={watchName} onChange={(e) => setWatchName(e.target.value)} editIcon />
                <AvatarSelect label="Owner" options={OWNER_OPTIONS} value={owner} onChange={setOwner} />
                <AvatarSelect label="Team" options={TEAM_OPTIONS} value={team} onChange={setTeam} />
                <TextField
                  label="Keywords"
                  value={keywords}
                  onChange={(e) => setKeywords(e.target.value)}
                  hint="Separate with commas."
                />
              </div>
            </Panel>

            <Panel title="Empty state, cards and toasts" as="h3">
              <div className="space-y-4">
                <EmptyState
                  icon={Telescope}
                  title="No watchlists yet"
                  description="Add a watchlist so the Finder helper knows which communities and keywords to scan."
                  steps={["Pick the client", "Add 3 to 5 keywords", "Choose Reddit, Quora or Discord"]}
                  action={{ label: "New watchlist", onClick: () => setModalOpen(true) }}
                />
                <div className="grid grid-cols-2 gap-3">
                  <Card>
                    <p className="text-sm font-semibold">Card</p>
                    <p className="mt-1 text-xs text-[var(--gtm-muted)]">Frosted white, 24px corners.</p>
                  </Card>
                  <Card selected>
                    <p className="text-sm font-semibold">Selected card</p>
                    <p className="mt-1 text-xs opacity-80">Black, like the active tile.</p>
                  </Card>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" size="sm" onClick={() => push({ title: "Answer sent", message: "Posted on Reddit.", tone: "done" })}>
                    Show done toast
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => push({ title: "Needs a person", message: "3 answers are waiting for approval.", tone: "waiting" })}
                  >
                    Show waiting toast
                  </Button>
                </div>
              </div>
            </Panel>
          </div>
        </div>
      </div>

      {/* 6. Modal form */}
      <ModalForm
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="New watchlist"
        description="Tell the Finder helper what to look for."
        submitLabel="Create watchlist"
        submitDisabled={watchName.trim().length === 0}
        onSubmit={() => {
          setModalOpen(false);
          push({ title: "Watchlist created", message: watchName, tone: "done" });
        }}
      >
        <TextField label="Name" value={watchName} onChange={(e) => setWatchName(e.target.value)} editIcon data-autofocus />
        <AvatarSelect label="Owner" options={OWNER_OPTIONS} value={owner} onChange={setOwner} />
        <AvatarSelect label="Team" options={TEAM_OPTIONS} value={team} onChange={setTeam} />
        <TextField label="Keywords" value={keywords} onChange={(e) => setKeywords(e.target.value)} />
        <TextField
          multiline
          label="Description"
          placeholder="What kind of questions should we answer?"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
      </ModalForm>

      <ToastViewport toasts={toasts} onDismiss={dismiss} />
    </>
  );
}
