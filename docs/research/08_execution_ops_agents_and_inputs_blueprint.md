# 08 — GTM Execution Engine, Task Management, AI Agents, Inputs & Finds Lifecycle

## 1. Operational Philosophy: One Operating System, Zero Chaos

Every pillar (`1. Platform listing`, `2. Content`, `3. Q/A websites`, `4. Outbound`, `5. Gem Portal / Govt. Contracts`, `Offline`) runs on **one standardized 6-stage Execution Loop**:

```mermaid
flowchart LR
    I["1. Inputs & Watchlists"] --> E["2. Scheduled & Manual Triggers"]
    E --> F["3. Raw Finds Vault"]
    F --> A["4. Multi-Agent Pipeline (Scout -> Triage -> Script -> Lint)"]
    A --> H["5. Operator Task & Approval Desk"]
    H --> O["6. Outcome & Closed-Loop Memory"]
    O --> I
```

Instead of expecting the founder or developers to remember dozens of disconnected scripts, every operation in the GTM suite maps cleanly into **four core pillars of operations**:

1. **Task Execution Engine** (Automated background jobs + On-demand operator actions + Retry/Rate-limit queues)
2. **Task & Routine Management** (Daily operator checklist, SLA timers, team ownership, recurring routines)
3. **Specialized AI Agent Fleet** (Strictly scoped Gemini + Claude agents with bounded schemas, tools, and guardrails)
4. **Inputs & Finds Memory System** (Exact one-time setup inputs, ongoing inputs, raw finds vault, and feedback loops)

## 2. How Tasks Execute (4 Trigger Modes + Job Queue)

| Execution Mode | Trigger Source | Examples Across Pillars | Guardrails |
|---|---|---|---|
| **Continuous / Scheduled Worker** (`workers/scheduler.py`) | Built-in async cron loop (`15m` default, configurable per source) | Poll `Reddit` JSON, `Discord` channels, `Substack` RSS, `Upwork`/`Freelancer` job feeds, `GeM` tenders; compile Friday `Substack` digest; send daily ops digest alert | Respects per-source cooldowns, deduplicates by `source_url` / external ID, logs every run into `pipeline_runs` |
| **Event / Webhook Driven** (`dashboard/api/routes/webhooks.py`) | Inbound SaaS webhooks | `Cal.com` `BOOKING_CREATED` -> instant Gemini domain scan + 5-bullet Pre-Call Brief + Telegram/Slack ping; browser bookmarklet -> `POST /api/pillar3/capture` | Signature verification (`CALCOM_WEBHOOK_SECRET`), idempotent UID check (`cal_booking_uid`) |
| **On-Demand Workbench Actions** (Next.js UI Buttons) | Operator clicks inside a Pillar Workbench | `Run Live Sweep Now`, `Peek Raw Stream`, `Generate 3 Hook Variations`, `Audit Prospect Website`, `Render Local Video`, `Queue Reply` | Explicit loading locks, clear toast confirmation, full audit trace in `llm_runs` |
| **Human-Guided Hybrid Tasks** (Semi-Automated Loops) | Daily task queue triggers human capture / post | Checking private `FB Groups`, `LinkedIn` feed, or `Quora` spaces via quick-open deep links -> 1-click capture -> AI drafts -> 1-click copy-paste post | Zero browser automation bans; copy-only lock prevents illegal API auto-posting |

### Standard Task State Machine

Every actionable unit of work (`TaskItem` / `ApprovalItem` / `RenderJob`) moves through clean audited states:

`queued` -> `running` -> `awaiting_human` -> `approved_dispatch` -> `completed` -> `outcome_logged` (with safe paths for `skipped`, `failed_retryable`, `rejected`, and `undone`).

## 3. Task Management & Daily Operator Routines

To make the tool genuinely operable rather than passive, **`Command Center -> Today Action Queue`** organizes work into **Operational Task Blocks** with owner assignment (`Founder`, `Marketing Ops`, `Sales Rep`, `AI Worker`), due time, and 1-click launch buttons straight into the target workbench:

### Daily & Weekly Operating Cadence

