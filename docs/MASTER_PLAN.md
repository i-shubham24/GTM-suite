# GTM Suite: Master Plan

**Version 4 · 29 Dec 2026** · v1 was based on a full test run of commit `665c296`, the notebook outline, and the 30-agent reference video. v2 added a re-audit of commits `4ad83f4` → `b1312fe` and the newsletter ideas. v3 added a re-audit of commit `5ae7fd4` (Phase 1.5) and a short **Phase 1.6**. **v4 turns the next plans into an automation plan for our 5-person internal team:** automation levels, a manual-work inventory, a precision system, the app integration map, and Sprints 0-11, plus a final design sprint (Sprint 12, SugarCRM-style theme, dark-mode colours unchanged).

> **How to read this document**
>
> 1. **Latest status:** what works today, verified by testing.
> 2. **Next plans (v4):** the automation plan for our 5 teammates (Sprints 0-12, each with a done check and target hours saved). **This is the build brief.**
> 3. Sections 1-9: the full design (rules, workflow, data, each pillar, AI helpers, tech).
> 4. Appendices: the bug list with status, and platform facts.
>
> Build in order, and don't skip a done check.

**Order of work (non-negotiable):**

1. **Structure & workflow:** get every flow, data object, status, and label exactly right, running fully in Practice Mode.
2. **Function:** plug in real AI keys and real services. Nothing about the structure should change when we do.
3. **Design:** make it simple, fast, and pleasant to use.

---

## Latest status (v3 re-audit after commit `5ae7fd4`, "Phase 1.5 consolidate")

**How it was checked:** fresh copy of `HEAD`. 40/40 tests pass. Every workflow was run for both clients in Practice Mode. One item per pillar was approved. Live novel-trap checks were run against StackOverflow and Remotive.

**Phase 1.5 is about 75% done.** Verified fixed:

- ✅ **One AI path:** `core/llm/router.py` deleted; all pillars run through `HelperRunner`.
- ✅ **One Inbox:** the UI reads `inbox_items`, with one label set (`jobs`, `content`, `communities`, `outbound`, `tenders`, `offline`, `inbound`).
- ✅ **Approve → Send wired:** approval calls the connector's `send()` or marks a manual hand-off and records a `Send`. Practice approvals correctly end as `copy_ready` / `manual`, never "published".
- ✅ **Clients scoped to their pillars:** Humble Solutions skips outbound/tenders; AssignXperts skips jobs/communities/content/offline. Zero cross-client items.
- ✅ **Real calls get full context:** Business Profile + do-not-offer + reply rules + 4 examples. Monthly budget. Warnings instead of silent fallback.
- ✅ **Auto-approve rules are applied** in the Inbox step (all off by default).
- ✅ **Worker honours per-workflow schedules;** duplicate legacy loops removed.
- ✅ **Honest counts:** Results Reader "0 posted items", Planner count = Today count, Money excludes sample data.
- ✅ **3 Lead Gates, Offer Check and Inbound Desk** exist as shared code and a workflow.
- ✅ **Jargon removed from the UI** (Assistant drawer, no Swarm/Siri/`trends.db`).
- ✅ **Instantly connector uses the real v2 leads API.**
- ✅ **Novel coding questions** (`useEffect infinite loop`, etc.) now score 5 and get no draft, instead of 9.

**Still open before Phase 2 (about 1 week):**

1. **Tier 1 still lets the AI reply.** Gate 3 doesn't block AI for Tier 1 or `inquiry_type = partnership`. In the test, a UK agency's 20% partnership enquiry got an automatic AI reply; the plan says a human replies to Tier 1. The practice fixture for it is even labelled `expects_human_handoff: false` (`core/workflow/gates.py:156-172`, `inbound_messages.jsonl` inb-02).
2. **All 28 helper prompts share one identical body.** Only the role line differs, so writer helpers (Bid, Email, Reply, Script, Inbound) have no writing method, structure or length rules of their own. Real AI output will be uniform.
3. **Placeholder case studies are treated as fact.** Drafts cite "4.6s → 1.8s LCP" from a case study still marked `[CUSTOMIZE METRICS]`. Block placeholder case studies from writer context until they're real.
4. **Fixtures and golden sets are still author-written** ("teardown episode 4/11/18", template data), not recorded or human-labelled real items. Coding-help questions should score ≤ 3 per the rubric; they score 5.
5. **Health checks are still key-present-only** (e.g. Upwork "healthy" while it fetches nothing).
6. **Legacy tables still dual-written** by the Communities pipeline (`QAOpportunity` etc.); 39 tables remain.
7. **Practice calendar link is invented** (`https://cal.com/humble-solutions/discovery` in `core/ai/practice.py:340`). Take it from the Business Profile.
8. Gate 2 marks nearly everything Tier 1 (any score ≥ 9 or the word "amc"). Tune it so Tier 1 means strategic accounts only.

**Phase 2 gaps unchanged:** no video stack (voice, avatar, b-roll, Remotion, captions); no Upwork Gmail alert parser; no bid-PDF reader or deadline reminders for tenders; no reply tracker for communities.

---

## Next plans (v4): automation plan for our 5-person team

**What this tool is:** an **internal** GTM assistant for our 5 teammates, not a product to sell. Its only job is to **take repetitive GTM work off the team**, with enough precision that we trust it to act.

**What success looks like:**

- About **60-70% less manual GTM work** each week. This is a target; it is measured against a real time audit in Sprint 0.
- **Zero embarrassing mistakes** reaching prospects: wrong facts, wrong prices, double emails, wrong client.
- The team works mostly from **phone approvals and a short Today list**, not by living inside the dashboard.

What we drop because it's internal: selling features, heavy multi-tenant polish, and marketing-style design. We keep the two workspaces (Humble Solutions, AssignXperts) and the Partner Portal (our partner agencies use it).

---

### A. How automation works here: 3 levels

| Level | Name | What happens | Example |
|---|---|---|---|
| **L1** | Assist | Tool finds and prepares everything; a human does the final action on the platform | Upwork bid submit, Reddit/LinkedIn post, GeM bid submit |
| **L2** | One-tap approve | Tool prepares; a human taps Approve (phone or dashboard); the tool does the action | First cold email of a campaign, video post, partner reply |
| **L3** | Auto + spot-check | Tool acts by itself; a human reviews a random 10% sample weekly | Lead scoring, job scanning, CRM logging, reply sorting, follow-up reminders, inbound first reply for standard leads |

**Promotion rule:** every task starts at L1 or L2. It moves to L3 only after it meets its accuracy bar (Section C) on our own labelled data **and** 4 weeks of ≥ 90% approve-without-edit. **Demotion is automatic:** if spot-checks show more than 2% errors, the task drops back to L2 and the owner gets an alert.

---

### B. Who does what (5 teammates)

These roles are a proposal; adjust names to the real team.

| # | Role | Owns in the tool | Approves |
|---|---|---|---|
| 1 | **Founder / Lead** | Business Profile, pricing, offer check, keys and budget | Tier 1 leads, new prompts and sequences, partner deals |
| 2 | **Sales (Outbound + calls)** | Outbound, calls, Deals pipeline | first email of each campaign, call follow-ups |
| 3 | **Freelance platforms** | Jobs & proposals, platform profiles | proposals before manual submit |
| 4 | **Content & Communities** | topics, scripts, videos, community replies | videos/posts (one tap), community replies |
| 5 | **Ops & Inbound** (team lead) | Inbound Desk rules, tiers, reply window, tenders, offline, partner commissions | inbound handoffs, tender bid/skip, weekly spot-checks |

Each person gets a **personal Today list** (max 15 items) and **personal phone alerts** for only their items.

---

### C. Manual work inventory: what gets automated

The hours below are **estimates for a 5-person team**. Sprint 0 replaces them with real numbers from a 5-day time log. They are listed in build order: biggest time saved × lowest accuracy risk first.

| # | Manual task today | Owner | Est. team hrs/week now | Target level | What the tool does | Accuracy bar to go L3 | Est. hrs/week after |
|---|---|---|---|---|---|---|---|
| 1 | Scanning Upwork / Fiverr / Freelancer for jobs | 3 | 7 | L3 find + score, L1 submit | reads alert emails + Freelancer API every 30 min, scores fit, pushes only good jobs | fit score within ±1 of human label ≥ 85%; bad-fit rejection ≥ 95% | 1 |
| 2 | Writing proposals | 3 | 6 | L2 | drafts proposal with matched case study + AMC upsell; human edits and submits | ≥ 60% approved with light edits | 2.5 |
| 3 | Replying to inbound leads (form, email, WhatsApp, Cal.com) | 5 | 4 (+ slow replies) | L3 first reply for Tier 2/3, L2 for the rest | 3 gates → first reply in < 60 s → owner alert | 0 guardrail breaks in 50 test messages | 1 |
| 4 | Building lead lists (research, finding emails) | 2 | 6 | L3 | Apollo search by ICP → company-domain dedup → website facts → email verification → score | ICP score ±1 ≥ 85%; 0 unverified emails | 0.5 |
| 5 | Writing and sending cold sequences | 2 | 5 | L2 first email per campaign, L3 follow-ups | writes sequence per lead, pushes to Instantly, stops on reply | ≥ 70% first emails approved without edit | 1.5 |
| 6 | Reading and sorting email replies | 2 | 3 | L3 sort, L2 response drafts | classifies replies, unsubscribes instantly, drafts responses | ≥ 95% correct; unsubscribe 100% | 0.5 |
| 7 | Updating CRM / logging activity | all | 3 | L3 | auto-logs emails, meetings, WhatsApp chats, stage moves by rule | ≥ 98% correct deal matching | 0.3 |
| 8 | Pre-call research | 2 | 2 | L3 | brief auto-made when a call is booked | facts only from sources, with links | 0.2 |
| 9 | Call notes + follow-up emails | 2 | 2 | L2 | Meet/Zoom transcript → summary, next steps, follow-up draft | ≥ 80% approved with light edits | 0.5 |
| 10 | Scanning communities for buyer questions | 4 | 5 | L3 find + score, L1 post | search API + watchlists; only real buyer questions reach the list | trap rejection ≥ 95% | 1.5 |
| 11 | Content ideas + scripts | 4 | 4 | L2 | topics from real buyer questions + competitor winners; scripts with hooks | ≥ 70% approved with light edits | 1.5 |
| 12 | Video editing, captions, thumbnails | 4 | 6 | L2 | camera clip → auto-cut, captions, hook text, music; thumbnail template | ≥ 80% approved first time | 1.5 |
| 13 | Posting to 6 social platforms | 4 | 2 | L3 after approval | Postiz schedules and posts, confirms URLs | 100% posted = confirmed | 0.1 |
| 14 | Searching tenders + reading tender PDFs | 5 | 4 | L3 find + read, L1 submit | daily GeM/CPPP pull, eligibility pass/fail from the PDF | field accuracy ≥ 90% on 25 checked bids | 1 |
| 15 | Weekly numbers / reporting | 1 | 2 | L3 | Monday report to Telegram from the DB | numbers match DB 100% | 0 |
| 16 | Chasing stale deals, AMC renewals | 1, 2 | 1.5 | L3 | alerts + follow-up drafts | 100% of due items flagged | 0.3 |
| 17 | Partner commission tracking | 5 | 1 | L3 | 20% ledger from won deals | 100% match to deals | 0.1 |
| 18 | Case studies / portfolio updates | 1 | 1 | L2 | draft from won deal, real numbers only | 0 invented numbers | 0.3 |
| | **Total (estimate)** | | **≈ 64.5** | | | | **≈ 14.3** (about 78% less on paper; we plan for 60-70% because first estimates are usually optimistic) |

---

### D. Precision & accuracy system (built before anything goes L3)

1. **Our own golden sets.** For each AI helper, 50-100 **real** examples from our own work (jobs we saw, leads, replies, threads, tenders), labelled by the owner. 20% are kept as a hidden hold-out. No synthetic data in quality checks.
2. **Confidence routing.** Every AI output returns a confidence (0-1) and its reasons. An action may run at L3 only if:
   - confidence ≥ the task's threshold;
   - all hard validators pass;
   - no human-only trigger fires.

   Otherwise it drops to L2 automatically.
3. **Hard validators (plain code, never AI):**
   - word limits;
   - banned phrases;
   - no prices, dates or discounts unless copied from the Business Profile;
   - link policy;
   - no placeholder facts;
   - a required personal fact present in outreach;
   - correct client and language;
   - duplicate and suppression checks;
   - daily send caps per inbox and per platform.
