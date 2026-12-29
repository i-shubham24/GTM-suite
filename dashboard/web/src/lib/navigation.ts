export type DomainId =
  | "command"
  | "clients"
  | "qa_websites"
  | "content"
  | "platform_listing"
  | "outbound"
  | "gem_portal"
  | "offline"
  | "foundation";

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
    label: "Command Center",
    subtitle: "Daily Operator Queue",
    subOptions: [{ id: "overview", label: "Command Center" }],
  },
  {
    id: "clients",
    label: "Clients & Handles",
    subtitle: "Switch · Socials · Settings",
    subOptions: [
      { id: "projects", label: "1. All Clients & Handles" },
      { id: "settings", label: "2. Client Tool Settings" },
    ],
  },
  {
    id: "qa_websites",
    label: "3. Q/A websites",
    subtitle: "Find Buyers · Auto-Draft Replies",
    subOptions: [
      { id: "radar", label: "1. Daily Plan & Auto-Scan" },
      { id: "capture", label: "2. Auto-Find & Grab Posts" },
      { id: "streams", label: "3. Connected Channels" },
      { id: "triage", label: "4. Pick Best Buyers" },
      { id: "scripting", label: "5. Write & Polish Replies" },
      { id: "dispatch", label: "6. Send, Auto-Reply & Track" },
    ],
  },
  {
    id: "content",
    label: "2. Content",
    subtitle: "Videos & Written Posts",
    subOptions: [
      { id: "miner", label: "1. Find Winning Topics" },
      { id: "competitors", label: "2. Competitor Spy" },
      { id: "camera", label: "3. Video Studio (YT, TikTok, Insta)" },
      { id: "non_camera", label: "4. Written Posts (LinkedIn, X)" },
      { id: "calendar", label: "5. Schedule & Results" },
    ],
  },
  {
    id: "platform_listing",
    label: "1. Platform listing",
    subtitle: "Upwork · Fiverr · Freelancing · Toptal",
    subOptions: [
      { id: "scorer", label: "1. Score Jobs & Write Bids" },
      { id: "rates", label: "2. Pricing & Monthly Plans" },
    ],
  },
  {
    id: "outbound",
    label: "4. Outbound",
    subtitle: "Find Leads · Emails · Calls",
    subOptions: [
      { id: "scraping", label: "1. Find Leads (AssignX)" },
      { id: "email", label: "2. Cold Email Sequences" },
      { id: "calls", label: "3. Cold Call Helper" },
    ],
  },
  {
    id: "gem_portal",
    label: "5. Gem Portal / Govt.",
    subtitle: "Govt. Contracts & Tenders",
    subOptions: [
      { id: "tenders", label: "1. Find Govt. Tenders" },
      { id: "checklist", label: "2. Margin & Checklist" },
    ],
  },
  {
    id: "offline",
    label: "Offline",
    subtitle: "Cards · Stores · 20% Agencies",
    subOptions: [
      { id: "agencies", label: "1. Marketing Agencies (20% Share)" },
      { id: "local", label: "2. Visiting Cards & Local Shops" },
    ],
  },
  {
    id: "foundation",
    label: "Website + Portfolio",
    subtitle: "Deals · AI Savings · Profile",
    subOptions: [
      { id: "crm", label: "1. Deals & Partner Payouts" },
      { id: "analytics", label: "2. AI Usage & Savings" },
      { id: "services", label: "3. Services & Revenue Plan" },
      { id: "knowledge", label: "4. Business Profile & Voice" },
    ],
  },
];

export function getDomainDef(domainId: DomainId): DomainDef {
  return NAV_DOMAINS.find((d) => d.id === domainId) ?? NAV_DOMAINS[0];
}
