# Handoff prompt for jaskirat (paste into Claude Code)

> Copy everything below the line into Claude Code, opened in the GTM-suite repo, on the latest `main`.

---

You are continuing the build of our internal GTM automation tool. It is used by our 5-person team, not sold. The goal is to remove repetitive GTM work with precision. Read `docs/MASTER_PLAN.md` first: the "Next plans (v4)" sections A-I are the build brief, and Section I is the design target. Then read this whole prompt before changing anything.

## Where things stand (as of 30 Dec 2026, merged to `main`)

Built on top of your Phase 0 → 1.5 work (nothing of yours was discarded).

**Done and reviewed**

- **Sprint 1, Phase 1.6 fixes.** All 8 gaps are closed:
  - Tier 1, partnership, pricing, support, complaint and legal enquiries always go to a human.
  - Gate 2 Tier 1 uses explicit signals only.
  - Each writer helper has its own prompt.
  - Placeholder facts are kept out of AI context.
  - Health checks make a live test call.
  - Legacy tables are migrated (`core/db/legacy_migration.py`, `cli.py migrate-legacy --drop`).
  - Calendar link and sender names come from the profile.
  - Fixtures are marked as sample data.
- **Sprint 1, accuracy system:**
  - `core/workflow/validators.py`;
  - `core/workflow/accuracy.py` (confidence routing L1/L2/L3, spot-checks with auto-demote, edit pairs, alerts, cost cap);
  - `core/workflow/tasks.py` (18 task keys and default levels);
  - kill switches with the `/stopall` etc. Telegram commands;
  - idempotent sends with a unique index on `sends.idempotency_key`;
  - `dashboard/api/routes/accuracy.py`;
  - Settings panels `AutomationAccuracyPanel.tsx` and `TimeAuditPanel.tsx`.
- **Sprint 0 tools:** time audit (`/api/time-audit`), golden-set labelling (`cli.py label-export / label-import`, `core/ai/golden.py`), and eval preferring human-labelled rows.
- **Pillar 3 Communities:**
  - code: `pillars/communities/communities/*`, `dashboard/api/routes/communities.py`, `dashboard/web/src/components/communities/*`, `lib/communitiesApi.ts`; 76 tests in `tests/communities`;
  - features: search-based finder with a budget cap, trap pre-filter, reply drafts (always L1, manual post), mark posted with URL, 24h/72h tracker, convert to deal, capture + bookmarklet, manual round, digest, Telegram payloads, metrics.
- **UI kit (design foundation):**
  - `dashboard/web/src/components/ui/*` (33 files) and the preview at `/ui-kit`;
  - `styles/theme-light.css`, `styles/dark-tokens.snapshot.css`, and `tests/design/test_dark_mode_frozen.py` (fails if any dark colour changes).
- **Media stack:**
  - `pillars/content/media/*` (voice, captions, b-roll, autocut, thumbnail, render client, `build_video` pipeline with honest flags);
  - `video_service/` (Remotion templates in 3 sizes plus a render server; a real render was verified locally).
- **Integrations (standalone, mocked-tested):**
  - `core/integrations/{google_auth,gmail_client,calendar_client,telegram_bot,types}.py`;
  - `pillars/jobs/email_alerts.py` (Upwork/Fiverr alert parser, which **must be validated on 10+ real alert emails**);
  - `pillars/tenders/tender_pdf.py` (GeM PDF eligibility reader + vault matching).

**Interrupted mid-way.** The subagents hit the usage limit, so these must be finished:

- **Sprints 2-3** (team backbone + Inbound Desk). Partly written:
  - backend: `core/team/`, `core/inbound/`, `core/crm/activity.py`, `core/connectors/real/team_backbone.py`;
  - routes: `dashboard/api/routes/team.py` and `inbound.py`;
  - Gmail/Calendar practice fixtures and `tests/test_sprint2_team_backbone.py`.

  **3 tests fail right now:**
  - `tests/test_sprint2_team_backbone.py::test_practice_week_emails_and_meetings_logged_to_right_deals`
  - `tests/test_sprint2_team_backbone.py::test_owner_gets_signed_buttons_and_telegram_approve_uses_dashboard_path`. The approval is blocked by the rule-based second opinion ("draft does not mention anything from the original message"). Fix the practice draft or fixture so it references the source message; do not weaken the second-opinion rule.
  - `tests/e2e/test_phase2_to_phase4.py::test_phase2_to_phase4_webhooks_suppression_money_and_autonomy`

  Communities is wired into the dashboard (AdminDashboard renders CommunitiesWorkspace; nav sub-options updated) and its API router is registered. Still verify the scheduler tick and the Telegram `cm.*` callback routing (steps in point 3 below).
- **Sprints 4-5** (freelance + outbound): `pillars/jobs/jobs_flow/`, `pillars/outbound/outbound_flow/`, `dashboard/api/routes/jobs_v2.py`, `tests/jobs/`. Outbound had only just started. No frontend yet, `outboundApi.ts`/`outbound_v2.py` may be missing, and nothing is registered.
- **Sprints 7-8** (content): `pillars/content/studio/`, `dashboard/api/routes/content_v2.py`, `tests/content/` (33 tests were passing). Frontend `components/content/` and `lib/contentApi.ts` may be missing or incomplete, and nothing is registered.

## Rules (non-negotiable)

