# Modular AI GTM Automation Suite

> **Team: start here.** Read [docs/TEAM_GUIDE.md](docs/TEAM_GUIDE.md) (how the tool works, flows, modules, rules, how to split sprints), then [docs/PROGRESS.md](docs/PROGRESS.md) (what's done and who owns what), then [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) (full design and roadmap).

Multi-pillar Go-To-Market automation suite supporting **Humble Solutions** (Tech/AMC, White-Label Agency 20% Partner Program, SEO/SMM/Performance Marketing) and **AssignXperts / AssignX** (Pillar 4 Outbound & GeM Contracts).

## Monorepo Architecture
- **`research/`**: GTM intelligence, ICP matrix, channel playbooks, LLM unit economics, and deployment ADR.
- **`skills/`**: Lean domain-specific AI skills (`qa_intent_filter`, `humble_reply_writer`, `assignx_site_auditor`, `content_hook_writer`, `competitor_outlier_decoder`).
- **`config/`**: Editable entity YAML knowledge bases (`humble_solutions.yaml`, `assignxperts.yaml`), LLM routing (`routing.yaml`), and Pillar 3 sources (`pillar3_sources.yaml`).
- **`core/`**: Shared Knowledge Base, WAL-mode SQLite DB, Gemini (`1–10` triage, `>= 7`) + Claude router, Central CRM + Cal.com webhook + 20% Partner Portal, and 1-click Approval Desk service.
- **`pillar3_qa/`**: Real-time Q/A & Community Agent (Reddit, Discord, Substack RSS, Quora/LinkedIn/FB capture, Weekly Substack Digest).
- **`pillar2_content/`**: Content Engine (`ContentResearcher`, `CompetitorDecoder`, `ScriptStudio`, `VideoProducer` for local FFmpeg/Whisper & ElevenLabs/HeyGen + Postiz).
- **`pillar4_outbound/`**: AssignXperts / AssignX Outbound Enricher, Cold Email & Call Brief Studio, GeM Portal monitor.
- **`pillar1_listings/`**: Upwork / Fiverr / Freelancer / Toptal job scorer & AMC-upsell proposal drafter.
- **`workers/`**: 24/7 15-minute polling worker (`python cli.py worker`).
- **`dashboard/api/` & `dashboard/web/`**: FastAPI backend + Next.js (App Router + Tailwind) Admin Control Plane (`/`) and scoped Agency Partner Portal (`/partner`).
- **`conversion_hub/` & `assets/cosell_kit/`**: 30-day UTM/partner attribution JS tracker, Cal.com event configs, and downloadable Partner Co-Sell Kit.
- **`deploy/` & `.github/workflows/`**: Oracle Cloud + Cloudflare Tunnel Docker Compose stack and GitHub Actions CI/CD auto-redeploy.

## Quick Start (Local Dev)

1. Copy `.env.example` to `.env` (leave keys blank for deterministic `mock` mode, or add `GEMINI_API_KEY` + `ANTHROPIC_API_KEY` for live routing):
   ```powershell
   copy .env.example .env
   ```
2. Run backend tests:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
3. Run FastAPI backend (`:8000`) and Next.js dashboard (`:3000` with `/api/*` rewrite):
   ```powershell
   # Terminal 1 (Python API)
   .\.venv\Scripts\python.exe cli.py serve

   # Terminal 2 (Next.js UI: / and /partner)
   cd dashboard\web
   npm run dev
   ```
4. Optional 24/7 worker (`15m` polling):
   ```powershell
   .\.venv\Scripts\python.exe cli.py worker
   ```


### Starting services separately (macOS / Linux)
Each service runs on its own. Start only the ones you need, each in its own terminal:

| Command | Service | Notes |
|---|---|---|
| `make api` | FastAPI backend on `:8000` | auto-reloads; or `scripts/start-api.sh --port 9000` |
| `make web` | Next.js dashboard on `:3000` | proxies `/api/*` to `API_ORIGIN` (default `http://127.0.0.1:8000`) |
| `make web-prod` | Next.js production build | |
| `make worker` | 24/7 polling worker | `scripts/start-worker.sh --once` for a single cycle |

The scripts create `.venv`, `node_modules` and `.env` on first run if they're missing. To point the UI at a remote API: `API_ORIGIN=https://api.example.com make web`.

## Oracle Cloud + Cloudflare Tunnel Deployment
See [deploy/ORACLE_CLOUDFLARE_SETUP.md](deploy/ORACLE_CLOUDFLARE_SETUP.md).
