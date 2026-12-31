# Build Progress

**Update this file in every PR** (status, %, owner, notes). Last update: **30 Dec 2026**, commit after `20c0e5f`.

**Overall: about 75% of the v4 plan is built.**

**Test status on `main` (2026-12-31):** `npx tsc --noEmit` is clean; Sprint 9-12 tests (assistant, money, offline, tenders, dashboard API) pass. Full suite not re-run yet: the C: drive was full.

Status legend: ✅ done and reviewed · 🟡 partly built · ⬜ not started. "Wired" = reachable in the running app.

## Sprint board

| Sprint | Scope (see `MASTER_PLAN.md` → Next plans v4) | Status | % | Wired? | Owner | Notes / what's left |
|---|---|---|---|---|---|---|
| 0 | Time audit, golden-set labelling tools | ✅ | 80 | yes (Settings → Time Audit; CLI) | | Team still has to log 5 days of time and label real examples |
| 1 | Accuracy system + Phase 1.6 fixes | ✅ | 100 | yes (Settings → Automation & AI Accuracy; Inbox) | | The second-opinion check is rule-based; an AI reviewer model is optional later |
| 2 | Team backbone: teammates, Gmail ingest, CRM auto-logging, per-person Telegram, personal Today | ✅ | 100 | yes (`TeamTodayPanel` + routes `team`) | Jaskirat | Real when Gmail/Calendar/Telegram tokens configured; Practice fixtures (`gmail/*`, `events.json`, `telegram_messages` log) otherwise; morning 08:30 digest + signed buttons + 3 failing tests fixed |
| 3 | Inbound Desk + calls: public lead form, safe first reply, reply timer, pre-call brief, call summary | ✅ | 95 | yes (Inbox → Inbound Desk + routes `inbound`, public form) | Jaskirat | Public form (key/honeypot/rate limit), 3 gates, SLA backup escalation, L3 pre-call briefs, L2 call summaries, UI `InboundWorkspace`; verify with live Google/Cal.com webhooks |
| 4 | Freelance: Freelancer API, Upwork/Fiverr alerts, scoring, proposals (manual submit), tracking, profiles | ✅ | 95 | yes (1. Get Listed & Win Jobs + routes `jobs_v2`) | Jaskirat | Freelancer API (real/practice), Gmail `ingest_alert_messages` hook, L2 proposals + L1 manual submit, win-rate metrics, `JobsWorkspace` UI; still validate on 10+ live emails |
| 5 | Outbound: ICP → Apollo → dedup → verify → score → sequences → Instantly → reply sorting → calls | ✅ | 95 | yes (4. Outbound + routes `outbound_v2`) | Jaskirat | Full `outbound_flow` (100-lead pilot + 20-sample gate + 40/40 reply sort + call list), `OutboundWorkspace` UI, raw `smtplib` removed; ready for live 100-lead pilot on warmed domain |
| 6 | **Communities (Q&A)**, founder's pillar | ✅ | 95 | **yes (3. Communities)** | Founder | Check scheduler tick + Telegram `cm.*` callback routing; try with a real Brave/Tavily key |
| 7-8 | Content machine: topics, competitors, scripts, video, composer, Postiz, results, pause rules | ✅ | 95 | yes (2. Content + routes `content_v2`) | Jaskirat | Full `studio` + `media` + pause rules + `ContentWorkspace` UI + `video_service/start.ps1` + scheduler hook; still needs live Postiz/YouTube keys + real MP4 week test |
| 9 | Money & reporting: Monday report, stale deals, AMC renewals, commissions, case studies | ✅ | 95 | yes (Website & Portfolio → 1. Cash Flow & Services; Deals → Follow-ups & Renewals; routes `money`) | | `core/money/*` + `MoneyWorkspace` UI (Overview, Follow-ups, Commissions, Reports, Case studies) + scheduler hook (Mon 09:00 report per recipient TZ, daily stale/renewal/proposal check, monthly commission rows + 1st-of-month payout reminder; pause flags + Stop-all-sending respected). Real: all numbers from DB queries, ledger, drafts in Inbox (L2, sends only via inbox_service). Practice: Telegram delivery logged when no bot token; case-study publish is a manual hand-off (send_mode `not_sent`). Left: enter tool costs + AMC renewal dates on real deals; check the first live Monday report on Telegram |
| 10 | Tenders + Offline | ✅ | 90 | yes (Tenders: Found Bids, Bid Packs & Deadlines, Results; Offline: QR Campaigns, Local Shops & Route, Visit Log, Referrals, Agency Partners; routes `tenders_v2`, `offline_v2`) | | `pillar4_outbound/tenders_flow/` (GeM/CPPP pull, PDF reader, Bid/Skip, deadline reminders) + `pillar6_offline/` (QR, shops, visits, referrals, partners) + `TendersWorkspace`/`OfflineWorkspace` UI. GeM submission stays L1 (a human clicks). Left: Apify + Google Places keys, GeM seller registration, first real bid |
| 11 | Usability per role + promote to L3 | 🟡 | 60 | yes (Assistant drawer, Today, Activity Log) | | `core/assistant/` tools with confirm-before-acting tokens (approve/reject/pause/send need a yes; kill switch respected), role-aware Today, workflow Activity Log (`/api/activity`). Replaces old orchestrator tests with `tests/assistant`. Left: promote helpers to L3 after real use |
| 12 | Design applied to every screen (SugarCRM theme, keep LeftRail, dark frozen) | 🟡 | 70 | yes | | Theme applied to Today, CRM/Deals, Analytics, Journey, Offline & Portfolio, Money, Tenders, Offline, Assistant, Inbox, Partner portal, Settings panels. Left: check the remaining older screens in the browser |
| Final | End-to-end test of everything | ⬜ | 0 | | | |

## Groundwork already built (ready to wire)

| Piece | Where | Tests |
|---|---|---|
| UI kit (33 components) + `/ui-kit` preview + dark-mode freeze test | `dashboard/web/src/components/ui/`, `tests/design` | 15 |
| Media toolkit + Remotion video service (real render verified) | `pillar2_content/media/`, `video_service/` | 69 |
| Gmail / Calendar / Google auth / Telegram signed buttons | `core/integrations/` | part of 67 |
| Upwork/Fiverr alert parser (**needs real-email validation**) | `pillar1_listings/email_alerts.py` | part of 67 |
| GeM tender PDF reader + vault match | `pillar4_outbound/tender_pdf.py` | part of 67 |

## Known failing tests (fix first)

None — all 3 Sprint 2 / E2E tests fixed (`test_sprint2_team_backbone.py` and `test_phase2_to_phase4.py` passing without weakening safety rules).

## Team inputs still needed (not code)

- [ ] Business Profile filled with real data (case studies, pricing, do-not-offer list, top 10 buyer questions, calendar link, sender names)
- [ ] 5-day time audit by all 5 teammates
- [ ] 50-100 labelled real examples per main helper
- [ ] API keys (Claude first), Gmail OAuth, Telegram bot + chat ids
- [ ] 10+ real Upwork/Fiverr alert emails for parser validation
- [ ] GeM seller registration (before Sprint 10)