1. **Order:** structure → function → design. Every sprint has a "Done check" in `MASTER_PLAN.md`; do not move on until it passes.
2. **Truth:** every item shows `origin` / `ai_mode` / `send_mode`. "Sent" only when a platform confirms or a human pastes the live URL. No invented counts.
3. **Practice Mode must work with no keys.** Adding a key switches one piece to real with zero code changes. Never send real messages or call paid APIs in tests; mock all HTTP.
4. **Safety:**
   - Platforms that ban automation (LinkedIn, FB groups, Quora, Reddit posting, Upwork bids, GeM submit) are L1 only: the tool prepares, a human clicks.
   - Every send goes through `inbox_service` checks: kill switch, idempotency, validators, second opinion.
5. **Client isolation:** always scope by `client_id` (`require_client_id` / `scoped_select`), and respect each client's `active_pillars`.
6. **Design:**
   - Main theme = the SugarCRM-style "Customer Journeys" reference (Section I).
   - **Keep the current left sidebar (`LeftRail.tsx`) exactly as it is.**
   - **Never change the dark-mode colours.** The design test enforces this.
   - Build screens only with `components/ui/*`.
7. **Copy:** plain-language labels, no em dashes in generated text, no reference brand names in the UI.
8. **Disk:** drive C: on the dev machine is almost full. Run pytest with `--basetemp D:/GTM-suite/.pytest-tmp-<name>` and npm with `--cache D:/GTM-suite/.npm-cache`.

## What to do, in order

1. **Get green.**
   - Run `python -m pytest -q -p no:cacheprovider` and `cd dashboard/web && npx tsc --noEmit`.
   - Fix the 3 failing Sprint 2 tests properly.
2. **Finish Sprints 2-3** per `MASTER_PLAN.md`:
   - teammates and roles;
   - Gmail ingest job (alerts → jobs, replies → outcomes, inbound → Inbound Desk);
   - auto CRM logging (≥98% on fixtures);
   - per-person Telegram approvals via `core/integrations/telegram_bot.py` (signed callbacks) in `/api/webhooks/telegram`;
   - personal Today lists;
   - public lead form `/api/public/lead/{form_key}` (honeypot, rate limit, CORS) + snippet;
   - inbound first reply L2 by default;
   - reply-window timer with escalation;
   - pre-call brief, call summary;
   - Today metrics;
   - Inbound screen.
3. **Wire Communities** (if not done):
   - `main.py` `include_router(communities_router)`;
   - in `workers/scheduler.py`, call `pillars.communities.communities.scheduled.run_scheduled_tick(db, ent.id)` when the pillar is active, and stop the old generic `communities_find_check` run;
   - in `AdminDashboard.tsx`, render `CommunitiesWorkspace` for `domain === "qa_websites"` in place of the three old Pillar3 components, and update the sub-options in `navigation.ts`;
   - route Telegram callbacks `cm.*`/`cmp.*` to `telegram_flow.handle_callback` and `#cmp`/`#cmf` replies to `handle_text_reply`.
4. **Finish Sprints 4-5:**
   - jobs: Freelancer API, `ingest_alert_messages` from Gmail, scoring, bid drafts (submit always manual), tracking, win rate, profiles;
   - outbound: ICP → Apollo → cross-pillar dedup → website facts → verification → scoring → sequences (first email L2 + 20-sample rule) → Instantly v2 → `handle_outbound_reply` (unsubscribe = suppression, 100%) → call list;
   - frontend `components/jobs/`, `components/outbound/` with the UI kit;
   - register routers;
   - remove the raw SMTP path in `routes/pillar4.py`.
5. **Finish Sprints 7-8:**
   - studio: topics, competitors (real median), scripts + fact-check block, `build_video` camera/AI tracks, written posts;
   - composer (Section I.4 screen 5) + scheduling → one-tap approval → Postiz, `sent` only on confirmation;
   - results 48h/7d, pause rules, `run_content_tick`;
   - `ContentWorkspace.tsx`;
   - register the router and add a launch config for `video_service`.
6. **Sprint 9:** Monday report, stale-deal and AMC-renewal alerts, 20% commission ledger, case-study drafts.
7. **Sprint 10:**
   - tenders: GeM/CPPP pull via Apify, then `tender_pdf.read_tender_pdf` + `match_against_vault`, Bid/Skip, deadline reminders T-7/T-3/T-1;
   - offline: Places shops, route, visit log, QR campaigns.
8. **Sprint 11:** usability pass per role on phone + Today list; promote eligible tasks to L3 per the Section A rule; compare against the time audit.
9. **Sprint 12:** apply the UI kit to every screen exactly like the main reference (Section I.4), keeping LeftRail and the dark colours unchanged.
10. **Final test:** full pytest, tsc, `next build`, then a practice-mode click-through of every pillar in the browser (Find → Check → Write → Approve → Send → Track), checking the truth chips and that nothing is "sent" without confirmation.

## Before real keys go in

- The team fills the Business Profile: real case studies, pricing, do-not-offer list, top 10 buyer questions, calendar link, sender names. The offer check must say `ready_for_live`.
- Label 50-100 real examples per helper (`label-export` / `label-import`).
- Run `python cli.py eval-helpers` with real keys; fix prompts until each helper passes its bar (Section C/D).

## Run locally

- API: `python cli.py serve --port 8000`
- Dashboard: `cd dashboard/web && npm run dev` (port 3000)
- Video service (optional): see `video_service/README.md`

Report after each sprint: what is real, what is practice, what is not built, and the test counts.
