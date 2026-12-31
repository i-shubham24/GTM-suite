"""QR campaigns for visiting cards, flyers and shop stickers.

Create a campaign (name, owner, landing URL, UTM) -> a real QR PNG (segno) that points at our scan redirect
``/api/offline/r/{code}`` -> every scan is logged (OutcomeRecord kind=qr_scan) and redirected (302) to the landing
URL with the campaign UTM -> bookings are attributed when an inbound lead or a Cal.com deal carries the same
``utm_campaign`` (read-only join, ``attribution``).
"""

from __future__ import annotations

import hashlib
import io
import os
import secrets
import string
import time
from collections import defaultdict, deque
from datetime import datetime
from threading import Lock
from typing import Any

import segno
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.models import CRMDeal, InboundLead, OutcomeRecord, SourceRecord
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.offline.common import (
    PILLAR,
    SRC_QR,
    as_utc,
    get_settings,
    iso,
    require_active,
    slug,
    utcnow,
    valid_http_url,
    with_params,
)

CODE_ALPHABET = string.ascii_lowercase + string.digits
CODE_LEN = 7

# Scan rate limits (per IP): above COUNT_LIMIT scans in the window the redirect still works but is not counted;
# above HARD_LIMIT the endpoint answers 429.
WINDOW_S = 600.0
COUNT_LIMIT = 10
HARD_LIMIT = 60
_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def reset_rate_limits() -> None:
    with _lock:
        _hits.clear()


def rate_check(key: str, now: float | None = None) -> str:
    """Return "ok", "uncounted" or "blocked" for one scan from this key."""
    cur = time.monotonic() if now is None else now
    with _lock:
        q = _hits[key]
        while q and cur - q[0] > WINDOW_S:
            q.popleft()
        q.append(cur)
        n = len(q)
    if n > HARD_LIMIT:
        return "blocked"
    if n > COUNT_LIMIT:
        return "uncounted"
    return "ok"


def scan_base_url(db: Session, client_id: str) -> str:
    base = str(get_settings(db, client_id).get("scan_base_url") or os.environ.get("PUBLIC_API_BASE_URL") or "http://localhost:8000")
    return base.rstrip("/")


def _new_code(db: Session) -> str:
    for _ in range(20):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
        if db.scalars(select(SourceRecord.id).where(SourceRecord.source_type == SRC_QR, SourceRecord.query == code)).first() is None:
            return code
    raise RuntimeError("Could not create a unique QR code; try again.")


def tracked_landing(cfg: dict[str, Any]) -> str:
    return with_params(cfg["landing_url"], {
        "utm_source": cfg.get("utm_source") or "qr", "utm_medium": cfg.get("utm_medium") or "offline",
        "utm_campaign": cfg.get("utm_campaign") or "", "utm_content": cfg.get("utm_content") or "",
    })


def create_campaign(db: Session, client_id: str, data: dict[str, Any], *, created_by: str = "operator") -> SourceRecord:
    cid = require_active(db, client_id)
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Give the campaign a name, for example 'Visiting cards Jan 2027'.")
    landing = str(data.get("landing_url") or get_settings(db, cid).get("landing_url") or "").strip()
    if not valid_http_url(landing):
        raise ValueError("Add a landing page link that starts with https:// (for example your Cal.com page).")
    utm_campaign = slug(str(data.get("utm_campaign") or name))
    clash = db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_QR)).all()
    if any((c.config_json or {}).get("utm_campaign") == utm_campaign for c in clash):
        raise ValueError(f"Another campaign already uses utm_campaign '{utm_campaign}'. Pick a different name.")
    code = _new_code(db)
    cfg = {
        "name": name[:120], "owner": str(data.get("owner") or created_by)[:64], "landing_url": landing,
        "utm_source": slug(str(data.get("utm_source") or "qr"), 30), "utm_medium": slug(str(data.get("utm_medium") or "offline"), 30),
        "utm_campaign": utm_campaign, "utm_content": slug(str(data.get("utm_content") or ""), 40) if data.get("utm_content") else "",
        "kind": str(data.get("kind") or "visiting_card")[:32], "created_by": created_by, "code": code,
    }
    cfg["tracked_url"] = tracked_landing(cfg)
    row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_QR, query=code, schedule="manual", active=True, config_json=cfg)
    db.add(row)
    db.flush()
    return row


def get_campaign(db: Session, client_id: str, campaign_id: int) -> SourceRecord:
    row = verify_client_record(db, SourceRecord, campaign_id, require_client_id(client_id))
    if row is None or row.source_type != SRC_QR:
        raise KeyError(f"QR campaign {campaign_id} not found for this client")
    return row


def scan_url(db: Session, row: SourceRecord) -> str:
    return f"{scan_base_url(db, row.client_id)}/api/offline/r/{row.query}"


def qr_png(db: Session, client_id: str, campaign_id: int, *, scale: int = 10) -> bytes:
    row = get_campaign(db, client_id, campaign_id)
    buf = io.BytesIO()
    segno.make(scan_url(db, row), error="m").save(buf, kind="png", scale=max(2, min(scale, 30)), border=4)
    return buf.getvalue()


