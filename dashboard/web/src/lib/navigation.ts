export type DomainId =
  | "command"
  | "inbox"
  | "platform_listing"
  | "content"
  | "qa_websites"
  | "outbound"
  | "gem_portal"
  | "offline"
  | "deals"
  | "foundation"
  | "clients";

export interface SubOptionDef {
  id: string;
  label: string;
}

export interface DomainDef {
  id: DomainId;
  label: string;
  subtitle: string;
  subOptions: SubOptionDef[];
  /** Pillar key for the four main pillars (used to show "Off for this brand"). */
  pillar?: "jobs" | "content" | "communities" | "outbound";
  /** Not in use right now: kept in code, left out of the menu. */
  hidden?: boolean;
}

export const NAV_DOMAINS: DomainDef[] = [
  {
    id: "command",
    label: "Today",
    subtitle: "Daily Task List & Activity",
    subOptions: [
      { id: "overview", label: "Today's Tasks" },
      { id: "team", label: "By Person" },
      { id: "activity", label: "Activity Log" },
    ],
  },
  {
    id: "inbox",
    label: "Inbox",
    subtitle: "Review & approve",
    subOptions: [
      { id: "queue", label: "Waiting for you" },
    ],
  },
  {
    id: "platform_listing",
    label: "Jobs",
    pillar: "jobs",
    subtitle: "Profiles · Jobs · Proposals",
    subOptions: [
      { id: "jobs", label: "Found jobs" },
      { id: "proposals", label: "Proposals" },
      { id: "metrics", label: "Win rates" },
      { id: "profiles", label: "Profiles" },
      { id: "platforms", label: "Platforms" },
    ],
  },
  {
    id: "content",
    label: "Content",
    pillar: "content",
    subtitle: "Topics · Video · Posts",
    subOptions: [
      { id: "miner", label: "Topics" },
      { id: "competitors", label: "Competitors" },
      { id: "camera", label: "Video" },
      { id: "non_camera", label: "Posts" },
      { id: "calendar", label: "Schedule" },
    ],
  },
  {
    id: "qa_websites",
    label: "Communities",
    pillar: "communities",
    subtitle: "Search Watchlists · Replies",
    subOptions: [
      { id: "watchlists", label: "Watchlists" },
      { id: "threads", label: "Threads" },
      { id: "replies", label: "Replies" },
      { id: "tracking", label: "Tracking" },
      { id: "manual", label: "Manual round" },
    ],
  },
  {
    id: "outbound",
    label: "Outbound",
    pillar: "outbound",
    subtitle: "Lead Data · Emails · Calls",
    subOptions: [
      { id: "scraping", label: "Find leads" },
      { id: "email", label: "Emails" },
      { id: "replies", label: "Replies" },
      { id: "calls", label: "Call list" },
    ],
  },
  {
    id: "gem_portal",
    label: "Govt Tenders",
    hidden: true,
    subtitle: "GeM & CPPP Bids",
    subOptions: [
      { id: "tenders", label: "1. Found Bids" },
      { id: "checklist", label: "2. Eligibility & Checklist" },
      { id: "packs", label: "3. Bid Packs & Deadlines" },
      { id: "results", label: "4. Results" },
    ],
  },
  {
    id: "offline",
    label: "Offline & Partners",
    hidden: true,
    subtitle: "Cards · Local Stores · 20% Agencies",
    subOptions: [
      { id: "qr", label: "1. QR Campaigns" },
      { id: "local", label: "2. Local Shops & Route" },
      { id: "visits", label: "3. Visit Log" },
      { id: "referrals", label: "4. Referrals" },
      { id: "agencies", label: "5. Agency Partners (20%)" },
    ],
  },
  {
    id: "deals",
    label: "Deals",
    hidden: true,
    subtitle: "Pipeline · MRR · Commissions",
    subOptions: [
      { id: "crm", label: "Deals & 20% Ledger" },
      { id: "followups", label: "Follow-ups & Renewals" },
    ],
  },
  {
    id: "foundation",
    label: "Business Profile",
    subtitle: "Services · Buyers · AI Cost",
    subOptions: [
      { id: "knowledge", label: "Business Profile" },
      { id: "analytics", label: "AI Cost & Usage" },
    ],
  },
  {
    id: "clients",
    label: "Settings",
    subtitle: "Clients · Accounts · Connections",
    subOptions: [
      { id: "connections", label: "Connections" },
      { id: "projects", label: "Companies & accounts" },
      { id: "settings", label: "Reply rules & roles" },
      { id: "time_audit", label: "Time audit" },
      { id: "automation", label: "Automation & accuracy" },
    ],
  },
];

/** The menu: the four main pillars plus Today, Inbox, Business Profile and Settings. */
export const VISIBLE_DOMAINS: DomainDef[] = NAV_DOMAINS.filter((d) => !d.hidden);

export function getDomainDef(domainId: DomainId): DomainDef {
  return NAV_DOMAINS.find((d) => d.id === domainId) ?? NAV_DOMAINS[0];
}
