# Modular AI GTM Automation Suite

> **Team: start here.** Read [docs/TEAM_GUIDE.md](docs/TEAM_GUIDE.md) (how the tool works, flows, modules, rules, how to split sprints), then [docs/PROGRESS.md](docs/PROGRESS.md) (what's done and who owns what), then [docs/MASTER_PLAN.md](docs/MASTER_PLAN.md) (full design and roadmap).

Multi-pillar Go-To-Market automation suite supporting **Humble Solutions** (Tech/AMC, White-Label Agency 20% Partner Program, SEO/SMM/Performance Marketing) and **AssignXperts / AssignX** (Pillar 4 Outbound & GeM Contracts).

## Repository layout

```
GTM-suite/
├── cli.py                 # entry point: serve, worker, eval-helpers, label-export/import, migrate-*
├── pyproject.toml         # Python package + dependencies (pip install -e ".[dev]")
├── Makefile               # make serve / worker / test shortcuts
├── core/                  # shared engine: config, DB models, workflow engine, AI runner,
│                          #   connectors, CRM, money, team, assistant, jobs runner
├── pillars/               # one package per GTM pillar
│   ├── jobs/              #   1. Get listed & win jobs (Upwork / Fiverr / Freelancer)
│   ├── content/           #   2. Content (topics, scripts, video toolkit, posting, results)
│   ├── communities/       #   3. Communities (Reddit / Quora / forum buyer questions)
│   ├── outbound/          #   4. Outbound (ICP, leads, sequences, replies, calls, GeM monitor)
│   ├── tenders/           #   5. Govt tenders (GeM / CPPP bids, PDF reader, deadlines)
│   └── offline/           #   6. Offline & partners (QR, local shops, visits, agencies)
├── helpers/               # AI helpers: prompt.md + schema.py + examples / holdout sets each
├── workers/               # scheduler (24/7 worker: python cli.py worker)
├── dashboard/
│   ├── api/               # FastAPI backend (routes/, schemas, auth)
│   └── web/               # Next.js admin app (/) and partner portal (/partner)
├── config/                # client profiles (entities/), model routing, Pillar 3 sources
├── resources/             # files the app serves or reads at runtime
│   ├── skills/            #   markdown skill prompts
│   ├── cosell_kit/        #   downloadable partner co-sell kit
│   └── conversion_hub/    #   UTM tracker + Cal.com event configs
├── video_service/         # Node + Remotion render server
├── requirements/          # optional extras: media.txt, integrations.txt
├── deploy/                # Dockerfiles, docker-compose, Caddy, Cloudflare tunnel
├── scripts/               # start-*.ps1 / start-*.sh helpers
├── tests/                 # pytest suite (per-pillar folders + cross-cutting tests)
└── docs/                  # TEAM_GUIDE, PROGRESS, MASTER_PLAN, research/
```

Pillar keys such as `pillar3_qa` still appear as stored data values (database rows,
`config/entities/*.yaml`, `config/routing.yaml`). They are labels, not folder names.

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
See [docs/DEPLOY.md](docs/DEPLOY.md) for the step-by-step Oracle + Cloudflare Tunnel deploy, backups and auto-deploy.
