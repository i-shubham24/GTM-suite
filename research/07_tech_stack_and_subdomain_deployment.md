# 07 — Tech Stack & Subdomain Deployment Architecture

---

## 1. Stack Selection & Rationale

| Layer | Choice | Rationale |
|---|---|---|
| **Backend & Workers** | **Python 3.15 + FastAPI + Uvicorn + 15m Worker** | Native async/typed APIs (`Pydantic v2`), `google-genai` & `anthropic` SDKs, 24/7 polling worker |
| **Database** | **SQLite (WAL mode) via SQLAlchemy 2.x** | Zero-ops local & single-VPS deployment; portable `DATABASE_URL` allows seamless switch to PostgreSQL when scaling |
| **Frontend (`Approval Desk` + `/partner`)** | **Next.js (App Router) + TypeScript + Tailwind CSS** | Native `/partner` & `/` App Router pages, proxies `/api/*` cleanly to FastAPI |
| **Subdomain Hosting** | **Oracle Cloud (Always Free ARM64/AMD) + Docker + Cloudflare Tunnel (`cloudflared`) + Caddy** | Zero open inbound ports, automatic Cloudflare SSL/TLS, multi-subdomain routing (`gtm.yourdomain.com`, `crm.`, `n8n.`) |

---

## 2. Subdomain Security & Deployment Model

Because the Approval Desk controls brand communications and API credentials on a public subdomain (e.g., `https://gtm.yourdomain.com`):
1. **Authentication**:
   - Signed `HttpOnly`, `SameSite=Lax` (and `Secure` in production HTTPS) session cookies backed by `DASHBOARD_ADMIN_PASSWORD` + `SESSION_SECRET` (`itsdangerous` HMAC signer).
   - Optional bypass/auto-auth only when `ENVIRONMENT=development` and explicitly toggled (`AUTH_DISABLED=false` by default).
2. **Origin & Host Protection**:
   - `TRUSTED_HOSTS` middleware restricting `Host` headers to `localhost`, `127.0.0.1`, and configured `APP_DOMAIN` (`gtm.yourdomain.com`).
   - Strict CORS allowlist matching `APP_ORIGIN`.
3. **Secret Hygiene**:
   - All API keys (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `REDDIT_*`, `DISCORD_BOT_TOKEN`) live strictly in `.env` (gitignored), never exposed in frontend bundles or API responses (UI displays masked connection health only).
4. **Caddy Reverse Proxy Flow**:
   - `https://gtm.yourdomain.com` -> Cloudflare Tunnel -> Caddy TLS/reverse proxy -> `gtm-web:3000` (Next.js App Router UI, proxying `/api/*` to `gtm-api:8000` FastAPI + Uvicorn).