def set_active(db: Session, client_id: str, campaign_id: int, active: bool) -> SourceRecord:
    row = get_campaign(db, client_id, campaign_id)
    row.active = bool(active)
    db.flush()
    return row


def log_scan(db: Session, code: str, *, ip: str = "", user_agent: str = "", now: datetime | None = None, counted: bool = True) -> str | None:
    """Public scan: log it and return the landing URL with UTM, or None when the code is unknown or paused."""
    code = (code or "").strip().lower()
    if not code or len(code) > 16 or any(ch not in CODE_ALPHABET for ch in code):
        return None
    row = db.scalars(select(SourceRecord).where(SourceRecord.source_type == SRC_QR, SourceRecord.query == code)).first()
    if row is None or not row.active:
        return None
    cfg = row.config_json or {}
    cur = as_utc(now) or utcnow()
    if counted:
        db.add(OutcomeRecord(
            client_id=row.client_id, clicks=1, recorded_at=cur,
            metadata_json={
                "kind": "qr_scan", "campaign_id": row.id, "code": code, "utm_campaign": cfg.get("utm_campaign"),
                "ip_hash": hashlib.sha256(f"{code}:{ip}".encode()).hexdigest()[:16] if ip else "",
                "user_agent": (user_agent or "")[:160],
            },
        ))
        row.last_run_at = cur
        db.flush()
    return str(cfg.get("tracked_url") or tracked_landing(cfg))


def _scans(db: Session, cid: str) -> list[OutcomeRecord]:
    return [r for r in db.scalars(scoped_select(OutcomeRecord, cid)).all() if (r.metadata_json or {}).get("kind") == "qr_scan"]


def attribution(db: Session, client_id: str, utm_campaign: str) -> dict[str, Any]:
    """Read-only join: inbound leads and deals that carry this utm_campaign (or the campaign slug in the source)."""
    cid = require_client_id(client_id)
    key = (utm_campaign or "").strip().lower()
    if not key:
        return {"leads": [], "deals": [], "bookings": 0}
    leads = []
    for lead in db.scalars(scoped_select(InboundLead, cid)).all():
        meta = {str(k).lower(): str(v).lower() for k, v in (lead.metadata_json or {}).items() if isinstance(v, (str, int, float))}
        if meta.get("utm_campaign") == key or key in meta.get("landing_url", "") or key in meta.get("page_url", ""):
            leads.append({"id": lead.id, "name": lead.contact_name, "company": lead.company, "source": lead.source, "status": lead.status,
                          "booked": bool(lead.booked_at) or lead.status == "booked", "deal_id": lead.deal_id, "received_at": iso(lead.received_at)})
    deals = []
    for deal in db.scalars(scoped_select(CRMDeal, cid)).all():
        hay = f"{deal.source_detail} {deal.notes}".lower()
        if f"utm_campaign={key}" in hay or f"campaign: {key}" in hay or hay.strip() == key or f"qr:{key}" in hay:
            deals.append({"id": deal.id, "company": deal.company_name, "stage": deal.stage, "value": deal.deal_value, "booked": bool(deal.cal_booking_uid)})
    lead_deals = {d["deal_id"] for d in leads if d["deal_id"]}
    bookings = sum(1 for d in leads if d["booked"]) + sum(1 for d in deals if d["booked"] and d["id"] not in lead_deals)
    return {"leads": leads, "deals": deals, "bookings": bookings}


def campaign_dict(db: Session, row: SourceRecord, scans: list[OutcomeRecord] | None = None) -> dict[str, Any]:
    cfg = row.config_json or {}
    mine = [s for s in (scans if scans is not None else _scans(db, row.client_id)) if (s.metadata_json or {}).get("campaign_id") == row.id]
    uniq = {(s.metadata_json or {}).get("ip_hash") for s in mine if (s.metadata_json or {}).get("ip_hash")}
    att = attribution(db, row.client_id, cfg.get("utm_campaign", ""))
    return {
        "id": row.id, "name": cfg.get("name"), "owner": cfg.get("owner"), "kind": cfg.get("kind"), "code": row.query, "active": row.active,
        "landing_url": cfg.get("landing_url"), "tracked_url": cfg.get("tracked_url"), "scan_url": scan_url(db, row),
        "utm_source": cfg.get("utm_source"), "utm_medium": cfg.get("utm_medium"), "utm_campaign": cfg.get("utm_campaign"),
        "utm_content": cfg.get("utm_content"), "scans": len(mine), "unique_scans": len(uniq) or len(mine),
        "last_scan_at": iso(row.last_run_at), "leads": len(att["leads"]), "bookings": att["bookings"], "deals": len(att["deals"]),
        "origin": "manual", "created_at": iso(row.created_at),
    }


def list_campaigns(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_QR).order_by(SourceRecord.id.desc())).all()
    scans = _scans(db, cid)
    return [campaign_dict(db, r, scans) for r in rows]