4. **Fact grounding.** Every number or claim in a draft must match a fact in the Business Profile or the source item. The Fact Checker blocks anything unmatched.
5. **Second-opinion check for risky sends.** A cheap reviewer model checks the writer's output against the rules before any L2/L3 send to a new prospect. A disagreement goes to a human.
6. **Weekly spot-check queue.** A random 10% of L3 actions, 15 minutes a week per owner. Error rate > 2% → automatic demotion to L2.
7. **Kill switches.** Pause any single workflow, or **"Stop all sending"** in one tap (dashboard and Telegram).
8. **No double actions.** Every send has a unique key (lead + campaign + step); retries never resend.
9. **Learn from edits.** Every human edit is saved as a before/after pair. Weekly, the tool proposes prompt or example updates; the owner approves them before they apply.
10. **Live monitoring.** Run failures and connector errors → Telegram alert. A connector is "healthy" only after a live test call. Daily cost cap per client.
11. **Accuracy dashboard.** Per helper: hold-out accuracy, approve-without-edit rate, spot-check error rate, current level (L1/L2/L3), hours saved this week.

---

### E. Apps to connect (integration map)

Priority **P1** = needed in the first 6 sprints, **P2** = later, **P3** = only if we use it. Confirm in Sprint 0 which apps the team actually uses.

| Area | App | What it does for us | How | Priority |
|---|---|---|---|---|
| **Team backbone** | **Gmail** (Google Workspace) | reads Upwork/Fiverr alerts, inbound leads, replies; sends approved replies; logs to CRM | Gmail API (OAuth, labels) | P1 |
| | **Google Calendar + Cal.com** | bookings → pre-call brief, reminders, CRM stage | Cal.com webhook (exists) + Calendar API | P1 |
| | **Telegram** | personal alerts + one-tap Approve / Fix / Stop for all 5 people | Bot API (exists) | P1 |
| | **WhatsApp Business** | click-to-chat links now; inbound WhatsApp leads + local shops later | wa.me links (P1) → WhatsApp Cloud API (P2) | P1/P2 |
| | **Google Meet / Zoom transcripts** | call summaries + follow-ups | Meet transcripts in Drive (if our plan has them) or Zoom API / a note-taker such as Fireflies | P2 |
| | **Google Sheets / Drive** | imports/exports, document vault for tenders, team-friendly reports | Sheets + Drive API | P2 |
| | Slack / Notion | only if the team already uses them | APIs | P3 |
| **Website** | website forms | inbound capture with service dropdown | public form endpoint (to build) | P1 |
| | Google Analytics + Search Console | content and SEO results, UTM attribution | GA4 + GSC APIs | P2 |
| | Google Business Profile | reviews, posts, local leads | GBP API (needs approval) | P3 |
| **Freelance platforms** | Upwork | jobs from saved-search alert emails → GraphQL API when approved | Gmail parser → API | P1 |
| | Fiverr | Briefs and buyer messages from email | Gmail parser | P1 |
| | Freelancer.com | project search | official API (connector exists) | P1 |
| | Contra / PeoplePerHour | extra job feeds | email alerts | P3 |
| **Outbound** | Apollo | lead search by ICP | API (connector exists) | P1 |
| | Hunter (or ZeroBounce / NeverBounce) | email verification | API (connector exists) | P1 |
| | Instantly (or Smartlead) | warmed sending, sequences, reply webhooks | v2 API (connector exists) | P1 |
| | LinkedIn | profile research, posting, DMs: **manual-assist only** (no automation) | copy-ready drafts + deep links | P1 |
| **Communities** | Brave Search / Tavily | find buyer threads on Reddit, Quora, LinkedIn posts, forums | API (connector exists) | P1 |
| | Discord | buyer questions in servers we joined | bot | P2 |
| | Substack | RSS of chosen newsletters; our weekly digest (manual publish) | RSS | P2 |
| **Content** | Postiz (self-hosted) | posts to YouTube, Instagram, TikTok, LinkedIn, X, Facebook + stats | API (connector exists) | P1 |
| | YouTube Data API | competitor stats, our results | API (connector exists) | P1 |
| | Remotion | video templates and rendering | small Node service | P2 |
| | ElevenLabs | voiceover (founder voice, with consent) | API | P2 |
| | Pexels / Pixabay | b-roll | API | P2 |
| | Canva | carousels and thumbnails from brand templates | Canva Connect API | P2 |
| | HeyGen | avatar clips (optional) | API | P3 |
| **Tenders** | GeM + CPPP | daily bids | Apify actor (connector exists) + own fallback | P2 |
| **Offline** | Google Places | local shop lists | API (connector exists) | P2 |
| **AI** | Claude (main), Gemini (optional cheap tier) | all helpers | APIs | P1 |
| **Running it** | Postgres, backups, Sentry, Langfuse | reliability, cost and quality tracking | self-hosted / SaaS | P1 |

---

### F. Build roadmap (sprint by sprint)

Each sprint is about one week for one developer with Claude Code, unless noted. **Don't start the next sprint until the done check passes.**

#### Sprint 0: Baseline & real data (3-4 days, whole team, little code)

- [ ] **Time audit:** each of the 5 logs GTM tasks for 5 working days (task, minutes, tool used). Replace the estimates in Section C.
- [ ] **App inventory:** which apps each person uses daily; confirm P1 integrations.
- [ ] **Business Profile, real:** case studies with real numbers, pricing (one-time / monthly / AMC), do-not-offer list, top 10 buyer questions + answers, calendar link, sender names, website + portfolio URLs. Remove all `[REPLACE` / `[CUSTOMIZE` placeholders.
- [ ] **Golden sets:** each owner labels 50-100 real examples for their helpers (spread across the sprint, about 1 hour each).

**Done check:** time baseline recorded per task; offer check passes; golden sets exist for the 6 P1 helpers.

#### Sprint 1: Accuracy foundation + Phase 1.6 fixes

- [ ] Phase 1.6 fixes (Section 8):
  - Tier 1 / partnership → human only;
  - a unique prompt per writer helper;
  - placeholder facts blocked;
  - live health checks;
  - drop legacy tables.
- [ ] Section D items 2-10:
  - confidence routing;
  - hard validators;
  - fact grounding;
  - second-opinion check;
  - spot-check queue;
  - kill switches;
  - idempotent send keys;
  - edit capture;
  - live monitoring.
- [ ] Accuracy dashboard (Section D.11) + L1/L2/L3 level per task in Settings.
- [ ] Real Claude key; `python cli.py eval-helpers` on hold-out sets; fix prompts until bars pass.

**Done check:** every P1 helper shows its hold-out accuracy; "Stop all sending" works from Telegram; a deliberately bad draft (fake price, placeholder metric, double send) is blocked by validators in tests.

#### Sprint 2: Team backbone (Gmail + Calendar + Telegram)

- [ ] Gmail connection per teammate (read-only labels first): inbound leads, replies, platform alerts flow in automatically.
- [ ] Auto CRM logging: emails and meetings matched to deals by company domain (Gate 1).
- [ ] Telegram per person: personal alerts, Approve / Fix / Stop buttons for every L2 item, morning digest of their Today list.
- [ ] Personal Today lists per role (Section B).

**Done check:** a week of real email and meetings is logged to the right deals at ≥ 98% accuracy; each teammate approves items from their phone. **Target saving:** task 7 (CRM logging).

#### Sprint 3: Inbound Desk + calls

- [ ] Public website form endpoint (form key, honeypot, rate limit) + embeddable form with service dropdown.
- [ ] Inbound from Gmail, website, Cal.com, WhatsApp click-to-chat → 3 gates → Inbound Replier.
- [ ] First reply at L2 for 2 weeks, then L3 for Tier 2/3 if the bar holds; reply-window timer with backup escalation.
- [ ] Pre-call brief on every booking (L3); call summary + follow-up draft from transcripts (L2).

**Done check:** a real 11 PM lead gets a safe reply in < 60 s; 50 test messages with 0 guardrail breaks; time to first reply shown on Today. **Target saving:** tasks 3, 8, 9.

#### Sprint 4: Freelance platforms

- [ ] Upwork + Fiverr alert-email parsers (Gmail); Freelancer API live; apply for the Upwork API.
- [ ] Job scoring (L3) → only good jobs reach person 3's list; proposal drafts (L2) with case study + AMC upsell.
- [ ] Proposal tracking (sent / viewed / replied / hired) and win rate by service and budget.
- [ ] Profile Writer for every platform + a monthly listing-health task.

**Done check:** 1 week of real jobs: bad-fit rejection ≥ 95%, proposal approve-with-light-edit ≥ 60%. **Target saving:** tasks 1, 2.

#### Sprint 5: Outbound

- [ ] ICP editor per client → Apollo search → dedup → website facts → verification → scoring (L3).
- [ ] Sequences: first email per campaign L2, follow-ups L3; Instantly v2 campaigns; stop on reply.
- [ ] Reply Sorter (L3) → Inbox / Deal / suppression; response drafts (L2).
- [ ] Remove the raw SMTP path; sending domains warmed; unsubscribe in every email.
- [ ] Call list with brief + one-tap outcome log.

**Done check:** 100-lead pilot with 0 unverified emails, 0 suppressed contacts, 0 double sends; reply sorting ≥ 95% on 60 labelled replies. **Target saving:** tasks 4, 5, 6.

#### Sprint 6: Communities

- [ ] Brave/Tavily search with watchlists per service; daily budget cap; scoring L3.
- [ ] One-click capture (bookmarklet) for FB/LinkedIn/Quora threads; manual round list.
- [ ] Reply drafts (L2), human posts (L1), live URL pasted → reply tracker at 24 h / 72 h.
- [ ] Top questions → content topics; weekly Substack digest draft.

**Done check:** trap rejection ≥ 95% on 50 live threads; 10 real buyer threads/day. **Target saving:** task 10.

#### Sprints 7-8: Content (2 weeks)

- [ ] Topics (from real buyer questions + competitor winners) → scripts with hooks (L2).
- [ ] **Camera track first** (team records on phone): upload → auto-cut (auto-editor) → captions (WhisperX) → hook text + music → Remotion render.
- [ ] Carousels and thumbnails via Canva templates.
- [ ] Optional AI track: ElevenLabs voice + Pexels b-roll (+ HeyGen later).
- [ ] One-tap approval in Telegram with preview → Postiz posts to 6 platforms (L3 after approval) → 48 h / 7 d results back.
- [ ] Pause rules: rejected, unverified claim, negative comment alert, viral alert.

**Done check:** in one real week, 3 videos + 5 posts approved first time ≥ 80% and posted with confirmed URLs. **Target saving:** tasks 11, 12, 13.

#### Sprint 9: Money, reporting, follow-ups (all L3)

- [ ] Monday report to Telegram (pipeline, wins, MRR, cash in, hours saved).
- [ ] Stale-deal and AMC-renewal alerts with follow-up drafts.
- [ ] 20% partner commission ledger from won deals; payout reminders.
- [ ] Case-study drafts from won deals (L2).

**Done check:** report numbers match the DB exactly for 2 weeks; no due renewal missed. **Target saving:** tasks 15-18.

#### Sprint 10: Tenders + Offline (if GeM registered)

- [ ] GeM/CPPP daily pull; Tender Reader on PDFs; document-vault pass/fail; deadline reminders; Bid/Skip (L2); submit (L1).
- [ ] Local shop lists (Places) + printable route + visit log + WhatsApp follow-ups; QR campaigns tracked.

**Done check:** eligibility field accuracy ≥ 90% on 25 checked bids; 0 missed deadlines in 2 weeks. **Target saving:** task 14.

#### Sprint 11: Make it effortless for the 5 + promote to L3

- [ ] Usability pass: each teammate does their daily routine from phone + Today list; fix every friction point found.
- [ ] Promote eligible tasks to L3 (Section A rule); show hours saved per person per week.
- [ ] Compare against the Sprint 0 time audit.

**Done check:** measured manual GTM time down ≥ 60% vs Sprint 0, with spot-check error rate ≤ 2% on all L3 tasks.

#### Sprint 12: Design (the very last sprint, 1-2 weeks)

Starts only after Sprint 11's done check passes. Build the design target in **Section I** below: the SugarCRM-style look is the main theme. **Dark-mode colours stay exactly as they are.**

**Done check:**

- The 5 key screens in Section I.4 match the references.
- `git diff` shows zero changes to the `html.dark { … }` colour block in `dashboard/web/src/app/globals.css`.
- All 5 teammates finish their daily routine on the new screens without help.

---

### G. A normal day after automation

