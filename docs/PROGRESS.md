# Build Progress

**Update this file in every PR** (status, %, owner, notes). Last update: **30 Dec 2026**, commit after `20c0e5f`.

**Overall: about 42% of the v4 plan is built.**

**Test status on `main`:** full suite runs; **3 known failures**, all in the unfinished Sprint 2 work (listed below). `npx tsc --noEmit` is clean.

Status legend: ✅ done and reviewed · 🟡 partly built · ⬜ not started. "Wired" = reachable in the running app.

## Sprint board

| Sprint | Scope (see `MASTER_PLAN.md` → Next plans v4) | Status | % | Wired? | Owner | Notes / what's left |
|---|---|---|---|---|---|---|
| 0 | Time audit, golden-set labelling tools | ✅ | 80 | yes (Settings → Time Audit; CLI) | | Team still has to log 5 days of time and label real examples |
| 1 | Accuracy system + Phase 1.6 fixes | ✅ | 100 | yes (Settings → Automation & AI Accuracy; Inbox) | | The second-opinion check is rule-based; an AI reviewer model is optional later |
| 2 | Team backbone: teammates, Gmail ingest, CRM auto-logging, per-person Telegram, personal Today | 🟡 | 50 | partly (routes `team` registered) | | **Fix 3 failing tests**; finish Telegram approvals and morning digest; Today per person in UI |
| 3 | Inbound Desk + calls: public lead form, safe first reply, reply timer, pre-call brief, call summary | 🟡 | 25 | partly (routes `inbound`, public form registered) | | Finish reply-window escalation, Inbound screen, Settings → Inbound, Today metrics |
| 4 | Freelance: Freelancer API, Upwork/Fiverr alerts, scoring, proposals (manual submit), tracking, profiles | 🟡 | 60 | no (`jobs_v2` not registered) | | Finish UI `components/jobs/`, register router, hook `ingest_alert_messages` into Gmail ingest, validate parser on 10+ real alert emails |
| 5 | Outbound: ICP → Apollo → dedup → verify → score → sequences → Instantly → reply sorting → calls | 🟡 | 20 | no | | Only `icp.py`, `sequences.py` started; build verification, campaigns (20-sample gate), `handle_outbound_reply`, call list, UI, routes; remove raw SMTP path |
| 6 | **Communities (Q&A)**, founder's pillar | ✅ | 95 | **yes (3. Communities)** | Founder | Check scheduler tick + Telegram `cm.*` callback routing; try with a real Brave/Tavily key |
| 7-8 | Content machine: topics, competitors, scripts, video, composer, Postiz, results, pause rules | 🟡 | 70 | no (`content_v2` not registered) | | Backend studio done (33 tests). Build `ContentWorkspace.tsx` (composer screen), register router, launch config for `video_service` |
| 9 | Money & reporting: Monday report, stale deals, AMC renewals, commissions, case studies | ⬜ | 0 | no | | |
| 10 | Tenders + Offline | 🟡 | 20 | no | | `tender_pdf.py` done; build GeM pull, Bid/Skip, reminders, offline shops/QR flow |
| 11 | Usability per role + promote to L3 | ⬜ | 0 | no | | After real use |
| 12 | Design applied to every screen (SugarCRM theme, keep LeftRail, dark frozen) | 🟡 | 30 | `/ui-kit` only | | UI kit done; apply to Today, Inbox, Deals, Settings, all pillars |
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

1. `tests/test_sprint2_team_backbone.py::test_practice_week_emails_and_meetings_logged_to_right_deals`
2. `tests/test_sprint2_team_backbone.py::test_owner_gets_signed_buttons_and_telegram_approve_uses_dashboard_path`. The approval is blocked by the second-opinion rule because the practice draft doesn't reference the source message. Fix the draft or fixture; **don't weaken the rule.**
3. `tests/e2e/test_phase2_to_phase4.py::test_phase2_to_phase4_webhooks_suppression_money_and_autonomy`

## Team inputs still needed (not code)

- [ ] Business Profile filled with real data (case studies, pricing, do-not-offer list, top 10 buyer questions, calendar link, sender names)
- [ ] 5-day time audit by all 5 teammates
- [ ] 50-100 labelled real examples per main helper
- [ ] API keys (Claude first), Gmail OAuth, Telegram bot + chat ids
- [ ] 10+ real Upwork/Fiverr alert emails for parser validation
- [ ] GeM seller registration (before Sprint 10)
