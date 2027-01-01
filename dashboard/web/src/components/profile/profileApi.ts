/** Business Profile wizard API (dashboard/api/routes/entities.py: /api/entities/{id}/profile). */

export type SectionId = "basics" | "services" | "who" | "proof" | "questions" | "rules";

export interface ServiceLine {
  id: string;
  name: string;
  billing_model: string;
  description: string;
  keywords: string[];
  price_guide: string;
  share_price: boolean;
}

export interface Icp {
  id: string;
  name: string;
  regions: string[];
  pain_points: string[];
  offer: string;
  buying_signals: string[];
}

export interface CaseStudy {
  id: string;
  title: string;
  service_line: string;
  client_archetype: string;
  problem: string;
  solution: string;
  outcome_metric: string;
  tags: string[];
  approved_for_public: boolean;
}

export interface BuyerQuestion {
  question: string;
  answer: string;
}

export interface ProfileSections {
  basics: {
    name: string;
    tagline: string;
    product_name: string;
    website_url: string;
    portfolio_url: string;
    calendar_url: string;
    sender_names: string[];
    target_regions: string[];
  };
  services: { service_lines: ServiceLine[] };
  who: { icps: Icp[] };
  proof: { case_studies: CaseStudy[] };
  questions: { buyer_questions: BuyerQuestion[] };
  rules: {
    do_not_offer: string[];
    tone_rules: string[];
    banned_phrases: string[];
    link_policy: string;
    cta_style: string;
    persona: string;
  };
}

export interface BusinessProfile {
  client_id: string;
  sections: ProfileSections;
  labels: Record<SectionId, string>;
  status: Record<SectionId, "done" | "todo">;
  missing: Record<SectionId, string[]>;
  percent_complete: number;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, { credentials: "include", headers: { "Content-Type": "application/json" }, ...init });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    const detail = (body as { detail?: unknown }).detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${resp.status})`);
  }
  return resp.json() as Promise<T>;
}

export const profileApi = {
  get: (clientId: string) => request<BusinessProfile>(`/api/entities/${encodeURIComponent(clientId)}/profile`),
  save: <K extends SectionId>(clientId: string, section: K, data: ProfileSections[K]) =>
    request<BusinessProfile>(`/api/entities/${encodeURIComponent(clientId)}/profile/${section}`, {
      method: "PUT",
      body: JSON.stringify({ data }),
    }),
};
