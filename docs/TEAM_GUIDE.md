# GTM Suite: Team Guide

**Read this first.** It explains what the tool is, how it works end to end, where every piece lives, the rules we all follow, and how 5 people can build sprints in parallel without breaking each other's work.

- **Full design and roadmap:** [`MASTER_PLAN.md`](MASTER_PLAN.md). Section "Next plans (v4)" is the build brief; Section I is the design target.
- **What's done, what's next, who owns what:** [`PROGRESS.md`](PROGRESS.md). Update it in every PR.

---

## 1. What this tool is

An **internal** tool for our 5-person team (Humble Solutions + AssignXperts). It is **not a product to sell**.

Its single job: **take repetitive go-to-market work off the team, with enough precision that we trust it to act.** It finds buyers, jobs, leads and tenders; checks them; writes replies, bids, emails and scripts; waits for a human OK; sends or hands off; tracks results; and learns.

The 6 GTM pillars come from the founder's notebook:

| # | Pillar | What it automates |
|---|---|---|
| 1 | **Get Listed & Win Jobs** | Upwork/Fiverr/Freelancer job finding, scoring, proposal drafts, platform profiles |
| 2 | **Content** | Topics, competitor watch, scripts, video, written posts, scheduling, results |
| 3 | **Communities (Q&A)** | Finding buyer questions on Reddit/Quora/LinkedIn/forums, reply drafts, tracking |
| 4 | **Outbound** | ICP lead lists, email verification, cold sequences, reply sorting, call list |
| 5 | **Govt Tenders** | GeM/CPPP bids, reading the tender PDF, eligibility pass/fail, deadlines |
| 6 | **Offline & Partners** | Visiting-card QR campaigns, local shops, referrals, 20% partner agencies |

