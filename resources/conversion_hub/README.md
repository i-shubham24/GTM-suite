# Conversion Hub Integration (`yourdomain.com` -> `gtm.yourdomain.com`)

1. Embed [`utm_tracker.js`](utm_tracker.js) on your main Website + Portfolio (`yourdomain.com`) so `?utm_source=...&utm_pillar=...&partner=CODE` persists for 30 days in cookies and `localStorage` and auto-populates hidden form fields and Cal.com links.
2. Create the 3 segmented event types defined in [`cal_events.yaml`](cal_events.yaml) inside Cal.com.
3. Point Cal.com's `BOOKING_CREATED` webhook to `https://gtm.yourdomain.com/api/webhooks/calcom` (set `CALCOM_WEBHOOK_SECRET` in `.env` for HMAC-SHA256 verification).
4. On booking, the backend automatically creates/updates a CRM deal at stage `Call Booked`, runs the Gemini site audit (`resources/skills/assignx_site_auditor.md`), generates a 5-bullet pre-call brief, and dispatches alerts to Telegram/Slack/n8n if configured.
