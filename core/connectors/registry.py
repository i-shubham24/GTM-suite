"""Client-isolated connector registry managing Real vs. Practice toggles and health checks."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from core.config import get_settings
from core.connectors.base import ConnectorHealth
from core.db.models import ConnectionRecord
from core.models.scope import require_client_id, scoped_select


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


CONNECTOR_CATALOG: list[dict[str, Any]] = [
    {"service": "claude", "display_name": "Claude API", "category": "ai", "env_vars": ["ANTHROPIC_API_KEY"], "notes": "High-nuance writing & Assistant"},
    {"service": "gemini", "display_name": "Gemini API", "category": "ai", "env_vars": ["GEMINI_API_KEY"], "notes": "Fast scoring, extraction & bulk checks"},
    {"service": "search_api", "display_name": "Web Search API", "category": "discovery", "env_vars": ["TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY"], "notes": "Tavily / Brave search for community buyer threads"},
    {"service": "freelancer", "display_name": "Freelancer.com API", "category": "discovery", "env_vars": [], "optional_env_vars": ["FREELANCER_OAUTH_TOKEN"], "notes": "Official project search. Works without a token (public search); add a token for client country, payment status and hire history"},
    {"service": "upwork", "display_name": "Upwork Email Alerts / GraphQL", "category": "discovery", "env_vars": ["UPWORK_ALERT_GMAIL_LABEL", "GMAIL_ACCESS_TOKEN"], "notes": "RSS ended Aug 2024; reads saved-search alert emails from a Gmail label (GraphQL later)"},
    {"service": "upwork_api", "display_name": "Upwork API (GraphQL, approved key)", "category": "discovery", "env_vars": ["UPWORK_API_ACCESS_TOKEN"], "notes": "Official job search after Upwork approves API access; bids stay manual"},
    {"service": "job_boards", "display_name": "Public job boards (Remotive, HN)", "category": "discovery", "env_vars": [], "notes": "Free public feeds, no account; labelled Job board, full-time roles filtered out"},
    {"service": "youtube", "display_name": "YouTube Data API v3", "category": "discovery", "env_vars": ["YOUTUBE_API_KEY"], "notes": "Real channel medians and topic stats"},
    {"service": "postiz", "display_name": "Postiz Social Scheduler", "category": "delivery", "env_vars": ["POSTIZ_API_URL", "POSTIZ_API_KEY"], "notes": "Publishes YT, TikTok, IG, LinkedIn, X, FB"},
    {"service": "apollo", "display_name": "Apollo Lead Data", "category": "discovery", "env_vars": ["APOLLO_API_KEY"], "notes": "Verified B2B ICP companies and contacts"},
    {"service": "email_verifier", "display_name": "Email Verifier", "category": "discovery", "env_vars": ["HUNTER_API_KEY"], "notes": "Drops risky emails before sequence push"},
    {"service": "instantly", "display_name": "Cold Email Sender (Instantly/Smartlead)", "category": "delivery", "env_vars": ["INSTANTLY_API_KEY"], "notes": "Instantly/Smartlead API on warmed secondary domains"},
    {"service": "crawl4ai", "display_name": "Website Reader (Crawl4AI / Playwright)", "category": "discovery", "env_vars": [], "notes": "Extracts clean site facts for outbound personalization"},
    {"service": "gem_apify", "display_name": "GeM & CPPP Tenders Scraper", "category": "discovery", "env_vars": ["APIFY_API_TOKEN"], "notes": "Pulls public bid lists + PDF requirements"},
    {"service": "places", "display_name": "Google Places API", "category": "discovery", "env_vars": ["GOOGLE_PLACES_API_KEY"], "notes": "Finds local shops for Offline visits"},
    {"service": "elevenlabs", "display_name": "ElevenLabs Voice", "category": "video", "env_vars": ["ELEVENLABS_API_KEY"], "notes": "Founder voice clone (with consent)"},
    {"service": "heygen", "display_name": "HeyGen Avatar", "category": "video", "env_vars": ["HEYGEN_API_KEY"], "notes": "AI avatar talking-head renders"},
    {"service": "pexels", "display_name": "Pexels Stock B-Roll", "category": "video", "env_vars": ["PEXELS_API_KEY"], "notes": "Non-camera background footage"},
    {"service": "telegram", "display_name": "Telegram Bot", "category": "delivery", "env_vars": ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"], "notes": "Mobile approvals, pre-call briefs, failure alerts"},
    {"service": "gmail", "display_name": "Gmail (team mailboxes)", "category": "team_backbone", "env_vars": ["GOOGLE_TOKEN_FILE"], "notes": "Reads alerts, replies and inbound leads; sends approved replies only after all checks"},
    {"service": "google_calendar", "display_name": "Google Calendar", "category": "team_backbone", "env_vars": ["GOOGLE_TOKEN_FILE"], "notes": "Meetings -> deal activity, stage rules and pre-call briefs (read-only)"},
    {"service": "calcom", "display_name": "Cal.com Bookings", "category": "crm", "env_vars": ["CALCOM_WEBHOOK_SECRET"], "notes": "Inbound call webhooks -> Deals"},
    {"service": "twenty_crm", "display_name": "Twenty / HubSpot CRM", "category": "crm", "env_vars": ["TWENTY_CRM_URL"], "notes": "Optional external CRM sync"},
]

CATALOG_BY_SERVICE = {entry["service"]: entry for entry in CONNECTOR_CATALOG}


def _resolve_secret(env_var: str, config_json: dict[str, Any] | None = None) -> str:
    if config_json and str(config_json.get(env_var, "")).strip():
        return str(config_json[env_var]).strip()
    if config_json and str(config_json.get("api_key", "")).strip() and "KEY" in env_var:
        return str(config_json["api_key"]).strip()
    settings = get_settings()
    attr_val = getattr(settings, env_var.lower(), "")
    if str(attr_val or "").strip():
        return str(attr_val).strip()
    return os.environ.get(env_var, "").strip()


LIVE_CHECK_TTL = timedelta(hours=12)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def live_check_is_fresh(row: ConnectionRecord) -> bool:
    ok_at = _as_utc(row.last_live_ok_at)
    return bool(ok_at and utcnow() - ok_at < LIVE_CHECK_TTL and row.health_status == "healthy")


def evaluate_health(row: ConnectionRecord) -> ConnectorHealth:
    """Status from saved state only (no network). Real + keys present is "healthy" ONLY after a recent live test."""
    spec = CATALOG_BY_SERVICE.get(row.service, {})
    req_vars: list[str] = list(spec.get("env_vars", []))
    if row.service == "search_api":
        has_any = any(_resolve_secret(var, row.config_json) for var in req_vars)
        missing = [] if has_any else ["TAVILY_API_KEY or BRAVE_SEARCH_API_KEY"]
    else:
        missing = [var for var in req_vars if not _resolve_secret(var, row.config_json)]

    if row.mode == "practice":
        return ConnectorHealth(
            service=row.service,
            display_name=row.display_name or spec.get("display_name", row.service),
            category=row.category or spec.get("category", "connector"),
            mode="practice",
            healthy=True,
            status="practice",
            detail="Using recorded practice fixture / stand-in.",
            requires_env_vars=req_vars,
        )

    if missing:
        status_label = "not_configured" if row.service == "upwork" else "missing_key"
        return ConnectorHealth(
            service=row.service,
            display_name=row.display_name or spec.get("display_name", row.service),
            category=row.category or spec.get("category", "connector"),
            mode="real",
            healthy=False,
            status=status_label,
            detail=f"Missing required key(s): {', '.join(missing)}. Add key or switch back to Practice.",
            requires_env_vars=req_vars,
        )

    if live_check_is_fresh(row):
        return ConnectorHealth(
            service=row.service,
            display_name=row.display_name or spec.get("display_name", row.service),
            category=row.category or spec.get("category", "connector"),
            mode="real",
            healthy=True,
            status="healthy",
            detail=row.health_detail or f"{row.display_name or row.service}: live test passed",
            requires_env_vars=req_vars,
        )
    if row.health_status in ("error", "not_configured", "unverified") and row.last_checked_at is not None:
        return ConnectorHealth(
            service=row.service,
            display_name=row.display_name or spec.get("display_name", row.service),
            category=row.category or spec.get("category", "connector"),
            mode="real",
            healthy=False,
            status=row.health_status,
            detail=row.health_detail,
            requires_env_vars=req_vars,
        )
    return ConnectorHealth(
        service=row.service,
        display_name=row.display_name or spec.get("display_name", row.service),
        category=row.category or spec.get("category", "connector"),
        mode="real",
        healthy=False,
        status="unverified",
        detail="Key saved; waiting for a live test call (press Check).",
        requires_env_vars=req_vars,
    )


def run_live_check(row: ConnectionRecord) -> ConnectorHealth:
    """Make the lightweight live test call for this connection and store the result on the row."""
    from core.connectors.live_health import live_health_for

    spec = CATALOG_BY_SERVICE.get(row.service, {})
    base = evaluate_health(row)
    if base.mode == "practice" or base.status in ("missing_key",):
        return base
    health = live_health_for(
        row.service,
        lambda var: _resolve_secret(var, row.config_json),
        display_name=row.display_name or spec.get("display_name", row.service),
        category=row.category or spec.get("category", "connector"),
    )
    now = utcnow()
    row.last_checked_at = now
    row.health_status = health.status
    row.health_detail = health.detail
    if health.healthy:
        row.last_live_ok_at = now
    return health


def sync_client_connections(db: Session, client_id: str) -> list[ConnectionRecord]:
    """Ensure every catalog service has a ConnectionRecord for this client_id."""
    cid = require_client_id(client_id)
    existing_rows = {
        r.service: r
        for r in db.scalars(scoped_select(ConnectionRecord, cid)).all()
    }
    created_or_updated: list[ConnectionRecord] = []
    for entry in CONNECTOR_CATALOG:
        svc = entry["service"]
        row = existing_rows.get(svc)
        if row is None:
            # A required key, or for key-optional services (Freelancer) the optional one, switches a new row to Real.
            key_vars = list(entry["env_vars"]) or list(entry.get("optional_env_vars", []))
            has_keys = all(_resolve_secret(v, {}) for v in key_vars) if key_vars else False
            row = ConnectionRecord(
                client_id=cid,
                service=svc,
                display_name=entry["display_name"],
                category=entry["category"],
                mode="real" if has_keys else "practice",
                health_status="unverified" if has_keys else "practice",
                health_detail=entry["notes"],
                config_json={},
            )
            db.add(row)
        if row.mode == "real" and live_check_is_fresh(row):
            created_or_updated.append(row)
            continue
        health = evaluate_health(row)
        row.health_status = health.status
        row.health_detail = health.detail
        created_or_updated.append(row)
    db.flush()
    return created_or_updated


def list_client_connections(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = sync_client_connections(db, cid)
    return [
        {
            "id": r.id,
            "client_id": r.client_id,
            "service": r.service,
            "display_name": r.display_name,
            "category": r.category,
            "mode": r.mode,
            "health_status": r.health_status,
            "health_detail": r.health_detail,
            "requires_env_vars": CATALOG_BY_SERVICE.get(r.service, {}).get("env_vars", []),
            "optional_env_vars": CATALOG_BY_SERVICE.get(r.service, {}).get("optional_env_vars", []),
            "notes": CATALOG_BY_SERVICE.get(r.service, {}).get("notes", ""),
            "has_saved_key": bool(r.config_json),
            "last_checked_at": r.last_checked_at.isoformat() if r.last_checked_at else None,
        }
        for r in rows
    ]


def toggle_connection_mode(
    db: Session,
    *,
    client_id: str,
    service: str,
    mode: str,
    config_updates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cid = require_client_id(client_id)
    if mode not in ("real", "practice"):
        raise ValueError("Connection mode must be 'real' or 'practice'")
    sync_client_connections(db, cid)
    row = db.scalars(
        scoped_select(ConnectionRecord, cid, ConnectionRecord.service == service)
    ).first()
    if row is None:
        raise ValueError(f"Unknown service '{service}'")

    if config_updates:
        merged = dict(row.config_json or {})
        for k, v in config_updates.items():
            if v is not None and str(v).strip():
                merged[k] = str(v).strip()
        row.config_json = merged

    if config_updates or row.mode != mode:
        row.last_live_ok_at = None  # new key or mode: must pass a fresh live test
        row.health_status = "unverified"
    row.mode = mode
    row.last_checked_at = utcnow()
    health = run_live_check(row) if mode == "real" else evaluate_health(row)
    row.health_status = health.status
    row.health_detail = health.detail
    db.commit()
    db.refresh(row)
    return {
        "client_id": row.client_id,
        "service": row.service,
        "display_name": row.display_name,
        "mode": row.mode,
        "health_status": row.health_status,
        "health_detail": row.health_detail,
        "healthy": health.healthy,
        "requires_env_vars": health.requires_env_vars,
    }


def check_connection_health(db: Session, *, client_id: str, service: str) -> ConnectorHealth:
    cid = require_client_id(client_id)
    sync_client_connections(db, cid)
    row = db.scalars(
        scoped_select(ConnectionRecord, cid, ConnectionRecord.service == service)
    ).first()
    if row is None:
        raise ValueError(f"Unknown service '{service}'")
    if row.mode == "real" and not live_check_is_fresh(row):
        health = run_live_check(row)
    else:
        health = evaluate_health(row)
        row.health_status = health.status
        row.health_detail = health.detail
        row.last_checked_at = row.last_checked_at or utcnow()
    # flush, not commit: callers are often mid-way through their own work (drafts, plans)
    # and commit it together with this health update, or roll it all back on error.
    db.flush()
    return health


def is_practice_mode_active(db: Session, client_id: str) -> dict[str, Any]:
    """Return whether any AI or core delivery/discovery service for this client is in Practice Mode."""
    cid = require_client_id(client_id)
    rows = sync_client_connections(db, cid)
    practice = [r.service for r in rows if r.mode == "practice"]
    real = [r.service for r in rows if r.mode == "real" and r.health_status == "healthy"]
    missing = [r.service for r in rows if r.mode == "real" and r.health_status in ("missing_key", "not_configured")]
    return {
        "client_id": cid,
        "in_practice": bool(practice) or len(real) == 0,
        "practice_services": practice,
        "real_services": real,
        "missing_key_services": missing,
    }
