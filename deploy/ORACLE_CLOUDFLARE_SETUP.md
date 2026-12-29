# Hosting on Oracle Cloud (OCI) + Cloudflare Tunnel

## 1. Oracle Cloud VM Setup (Always Free Tier)
- Recommended shape: **VM.Standard.A1.Flex (Ampere ARM64, 2–4 OCPUs, 12–24 GB RAM)** on Ubuntu 24.04 (or **VM.Standard.E2.1.Micro** for minimal GTM-only stack).
- Security List: You can keep inbound ports `80` and `443` **closed**—`cloudflared` connects outbound to Cloudflare.
- Install Docker & Docker Compose plugin on the VM.

## 2. Cloudflare Tunnel Setup
1. In **Cloudflare Zero Trust -> Networks -> Tunnels**, create a tunnel (e.g. `gtm-oracle`).
2. Add a Public Hostname:
   - Subdomain: `gtm` | Domain: `yourdomain.com`
   - Service: `HTTP` -> `caddy:80`
3. *(Optional)* If you enable Cloudflare Access in front of `gtm.yourdomain.com`:
   - Add a **Bypass** policy for `/api/webhooks/calcom` (secured via `CALCOM_WEBHOOK_SECRET` HMAC-SHA256).
   - Add a **Bypass** policy for `/partner*` and `/api/partner-portal/*` so external marketing agencies sign in with their scoped partner credentials.

## 3. Configure `.env` & Launch
```bash
cp .env.example .env
# Set APP_DOMAIN=gtm.yourdomain.com
# Set ALLOWED_HOSTS=localhost,127.0.0.1,gtm.yourdomain.com
# Set CORS_ORIGINS=https://gtm.yourdomain.com
# Set AUTH_ENABLED=true, DASHBOARD_ADMIN_PASSWORD, SESSION_SECRET, CLOUDFLARE_TUNNEL_TOKEN

cd deploy
docker compose --env-file ../.env -f docker-compose.yml -f docker-compose.oracle.yml up -d --build
```