| Cadence | Operational Task | Owner | Target Pillar | Where Executed in App |
|---|---|---|---|---|
| **Every 15 mins** | Auto-poll `Reddit`, `Discord`, `Substack`, `Upwork`, `GeM` streams + run Gemini triage (`>= 7`) | AI Poller | `3. Q/A`, `1. Platform`, `5. GeM` | Background worker (`Live Signal Radar` telemetry) |
| **Morning (20 mins)** | Clear `Approval Desk` overnight drafts: approve/edit, copy-post `LinkedIn/Quora/FB`, dispatch safe `Reddit/Discord` | Operator | `3. Q/A websites` | `Dispatch & Substack Digest` |
| **Midday (20 mins)** | Browse saved `FB Groups`, `LinkedIn`, `Quora` search bookmarks (`Mark Checked Now` tracker) + push 3 to 5 hot threads | Operator | `3. Q/A websites` | `FB, LinkedIn & Quora Capture` |
| **Afternoon (30 mins)** | Run `AssignX` prospect website audits, review cold email sequences, complete 10 `Cold Calls` from cockpit | Sales / Founder | `4. Outbound` | `Cold Calls` & `Email Marketing` |
| **Daily (15 mins)** | Approve `1. Platform listing` high-fit (`>= 7`) `Upwork` / `Fiverr` / `Toptal` proposals with `Tech AMC` upsell | Tech Lead | `1. Platform listing` | `Proposal & AMC Upsell Studio` |
| **3x Weekly** | Run `Topic Miner` (fed from winning Pillar 3 Q/As) + `Competitor Spy` -> pick 2 `Camera` & 3 `Non Camera` pieces | Content Ops | `2. Content` | `Camera` & `Non Camera` Studios |
| **Fridays** | Compile top 3 to 5 answered community threads into weekly `Substack` issue + review `20%` partner commissions | Founder | `3. Q/A` & `Offline` | `Substack Digest` & `20% Partner Ledger` |

## 4. Specialized AI Agent Architecture (Who Does What)

All AI calls route through `core.llm.LLMRouter` with strict Pydantic output contracts, zero em dashes, zero spam links, and logged token costs (`llm_runs`).

| Agent Name | Tier / Model | Primary Job | Tools & Data Access | Strict Constraints |
|---|---|---|---|---|
| **Agent 1: Signal Scout** | Python + Stage 1 Gemini Flash | Ingests raw posts, parses messy HTML/RSS/CSV/tender text into normalized signals, strips spam/bots | `reddit_json`, `discord_api`, `rss`, `Crawl4AI`, `GeM` parser | Read-only external fetch; deduplicates URLs |
| **Agent 2: Qualification & ICP Judge** | Stage 1 Gemini (`gemini-3.5-flash`) | Scores buyer intent (`1-10`), job fit (`1-10`), or ICP fit (`1-10`); maps region (`America, Canada, Europe, Australia, UK`) and service (`One-time` vs `MRR/AMC`) | `skills/qa_intent_filter.md`, `humble_solutions.yaml`, `assignxperts.yaml`, keyword watchlists | Items `< 7` go to Rejected Bucket (viewable for override); never hallucinates contact info |
| **Agent 3: Deep Researcher & Site Auditor** | Stage 1 Gemini Flash + Web Fetch | Audits prospect websites/domains upon `Cal.com` booking or Outbound enrichment; extracts stack, mobile speed bottlenecks, hiring triggers | Website metadata, `skills/assignx_site_auditor.md` | Must cite observed domain signals; marks missing data explicitly |
| **Agent 4: Brand-Voice Scripting Agent** | Stage 2 Claude (`claude-sonnet`) | Crafts human-grade `90/10` community replies (`FB/LI/Discord/Quora/Reddit`), platform proposals (`Upwork/Fiverr/Toptal`), scripts/hooks (`YouTube/TikTok/Insta/LI/X`), and `AssignX` cold email/call briefs | `skills/humble_reply_writer.md`, `content_hook_writer.md`, approved `case_studies` | `0` unsolicited links unless requested; `0` em dashes; `0` banned hype phrases |
| **Agent 5: Policy & Zero-Spam Critic** | Deterministic + Light Check | Validates character caps, daily post cap (`<= 5/day`), cooldown (`30m`), forbidden phrases, link policy (`no_unsolicited_links`), formatting hygiene before queuing | Regex/rule engine + platform limits | Blocks unsafe OAuth dispatch automatically; converts risky platforms to `copy_only` |
| **Agent 6: Repurposing & Memory Agent** | Gemini + Claude | Converts top winning Pillar 3 Q/A threads into `content_questions` (Pillar 2) and weekly `Substack` digests; logs winning hooks back to KB | `qa_opportunities`, `approval_queue`, `content_questions`, `substack_digests` | Only elevates verified high-intent or operator-approved wins |