Shared areas: **Inbound Desk** (leads that come to us), **Inbox** (all approvals), **Deals** (CRM, MRR, commissions), **Today** (each person's task list), **Settings** (clients, teammates, connections, business profile, automation levels).

---

## 2. How it works: the one workflow

**Every pillar runs the same 7 steps.** Learn it once.

```mermaid
flowchart LR
    A["1 FIND<br/>pull from sources"] --> B["2 CHECK<br/>score 1-10 + reasons"]
    B --> C["3 WRITE<br/>draft reply / bid / email / script"]
    C --> D["4 APPROVE<br/>human in Inbox or Telegram"]
    D --> E["5 SEND<br/>API send, or hand to human"]
    E --> F["6 TRACK<br/>replies, views, wins"]
    F --> G["7 LEARN<br/>edits + outcomes improve it"]
    G --> A
```

### Data objects (`core/db/models.py`)

`Client` → `Source` → `Find` → `Opportunity` → `Draft` → `InboxItem` → `Send` → `Outcome` → `Deal` (→ `Commission`). Plus `Run` (every job run) and `AICall` (every AI call with cost).

### Statuses (same everywhere)

`found` → `skipped` | `qualified` → `drafted` → `in_inbox` → `approved` | `rejected` → `handed_off` | `sent` → `replied` → `won` | `lost` (and `failed`).

### Truth labels (on every card, never fake)

- `origin`: `live` | `sample` | `manual` | `import`
- `ai_mode`: `real` | `practice` | `none`
- `send_mode`: `api` | `manual` | `not_sent`

**"Sent" only when a platform confirms it, or a human pastes the live URL.**

### The 3 lead gates (`core/workflow/gates.py`), plain code, never AI

1. **Dedup:** is this company already known in *any* pillar? Matched by company email domain. Personal mailboxes (gmail etc.) match on the full email only.
2. **Tier:**
   - **Tier 1** = strategic signals only: budget above the client's line, a named target account, a partner agency, or AMC + build together. Goes to the founder, and a human replies.
   - **Tier 2** = qualified (score ≥ 7).
   - **Tier 3** = nurture.
3. **May the AI speak?** No for Tier 1, and no for pricing / partnership / support / complaint / legal enquiries, or services we don't offer.

---

## 3. Automation levels and the accuracy system

### Levels per task (`core/workflow/tasks.py`, editable in Settings → Automation & AI Accuracy)

| Level | Meaning | Examples |
|---|---|---|
| **L1 Assist** | Tool prepares everything, a human does the final click on the platform | Upwork bids, Reddit/LinkedIn/Quora posts, GeM submit |
| **L2 One-tap approve** | Human taps Approve (dashboard or Telegram), the tool does the action | First email of a campaign, video posts |
| **L3 Auto + spot-check** | Tool acts alone; a random 10% goes to a weekly spot-check | Lead scoring, job scanning, CRM logging, reply sorting |

**Promotion:** a task reaches L3 only after it hits its accuracy bar on our real labelled data and 4 weeks at ≥ 90% approved-without-edit. **Demotion is automatic** when spot-checks show more than 2% errors.

### Precision checks (`core/workflow/validators.py`, `core/workflow/accuracy.py`, `core/workflow/inbox_service.py`)

Before anything is sent:

- **Hard validators (plain code):**
  - word limits;
  - banned phrases;
  - no prices, dates or discounts unless in the profile;
  - link policy;
  - no placeholder facts;
  - every number must exist in the profile or the source;
  - a personal fact is required in outreach;
  - the right client;
  - no em dashes;
  - duplicate, suppression and daily-cap checks.
- **Fact checker + second-opinion check:** if they disagree, a human decides.
- **Kill switches:** "Stop all sending" and per-workflow pause, in the dashboard and via Telegram `/stopall`, `/resume`, `/pause`, `/status`.
- **No double sends:** every send has a unique key, enforced in the database.
- **Edit capture:** every human edit is saved as a before/after pair, to improve prompts weekly (with approval).

---

## 4. Practice Mode (how we build without real keys)

- **No keys = Practice Mode.** Each outside service has a **practice stand-in** with the same inputs and outputs. Sample data is labelled `origin=sample`, and a banner says Practice Mode is on.
- **Adding a key** in Settings → Connections switches that one service to real **with no code change**. It shows "healthy" only after a **live test call** passes.
- **Tests never call real services.** All HTTP is mocked (an autouse fixture in `tests/conftest.py` blocks real calls).
- **Before going live with real AI:**
  1. The team fills the Business Profile (`config/entities/*.yaml`: real case studies, pricing, do-not-offer list, top 10 buyer questions, calendar link, sender names). The offer check must say `ready_for_live`.
  2. Label 50-100 real examples per AI helper: `python cli.py label-export --helper X`, fill in the CSV, then `label-import`.
  3. Run `python cli.py eval-helpers` with real keys and fix prompts until each helper passes its bar.

---

## 5. Where everything lives (module map)

### Backend (Python, FastAPI)

| Folder / file | What it does |
|---|---|
| `core/db/models.py`, `connection.py` | All tables; `init_db` also runs the legacy-table migration |
| `core/workflow/engine.py` | The 7-step engine: `ingest_find` → `score_find` → `save_draft` → `push_to_inbox` → `record_send` → `record_outcome` |
| `core/workflow/gates.py` | The 3 lead gates |
| `core/workflow/inbox_service.py` | Approve / reject / send, with every safety check before any connector send |
| `core/workflow/validators.py`, `accuracy.py`, `tasks.py` | Precision system, L1/L2/L3 routing, spot-checks, alerts, task list |
| `core/workflow/offer_check.py`, `time_audit.py`, `telegram_commands.py`, `pillars.py` | Offer check, time audit, Telegram kill-switch commands, which pillars a client has active |
| `core/ai/runner.py` | `HelperRunner`: runs any AI helper with the full Business Profile context, examples, budget cap and logging. Real vs practice is decided here |
| `core/ai/practice.py`, `eval.py`, `golden.py` | Practice AI, quality gate, golden-set labelling |
| `core/autonomy/service.py` | Money overview, case-study generation, approval-rate measurement and learning suggestions |
| `core/agent/orchestrator.py` | Voice/text agent commands and multi-pillar autopilot orchestration |
| `helpers/<name>/` | One folder per AI helper: `prompt.md`, `schema.py`, `examples.jsonl`, `holdout.jsonl` (see Section 6) |
| `core/connectors/` | `base.py` interface, `registry.py` / `factory.py`, `live_health.py`, `practice/` stand-ins + fixtures, `real/` live connectors |
| `core/integrations/` | Gmail, Google Calendar, Google auth, Telegram signed approval buttons |
| `core/jobs/runner.py`, `workers/scheduler.py` | Unified job runner + 24/7 scheduler (each workflow on its own schedule) |
| `core/team/` | Teammates and roles, Gmail ingest, per-person Telegram, personal Today lists *(Sprint 2, partly done)* |
| `core/inbound/` | Inbound Desk (`desk.py`), call briefs and summaries (`calls.py`) *(Sprint 3, partly done)* |
| `core/crm/` | Deals, activity log, Cal.com webhook, notifications |
| `core/knowledge_base.py` + `config/entities/*.yaml` | Business Profile per client (services, ICPs, case studies, voice, rules) |
| `pillars/jobs/jobs_flow/`, `email_alerts.py` | Jobs pillar (new flow) + Upwork/Fiverr alert-email parser |
| `pillars/content/studio/`, `media/` | Content pillar (new flow) + video/voice/captions/b-roll/render toolkit |
| `pillars/communities/communities/` | Communities pillar (new flow, done) |
| `pillars/outbound/outbound_flow/` | Outbound pillar (ICP, leads, sequences, replies, calls) |
| `pillars/tenders/` (`tender_pdf.py`, `decisions.py`, `reader.py`, `reminders.py`) | Govt tenders pillar: GeM/CPPP pull, PDF reader, Bid/Skip, deadline reminders |
| `pillars/offline/` | Offline & partners pillar: QR campaigns, local shops, visits, referrals, agencies |
| `resources/` | Runtime files: `skills/` prompts, `cosell_kit/`, `conversion_hub/` |
| `dashboard/api/main.py`, `routes/*.py` | API. Registered routers include `agent`, `communities`, `accuracy`, `team`, `inbound`, `jobs_v2`, `content_v2`, `outbound_v2`, and `governance`. `/api/activity` lists workflow runs; `/api/money/overview` and `/api/offline/visits` are in `governance`. There are no separate `tenders_v2` or `offline_v2` routers |
| `video_service/` | Node + Remotion render server (3 video sizes) |
| `cli.py` | `serve`, `worker`, `eval-helpers`, `label-export`, `label-import`, `migrate-legacy`, `migrate-pg`, `scan-pillar3`, `digest` |

### Frontend (Next.js 15, React 19, Tailwind 4) in `dashboard/web/src/`

| Path | What it is |
|---|---|
| `components/ui/` | **The UI kit.** Build every new screen only with these (PillNav, Panel, WorkflowBoard, TaskCard, StatusPill, DataTable, KanbanColumn, RowCard, ModalForm, AvatarSelect, Composer pieces, HalfDonutGauge, EmptyState, Toast…). Preview: **`/ui-kit`** |
| `components/communities/` | New Communities screen (live in the app) |
| `components/jobs/`, `components/outbound/` | New screens (in progress, not wired) |
| `components/AssistantDrawer.tsx`, `components/TodayAndActivityView.tsx` | Assistant drawer and Today / workflow Activity Log UI |
| `components/LeftRail.tsx` | Left sidebar. **Keep exactly as it is** |
| `components/AdminDashboard.tsx`, `lib/navigation.ts` | Page shell and menu; new screens get wired here |
| `lib/api.ts`, `lib/*Api.ts`, `lib/types.ts` | API clients |
| `app/globals.css`, `styles/` | Theme tokens. **Never change the `html.dark` block** (`tests/design` fails if you do) |

---

## 6. AI helpers ("skills")

Each helper lives in `helpers/<name>/` and is called through `HelperRunner.run(...)`. Writers have their own hand-written prompts; scorers have their own rubrics. Every output carries `confidence` and reasons.

| Helper | Pillar | Job |
|---|---|---|
| `lead_checker_jobs` / `_threads` / `_companies` | Jobs / Communities / Outbound | Score fit 1-10 with reasons; traps score ≤ 3 |
| `bid_writer`, `profile_writer` | Jobs | Proposal (≤ 180 words, 1 case study, AMC upsell, 1 question); platform profiles |
| `reply_writer` | Communities | Diagnosis-first community reply, no links unless asked |
| `email_writer`, `reply_sorter`, `call_prep` | Outbound | Cold sequence (≤ 110 words, 1 fact, opt-out); classify replies; 60-second call brief |
| `inbound_replier`, `call_summary` | Inbound | Safe first reply (approved facts only, never price or book); call summary + follow-up |
| `topic_finder`, `competitor_watcher`, `script_writer`, `hook_checker`, `fact_checker`, `results_reader` | Content | Topics with evidence, outliers, scripts, hook scores, claim checks, results |
| `tender_reader` | Tenders | Eligibility from the bid PDF |
| `shop_finder` | Offline | Local shop opportunities |
| `case_study_writer`, `objection_library`, `stuck_deal_watcher`, `weekly_report`, `daily_planner`, `assistant` | Shared / Deals | Case studies, objection answers, stale deals, Monday report, Today list, chat/voice intent mapped to dashboard actions |

**Models** are set in `config/routing.yaml` by tier:

- fast/cheap: scoring;
- writer: Claude Sonnet;
- thinker: Claude Opus, for the assistant and tender PDFs.

---

## 7. Connections (outside apps)

**Practice stand-in exists for each.** Set keys in `.env` or Settings → Connections.

| Area | Services |
|---|---|
| AI | Claude, Gemini (optional) |
| Team backbone | Gmail, Google Calendar, Cal.com, Telegram, WhatsApp click-to-chat |
| Jobs | Upwork (via Gmail alerts; API on approval), Fiverr (email), Freelancer API |
| Communities | Brave Search / Tavily, Discord, Substack RSS |
| Outbound | Apollo, Hunter (verification), Instantly v2 |
| Content | Postiz (posts to YouTube/IG/TikTok/LinkedIn/X/FB), YouTube Data API, ElevenLabs, Pexels/Pixabay, Remotion `video_service` |
| Tenders / Offline | Apify (GeM/CPPP tenders), Google Places (local shop discovery) |

**Never automate:** LinkedIn, Facebook groups, Quora or Reddit posting, Upwork bid submission, GeM submission. These stay L1: the tool prepares, a human clicks.

---

## 8. Design rules

- **Main theme:** the SugarCRM-style "Customer Journeys" reference (`MASTER_PLAN.md` Section I).
- **Left sidebar:** keep `LeftRail.tsx` as it is.
- **Dark mode:** colours are frozen.
- **The theme is not yet applied to most existing screens.** Today it shows on `/ui-kit` and inside the new Communities screen. Applying it everywhere is **Sprint 12**. New screens must be built with `components/ui/*` so they already match.
- Plain-language labels. No em dashes in generated copy. No reference brand names in the UI.

---

## 9. How to run it locally

```powershell
copy .env.example .env
```

```powershell
python -m pip install -e ".[dev]"
```

```powershell
python cli.py serve --port 8000
```

```powershell
cd dashboard/web; npm install; npm run dev
```

Open http://localhost:3000 (app) and http://localhost:3000/ui-kit (design kit). The video service is optional; see `video_service/README.md`.

**Tests:**

```powershell
python -m pytest -q -p no:cacheprovider
```

```powershell
cd dashboard/web; npx tsc --noEmit
```

---

## 10. How we build in parallel (5 people)

1. **Pick a sprint** from [`PROGRESS.md`](PROGRESS.md). Put your name in the Owner column in a tiny PR first, so two people never take the same one.
2. **Branch per sprint:** `sprint-<n>-<name>` from the latest `main`. Pull `main` daily.
3. **Own your files.** Work inside your pillar's folders (e.g. `pillars/outbound/outbound_flow/`, `components/outbound/`, `tests/outbound/`). **Shared files** need a short heads-up in the team chat before editing, and small separate commits:
   - `core/db/models.py`
   - `core/workflow/*`
   - `core/ai/runner.py`
   - `core/connectors/registry.py` / `factory.py`
   - `dashboard/api/main.py`
   - `workers/scheduler.py`
   - `AdminDashboard.tsx`
   - `navigation.ts`
   - `lib/api.ts`
   - `lib/types.ts`
4. **Reuse, don't rebuild:** `WorkflowEngine`, `HelperRunner`, gates, validators, `inbox_service` for every send, connectors + practice stand-ins, and the UI kit. Copy the structure of `pillars/communities/communities/` (the reference pillar).
5. **Definition of done for any PR:**
   - [ ] Meets the sprint's "Done check" in `MASTER_PLAN.md`
   - [ ] Works fully in Practice Mode; no real sends in tests; all HTTP mocked
   - [ ] Truth labels correct; no fake "sent" or invented counts
   - [ ] Client isolation (`client_id` everywhere) + `active_pillars` respected
   - [ ] All sends go through `inbox_service` (kill switch, idempotency, validators)
   - [ ] Full `pytest` green + `npx tsc --noEmit` clean
   - [ ] New screens use `components/ui/*`; LeftRail and dark colours untouched
   - [ ] `PROGRESS.md` updated (status %, what's real vs practice, what's left)
6. **Never commit** `.env` or keys. Use `.env.example` for new variables.

---

## 11. Glossary

| Term | Meaning |
|---|---|
| Find | One raw item pulled from a source (job, thread, lead, tender) |
| Opportunity | A Find worth acting on (score + reasons) |
| Draft | What the AI wrote |
| Inbox item | A decision waiting for a human |
| Send | Something that went out (API-confirmed or manually posted with URL) |
| Practice Mode | Running with stand-ins instead of real services |
| Golden set | Real examples labelled by us, used to measure AI accuracy |
| Hold-out | 20% of the golden set kept hidden for honest scoring |
| L1/L2/L3 | Automation levels (Section 3) |
