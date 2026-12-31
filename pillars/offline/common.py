"""Shared constants and helpers for the Offline & Partners package (Sprint 10)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from sqlalchemy.orm import Session

from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select

PILLAR = "offline"
WORKFLOW = "offline_shop_scan"  # existing workflow key (core/workflow/tasks.py)
TASK = "lead_list_building"
OWNER_ROLE = "ops_inbound"

# SourceRecord.source_type values owned by this package (pillar = "offline").
SRC_SETTINGS = "offline_settings"
SRC_QR = "qr_campaign"
SRC_REFERRAL = "referral_code"

# FindRecord.platform values owned by this package.
PLATFORM_SHOP = "google_places"  # same key as the old shop runner, so a place is never stored twice
PLATFORM_AGENCY = "agency_finder"

RAW_MARK = "offline_flow"
SHOP_RUN = "offline_shop_find"
AGENCY_RUN = "offline_agency_find"

DEFAULT_SETTINGS: dict[str, Any] = {
    "landing_url": "",  # default landing page for QR cards and referral links (Cal.com / WhatsApp page)
    "home_lat": None,
    "home_lng": None,
    "min_shop_score": 6,
    "reward_inr": 5000,  # default referral reward (a person approves every payout)
    "whatsapp_template": "Hi {name}, this is {sender} from {company}. Thanks for your time at {shop} today. As discussed, here is how we can help: {offer}. Shall I share a quick example?",
}


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def iso(dt: datetime | None) -> str | None:
    d = as_utc(dt)
    return d.isoformat() if d else None


def clean_copy(text: str) -> str:
    """Generated copy rules: no em/en dashes, no double hyphens."""
    out = (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")
    out = re.sub(r" ,", ",", out)
    return out.strip()


def offline_active(db: Session, client_id: str) -> bool:
    from core.workflow.pillars import is_pillar_active_for_client

    try:
        return is_pillar_active_for_client(db, client_id, PILLAR)
    except Exception:  # noqa: BLE001
        return False


def require_active(db: Session, client_id: str) -> str:
    cid = require_client_id(client_id)
    if not offline_active(db, cid):
        raise PermissionError("Offline & Partners is not turned on for this client (Settings, active pillars).")
    return cid


def valid_http_url(url: str) -> bool:
    parts = urlsplit((url or "").strip())
    return parts.scheme in ("http", "https") and bool(parts.netloc) and " " not in url.strip()


def with_params(url: str, params: dict[str, str]) -> str:
    """Add / replace query params (UTM, ref) on a landing URL."""
    parts = urlsplit(url.strip())
    q = dict(parse_qsl(parts.query, keep_blank_values=True))
    q.update({k: v for k, v in params.items() if v})
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(q), parts.fragment))


def slug(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:max_len].strip("-") or "campaign"


def digits_only(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def wa_link(phone: str, text: str, *, default_country: str = "91") -> str:
    """WhatsApp click-to-chat link with prefilled text. It only opens WhatsApp; nothing is ever sent by the tool."""
    num = digits_only(phone)
    if not num:
        raise ValueError("This shop has no phone or WhatsApp number yet.")
    if len(num) == 10:
        num = default_country + num
    elif num.startswith("0") and len(num) == 11:
        num = default_country + num[1:]
    return f"https://wa.me/{num}?text={quote(clean_copy(text), safe='')}"


def _settings_row(db: Session, cid: str) -> SourceRecord | None:
    return db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)).first()


def get_settings(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = _settings_row(db, cid)
    return {**DEFAULT_SETTINGS, **((row.config_json or {}) if row else {})}


def save_settings(db: Session, client_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = _settings_row(db, cid)
    if row is None:
        row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_SETTINGS, query="settings", schedule="manual", config_json={})
        db.add(row)
    cur = get_settings(db, cid)
    if patch.get("landing_url") is not None:
        url = str(patch["landing_url"]).strip()
        if url and not valid_http_url(url):
            raise ValueError("The landing page must be a full link starting with https://.")
        cur["landing_url"] = url
    for key in ("home_lat", "home_lng"):
        if key in patch:
            cur[key] = None if patch[key] in (None, "") else float(patch[key])
    if patch.get("min_shop_score") is not None:
        v = int(patch["min_shop_score"])
        if not 1 <= v <= 10:
            raise ValueError("Minimum shop score must be between 1 and 10.")
        cur["min_shop_score"] = v
    if patch.get("reward_inr") is not None:
        cur["reward_inr"] = max(0.0, float(patch["reward_inr"]))
    if patch.get("whatsapp_template") is not None:
        cur["whatsapp_template"] = clean_copy(str(patch["whatsapp_template"]))[:600]
    row.config_json = cur
    db.flush()
    return cur
