# Deploying the GTM Suite (Oracle Cloud + Cloudflare Tunnel)

This is the same setup the SEO tool (`seo.assignx.in`) already runs on: Docker Compose on an Oracle
Cloud VM, no open inbound ports, and a Cloudflare Tunnel in front. The GTM Suite can share that VM.

```
Browser ──HTTPS──> Cloudflare edge (Access login) ──tunnel──> cloudflared ──> caddy:80
                                                                   ├─ /api/*  → gtm-api (FastAPI)
                                                                   └─ /*      → gtm-web (Next.js)
gtm-worker (24/7 scheduler) ── gtm-db (Postgres 16, named volume pg_data)
```

Safety built in:

- The API and worker **refuse to start** in production if login is off, or the admin password,
  session secret, Postgres password or domain is missing or a placeholder.
- On the **first boot, "Stop all sending" is ON**. Nothing is emailed, posted or replied until a
  person turns sending on in Settings → Automation & AI Accuracy, after the live checks pass.
- Compose stops with a clear message if a required secret is missing (`${VAR:?...}`).

---

## 1. What you need

| Item | Notes |
|---|---|
| Oracle VM | The SEO tool's `VM.Standard.A1.Flex` (ARM, Ubuntu 24.04) is fine. The GTM stack needs about 2.5 GB RAM on top of what is running; the Always Free 12 GB shape fits both. |
| Docker | Docker Engine + Compose v2 (already installed for the SEO tool). |
| Domain | A hostname on Cloudflare, e.g. `gtm.assignx.in`. |
| Cloudflare Zero Trust | Free plan: one tunnel for this stack and one Access application. |

