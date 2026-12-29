# 01 — Business Context, Entities & ICP Matrix

> **Purpose**: Foundational GTM intelligence shared across all pillars (`core/knowledge_base.py`) and consumed by both Gemini (triage/scoring) and Claude (brand-voice drafting).

---

## 1. Strategic GTM Framework ("What / Why / Who")

Derived from the master GTM architecture:

| Axis | Core Question | Humble Solutions | AssignXperts / AssignX |
|---|---|---|---|
| **WHAT** | Services / Product | One-time web/app builds, Monthly Recurring Revenue (MRR) retainers: **Tech AMC & White-Label Outsourcing Partner**, **SEO, SMM, Performance Marketing**, Website + Portfolio conversion hub | **AssignX** software/platform under parent company **AssignXperts** *(outbound GTM focus)* |
| **WHY** | Why buyers choose us | Cash-flow-focused delivery: reliable tech execution without full-time US/UK/EU/AU overhead; single partner uniting Tech + AMC + Growth Marketing; 20% rev-share white-label margin for partner marketing agencies | High-ROI automation / operational leverage for target B2B segments *(update with exact product proof points in `config/entities/assignxperts.yaml`)* |
| **WHO** | Target Regions & ICPs | SMBs, funded startups, e-commerce brands, and marketing agencies in **America, Canada, Europe, Australia, UK** (+ local & Govt./GeM tracks) | Multi-segment B2B ICPs targeted via AI data scraping, personalized cold email, cold calling, and GeM/Govt. procurement |

---

## 2. Entity 1: Humble Solutions (Pillars 1, 2, 3 & Offline)

### 2.1 Revenue Architecture ("Business is nothing without cash flow")
1. **One-Time Builds (Acquisition Wedge)**
   - High-converting websites, SaaS MVPs, e-commerce storefronts, custom web portals, and portfolio redesigns.
   - Serves as the **Foundation Hub (`Website + Portfolio + SEO`)** for every inbound/outbound channel.
2. **Monthly Recurring Revenue (MRR) & AMC (Retention Engine)**
   - **Tech AMC (Annual Maintenance Contracts)**: Uptime monitoring, security patching, bug fixes, speed optimization, feature sprints, cloud ops.
   - **White-Label / Outsourcing Tech Partner**: Dedicated engineering capacity for marketing/creative agencies at **20% revenue share** or fixed monthly pods.
   - **Marketing Retainers**: SEO (technical + content), Social Media Management (SMM), and Performance Marketing (Meta/Google Ads + CRO).

### 2.2 Ideal Customer Personas (ICPs)

| ICP ID | Persona | Target Regions | Core Pain Points | Primary Offer | Buying Signals |
|---|---|---|---|---|---|
| `hs_icp_founder` | Non-technical / lean startup founders & SMB owners | US, CA, UK, EU, AU | Slow freelancers, broken sites, high local agency cost, low website conversion | One-time build + Tech AMC + SEO/Performance retainer | Asking for dev shops, site rebuilds, slow WordPress/Shopify/Next.js fixes, "reliable maintenance partner" |
| `hs_icp_agency` | Digital / creative / SEO marketing agencies | US, CA, UK, AU, EU | Turning away dev work, unreliable contractors hurting client retention | **Tech Outsourcing Partner (20% rev-share / white-label)** | Looking for white-label web/app developers, overflow tech partners, or reliable AMC fulfillment |
| `hs_icp_growth_smb` | E-commerce & local/service businesses | US, CA, UK, AU, EU | Burning ad spend on poor landing pages, stagnant organic traffic | Website/Portfolio CRO + SEO + Performance Marketing retainer | Asking about ROAS drops, Google Ads/Meta attribution, technical SEO audits, conversion rate fixes |
| `hs_icp_offline_local` | Local stores / SMBs via visiting cards & referrals | Local / regional | Need affordable web presence & local digital visibility | Starter web + local SEO + referral loop into agency partnerships | Offline walk-ins, visiting card outreach, warm referrals |

### 2.3 Brand Voice & Guardrails
- **Tone**: Practical, engineering-literate, transparent, outcome-focused—never pushy or sales-brochure generic.
- **Proof-First Principle**: Always diagnose the prospect's technical or marketing bottleneck in plain terms before referencing past results.
- **Case Study Slots** *(populate real metrics in `config/entities/humble_solutions.yaml`)*:
  - `cs_amc_stability`: Tech AMC & speed/uptime rescue for SaaS/e-commerce site.
  - `cs_agency_whitelabel`: White-label tech partnership delivering multi-client builds on predictable SLAs (20% rev-share model).
  - `cs_web_cro_growth`: Website + SEO + Performance Marketing funnel overhaul driving measurable lead/ROAS improvement.

---

## 3. Entity 2: AssignXperts / AssignX (Pillar 4 Outbound)

- **Parent Entity**: `AssignXperts`
- **Flagship Product**: `AssignX`
- **Primary Channels**: AI Data Scraping -> ICP Enrichment -> Multi-step Cold Email + Cold Call Briefs + GeM Portal / Govt. Contracts.
- **Positioning Template** *(editable in `config/entities/assignxperts.yaml`)*:
  - Core Value Prop: `[DEFINE ASSIGNX CORE WORKFLOW / OUTCOME]`
  - Primary Buyer Titles: Operations Leads, Founders, Procurement/IT Heads, Agency/Team Managers.
  - Trigger Events: Hiring spikes, tool-stack changes, compliance/workflow bottlenecks, active public tenders (GeM).

---

## 4. Offline GTM Integration (CRM & Lead Tagging)

Even though the suite automates the 4 online pillars first, the shared database reserves source tags for offline channels so cash-flow attribution remains unified:
- `offline_visiting_card` -> Local/grocery & retail store outreach
- `offline_referral` -> Warm customer/partner referrals
- `offline_agency_partner` -> Marketing agency tech partnerships (**20% revenue share**)
- `govt_gem_portal` -> GeM Portal & government contract bids