| Teammate | Morning (phone) | During the day | Weekly |
|---|---|---|---|
| Founder | approve Tier 1 replies + new campaigns (10 min) | calls | approve prompt updates; read Monday report |
| Sales | approve first emails of new campaigns; check sorted replies (15 min) | calls from the call list (briefs ready) | 15-min spot-check |
| Freelance | review 5-10 scored jobs with drafted proposals, submit on platforms (45 min) | answer client messages | update profiles when asked |
| Content & Communities | approve videos/posts (one tap); post 5-10 community replies from drafts (40 min) | record 1-2 camera clips | pick next week's topics |
| Ops & Inbound | review inbound handoffs; tender bid/skip (20 min) | take over Tier 1 inbound | spot-checks, commissions |

---

### H. Running cost (rough, verify current prices)

Expect roughly **$300-600/month** for the full setup:

- Claude API usage;
- 1 Apollo seat;
- verification credits;
- Instantly;
- search API;
- ElevenLabs;
- Apify.

Postiz, Remotion, WhisperX and auto-editor are self-hosted and free; the Oracle server already exists. Compare this against the hours saved each month from the accuracy dashboard.

---

### I. Design target (built last, in Sprint 12)

**References** (saved from the founder, Dec 29):

1. **Main theme:** the SugarCRM "Customer Journeys" dashboard screenshot. This sets the overall look, colours and UI style.
2. **Motion and flows:** the reference video (case pipelines board, "new case" modal form, zoom transitions into the journey board).
3. **Post composer layout:** the Pastis "Create Post" screenshot. Use its layout only; it follows the main theme's styling.

We copy the **style and layout ideas**, not their brand names, logos or wording. Our app keeps its own name and plain labels.

#### I.1 Colours

- **Dark mode: frozen. Do not change any value.** The `html.dark` block in `dashboard/web/src/app/globals.css` stays exactly as it is today:
  - canvas `#17171a → #0d0d0f → #09090b`;
  - glass `rgba(20,20,22,0.94)` / `rgba(28,28,31,0.96)`;
  - border `rgba(255,255,255,0.085)`, hairline `rgba(255,255,255,0.07)`;
  - ink `#f4f4f5`, muted `#9a9aa2`, obsidian `#fafafa`;
  - slate scale `#0c0c0e` … `#fafafa`.

  New components must use these existing tokens in dark mode, never new hard-coded colours.
- **Light mode = the SugarCRM look (main theme).** Today's light tokens are already close and become the reference palette:

  | Role | Token | Value | Used for |
  |---|---|---|---|
  | Canvas | `--gtm-canvas` | soft grey-lavender gradient (`#eef2ff → #f3f5fa → #e7ecf7`) | page background |
  | Cards | `--gtm-glass` / `--gtm-glass-strong` | frosted white (72% / 92%) | panels, cards, list rows |
  | Text | `--gtm-ink` / `--gtm-muted` | `#111827` / `#64748b` | headings / labels |
  | Primary | `--gtm-obsidian` | `#0d0e12` | active nav pill, selected card, primary buttons |
  | Positive / done | `--gtm-periwinkle` | `#8ea9f8` | "Sent / Done" pills, done connector lines, gauges, count badges |
  | Needs attention | `--gtm-coral` | `#e17066` | "Scheduled / Waiting / Overdue" pills, blocked connector lines (dashed), alert dots |

  Do not add other accent colours. The Pastis orange is **not** used; the primary button is the black pill.

#### I.2 Shapes, spacing, type

- **Big rounded shapes:** panels 28-32 px radius; inner cards 20-24 px; inputs and dropdowns fully rounded (pill-like, 16 px+).
- **Round icon buttons** (44 px circles, thin outline) for add / share / calendar / search / mail / notifications, as in the reference header and panel corners.
- **Pill navigation:** top nav as text items with a **black pill on the active item**. Sub-tabs are pills too ("Pipelines / In Progress / Completed").
- **Left sidebar: keep exactly as it is today** (`components/LeftRail.tsx`, current look and behaviour). Do not restyle or replace it.
- **Everything else matches the main reference as exactly as possible:** same header layout, nav pills, panel shapes, spacing, radii, shadows, font weights and colours.
- **Avatar-first rows:** every task, lead, job or post card starts with a person or account avatar (owner, AI helper or platform account), then a 2-line title, then a status icon on the right.
- **Typography:** keep Plus Jakarta Sans. Page title large and bold; panel titles medium; card text small and two lines max. Lots of whitespace, no dense tables except where data needs them.

#### I.3 Motion (from the video)

- Smooth **zoom + blur transitions** between overview and detail (board → journey → modal).
- Modals slide or scale in over a blurred background.
- Dropdowns expand in place, showing avatar stacks.
- All motion stays under 300 ms and respects `prefers-reduced-motion`.

#### I.4 The 5 key screens and what each maps to

| # | Our screen | Reference | How it looks |
|---|---|---|---|
| 1 | **Pillar workflow board** (each pillar: Find → Check → Write → Approve → Send → Track → Learn) | SugarCRM "Customer Journeys" board | Columns are the 7 steps; each holds stacked task cards (avatar + 2-line title). Right side: ✓✓ when done, 📅 when scheduled, ••• when waiting. **Thin connector lines** between steps: periwinkle solid = done path, coral dashed = blocked or waiting for a human. Team avatar strip on top with count badges (pending items per teammate; periwinkle = normal, coral = overdue). Last column is a grid of rounded tiles; the selected tile is black. |
| 2 | **Today + Inbox overview** | lower half of the SugarCRM screenshot | Left panel: Inbox table (star, title, status pill, scheduled/sent dates, assignee). Status pills: periwinkle "Sent", coral "Scheduled / Waiting". Right panel: big half-donut gauges for *Sent* vs *Waiting* counts with the number in a small circle badge. |
| 3 | **Deals & Inbox pipelines (kanban)** | video "Case Pipelines" | Pill tabs on top; columns (New / In Progress / Done) of rounded row cards: avatar, title, and a small grey line like "waiting 22 min" (time to first reply / time in stage). ••• menu per card. |
| 4 | **Create forms** (new campaign, new client, new watchlist, new source) | video "Processing of the New Case" modal | Centered rounded modal with a close circle. Labelled fields (Name with edit icon; Owner dropdown showing avatar + name + role; Team dropdown showing an avatar stack + team name; Budget; Description). |
| 5 | **Content composer** (write once, post to many accounts) | Pastis "Create Post" (layout only, main-theme styling) | Left: accounts list grouped by client, each avatar with a small platform badge (LinkedIn, Instagram, YouTube, X, TikTok, Facebook). Middle: calendar day view. Composer panel: account picker (avatar row, multi-select); text block with **per-platform character counter** (e.g. 522/4000); thread/variant blocks; Insert media, bold, emoji; tags, repeat, date-time picker; **Save draft** + black-pill **Schedule** button. Right: live **post preview** per platform. |

#### I.5 Shared components to build (once, reused everywhere)

PillNav · IconCircleButton · Avatar (+ count badge, + platform badge) · AvatarStack · StepColumn + TaskCard · ConnectorLines (SVG, solid/dashed) · StatusPill · HalfDonutGauge · KanbanColumn + RowCard · ModalForm · AvatarSelect (person / team) · Composer (+ CharCounter per platform) · PreviewCard · TileGrid.

#### I.6 Rules for the design sprint

- Only after all functional done checks pass. No design work blocks automation work.
- Style lives in tokens (`globals.css`) and shared components, not one-off classes.
- Contrast meets WCAG AA in both modes; every action works by keyboard.
- Phone views first for Today, Inbox and approvals (the team approves from phones).
- Dark mode: a test compares the `html.dark` block against a saved copy and fails on any change.

---

## Earlier status (v2 re-audit after commits `4ad83f4` → `b1312fe`)

**How it was checked:** fresh copy of `HEAD` in a scratch folder. 37/37 tests pass. The API was started in Practice Mode and every new workflow was triggered. All v1 audit checks were re-run against live public sources (Remotive, HN, StackExchange, YouTube, Google News).

### Phase scorecard

| Phase | Claimed | Real status | Verdict |
|---|---|---|---|
| 0: Stop false signals | Done | Truth chips, Practice banner, honest labels, real YouTube median, "handed_off" instead of fake "published", Autopilot no longer injects fake leads. All verified. | ✅ **Done** (2 small leftovers, see Appendix A) |
| 1: Structure | Done | New shared tables, workflow engine, 23 helper folders, connections page, job runner, renamed menu, all built. **But** it was added **next to** the old system instead of replacing it. Old pillar code still runs on old tables and the old AI router. Helpers are 6-line template prompts. Practice fixtures are template-generated, not recorded real data. | 🟡 **Scaffolded, not finished** |
| 2: Real services | Done | Real connectors written for Freelancer, Brave/Tavily search, Apify GeM, Google Places, Apollo, Hunter, Crawl4AI, YouTube, Postiz, Telegram. **But** nothing calls their `send()` when an item is approved. The Upwork connector does nothing without a Gmail parser. "Instantly" is a generic webhook, not Instantly's API. No video stack at all. | 🟠 **Partly** |
| 3: Design | Done | Plain menu, Today page, setup wizard, Money view exist. Jargon left in places ("Siri", "Swarm", "Gemini Stage 1", `trends.db`). | 🟡 **Partly** |
| 4: Autonomy | Done | Approval rates are measured, but auto-approve rules are **never applied** anywhere. Learning suggestions exist. | 🟠 **Display only** |

### The 6 problems that block "add keys and it just works"

1. **Two systems in one app.** 39 tables: the old 22 plus 17 new ones. The Inbox shows both, with mixed labels: `pillar3_qa` and `communities`, `pillar2_content` and `content`. The same thread appears twice. The worker runs the old Pillar 3 scan **and** the new Communities workflow every cycle.
2. **Real AI would get almost no context.** In real mode a helper sends only its 6-line `prompt.md` and the input JSON. It sends no Business Profile, no services or do-not-offer list, no brand voice, and no examples (`core/ai/runner.py:150-185`). Output would be generic.
3. **Approving never sends.** Real `send()` methods exist but nothing calls them, so Postiz, the email sender and Telegram are never reached from the Inbox.
4. **Clients and pillars are not scoped.** Every workflow runs for every client. Humble Solutions (active pillars 1-3) received AssignX outbound leads, GeM tenders and AssignX content in the test run.
5. **Practice passes because it was built to pass.** Trap rules hard-code the exact audit examples, e.g. `"payments operations specialist"` in `core/ai/practice.py`. The golden sets come from the same generator as the fixtures, so the check is circular. Anything new still scores wrong: three ordinary StackOverflow coding questions scored **9/10 buyer intent** through the old Communities path.
6. **Some counts are still invented.** "Results Reader reviewed 1 scheduled post" when none existed. "Daily Planner organized 15 tasks" while Today showed 8. Money's "45 qualified leads" counts sample data.

**Next step (v2):** do **Phase 1.5: Consolidate** (Section 8) before any more features. *(v3: mostly done; see "Latest status" above.)*

---

## Contents