Check free memory on the VM first: `free -h` (want 3 GB+ available, or add swap as in the SEO
tool's runbook).

## 2. Put the code on the VM

```bash
sudo mkdir -p /opt/gtm-suite && sudo chown "$USER" /opt/gtm-suite
git clone https://github.com/i-shubham24/GTM-suite.git /opt/gtm-suite
cd /opt/gtm-suite
```

## 3. Create the production `.env`

```bash
cp .env.example .env
chmod 600 .env
# generate values (letters + digits only, safe in URLs)
echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
echo "SESSION_SECRET=$(openssl rand -hex 32)"
echo "OUTBOUND_WEBHOOK_SECRET=$(openssl rand -hex 24)"
echo "TELEGRAM_WEBHOOK_SECRET=$(openssl rand -hex 24)"
```

Edit `.env` and set at least:

```ini
APP_DOMAIN=gtm.assignx.in
POSTGRES_PASSWORD=<generated>
DASHBOARD_ADMIN_PASSWORD=<12+ characters, share with the team in your password manager>
SESSION_SECRET=<generated>
CLOUDFLARE_TUNNEL_TOKEN=<from step 4>
OUTBOUND_WEBHOOK_SECRET=<generated>
TELEGRAM_WEBHOOK_SECRET=<generated>
LLM_MODE=auto
GEMINI_API_KEY=...
ANTHROPIC_API_KEY=...
```

You do **not** need to set `ENVIRONMENT`, `AUTH_ENABLED` or `DATABASE_URL`: `deploy/docker-compose.yml`
sets them (production, true, and the Postgres URL built from `POSTGRES_PASSWORD`).

Add the other service keys (Telegram, Gmail, Apollo, Instantly, Postiz, YouTube, Apify, Google
Places, Brave/Tavily) whenever you have them; each service stays in practice mode until its key is
added and its live check passes.

## 4. Cloudflare: tunnel + login

**Tunnel** (Zero Trust → Networks → Tunnels → Create a tunnel → Cloudflared → Docker):

1. Name it `gtm-suite` and copy the token into `CLOUDFLARE_TUNNEL_TOKEN` in `.env`.
   Use a separate tunnel from the SEO tool so each stack can be restarted on its own.
2. Public hostname: `gtm.assignx.in` → Service `HTTP` → `caddy:80`.
3. In Cloudflare **SSL/TLS → Overview**, confirm encryption mode is **Full (Strict)** (same as `seo.assignx.in`).

**Access (login in front of the admin app)** (Zero Trust → Access → Applications → Self-hosted):

1. Application domain `gtm.assignx.in`, policy **Allow** → Emails: the 5 teammates (one-time PIN
   by email, or Google login).
2. Add a second application (or policy) with action **Bypass** for the paths that must stay
   public. They have their own protection:

| Path | Why public | Its own protection |
|---|---|---|
| `/partner*`, `/api/partner-portal/*` | partner agencies log in here | partner password + session |
| `/_next/static/*`, `/icon.svg` | page scripts/styles for the partner portal | static files only |
| `/api/public/*` | website lead form | form key, honeypot, rate limit |
| `/api/webhooks/*` | Cal.com, Telegram, outbound reply webhooks | signed / shared secret |
| `/api/offline/r/*` | QR code scans from visiting cards | rate limit, counts only |
| `/api/communities/capture/bookmarklet` | save a thread from any site | per-user capture token |
| `/api/health` | uptime checks | returns status only |

The app's own login (`DASHBOARD_ADMIN_PASSWORD`) stays on as a second lock behind Access.

## 5. First start

```bash
cd /opt/gtm-suite/deploy
docker compose --env-file ../.env -f docker-compose.yml -f docker-compose.oracle.yml up -d --build
docker compose -p gtm-suite ps            # all services should become "healthy"
docker compose -p gtm-suite logs -f gtm-api   # Ctrl+C to stop following
```

If the API stops with `Refusing to start in production with unsafe settings`, the log lists
exactly which values to fix in `.env`. Fix them and run the `up -d` command again.

## 6. Go-live checks

1. `https://gtm.assignx.in/api/health` returns `{"status": "ok", "environment": "production"}`.
2. `https://gtm.assignx.in` asks for the Cloudflare login, then the app login.
3. Settings → Automation & AI Accuracy shows **Sending STOPPED** (first boot).
4. Settings → Connections: run the live check for each service with a key (Claude and Gemini first).
5. Only when the services you use pass: turn **Stop all sending** off, with a reason.
6. Partner portal `https://gtm.assignx.in/partner` opens without the Cloudflare login.

## 7. Backups (nightly, encrypted)

Same pattern as the SEO tool: `pg_dump` → gzip → AES-256 → kept 14 days on the VM, optionally
copied to Cloudflare R2.

```bash
# 1. passphrase (save an offline copy in your password manager!)
openssl rand -base64 32 | sudo tee /root/.gtm_backup_passphrase >/dev/null
sudo chmod 600 /root/.gtm_backup_passphrase

# 2. optional R2 copy: reuse the SEO tool's rclone "r2" remote with a separate folder
#    add GTM_BACKUP_R2_DEST=r2:seo-platform-backups/gtm-suite/ to the cron line below

# 3. nightly at 04:00 UTC (after the SEO tool's 03:30 job)
(sudo crontab -l 2>/dev/null; echo "0 4 * * * GTM_APP_DIR=/opt/gtm-suite /opt/gtm-suite/deploy/backup/pg-backup.sh >> /var/log/gtm-backup.log 2>&1") | sudo crontab -

# 4. first backup now, then a restore drill (decrypt + read the first lines)
sudo GTM_APP_DIR=/opt/gtm-suite /opt/gtm-suite/deploy/backup/pg-backup.sh
LATEST=$(ls -t /opt/gtm-suite/backups/*.enc | head -1)
sudo openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -pass file:/root/.gtm_backup_passphrase -in "$LATEST" | gunzip | head -20
```

Full restore (replaces the database):

```bash
docker compose -p gtm-suite stop gtm-worker gtm-api
sudo GTM_APP_DIR=/opt/gtm-suite /opt/gtm-suite/deploy/backup/pg-restore.sh /opt/gtm-suite/backups/<file>.sql.gz.enc
docker compose -p gtm-suite start gtm-api gtm-worker
```

## 8. Automatic deploys from GitHub

CI runs on every push: tests on SQLite and on Postgres, the front-end build, and both Docker image
builds. Only when all pass does the deploy job run (if enabled).

In GitHub → Settings → Secrets and variables → Actions:

| Type | Name | Value |
|---|---|---|
| Secret | `ORACLE_HOST` | VM public IP |
| Secret | `ORACLE_USER` | e.g. `ubuntu` |
| Secret | `ORACLE_SSH_KEY` | a deploy key's private key (its public key in `~/.ssh/authorized_keys` on the VM) |
| Variable | `ORACLE_REPO_DIR` | `/opt/gtm-suite` |
| Variable | `ENABLE_AUTO_DEPLOY` | `true` (leave unset until the first manual deploy works) |

The deploy job runs `git pull` and `docker compose ... up -d --build` on the VM.

## 9. Everyday commands

```bash
cd /opt/gtm-suite/deploy
docker compose -p gtm-suite ps                     # status
docker compose -p gtm-suite logs --tail=200 gtm-worker
docker compose --env-file ../.env -f docker-compose.yml -f docker-compose.oracle.yml up -d --build   # update after git pull
docker compose -p gtm-suite restart gtm-api
```

Roll back: `git checkout <previous commit>` in `/opt/gtm-suite`, then the `up -d --build` command.

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `Refusing to start in production with unsafe settings` | the log lists the values to change in `.env` |
| `POSTGRES_PASSWORD is required` when running compose | add it to `/opt/gtm-suite/.env` and keep `--env-file ../.env` in the command |
| Page shows the Cloudflare error 1033 | the tunnel is down: `docker compose -p gtm-suite logs cloudflared` |
| Outbound reply webhook returns 503 | set `OUTBOUND_WEBHOOK_SECRET` and send it as the `X-Webhook-Secret` header |
| VM runs out of memory | lower `MEM_LIMIT_*` in `.env` or add swap; check with `docker stats` |
