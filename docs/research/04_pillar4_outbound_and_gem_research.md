# 04 — Pillar 4: Outbound Engine (AssignXperts / AssignX) & GeM / Offline Research

> **Priority 3 Build Target**: Automated outbound engine built for **AssignXperts** (parent company of **AssignX**), plus **GeM Portal / Govt. Contracts** and **Offline Agency Partner** pipeline tracking.

---

## 1. Outbound Pipeline Architecture

1. **AI Data Scraping & ICP Enrichment (`Gemini Flash`)**
   - Ingests prospect lists (websites, directories, LinkedIn/Apollo/CSV exports, job postings, tech-stack signals).
   - Gemini summarizes company profile, detects trigger events (e.g., hiring ops/dev roles, outdated web stack, missing automation), and scores ICP fit (`0–100`).
2. **Automated Prospect Audit (`Gemini + Claude`)**
   - Pulls public website / workflow signals and produces a 3-bullet pain hypothesis tailored to **AssignX / AssignXperts** (or Humble Solutions for GeM/Agency partner tracks).
3. **Multi-Channel Sequence Generation (`Claude Sonnet`)**
   - **Cold Email Sequence**: 3–4 concise, plain-text emails (Trigger hook -> Micro case study -> Low-friction CTA -> Breakup).
   - **Cold Call Brief**: 60-second pre-call cheat sheet (Opener, 2 diagnostic questions, likely objection & rebuttal, desired next step).
4. **Human Approval & CRM / Sending Sync**
   - High-tier or customized batches pass through the unified `approval_queue` before syncing to sending tools (Instantly / Smartlead / SMTP / HubSpot / CSV export).

---

## 2. GeM Portal & Government Contracts Track

From the GTM diagram (`5. GeM Portal / Govt. Contracts`):
- **Scope**: Public-sector IT, software maintenance (AMC), web portal, and digital services tenders.
- **Automation Opportunity**:
  - Scheduled tender keyword monitoring (`web development`, `AMC`, `digital marketing`, `IT outsourcing`, `software`).
  - Gemini eligibility & deadline extraction (EMD, turnover criteria, submission window, scope summary).
  - Checklist generation + alert into Dashboard for bid/no-bid approval.

---

## 3. Offline GTM & 20% Rev-Share Agency Partner Track

From the GTM diagram (`2. Offline`):
- Flow: **Visiting Cards -> Local/Grocery Stores -> Referrals -> Marketing Agencies (Tech Partner @ 20% Revenue Share)**.
- Stored as selectable outbound/partner campaigns inside `pillars/outbound/interfaces.py` so agency-partner outreach scripts (pitching 20% recurring rev-share on referred web/tech/AMC deals) share the exact same CRM/approval loop.
