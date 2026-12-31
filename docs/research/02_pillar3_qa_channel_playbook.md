# 02 — Pillar 3: Real-Time Q/A & Community Agent Playbook

> **Priority 1 Build Target**: Drives high-intent inbound conversations for **Humble Solutions** across Reddit, Discord, Quora, LinkedIn, Facebook Groups, and Substack using safe automation + 1-click human approval.

---

## 1. Channel Capability & Platform Safety Matrix

To prevent account bans while preserving real-time discovery speed, every platform is classified into **API-Native** vs. **Safe-Capture + Copy-Post**:

| Platform | Ingestion Strategy | Publishing Strategy | Safety Guardrails |
|---|---|---|---|
| **Reddit** | Official JSON feeds / RSS / OAuth API polling by subreddit & keyword | 1-click **Approve & Auto-Post** (when OAuth creds configured) OR **Approve & Copy** | Max 3–5 replies/day per account; min 45m cooldown; never drop unsolicited links; match subreddit rules |
| **Discord** | Bot listener / channel history fetch on opted-in community servers | 1-click **Approve & Post** via Bot/Webhook OR manual copy | Respond only in help/hiring/feedback channels; obey server self-promo channels |
| **Substack** | RSS feed ingestion from niche newsletters + notes | **Weekly Digest Studio** compiles top approved Q&A answers into a Substack newsletter draft | Human editorial review before publishing digest |
| **Quora** | Alert/RSS/JSON/manual-capture webhook | **Approve & Copy** (opens thread URL + copies edited answer to clipboard) | Avoid headless bots/auto-posters that trigger Quora anti-spam locks |
| **LinkedIn** | Saved alert / webhook / manual thread import | **Approve & Copy** (human posts via own logged-in profile) | Protects founder/company LinkedIn profile from automation flags |
| **Facebook Groups** | Manual paste / webhook / RSS-bridge capture | **Approve & Copy** | Avoids group-ban triggers and Meta scraping violations |

---

## 2. Target Communities & Keyword Taxonomy (Humble Solutions)

### 2.1 Reddit Subreddits (Starter Set)
- **Tech / Builds / AMC**: `r/SaaS`, `r/startups`, `r/webdev`, `r/Wordpress`, `r/shopify`, `r/nextjs`, `r/smallbusiness`, `r/entrepreneur`
- **Agency / Outsourcing / White-Label**: `r/agency`, `r/digital_marketing`, `r/marketing`, `r/freelance`, `r/web_design`
- **Marketing / SEO / Ads**: `r/SEO`, `r/PPC`, `r/TechSEO`, `r/ecommerce`, `r/socialmediamarketing`

### 2.2 High-Intent Buyer Keyword Clusters
1. **Tech Build & Redesign**: `"looking for web developer"`, `"rebuild our website"`, `"MVP agency"`, `"Shopify developer needed"`, `"WordPress site hacked"`, `"Next.js freelancer"`, `"website not converting"`.
2. **Tech AMC & Reliability**: `"ongoing website maintenance"`, `"retainer for site updates"`, `"need reliable dev support"`, `"agency disappeared"`, `"Core Web Vitals failing"`, `"site keeps going down"`.
3. **White-Label / Agency Outsourcing**: `"white label dev partner"`, `"overflow development"`, `"need tech partner for my agency"`, `"outsource client websites"`, `"dev shop revenue share"`.
4. **Marketing Retainers (SEO / SMM / Performance)**: `"SEO agency recommendations"`, `"Meta ads ROAS dropped"`, `"need performance marketing help"`, `"organic traffic tanked"`, `"monthly marketing retainer"`.

---

## 3. Gemini Flash Buyer-Intent Scoring Rubric (`1–10`, Escalate `>= 7`)

Gemini runs fast, low-cost triage on every ingested item and outputs structured JSON:

| Score Range | Classification | Action | Examples |
|---|---|---|---|
| **9–10** | `high_intent` | Route to Claude immediately + highlight in Approval Desk | Active buyer asking for dev/AMC/SEO partner, budget/timeline mentioned, agency seeking white-label tech partner |
| **7–8** | `medium_intent` | Route to Claude for value-first advisory reply (build authority) | Founder describing technical/conversion/ROAS pain without explicitly asking to hire yet |
| **4–6** | `low_intent` | Skip drafting (`default >= 7`) | General discussion ("what stack do you prefer?") with weak commercial signal |
| **1–3** | `noise` | Mark `filtered_out` (never call Claude — saves 70–85% LLM cost) | Self-promotion, memes, homework/student questions, off-region spam, competitor ads |

---

## 4. Claude Reply Drafting Principles ("90% Help, 0% Hard Pitch")

Every Claude prompt enforces:
1. **Lead with concrete diagnosis**: Answer the exact technical or marketing question in 3–6 crisp sentences/bullets so the reply stands alone even if they never DM.
2. **Subtle authority / optional proof**: Reference a relevant pattern or anonymized case study *only* when natural (e.g., *"We saw this on a client Shopify-to-custom-checkout AMC—fixing X cut TTFB by Y"*).
3. **Zero link spam**: Never inject promotional URLs unless the thread explicitly asks for portfolios/links and the subreddit/channel allows it.
4. **Soft, optional next step**: End with an open question or *"Happy to share the checklist if useful"* rather than *"Book a call at..."*.
5. **Platform tone calibration**:
   - **Reddit**: Direct, peer-to-peer, technical, concise, zero corporate buzzwords.
   - **Discord**: Short conversational helper format (2–4 sentences, clear bullets).
   - **LinkedIn / Substack**: Structured insight + strategic takeaway.
   - **Quora / FB Groups**: Clear step-by-step explanation accessible to business owners.

---

## 5. Weekly Substack Digest Loop

Every Friday/Sunday, Pillar 3 aggregates top-performing approved/posted Q&A threads into a structured newsletter issue (`substack_digests` table):
- Theme grouping (e.g., *"3 Website & Growth Mistakes Founders Made This Week — and How to Fix Them"*)
- Converts ephemeral Q&A work into compounding organic email/Substack assets and feeds Pillar 2 (Content Engine) topic ideas.