0. [Latest status (v3 re-audit)](#latest-status-v3-re-audit-after-commit-5ae7fd4-phase-15-consolidate) · **[Next plans (v4): automation plan, Sprints 0-12](#next-plans-v4-automation-plan-for-our-5-person-team)** · [Earlier status (v2)](#earlier-status-v2-re-audit-after-commits-4ad83f4--b1312fe)
1. [The rules we build by](#1-the-rules-we-build-by)
2. [One workflow for everything](#2-one-workflow-for-everything) (now with the 3 lead gates)
3. [Plain names (renaming map)](#3-plain-names-renaming-map)
4. [Target structure: data, code, Practice Mode](#4-target-structure)
5. [Workflow per pillar](#5-workflow-per-pillar)
6. [AI helpers (agents) catalog](#6-ai-helpers-agents-catalog)
7. [Best tech, services and open-source repos](#7-best-tech-services-and-open-source-repos)
8. [Roadmap with "done" checks](#8-roadmap-with-done-checks)
9. [What we need from the team](#9-what-we-need-from-the-team)
10. [Appendix A: bugs found in the audit](#appendix-a-bugs-found-in-the-audit)
11. [Appendix B: platform reality check (Dec 2026)](#appendix-b-platform-reality-check-dec-2026)

---

## 1. The rules we build by

| # | Rule | What it means in practice |
|---|---|---|
| 1 | **Never lie on screen** | Every item shows **where it came from** (Upwork, Reddit, Apollo, Sample, Manual), **whether the AI was real or practice**, and **whether it was actually sent**. "Published" means a platform confirmed it, nothing else. |
| 2 | **Practice Mode = the real thing minus keys** | Same screens, same steps, same data shapes. Only two things swap: AI answers and outside services. Adding a key switches that one piece to real with **zero code changes**. |
| 3 | **One flow for everything** | Every pillar uses the same 7 steps (Section 2). Learn it once, use it everywhere. |
| 4 | **Humans approve anything that goes out** | Until a workflow has proven itself (measured approval rate), nothing is posted or sent without a click. Later we add "auto-approve" rules per workflow, one at a time. |
| 5 | **Plain words only** | No "Swarm", "Siri", "Gemini Stage 1", "Triage", "Choreography". Buttons say what they do: *Find jobs*, *Write reply*, *Approve*, *Send*. |
| 6 | **Safe for our accounts** | Use official APIs or paid data providers. Where a platform bans automation (LinkedIn, Facebook groups, Quora, Upwork bidding), the tool **prepares everything** and a human does the final click. |
| 7 | **Every outside service has a stand-in** | Each connector has a real version and a practice version with identical inputs and outputs. |
| 8 | **Measure everything** | Every run, AI call, cost, send, reply, and win is logged so we know what works and what it cost. |
| 9 | **Clients never mix** | Humble Solutions and AssignXperts data are fully separate in every query, job, setting, and number. A workflow only runs for a client whose `active_pillars` include it. |
| 10 | **Rules decide, AI advises** | Duplicates, lead owner, tier, and status moves are plain code. AI scores and explains; the rule decides. (Newsletter split: about 55% hard rules, 15% AI with limits, 30% human.) |
| 11 | **Speed to lead** | Every incoming lead gets a safe first reply within minutes, including nights and weekends. "Time to first reply" is a top number on the Today page. |
| 12 | **Offer first, automation second** | A client's workflows can't go live until its offer passes the What / Why / Who check (Section 4.6). |
| 13 | **Shadow before switch-on** | New rules and helpers run in *shadow mode* first. The system suggests, a human decides, and we measure agreement for 10-14 days before automating. |

---

## 2. One workflow for everything

Every pillar (Jobs, Content, Communities, Outbound, Tenders, Offline) runs the same 7-step loop:

```mermaid
flowchart LR
    A["1. FIND<br/>pull from sources"] --> B["2. CHECK<br/>score fit 1-10 + reasons"]
    B --> C["3. WRITE<br/>draft reply / bid / email / script"]
    C --> D["4. APPROVE<br/>human in the Inbox"]
    D --> E["5. SEND<br/>post / email / submit, or hand to human"]
    E --> F["6. TRACK<br/>replies, views, calls, wins"]
    F --> G["7. LEARN<br/>update scoring + writing"]
    G --> A
```

### Standard statuses (the same for every item, in every pillar)

| Status | Meaning | Who moves it |
|---|---|---|
| `found` | Pulled from a source, not checked yet | System |
| `skipped` | Checked and scored below the bar (reason saved) | System |
| `qualified` | Score is at or above the bar; worth acting on | System |
| `drafted` | AI wrote the reply, bid, email, or script | System |
| `in_inbox` | Waiting for a human decision | System |
| `approved` | Human said yes; ready to send | Human |
| `rejected` | Human said no (reason saved, used for learning) | Human |
| `handed_off` | Needs a manual post (copy is ready, link opened) | System |
| `sent` | **Confirmed** by the platform API, or a human pasted the live URL | System or human |
| `replied` | The other side answered | System or human |
| `won` / `lost` | Became a deal, or closed out | Human |
| `failed` | Send failed; retry or fix | System |

Every item also carries three **truth labels**:

- `origin`: `live` · `sample` · `manual` · `import`
- `ai_mode`: `real` · `practice` · `none`
- `send_mode`: `api` · `manual` · `not_sent`

The UI shows them as small chips on every card.

### The 3 gates every new lead passes (all pillars, before any AI writes)

These are plain-code rules, adapted from the newsletter's routing post.

**Gate 1: Is this company already known? (dedup)**

1. Take the email domain (the part after `@`) or the website domain.
2. Personal mailbox (gmail, yahoo, outlook, hotmail, icloud, proton…) → match on the full email only. If the company name matches a known account, flag it for a human.
3. Company domain → look for an existing account in **any pillar**: Jobs, Communities, Outbound, Tenders, Offline, Deals.
4. Found → attach to that account, keep its owner, and add an audit note: "Matched on company domain, owner kept". Outbound never cold-emails a company already in talks elsewhere.
5. Edge cases go to a human: sister companies (keep a pre-listed map), an agency enquiring for its client (name vs domain mismatch), an account with no owner (send to Gate 2, never leave it unassigned).

**Gate 2: Which tier?**

| Tier | Signals (set per client) | Owner | Who replies first |
|---|---|---|---|
| 1. Strategic | budget/size above the line, named target account, AMC + build together, partner agency | Founder | a human, with an instant alert |
| 2. Standard qualified | score ≥ 7 and matches a service | round-robin across the team | a human within the agreed reply window; if it lapses, alert the owner and a backup |
| 3. Not a fit / just exploring | vague, vendors, services we don't offer, job seekers | nurture | automatic resource email or nurture sequence; re-enters at Gate 1 on a new buying signal |

**Gate 3: May the AI speak?**
Only for Tier 2/3 items whose inquiry type and service are on the approved list. "Something else", pricing, legal, timelines, discounts, complaints → human only.

---

## 3. Plain names (renaming map)

### Main menu

| Today in the app | New name | Notebook item |
|---|---|---|
| Command Center | **Today** (task list for the day) | n/a |
| Approval Desk / Review & Approve | **Inbox** | n/a |
| 1. Platform listing | **1. Get Listed & Win Jobs** | Platform listing |
| 2. Content | **2. Content** | Content (camera / non-camera) |
| 3. Q/A websites | **3. Communities** | Q/A websites, groups |
| 4. Outbound | **4. Outbound** | Email marketing, cold calls, data scraping → ICP |
| 5. Gem Portal / Govt. | **5. Govt Tenders** | GeM Portal / Govt. contracts |
| Offline | **6. Offline & Partners** | Visiting cards → stores → referrals → agencies (20%) |
| Website + Portfolio (CRM, analytics) | Split: **Deals** + **Website & Portfolio** | Website + Portfolio, cash flow |
| Clients & Handles | **Settings** → Clients · Accounts · Connections · Business Profile | What / Why / Who → ICP |

### Things to remove or rename in the UI

| Remove / rename | Replace with |
|---|---|
| "Live AI Swarm", agent choreography animation | Remove. Show a simple **Activity log** ("Job Finder checked 12 jobs, 3 good"). |
| "Claude Siri Copilot" orb | **Assistant** (chat + voice). Same feature, plain name. |
| "Practice Mode" button (unclear) | A **Practice Mode banner** at the top whenever any AI or service is not real, with a link to Connections. |
| "Gemini ≥ 7 Triage → Claude Brand-Voice Draft" | "Find → Check → Write → Approve" |
| `trends.db`, `questions.db`, "Stage 1" | Remove internal names from the UI. |
| "90/10 Value Reply", "Zero-Spam & Link Policy" chips | Move into Settings → Business Profile → Reply Rules. |

### AI helper names (plain job titles)

Job Finder · Profile Writer · Bid Writer · Buyer Finder · Reply Writer · Topic Finder · Competitor Watcher · Script Writer · Hook Checker · Fact Checker · Video Maker · Video Editor · Post Scheduler · Results Reader · Lead Finder · Lead Checker · Email Writer · Reply Sorter · Call Prep · Tender Finder · Tender Reader · Shop Finder · Partner Finder · Daily Planner · Assistant.

---

## 4. Target structure

### 4.1 Core data objects (one model for all pillars)

Today the app has 22 tables, with each pillar inventing its own shape. Replace them with **one shared core** plus small per-pillar detail fields.

```mermaid
erDiagram
    CLIENT ||--o{ ACCOUNT : has
    CLIENT ||--o{ CONNECTION : uses
    CLIENT ||--o{ SOURCE : watches
    SOURCE ||--o{ FIND : produces
    FIND ||--o| OPPORTUNITY : "qualifies into"
    OPPORTUNITY ||--o{ DRAFT : gets
    DRAFT ||--o| INBOX_ITEM : "waits in"
    INBOX_ITEM ||--o{ SEND : "goes out as"
    SEND ||--o{ OUTCOME : produces
    OPPORTUNITY ||--o| DEAL : "becomes"
    DEAL ||--o{ COMMISSION : "pays"
    RUN ||--o{ AI_CALL : logs
```

| Object | What it is | Key fields |
|---|---|---|
| **Client** | Humble Solutions, AssignXperts, future clients | name, regions, services, ICPs, brand voice, monthly AI budget |
| **Account** | Our handles (Upwork profile, YT channel, LinkedIn page, sending inbox) | platform, handle, URL, owner, status |
| **Connection** | An outside service + key (Apollo, Postiz, Claude…) | service, mode (`real`/`practice`), health, last check |
| **Source** | What we watch (keyword set, subreddit, competitor, tender category, map area) | pillar, type, query, schedule, active |
| **Find** | One raw thing pulled (a job, thread, video, company, tender, shop) | source, external_id (dedupe key), URL, title, body, raw JSON, `origin` |
| **Opportunity** | A Find worth acting on | score 1-10, reasons, matched service, region, `status` |
| **Draft** | What the AI wrote | kind (reply/bid/email/script/checklist), text, versions, `ai_mode`, checks passed |
| **Inbox item** | A decision for a human | assignee, due time, priority, decision, reason |
| **Send** | One thing that went out | channel, `send_mode`, live URL or message ID, sent_at, error |
| **Outcome** | What happened after | replied, views, clicks, call booked, won value |
| **Deal** | Revenue | stage, one-time value, monthly value (MRR), partner, source pillar |
| **Commission** | 20% partner share | deal, partner, amount, status (pending/ready/paid) |
| **Run** | One job execution | workflow, trigger (schedule/button/assistant), counts, warnings, duration |
| **AI call** | One model call | helper name, model, `ai_mode`, tokens, cost, latency, schema valid |

Every row has `client_id`. Every query goes through one helper that **requires** `client_id`, so mixing clients is impossible by design.

### 4.2 Code layout (target)

```
core/
  models/          # the shared objects above
  workflow/        # the 7-step engine + status rules (one place)
  jobs/            # scheduler + queue + retries + rate limits (all pillars)
  ai/              # model router, practice AI, cost + budget guard
  connectors/
    base.py        # Connector interface: fetch() / send() / health()
    practice/      # stand-ins that return realistic recorded data
    apollo/ postiz/ youtube/ freelancer/ gem/ search/ maps/ email/ telegram/ ...
helpers/           # one folder per AI helper
  job_finder/      #   prompt.md + schema.py + examples.jsonl (golden set) + README
  reply_writer/
  ...
workflows/
  jobs/ content/ communities/ outbound/ tenders/ offline/   # step definitions only
dashboard/         # API + web (UI reads only from core, never from a pillar directly)
tests/
  contract/        # same workflow, practice vs recorded-real, must match shape
  golden/          # helper quality checks
  e2e/             # click-through of each workflow in practice mode
```

### 4.3 Practice Mode, done properly (the most important part of Phase 1)

The current mock gives almost everything 9/10 and writes off-topic drafts. In the test run, a *"Payments Operations Specialist"* job got a 9/10 web-build fit, and a WordPress-hacked question got an agency-overflow reply. That hides real bugs.

**New Practice Mode:**

1. **Recorded real data, not invented data.** For each connector, save 30 to 100 real responses once (real Upwork-style jobs, real Reddit threads, real Apollo results, real GeM bids) into `connectors/practice/fixtures/`. Practice fetches replay them. They are labelled `origin=sample` on screen.
2. **Labelled examples drive practice AI.** Each helper has a golden set (`examples.jsonl`) with input → expected score/category and a good example output. The practice AI:
   - returns the **labelled answer** when the input is a known example;
   - otherwise uses a **simple, honest rule** (keyword and ICP match) that produces a **spread** of scores (2 to 9), never a constant;
   - writes drafts from **templates that use the actual input** (title, pain, service), so they stay on topic.
3. **Same contract both ways.** Every helper returns a Pydantic schema. Contract tests run each workflow with practice AI **and** against recorded real model outputs. Both must validate. When keys arrive, only quality changes, never shape.
4. **Practice sending.** Practice connectors "send" into a log and return a fake message ID marked `send_mode=practice`. The UI never shows "Published" for these.
5. **Switch per piece.** Settings → Connections lists every service with a Real/Practice toggle and a health check ("Claude: real ✓", "Apollo: practice"). A banner shows while anything is in practice.
6. **Quality gate when keys arrive.** One command runs every helper's golden set against the real model and prints accuracy, cost, and failures. A helper goes live only if it passes its bar (for example, intent scoring ≥ 85% within ±1 of the label).

**v2 corrections (from the re-audit):**

7. **Golden sets must be independent of the practice rules.** They are written or labelled by a human from **real** posts, jobs, companies and tenders, never produced by the same generator as the fixtures. Practice rules must not contain strings copied from golden examples. Keep a hidden 20% hold-out set that the practice rules are never tuned on.
8. **Trap and messy-input categories in every golden set:** gibberish ("asdf"), "just exploring", requests for services we don't offer, custom price requests, job seekers, students, "Show HN"/self-promotion, coding help questions, news articles, and angry or emotional messages.
9. **Test without sending.** Every new writer runs first with the send path cut. Three test inputs are checked (normal question, price question, unoffered service) before sending is switched on. In practice mode this is the default; in real mode it's the first step of the quality gate.
10. **20-sample rule.** No new prompt or sequence is scaled until a human has reviewed 20 real outputs.
11. **Real mode gets full context.** Each real call sends: helper prompt + client Business Profile block (services, do-not-offer list, ICP, regions, case studies, brand voice, reply rules) + 3-5 good examples from `examples.jsonl` + the input. Use prompt caching for the Business Profile block.
12. **No silent fallback.** If a real call fails, the item shows `ai_mode=practice` **and** an "AI error, using practice answer" warning in the Inbox, and the run is marked `completed_with_warnings`.

### 4.6 Offer check (setup gate per client)

Before any workflow goes live for a client, Settings → Business Profile must answer, in the buyer's words:

1. **Who is it for?** (ICP, region, size)
2. **What problem does it solve this month?** (pain in their words, the result after buying)
3. **Why believe us?** (real case study numbers, guarantee or low-risk first step)

Plus a **reply rules block** that every writer uses:

- Approved services list **and** a "do not offer" list.
- "Don't guess" triggers → hand to a human: custom pricing, discounts, timelines, legal, complaints, enterprise requests, anything not in the FAQ.
- Never book or confirm a slot. Offer the calendar link and say a person will confirm.
- For vague messages, ask one short clarifying question; never invent a need.
- The 10 real buyer questions with approved answers (from the last 30 inbound messages).

### 4.4 One job runner for all pillars

One scheduler runs every workflow at its own time (v2: the current worker runs 4 workflows every cycle and ignores these times; fix in Phase 1.5):

| Workflow | Default schedule | Notes |
|---|---|---|
| Jobs: find + check | every 30 min (working hours, client time zones) | dedupe by external_id |
| Communities: find + check | every 30 min | search-API budget cap per day |
| Content: competitor watch | daily 7:00 | real per-channel median |
| Content: results reader | 48 h and 7 days after each post | |
| Outbound: reply sorter | every 15 min | from the sending tool's webhook |
| Tenders: find + read | daily 8:00 IST + 18:00 IST | deadline reminders T-7, T-3, T-1 |
| Daily Planner | daily 8:30 local | builds the **Today** list |
| Weekly digest + learning | Fridays | |

Each job has: retries with backoff, per-connector rate limits, a daily cost cap, a `Run` record, and an alert to Telegram if it fails twice.

### 4.5 Users and roles

| Role | Can |
|---|---|
| Founder / Admin | everything, connections, budgets |
| Operator | Inbox, manual posting, Today list |
| Sales | Outbound, Deals, calls |
| Content | Content pillar, approve scripts/videos |
| Partner (external) | only the Partner Portal: their leads and commissions |

---

## 5. Workflow per pillar

Each pillar is described as **Goal → Setup inputs → Steps (A = automatic, H = human) → Connectors → Practice behaviour → Numbers we track → Done check.**

### 5.1 Pillar 1: Get Listed & Win Jobs

**Goal:** be visible on the platforms buyers search, and win jobs there with fast, sharp proposals that upsell AMC.

The current build only does job scoring, and its jobs actually come from Remotive and HN (full-time roles), labelled as Upwork/Toptal. Upwork RSS was discontinued in Aug 2024. Fiverr and Toptal are not bidding platforms. This pillar needs two halves.

**Half A: Get listed (profiles & directories)**

| Step | Who | What |
|---|---|---|
| A1 | H | Settings → Accounts: add each profile (Upwork, Fiverr, Freelancer, Toptal, Contra, PeoplePerHour, Clutch, GoodFirms, DesignRush, Google Business Profile, LinkedIn company page). |
| A2 | A | **Profile Writer** drafts or improves the title, overview, gig packages (one-time + monthly tiers), FAQs and tags for each platform, using services, ICPs and case studies. |
| A3 | H | Approve in Inbox → paste into the platform (copy button + direct link). |
| A4 | A | Monthly **listing health check**: completeness checklist, reviews count, response time, missing portfolio items → tasks in Today. |
| A5 | A | Ask-for-review task after every won deal (template ready). |

**Half B: Win jobs**

| Step | Who | What |
|---|---|---|
| B1 | A | **Job Finder** pulls jobs from real sources (below) every 30 min. |
| B2 | A | **Lead Checker** scores fit 1-10 with reasons: service match, budget, client history, region, red flags. |
| B3 | A | **Bid Writer** drafts the proposal: hook on their problem, 2-3 line plan, relevant case study, AMC/monthly upsell, one question. |
| B4 | H | Approve or edit in Inbox → **submit manually on the platform** (automated bidding breaks platform rules). |
| B5 | H | Paste proposal URL → status `sent`; later mark viewed / replied / hired. |
| B6 | A | Learning: win rate by service, budget band, and proposal style feeds back into scoring. |

**Connectors (best to fallback):**

| Platform | Real source | Notes |
|---|---|---|
| Upwork | Official GraphQL API (apply for access with a business case) → or a job-alert service built on the official API → or Upwork saved-search **email alerts parsed from Gmail** | Do not scrape Upwork. Bids are always manual. |
| Freelancer.com | Official public API (project search) | Good automation candidate. |
| Fiverr | No job feed. "Fiverr Briefs" arrive by email/app → parse email | Mainly Half A (gig optimisation). |
| Toptal | Application-based network | Half A only (profile + application checklist). |
| Remote job boards (Remotive, HN "Who's hiring", Wellfound) | Their APIs/feeds | Keep, but **label honestly** as "Job board", not Upwork. Many are full-time roles; filter for contract. |

**Practice:** 60 recorded real job posts with labelled fit scores (including bad fits like "Payments Operations Specialist" that must score ≤ 3).

**Numbers:** jobs found, % qualified, proposals sent, reply rate, win rate, revenue per platform, time from post to bid.

**Done check:** a known bad-fit job scores ≤ 3; a known great fit scores ≥ 8; the proposal mentions the client's actual problem; every job shows its true platform.

---

### 5.2 Pillar 2: Content (the machine from the video)

**Goal:** turn real buyer questions and competitor winners into posts and videos for YouTube, TikTok, Instagram, LinkedIn, X and Facebook, with one approval, then auto-post and learn.

Video squad → our plain steps:

| Video squad | Our step | Helpers | Real tech |
|---|---|---|---|
| Researcher (Trend Spotter, Reddit Miner, YouTube Scout, Keyword Finder, Topic Ranker) | **1. Find topics** | Topic Finder | Questions from Pillar 3 + YouTube Data API (search, stats) + keyword data (DataForSEO or Google Ads Keyword Planner) + Google Trends via a search/SERP API |
| Competitor Researcher (Profile Tracker, 24h Watcher, View Counter, Viral Picker, Format Decoder) | **2. Watch competitors** | Competitor Watcher | YouTube Data API v3 (real view counts, **per-channel median of the last 20 videos**). IG/TikTok via Apify actors (accept ToS risk) or manual paste |
| Script Writer & Hooks (Style Learner, Script Writer, Hook Generator, Hook Scorer, Fact Checker) | **3. Write** | Script Writer, Hook Checker, Fact Checker | Claude + brand voice + our past best scripts as style examples; Fact Checker blocks any number not found in the Business Profile |
| Video Generator (AI Avatar, Voice Clone, Scene Builder, B-roll Finder, Lip Sync) | **4. Make video** | Video Maker | Voice: ElevenLabs (founder voice clone, with consent). Avatar: HeyGen API. B-roll: Pexels/Pixabay API. Assembly: **Remotion** (React, same stack as our dashboard) or Creatomate (template API) |
| Video Editor (Cut, Caption, Motion, Sound, Thumbnail) | **5. Edit** | Video Editor | auto-editor (silence cuts for camera videos), WhisperX/faster-whisper (word-level captions, burned in), licensed music library, thumbnail from an image model + template |
| Approval Taker (Approval Desk, Feedback Fixer, Scheduler, Auto Uploader, Analytics Loop) | **6. Approve & post** → **7. Learn** | Post Scheduler, Results Reader | Inbox + Telegram approval message; **Postiz** (self-hosted, public API) posts to YT/TikTok/IG/LinkedIn/X/FB; results pulled at 48 h and 7 days |

**Two tracks:**

- **Camera:** the team records a raw clip → uploads in the app → Video Editor auto-cuts, captions, adds hook text and music → Inbox.
- **Non-camera:** fully AI: script → voice → avatar or b-roll → captions → Inbox. Written posts (LinkedIn/X threads, carousels) go the same way without video.

**Steps:**

| Step | Who | What |
|---|---|---|
| 1 | A | Weekly: Topic Finder ranks 10 topics from buyer questions + search demand + competitor winners (each topic shows its evidence). |
| 2 | H | Pick topics (or "auto-pick top 3"). |
| 3 | A | Script Writer writes 3 hooks + script per channel format. Hook Checker scores hooks. Fact Checker flags claims. |
| 4 | A | Video Maker / Video Editor render a draft video, captions and thumbnail. |
| 5 | H | **One approval** (Inbox or a Telegram message with preview + Approve/Fix buttons). "Fix" sends a note back to the Feedback step and re-renders. |
| 6 | A | Post Scheduler puts it in the best slot per channel via Postiz → status `sent` only when Postiz confirms. |
| 7 | A | Results Reader pulls views, watch time, clicks and leads at 48 h / 7 d → updates topic and hook scores. |

**"Pause the loop" rules (from the video):**

| Trigger | Action |
|---|---|
| Human rejects | Stop that piece, save the reason, learn from it |
| Fact Checker finds an unverified claim | Block posting until a human edits |
| Angry / negative comment detected | Alert + suggested reply in Inbox |
| Post goes viral (> 3× channel median at 48 h) | Alert: reply to comments, make a follow-up, consider boosting |

**Practice:** recorded real YouTube stats for 5 competitor channels; sample renders (a short real MP4 from a template) so the whole flow is visible.

**Numbers:** pieces posted per week per channel, approval rate on first try, views/post vs median, leads from content (UTM), cost per video.

**Done check:** the competitor watcher flags only genuinely above-median videos (not 8 of 8); a rejected piece never posts; "posted" items have a real platform URL.

---

### 5.3 Pillar 3: Communities (Q/A sites & groups)

**Goal:** find people asking for exactly what we sell, and answer helpfully with a human posting from our real accounts.

**Reality check (Dec 2026):** Reddit shut down RSS feeds on **13 Nov 2026**, closed new public-API requests on **31 Oct 2026**, and ends remaining public access in **March 2027**. Our current Reddit adapter (RSS/JSON) is effectively dead (every subreddit returned 429 in the test). LinkedIn, Facebook groups and Quora have no allowed automation.

**New design: search, don't scrape.**

| Step | Who | What |
|---|---|---|
| 1 | H | Setup: **Watchlists** = keyword sets per service ("website keeps crashing", "need shopify developer", "white label dev partner") + community list (subreddits, FB groups, LinkedIn groups, Discord servers, Quora spaces, Substack pubs). |
| 2 | A | **Buyer Finder** queries a **web search API** with site filters (`site:reddit.com`, `site:quora.com`, `site:linkedin.com/posts`, `site:indiehackers.com` …) for fresh results, plus Discord (our bot, only in servers we joined) and Substack RSS. |
| 3 | A | **Lead Checker** scores buyer intent 1-10 with a **written reason**, region, service match, thread age. Questions from students, devs asking code help, news and "Show HN" posts score low. |
| 4 | A | **Reply Writer** drafts a helpful answer (diagnosis first, no link unless asked), adapted to the community's tone. |
| 5 | H | Inbox → **Open thread + Copy reply** in one click → human posts → pastes live comment URL → `sent`. |
| 6 | A | Reply tracker re-checks the thread (via search API or the URL) at 24 h / 72 h; replies go to Inbox; DM/call interest → Deal. |
| 7 | A | Top questions flow to Content (Topic Finder). Fridays: best answers compiled into the Substack digest (draft → approve → manual publish). |
| 8 | H | Daily "manual round" list for private groups (FB/LinkedIn): links + "mark checked" + quick capture box (paste the thread → AI drafts). |

**Source labels must be honest:** HN is "Hacker News", StackExchange is "Stack Overflow", news is "News". Never re-label them as LinkedIn/Quora/Substack (today's code does this).

**Connectors:** a web search API (Brave Search API, Exa, Tavily or SerpAPI: pick one primary, one fallback); Discord bot; Substack RSS; browser bookmarklet / extension for one-click capture from any page.

**Practice:** 80 recorded real threads with labelled intent (including traps: memes, homework, job seekers, "Show HN").

**Numbers:** threads found, % qualified, replies posted per day, reply-to-conversation rate, conversations → calls → deals.

**Done check:** a "Show HN" post scores ≤ 3; a "need a dev to fix my Shopify checkout" post scores ≥ 8; the WordPress-hacked question gets a WordPress-security answer.

---

### 5.4 Pillar 4: Outbound (email, calls, lead data)

**Goal:** a steady list of verified ICP leads, personalised sequences sent safely, replies sorted, calls booked.

| Step | Who | What |
|---|---|---|
| 1 | H | Setup: ICP filters per client (industry, size, region, titles, tech stack, hiring signals) + sending domains + calendar link. |
| 2 | A | **Lead Finder** pulls companies + contacts from **Apollo API** (search by ICP filters). Optional: CSV import, domain list, Google Maps (local), job-post signals. |
| 3 | A | **Website reader** crawls each company site (Crawl4AI/Firecrawl) for stack, speed issues, recent news → personalisation facts. |
| 4 | A | **Email verifier** (Hunter, ZeroBounce, NeverBounce or MillionVerifier) → drop risky emails. |
| 5 | A | **Lead Checker** scores ICP fit 1-10 with reasons; only ≥ 7 continue. |
| 6 | A | **Email Writer** writes a 3-4 step sequence (< 110 words each, one real personal fact, one question, opt-out line). **Call Prep** writes a 60-second call brief. |
| 7 | H | Inbox: approve the **campaign template + first 10 samples**, then batches. |
| 8 | A | Push to a **sending tool** (Instantly or Smartlead) with warmed secondary domains, never raw SMTP from the main domain. |
| 9 | A | **Reply Sorter** classifies replies (interested / later / not interested / unsubscribe / out-of-office) from the sending tool's webhook → Inbox / Deal / suppression list. |
| 10 | H | Calls: daily call list with brief + one-click log outcome. Booked → Cal.com → **pre-call brief** auto-made. |

**Compliance built in:** unsubscribe in every email, global suppression list, UK/EU legitimate-interest note, send caps per inbox, no LinkedIn automation (manual-assist only).

**Practice:** recorded Apollo-shaped results (fictional companies clearly labelled `sample`), practice sender that logs instead of sending.

**Numbers:** leads found → verified → qualified, open/reply/positive-reply rate per sequence, calls made → booked → won, cost per meeting.

**Done check:** no email can be sent without verification + approval; replies land correctly sorted; samples never mix into real campaigns.

---

### 5.5 Pillar 5: Govt Tenders (GeM & CPPP)

**Goal:** never miss a relevant government tender; decide bid/no-bid in minutes; never miss a deadline.

**Reality:** GeM has **no official public API**. Today's "GeM discover" is a Google News search and returned 0 results. Public bid lists are readable on `bidplus.gem.gov.in` and the CPPP GeM data pages on `eprocure.gov.in`. Several Apify actors scrape them; some sources report captcha gating, so verify with a small test.

| Step | Who | What |
|---|---|---|
| 0 | H | Prerequisites: GeM seller registration, correct categories, MSME/Startup India certificates, document vault (PAN, GST, turnover, experience letters). |
| 1 | H | Setup: categories + keywords ("website development", "AMC software", "portal maintenance"), states, min/max value. |
| 2 | A | **Tender Finder** pulls new bids twice daily from GeM bid list + CPPP (own Playwright scraper or Apify actor; paid aggregator such as BidAssist/TenderDetail as fallback). Dedupe by **bid number**. |
| 3 | A | **Tender Reader** downloads the bid PDF, extracts eligibility (turnover, years, past orders, EMD, MSME/startup exemptions, OEM needs, deadline, pre-bid date). |
| 4 | A | Bid/No-bid score 1-10 with **pass/fail per eligibility rule** against our document vault. |
| 5 | H | Inbox: Bid or Skip (reason). |
| 6 | A | Bid pack: checklist, documents mapped, draft technical response, price sheet template; deadline reminders T-7/T-3/T-1 to Telegram. |
| 7 | H | Submit on GeM (always manual, with DSC). Log the bid. |
| 8 | A | Results tracker: L1 price, winner, our rank → pricing intelligence for next bids. |

**Practice:** 40 recorded real GeM bids with labelled eligibility results.

**Numbers:** relevant tenders found per week, bids submitted, win rate, average L1 gap.

**Done check:** every tender shows its real GeM bid number and real deadline (not an article's publish date); no fake tenders anywhere.

---

### 5.6 Pillar 6: Offline & Partners

Notebook chain: **Visiting cards → Grocery/local stores → Referrals → Tech-partner marketing agencies (20% revenue share).**

| Flow | Steps |
|---|---|
| **Visiting cards** | Create campaign → app generates a **real QR image** (per campaign/person) with UTM → short landing page with Cal.com + WhatsApp button → scans and bookings tracked in Deals. |
| **Local stores** | **Shop Finder** pulls shops by area + category from Google Places API → score (no website, low reviews, no online ordering) → printable visit route + 1-page pitch → mobile **visit log** (visited / interested / follow-up date) → WhatsApp follow-up template → Deal. |
| **Referrals** | Every client gets a referral code/link → referred leads tracked → reward ledger. |
| **Agency partners (20%)** | **Partner Finder** lists marketing agencies (Clutch, Google Maps, Apollo) → outreach via Pillar 4 → onboarding → **Partner Portal** (register lead, co-sell kit, status) → 20% commission ledger → payout. |

**Numbers:** cards → scans → bookings; shops visited → interested → won; partners active; partner-sourced MRR; commissions owed/paid.

---

### 5.7 Inbound Desk (new in v2)

**Goal:** no lead waits. Every lead that comes *to* us gets a fast, safe first reply, the 3 gates, and an owner.

**Why:** most of our pillars create inbound leads: website form, QR-card landing page, content CTAs, community DMs, partner-portal referrals, Cal.com, and Meta/Google ads for us and our marketing clients. The newsletter's rule of thumb: if more than one-third of leads wait 7+ hours for a first reply, fix reply speed before spending more on ads.

| Step | Who | What |
|---|---|---|
| 1 | A | Capture from: website form webhook, QR landing page, partner portal, Cal.com, email inbox, WhatsApp click-to-chat, ad lead forms. |
| 2 | A | Form design rule: a **dropdown of our services + "Something else"**, an inquiry type (pricing / book a call / partnership / support / other), and required work email + company. Free text is optional and never the only thing the AI reads. |
| 3 | A | Gate 1 (dedup), Gate 2 (tier), Gate 3 (may the AI speak), from Section 2. |
| 4 | A | **Inbound Replier** sends a first reply within 60 seconds: greet by name, answer the question using only approved facts, offer the calendar link, say a person will confirm. Under 120 words. Never prices, never books, never offers unlisted services. |
| 5 | A | Team alert (Telegram) with the lead, tier, the reply sent, and a WhatsApp click-to-chat link. |
| 6 | H | The owner takes over within the reply window; otherwise escalate to the backup. |
| 7 | A | Track time to first reply, time to human reply, booked rate, and after-hours share. |

**Autonomy note:** the step-4 first reply is the **first** workflow allowed to auto-send, and only after it passes the test-without-sending check and 20 reviewed samples. Everything else stays human-approved.

**Practice:** 30 recorded inbound messages, including traps (gibberish, price-only, unoffered service, angry customer, an agency asking for its client).

**Done check:** all trap messages get either a single clarifying question or a human handoff; none get a price, a booked slot, or an invented service.

### 5.8 Shared: Inbox, Deals, Website & Portfolio, Money

- **Inbox:** one list for every decision across pillars. Filters: pillar, client, type, due. Keyboard shortcuts (A approve, E edit, R reject). Mobile-friendly. Telegram approvals for quick yes/no.
- **Deals (CRM):** stages New → Contacted → Call booked → Proposal → Won / Lost. Each deal records **source pillar**, **one-time value** and **monthly value (MRR)**, AMC start/renewal date, partner (if any). Stage moves follow written rules (what must be true to move). Optional sync to HubSpot/Twenty.
- **Deal helpers (v2, inspired by the "Claude as VP of Sales" areas):**
  - **Call Summary:** after a Cal.com call, it turns the notes or recording into a summary, next steps, and a follow-up email draft for approval.
  - **Objection Library:** approved answers to common pushback ("too expensive", "we have a freelancer", "not now"), used by every writer.
  - **Stuck-deal Watcher:** flags deals with no movement in X days and AMC renewals due in 30 days → Today list.
  - **Weekly Report:** an automatic Monday summary of pipeline, wins, MRR change, and top pillar, sent to Telegram.
  - Use a light SMB qualification check (budget, decision-maker, timeline, need), not enterprise MEDDIC.
- **Website & Portfolio:** after every win, a **Case Study Writer** drafts a portfolio entry (problem → solution → result) for approval → publishes to the website (CMS/Git) and to every listing profile (Pillar 1). Site health check (speed, SEO basics) monthly.
- **Money view ("Business is nothing without cash flow"):** MRR, one-time revenue, AMC renewals due, partner payouts due, AI + tools spend, revenue per pillar, cost per lead per pillar.

---

## 6. AI helpers (agents) catalog

**Model tiers** (pick per helper; IDs set in one config file, never in code):

| Tier | Use for | Suggested model (verify at build time) |
|---|---|---|
| Fast & cheap | scoring, sorting, extraction, labelling | Claude Haiku 5.5 or a Gemini Flash model |
| Writer | replies, bids, emails, scripts | Claude Sonnet 5.6 |
| Thinker | Assistant, planning, hard documents (tender PDFs) | Claude Opus 5.6 |

`config/routing.yaml` still names `claude-sonnet-4-6`. Update it to the current models.

| Helper | Pillar | Tier | Input → Output (schema) | Guardrails | Golden set |
|---|---|---|---|---|---|
| Job Finder | 1 | none (code) | sources → Finds | dedupe, honest platform label | n/a |
| Lead Checker (jobs) | 1 | Fast | job → score, reasons, service, red flags | must give reasons | 60 |
| Bid Writer | 1 | Writer | job + KB → proposal | ≤ 180 words, 1 case study, 1 question | 20 |
| Profile Writer | 1 | Writer | platform + KB → profile/gig copy | platform char limits | 10 |
| Buyer Finder | 3 | none (code) | watchlists → Finds | daily search cap | n/a |
| Lead Checker (threads) | 3 | Fast | thread → intent, reasons, region, service | traps score low | 80 |
| Reply Writer | 3 | Writer | thread + KB → reply | no links unless asked, banned phrases, no em dashes | 30 |
| Topic Finder | 2 | Fast | questions + stats → ranked topics with evidence | evidence required | 20 |
| Competitor Watcher | 2 | none (code) + Writer | channel stats → outliers + decoded format | real median | 15 |
| Script Writer | 2 | Writer | topic + style examples → hooks + script | channel length rules | 20 |
| Hook Checker | 2 | Fast | hooks → scores + reasons | rubric | 40 |
| Fact Checker | 2 | Fast | script + KB → unverified claims list | blocks posting | 30 |
| Results Reader | 2 | Fast | metrics → insights + next actions | n/a | 10 |
| Lead Finder | 4 | none (code) | ICP → leads | verified emails only | n/a |
| Lead Checker (companies) | 4 | Fast | company facts → ICP score + pain | reasons | 50 |
| Email Writer | 4 | Writer | lead facts → sequence | < 110 words, opt-out | 20 |
| Reply Sorter | 4 | Fast | reply → category | unsubscribe never missed | 60 |
| Call Prep | 4 | Writer | lead → 60s brief | n/a | 10 |
| Tender Reader | 5 | Thinker | bid PDF → eligibility JSON | quote source page | 25 |
| Shop Finder | 6 | none (code) | area + category → shops | n/a | n/a |
| Inbound Replier (v2) | Inbound | Writer | lead form → first reply | approved facts only, never price/book, < 120 words | 30 incl. traps |
| Call Summary (v2) | Deals | Writer | call notes/recording → summary + next steps + follow-up draft | no promises not said on the call | 10 |
| Objection Library (v2) | Deals | Writer | objection → approved answer | human-approved answers only | 15 |
| Stuck-deal Watcher (v2) | Deals | none (code) | deals → stale/renewal alerts | n/a | n/a |
| Weekly Report (v2) | Deals | Fast | pipeline + money → summary | numbers from DB only | 5 |
| Case Study Writer | shared | Writer | won deal → case study | only real numbers | 10 |
| Daily Planner | shared | Fast | all queues → Today list | max 15 tasks | 10 |
| Assistant | shared | Thinker | chat/voice → calls the same actions as buttons | asks before sending anything | 30 scripted tasks |

**How helpers are built (simple and testable):** each helper is a folder with `prompt.md`, `schema.py`, `examples.jsonl`, `README.md`. No framework magic. **v2:** a `prompt.md` must be a real working prompt (role, step-by-step method, scoring rubric or writing rules, output rules, 2-3 inline examples), typically 40-120 lines, not a 6-line stub. Schemas must carry every field the next step needs, e.g. the score schema needs `reasons` **and** `tier_signals`. The **Assistant** uses Claude tool use (Claude Agent SDK or the Messages API tool runner) over the **same actions the buttons use**, so anything you can click, you can ask for, with the same approvals.

**Quality & cost:**

- Golden-set checks run in CI (practice) and nightly (real keys) with pass bars.
- Every AI call is traced (Langfuse, open source) with cost.
- Monthly budget per client, hard stop + alert at 90%.
- Prompt caching for the Business Profile block; batch API for bulk scoring.

---

## 7. Best tech, services and open-source repos

**Keep:** Python + FastAPI backend, Next.js + Tailwind dashboard, Docker + Oracle Cloud + Cloudflare Tunnel, Cal.com.

| Need | Recommended | Why / notes |
|---|---|---|
| Database | **PostgreSQL** (move from SQLite in Phase 1) | multiple users + background jobs + reporting |
| Job queue & scheduler | Postgres-backed queue (e.g. Procrastinate) or Redis + arq | retries, rate limits, one runner for all pillars |
| Web crawling | **Crawl4AI** (open source) · Firecrawl (hosted) · Playwright | clean page text for AI |
| Platform scrapers | **Apify** actors (GeM, IG/TikTok stats) | pay per run; check each platform's ToS |
| Web search (Communities) | Brave Search API / Exa / Tavily / SerpAPI | replaces dead Reddit RSS; legal read-only discovery |
| Lead data | **Apollo API** · Hunter (domain search) | ICP search + contacts |
| Email verification | ZeroBounce / NeverBounce / MillionVerifier / Hunter | protects domains |
| Cold email sending | **Instantly** or **Smartlead** | warmup, inbox rotation, reply webhooks |
| Social posting | **Postiz** (self-host, public API, ~30 platforms incl. YT, TikTok, IG, LinkedIn, X, FB) | one connector for all posting |
| YouTube data | YouTube Data API v3 + channel RSS | real stats, free quota |
| Keywords | DataForSEO or Google Ads Keyword Planner API | search demand for topics |
| Voice | **ElevenLabs** (voice clone) · Piper/Kokoro (free local) | |
| Avatar video | **HeyGen API** | talking-head reels |
| Video assembly | **Remotion** (React) or Creatomate | templates in code, same stack as dashboard |
| Captions | **WhisperX** / faster-whisper | word-level burned-in captions |
| Silence cutting | **auto-editor** (open source) | camera track |
| Stock b-roll | Pexels / Pixabay API | free with attribution rules |
| Local shops | Google Places API | Offline pillar |
| QR codes | `segno` or `qrcode` (Python) | real QR images |
| Approvals on phone | **Telegram bot** first · WhatsApp Cloud API later | Telegram is free and simple; WhatsApp needs templates |
| AI tracing | **Langfuse** (open source) | cost + quality per helper |
| Errors | Sentry | |
| CRM sync (optional) | Twenty (open source) / HubSpot | |
| Glue for one-offs (optional) | n8n | only for side integrations, not the core flow |

**Open-source repos worth using:** `gitroomhq/postiz-app`, `remotion-dev/remotion`, `unclecode/crawl4ai`, `SYSTRAN/faster-whisper`, `m-bain/whisperX`, `WyattBlue/auto-editor`, `langfuse/langfuse`, `calcom/cal.com`, `twentyhq/twenty`, `microsoft/playwright-python`, `browser-use/browser-use` (only for human-assisted capture, never for auto-posting).

---

## 8. Roadmap with "done" checks

Assumes 1-2 developers using Claude Code. Weeks are a guide; **don't move to the next phase until the done check passes.**

Status legend (v2 re-audit): ✅ done and verified · 🟡 partly done · ⬜ not done.

### Phase 0: Stop the false signals (week 1)

- ✅ Practice Mode banner + truth chips (`origin`, `ai_mode`, `send_mode`) on every card.
- ✅ Remove hard-coded fake prospects and the fake GeM tender from Autopilot.
- ✅ Remove fabricated competitor stats (decode now returns nothing without real data).
- ✅ "Publish" marks `handed_off` unless Postiz confirms.
- ✅ Honest source labels (verified live: HN shows "Hacker News", Remotive shows "job_board").
- ✅ Post-cap check scoped per client.
- ✅ Real per-channel median for YouTube outliers (verified: Fireship median about 1.9M, 0 false outliers).
- ✅ Dead Reddit RSS/JSON disabled with a clear warning.
- 🟡 "GeM discover" is still a Google News search under the old route (now returns 429). Rename it or remove it; the real Tender Finder lives in the new runner.

**Done check:** a reviewer can look at any screen and tell, for every item, where it came from, whether AI was real, and whether it was really sent. **Passed**, except invented counts (Appendix A, items 17-19).

### Phase 1: Structure & workflow, 200% right (weeks 2-5)

- 🟡 Shared data model on Postgres: new tables + migration script exist, but the **old 22 tables are still live** alongside them.
- 🟡 Workflow engine with standard statuses exists; **only the new runner uses it**. The old pillar modules and most UI screens still use the old flow.
- 🟡 Connector interface + practice stand-ins exist for 19 services. Fixtures are **template-generated**, not recorded real data.
- 🟡 23 helper folders exist, but prompts are 6-line stubs and golden sets are generated by the same code as the fixtures.
- 🟡 Practice AI v2 gives a score spread, but its trap rules are copied from the test cases. Novel inputs still mis-score.
- 🟡 One job runner covers 8 workflows, but the worker ignores per-workflow schedules (tenders run every cycle; content, offline and planner never run on schedule) and still runs the old Pillar 3 scan too.
- 🟡 Users & roles table exists; per-client isolation helper exists, but workflows ignore `active_pillars`.
- ✅ UI menu renamed (Today · Inbox · 6 pillars · Deals · Website & Portfolio · Settings). 🟡 Jargon left in strings and component names.
- ✅ Settings → Connections page with Real/Practice toggle + health check. 🟡 Some "healthy" checks only test that a key exists (e.g. Upwork is "healthy" while doing nothing).
- 🟡 Tests: contract, golden and e2e folders exist and pass (37/37), but they validate generated data against itself.

### Phase 1.5: Consolidate (new in v2, do this next, about 2 weeks)

The goal is **one system, not two**. No new features until this passes.

- [ ] **Move every pillar onto the new engine.** Pillar 1/2/3/4 modules become thin step definitions that call `WorkflowEngine` + `HelperRunner` + connectors. Delete `core/llm/router.py` paths, `skills/` duplicates, and the old Pillar 3 pipeline once each pillar is moved.
- [ ] **One Inbox table.** The UI reads and writes only the new inbox; drop the legacy `approval_queue` bridge after migrating rows. One label set: `jobs`, `content`, `communities`, `outbound`, `tenders`, `offline`, `inbound`.
- [ ] **Approve → Send is wired.** Inbox approval calls the right connector's `send()` (Postiz, email sender, Telegram) or marks `handed_off` for manual platforms, then records a `Send`. Test with practice connectors for every channel.
- [ ] **Apply auto-approve rules** in the approval step (the rules are measured today but never applied). Start with every rule off.
- [ ] **Scope workflows** to each client's `active_pillars` and make practice fixtures per client (Humble Solutions never gets AssignX leads or GeM tenders).
- [ ] **Worker honours the schedule** in Section 4.4 (per-workflow cron times, client time zones). Remove the duplicate legacy scans.
- [ ] **Real prompts with full context** (Section 4.3, items 11-12): Business Profile block, reply rules, 3-5 examples, no silent fallback. Fix the tier → model mapping (thinker tier currently uses the writer model when `CLAUDE_CRAFT_MODEL` is set). Make the budget monthly, not all-time.
- [ ] **Independent golden sets** (Section 4.3, items 7-8): human-labelled from real items, with a 20% hold-out. Remove test-case strings from practice rules.
- [ ] **Recorded real fixtures:** capture real responses once per connector (scrub personal data) instead of templated "Division 7" / "Case Breakdown #11" rows.
- [ ] **No invented counts:** Results Reader only counts real scheduled posts; the Planner count matches Today; Money excludes `origin=sample` from KPIs.
- [ ] **Remove jargon:** rename `ClaudeSiriCopilot` → Assistant, remove the Swarm/Choreography overlay, "Gemini Stage 1", `trends.db`/`questions.db` strings.
- [ ] **Honest health checks:** "healthy" means a live test call succeeded, not just that a key is present.
- [ ] **The 3 gates** (Section 2) as shared code used by every pillar, plus the Offer check (Section 4.6) as a setup gate.

**Done check:** `grep` finds no use of the old router or `approval_queue` outside the migration; every pillar shows in one Inbox with one label set; approving a practice item in each channel creates a `Send`; a novel trap set (not in the generator) scores ≥ 85% correct in practice mode; Humble Solutions sees zero AssignX items.

**v3 result (commit `5ae7fd4`):**

- ✅ old router gone
- ✅ one Inbox + one label set
- ✅ approve creates a Send or hand-off
- ✅ client isolation
- ✅ schedules, honest counts, jargon
- 🟡 novel traps no longer drafted but score 5, not ≤ 3
- 🟡 legacy tables still dual-written by Communities
- ❌ Tier 1 / partnership still AI-replied
- ❌ prompts share one body
- ❌ placeholder case studies used as fact
- ❌ health checks key-only
- ❌ fixtures not recorded real data

### Phase 1.6: Finish the gaps (new in v3, about 1 week)

- [ ] Gate 3: block AI for Tier 1 and for `inquiry_type` partnership / support / pricing; fix fixture labels to match.
- [ ] Gate 2: Tier 1 = strategic signals only (budget line, named account, partner agency), not every score ≥ 9.
- [ ] Write a **distinct prompt per writer helper**: Bid (hook → plan → proof → AMC → question, ≤ 180 words), Email (≤ 110 words, 1 fact, 1 question, opt-out), Reply (diagnosis first, community tone), Script (hook/beat timing per channel), Inbound (≤ 120 words, approved facts only).
- [ ] Exclude case studies containing `[CUSTOMIZE` or placeholder URLs from writer context; show a setup warning instead.
- [ ] Health check = a live test call per connector.
- [ ] Stop dual-writing legacy Communities tables; migrate, then drop the 22 legacy tables.
- [ ] Calendar link and sender names come from the Business Profile only.
- [ ] Replace author-written fixtures with 20-50 recorded real items per connector (personal data scrubbed), labelled by a human; coding-help questions labelled ≤ 3.

**Done check:** a partnership enquiry and a Tier 1 lead both go to a human with no AI reply; each writer helper's prompt is unique and tested on 20 samples; no draft cites a placeholder metric; Connections shows "healthy" only after a live test call.

**Done check:**

1. Every workflow in Section 5 runs end to end in Practice Mode with correct statuses and labels.
2. Practice scores show a realistic spread, and every trap example scores low.
3. Contract tests prove real-model outputs fit the same schemas.
4. Flipping one connection to Real needs only a key in Settings, no code change.
5. Two clients run side by side with zero leakage (test).

### Phase 2: Make it functional, in revenue order (weeks 6-14)

Starts only after Phase 1.5 passes.

| Order | Pillar | Why first | Go-live check | v2 status |
|---|---|---|---|---|
| 0 | **Inbound Desk** (new) | leads we already get are the cheapest wins; speed-to-lead | form → 3 gates → first reply < 60 s → Telegram alert; all trap messages handled safely | ⬜ not started |
| 1 | **Outbound + Deals** | fastest path to booked calls | 100 verified leads → approved sequence → sent via Instantly/Smartlead **API** (campaign + lead add, not a generic webhook) → replies sorted correctly | 🟡 Apollo + Hunter + Crawl4AI connectors written; sender is a generic webhook; reply sorting webhook exists; sending never triggered from Inbox |
| 2 | **Get Listed & Win Jobs** | profiles + bids bring near-term work | all profiles optimised; Freelancer API live; Upwork alerts parsed **from Gmail**; 10 bids/week from the tool | 🟡 Freelancer connector written; Upwork connector is a placeholder (no email parser); profile/listing half not built |
| 3 | **Communities** | steady inbound at low cost | search API live; 10 qualified threads/day; reply tracker working | 🟡 Brave/Tavily connector written; old Communities path still active and mis-scores coding questions |
| 4 | **Content machine** | compounding, needs the most tech | 3 videos + 5 posts/week auto-made, 1-click approved, posted via Postiz, results pulled | 🟠 YouTube + Postiz connectors only; **no voice, avatar, b-roll, Remotion, captions burn-in, or results pulling**; "pause the loop" rules not built |
| 5 | **Govt Tenders** | needs GeM registration first | daily real bids with eligibility pass/fail; zero missed deadlines | 🟡 Apify GeM connector written; no bid-PDF reader, document vault matching or deadline reminders |
| 6 | **Offline & Partners** | depends on Deals + Outbound | QR campaigns tracked; shop visit log in use; 3 active partners in portal | 🟡 real QR images (segno), Places connector and visit log exist; referral codes not built |

For each: add keys → run the golden-set quality gate on the real model → test without sending → review 20 samples → go live with human approval on everything.

### Phase 3: Design & ease of use (weeks 15-17)

> **v4:** the design target now lives in **Next plans → Section I** (SugarCRM-style main theme, dark-mode colours frozen) and is built in **Sprint 12**, the last sprint.

- Today page: max 15 tasks, each with one button that opens exactly the right screen.
- Inbox: fast keyboard flow, mobile layout, Telegram approve/fix.
- Each pillar: at most 3-4 tabs, plain labels, empty states that say what to set up.
- Setup wizard per new client (profile → services → ICP → accounts → connections).
- Money view and pillar dashboards.

### Phase 4: Earn autonomy (ongoing)

- Every new rule or helper starts in **shadow mode** (it suggests, a human decides) for 10-14 days, and we log where they disagree.
- Per workflow, once first-try approval is ≥ 90% for 4 weeks, allow **auto-approve rules** (e.g. "auto-send follow-up email step 2 if step 1 was approved"). The Inbound first reply (Section 5.7) is the first candidate.
- Weekly learning: rejected reasons and wins update scoring examples and writing style automatically (with a human review of the changes).

---

## 9. What we need from the team

**Decisions**

1. Monthly budget for tools + AI (rough: lean ≈ $150-300, full content machine + outbound ≈ $600-1,200; verify current prices).
2. Who owns each role (Founder, Operator, Sales, Content).
3. Is AssignXperts in scope now, or Humble Solutions first?
4. Which search API, sending tool, and video route (HeyGen avatar vs founder-on-camera vs both)?

**Inputs (for the Business Profile)**

- Real website + portfolio URLs; 3-5 real case studies with real numbers.
- Pricing: one-time packages, monthly retainers, AMC tiers.
- Founder voice sample (for voice clone, with consent) and 10 best past posts/scripts (style examples).

**Accounts & keys (when Phase 2 starts)**

Claude (Anthropic) · optional Gemini · Apollo · email verifier · Instantly/Smartlead + 2-3 sending domains · Postiz (self-host) + social accounts connected · YouTube Data API · search API · ElevenLabs · HeyGen · Pexels · Google Places · Telegram bot · Upwork API application · Freelancer API · GeM seller registration + DSC · Apify (if used).

---

## Appendix A: bugs found in the audit

Status after the v2 re-audit of `b1312fe`: ✅ fixed and verified · 🟡 partly fixed · ❌ still open.

**v3 update (commit `5ae7fd4`):**

- **Now fixed:** #1 (old router deleted, warnings shown), #12 (worker schedules), #17 (single Inbox; legacy Communities tables still dual-written), #18 (full context sent), #19 (approve → send/hand-off), #20 (pillar scoping), #22 (honest counts), #23 (auto-approve applied), #24 (separate reply-sorter workflow), #26 (Instantly v2 API), #27 (tier models + monthly budget), #28 (jargon).
- **Partly fixed:** #21. Golden sets now have a hold-out and the copied audit strings are gone, but they are still author-written; coding questions score 5, not ≤ 3.
- **Still open:** #5, #11, #13, #15, #16, #25 (health checks).
- **New in v3:**
  - #29 Tier 1 and partnership enquiries still get AI replies.
  - #30 All helper prompts share one body.
  - #31 Placeholder case-study metrics are cited as fact.
  - #32 Invented calendar link in practice output.
  - #33 Gate 2 over-assigns Tier 1.

| # | Severity | Problem | Where | v2 status |
|---|---|---|---|---|
| 1 | High | Silent fallback to mock AI with confident 9/10 scores and no on-screen warning | `core/llm/router.py`, UI | 🟡 banner + chips added; the old router path still gives 9/10 to ordinary coding questions; new runner falls back silently on real-call errors |
| 2 | High | Autopilot inserts hard-coded fake companies and a fake GeM tender into the Inbox, under the wrong client | `core/agent/orchestrator.py` | ✅ |
| 3 | High | Competitor decoder invents a 32k-view "4× outlier" with a fake URL | `pillars/content/competitor_decoder.py` | ✅ |
| 4 | High | "Publish" marks content published even when nothing was posted | `dashboard/api/routes/pillar2.py` | ✅ (now `handed_off`) |
| 5 | High | "GeM discover" is a Google News search; deadline = article date; colliding IDs | `dashboard/api/routes/pillar4.py` | ❌ old route unchanged (now 429); real Apify connector exists only in the new runner |
| 6 | Medium | HN/StackExchange/News labelled as LinkedIn/Quora/Substack | `pillars/communities/live_finder.py` | ✅ |
| 7 | Medium | Remotive/HN full-time jobs labelled as Upwork/Toptal | `pillars/jobs/feed_watcher.py` | ✅ |
| 8 | Medium | YouTube outlier baseline hard-coded to 5,000 | `dashboard/api/routes/pillar2.py` | ✅ |
| 9 | Medium | Post-cap reads Humble Solutions settings for every client | `core/approvals/service.py` | ✅ |
| 10 | Medium | Reddit RSS/JSON adapter dead | `pillars/communities/adapters/reddit.py` | ✅ disabled with warning |
| 11 | Medium | Reddit URL capture returns an empty body | `core/browser/crawler.py` | ❌ |
| 12 | Medium | Background worker covers only Communities | `workers/scheduler.py` | 🟡 covers 4 of 8 workflows, ignores schedules, still runs the old scan too |
| 13 | Low | Outbound send uses raw SMTP | `dashboard/api/routes/pillar4.py` | ❌ |
| 14 | Low | Offline QR shows only a URL | Offline workbench | ✅ real QR images via `segno` |
| 15 | Low | Placeholder URLs and `[CUSTOMIZE METRICS]` case studies | `config/entities/*.yaml` | ❌ 11 placeholders left (team input needed) |
| 16 | Low | Tests only check mock plumbing | `tests/` | 🟡 more tests (37), but they check generated data against itself |
| 17 | High | **Two systems side by side:** 39 tables, old and new pipelines both write to the Inbox with different labels and duplicates | whole repo | ❌ new |
| 18 | High | **Real AI gets no business context:** only a 6-line prompt + input JSON | `core/ai/runner.py:150-185`, `helpers/*/prompt.md` | ❌ new |
| 19 | High | **Approve never sends:** connector `send()` is never called | `core/connectors/real/*`, approvals | ❌ new |
| 20 | High | **Workflows ignore client `active_pillars`:** AssignX leads, GeM and AssignX content land in Humble Solutions | `core/jobs/runner.py`, practice fixtures | ❌ new |
| 21 | Medium | Practice trap rules copy the exact audit examples; golden sets are generated by the same code as fixtures (circular) | `core/ai/practice.py`, `helpers/catalog_builder.py` | ❌ new |
| 22 | Medium | Invented counts: Results Reader "reviewed 1 post" with none; Planner says 15 while Today shows 8; Money counts sample leads | `core/jobs/runner.py`, `core/autonomy/service.py` | ❌ new |
| 23 | Medium | Auto-approve rules measured but never applied | `core/autonomy/service.py` | ❌ new |
| 24 | Medium | Workflow named `outbound_reply_sorter` actually finds leads and writes emails; real reply sorting is only via webhook | `core/jobs/runner.py` | ❌ new |
| 25 | Medium | Upwork connector reports "healthy" with only a client ID but fetches nothing (no Gmail alert parser) | `core/connectors/real/discovery.py` | ❌ new |
| 26 | Medium | "Instantly" connector is a generic webhook POST, not the Instantly/Smartlead API | `core/connectors/real/outbound.py` | ❌ new |
| 27 | Low | Thinker-tier helpers use the writer model when `CLAUDE_CRAFT_MODEL` is set; budget is all-time, not monthly | `core/ai/runner.py` | ❌ new |
| 28 | Low | Jargon left: `ClaudeSiriCopilot`, Swarm handlers, "Gemini Stage 1", `trends.db`/`questions.db` strings | dashboard components | ❌ new |

## Appendix B: platform reality check (Dec 2026)

| Platform | Status | Source |
|---|---|---|
| Reddit | RSS shut down 13 Nov 2026; new public-API requests closed 31 Oct 2026; remaining public access ends March 2027 | [TechCrunch](https://techcrunch.com/2026/09/30/reddit-is-killing-rss-feeds-ending-public-api-access-because-of-ai-bots/), [The Next Web](https://thenextweb.com/news/reddit-rss-feeds-shut-down-old-reddit-ai-scraping), [CPO Magazine](https://www.cpomagazine.com/digital/reddits-2026-api-changes-what-enterprise-data-and-privacy-teams-need-to-know/) |
| Upwork | RSS discontinued after 20 Aug 2024; official GraphQL API is approval-gated | [Upwork Support](https://support.upwork.com/hc/en-us/articles/52052528243731-RSS-deprecation) |
| GeM | No official public API; public bid lists readable; third-party Apify scrapers exist, some report captcha gating | [Apify GeM actors](https://apify.com/automatic/gem-tenders-scraper), [CPPP GeM data](https://eprocure.gov.in/cppp/latestactivetendersnew/gemdata) |
| Postiz | Open source (AGPL-3.0), public API with API key, ~27-34 platforms incl. YouTube, TikTok, Instagram, LinkedIn, X, Facebook | [Postiz API docs](https://docs.postiz.com/public-api/introduction), [GitHub](https://github.com/gitroomhq/postiz-app) |
| Apollo / Hunter | Apollo has company + contact + phone data with API; Hunter focuses on email find/verify; Hunter API terms forbid LinkedIn automation use | [Apollo vs Hunter](https://www.apollo.io/insights/apollo-vs-hunterio), [Prospeo review](https://prospeo.io/s/hunter-vs-apolloio) |

Prices and API terms change often. Re-check each vendor's official page before signing up.

**v2 idea sources (free, public posts; nothing purchased):** *GTM Systems & AI Scale* newsletter: [70/30 playbook](https://goyaamjain.substack.com/p/the-7030-gtm-automation-playbook), [lead routing](https://goyaamjain.substack.com/p/same-company-two-emails-lead-routing), [reply gap](https://goyaamjain.substack.com/p/meta-ads-7-hour-reply-gap), [instant lead reply](https://goyaamjain.substack.com/p/instant-lead-reply-make-playbook), [GTM in 2027](https://goyaamjain.substack.com/p/gtm-in-2027-five-shifts). LinkedIn post ["I turned Claude into a complete VP of Sales"](https://www.linkedin.com/posts/bkp31415_i-turned-claude-into-a-complete-vp-of-sales-share-7543696067469520896-ENFl/) (area list only; its skills weren't publicly visible).
