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
    subtitle: "Review · Approve · Inbound",
    subOptions: [
      { id: "queue", label: "Pending Approvals" },
      { id: "inbound", label: "Inbound Desk" },
      { id: "calls", label: "Calls & Briefs" },
      { id: "inbound_settings", label: "Form & Timers" },
    ],
  },
  {
    id: "platform_listing",
    label: "1. Get Listed & Win Jobs",
    subtitle: "Profiles · Jobs · Proposals",
    subOptions: [
      { id: "jobs", label: "1. Found Jobs & Scores" },
      { id: "proposals", label: "2. Proposals & Manual Submit" },
      { id: "metrics", label: "3. Metrics & Win Rates" },
      { id: "profiles", label: "4. Profiles & Health" },
      { id: "platforms", label: "5. Platform Support & Setup" },
    ],
  },
  {
    id: "content",
    label: "2. Content",
    subtitle: "Topics · Video · Posts",
    subOptions: [
      { id: "miner", label: "1. Find Topics" },
      { id: "competitors", label: "2. Watch Competitors" },
      { id: "camera", label: "3. Make & Edit Video" },
      { id: "non_camera", label: "4. Written Posts" },
      { id: "calendar", label: "5. Schedule & Results" },
    ],
  },
  {
    id: "qa_websites",
    label: "3. Communities",
    subtitle: "Search Watchlists · Replies",
    subOptions: [
      { id: "watchlists", label: "1. Watchlists & Sources" },
      { id: "threads", label: "2. Found Threads" },
      { id: "replies", label: "3. Replies" },
      { id: "tracking", label: "4. Tracking" },
      { id: "manual", label: "5. Manual Round" },
    ],
  },
  {
    id: "outbound",
    label: "4. Outbound",
    subtitle: "Lead Data · Emails · Calls",
    subOptions: [
      { id: "scraping", label: "1. Find Leads (AssignX)" },
      { id: "email", label: "2. Email Sequences" },
      { id: "replies", label: "3. Reply Sorter" },
      { id: "calls", label: "4. Call List" },
    ],
  },
  {
    id: "gem_portal",
    label: "5. Govt Tenders",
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
    label: "6. Offline & Partners",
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
    subtitle: "Pipeline · MRR · Commissions",
    subOptions: [
      { id: "crm", label: "Deals & 20% Ledger" },
      { id: "followups", label: "Follow-ups & Renewals" },
    ],
  },
  {
    id: "foundation",
    label: "Website & Portfolio",
    subtitle: "Case Studies · Cash Flow · AI Cost",
    subOptions: [
      { id: "services", label: "1. Cash Flow & Services" },
      { id: "analytics", label: "2. AI Cost & Usage" },
      { id: "knowledge", label: "3. Business Profile" },
    ],
  },
  {
    id: "clients",
    label: "Settings",
    subtitle: "Clients · Accounts · Connections",
    subOptions: [
      { id: "connections", label: "1. Connections (Real / Practice)" },
      { id: "projects", label: "2. Clients & Accounts" },
      { id: "settings", label: "3. Reply Rules & Roles" },
      { id: "time_audit", label: "4. Time Audit" },
      { id: "automation", label: "5. Automation & AI Accuracy" },
    ],
  },
];

export function getDomainDef(domainId: DomainId): DomainDef {
  return NAV_DOMAINS.find((d) => d.id === domainId) ?? NAV_DOMAINS[0];
}