## 5. Complete Inputs Matrix (What We Feed In vs What Runs Automatically)

### A. One-Time Setup Inputs (Configured in `.env`, `config/entities/`, & UI Settings)

1. **LLM & Hosting Keys**: `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `DASHBOARD_ADMIN_PASSWORD`, `SESSION_SECRET`, `APP_DOMAIN` (`gtm.yourdomain.com`).
2. **Entity Truth (`config/entities/*.yaml` + Knowledge UI)**:
   - **Humble Solutions**: Exact website + portfolio URLs (replacing placeholder `.example.com` links), verified Case Study numbers, target SLA rates (`One-time` project minimums vs `Monthly Recurring Revenue` / `Tech AMC` tiers vs `SEO/SMM/Perf Marketing` monthly retainers), and `20% Revenue` partner terms.
   - **AssignXperts (`AssignX`)**: Product demo link, exact ICP pain points, pricing tiers, case metrics.
3. **Channel Connectors**:
   - **Pillar 3**: Subreddits list (`r/SaaS`, `r/agency`, `r/ecommerce`, etc.), Discord Server + Channel IDs (`DISCORD_BOT_TOKEN`), Substack RSS feeds, `FB Group / LinkedIn Search / Quora Topic` watchlist URLs, positive/negative intent keywords.
   - **Pillar 2**: Own social handles + 5 to 10 Competitor Creator handles per channel (`YouTube`, `TikTok`, `Insta`, `LinkedIn`, `Twitter`) + Local FFmpeg/TTS vs Optional `ELEVENLABS_API_KEY` / `HEYGEN_API_KEY`.
   - **Pillar 1**: `Upwork` search RSS/queries, hourly vs fixed-project rate floor, Fiverr gig URLs.
   - **Pillar 4 & 5**: Outbound sending account webhook (`Smartlead`/`Instantly`/SMTP), `GeM Portal` tender category codes & MSE turnover limits.
   - **Backbone**: `Cal.com` 3 event slugs + webhook secret, `Twenty CRM` / `HubSpot` API token, `Telegram` / `Slack` alert webhook URL.

### B. Ongoing Daily Operator Inputs (Fast 30-Second Micro-Inputs)

- Pasting a high-intent `FB Group`, `LinkedIn`, or `Quora` thread URL/text into Safe Capture (or clicking the browser bookmarklet).
- Approving, tweaking, or rejecting queued Stage-2 drafts (`1-click Approve`).
- Uploading raw CSV prospect lists or competitor URLs when launching a new Outbound sprint.
- Logging call outcomes (`Booked`, `Callback`, `Objection`) and offline store/visiting-card follow-ups.

## 6. How All "Finds" & Outcomes Flow Into Closed-Loop Memory

Nothing the system discovers is thrown away. Every signal becomes a structured asset in `data/gtm.db`:

1. **All Raw Finds Vault (`raw_finds` / `qa_opportunities` / `outbound_leads` / `gem_tenders`)**:
   - Every thread, job, tender, or competitor outlier is stored with timestamp, source, raw score (`1-10`), and rejection or qualification reason.
   - **Noise Review & Override**: Rejected `< 7` finds remain searchable for 30 days so the team can tune keywords and promote false negatives in 1 click.
2. **Outcome Telemetry (`qa_outcomes` & `crm_deals`)**:
   - Tracks which Q/A angle (`Diagnostic Checklist` vs `Case Study Proof`), which Reddit subreddit, or which Email subject actually yielded **`OP Replied` -> `DM Started` -> `Call Booked` -> `Revenue Won` (`One-Time` / `MRR`)**.
3. **Compounding Flywheel Across Pillars**:
   - **Pillar 3 Finds -> Pillar 2 Content**: Every `8-10/10` buyer question automatically populates `content_questions` for `YouTube / TikTok / Insta / LinkedIn / Twitter` videos and posts.
   - **Winning Q/A Replies -> Friday Substack**: Approved high-value answers compile automatically into weekly authority newsletters (`substack_digests`).
   - **Winning Audits & Deals -> Knowledge Base**: Won client outcomes enrich `case_studies`, making Claude replies and cold emails sharper every month.
