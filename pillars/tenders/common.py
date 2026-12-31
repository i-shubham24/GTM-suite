"""Shared constants and helpers for the Govt Tenders (GeM / CPPP) package."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select

PILLAR = "tenders"
# Existing workflow + task keys (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py WORKFLOW_TASK).
WORKFLOW = "tenders_find_read"
TASK = "tender_scanning"
OWNER_ROLE = "ops_inbound"  # Section B role 5: Ops & Inbound decides Bid / Skip

PLATFORM_GEM = "gem_portal"  # same platform key as the old runner, so a bid number is never stored twice
PLATFORM_CPPP = "cppp"
PLATFORMS = (PLATFORM_GEM, PLATFORM_CPPP)
PLATFORM_LABELS = {PLATFORM_GEM: "GeM", PLATFORM_CPPP: "CPPP (eprocure.gov.in)", "manual": "Added by hand"}

# RunRecord.workflow names owned by this package.
PULL_RUN = "tenders_pull"
REMIND_RUN = "tenders_reminders"

SRC_SETTINGS = "tenders_settings"
RAW_MARK = "tenders_flow"  # FindRecord.raw_json key that marks rows written by this package

IST = timezone(timedelta(hours=5, minutes=30))
REMINDER_OFFSETS = (7, 3, 1)  # days before the bid end date

DEFAULT_SETTINGS: dict[str, Any] = {
    "keywords": ["website", "web portal", "portal", "software", "amc", "app", "digital", "workflow", "saas", "maintenance"],
    "categories": [],  # GeM item categories to keep (empty = any category that matches a keyword)
    "states": [],  # empty = all of India
    "min_value_inr": 0,
    "max_value_inr": 0,  # 0 = no upper limit
    "sources": {"gem": True, "cppp": True},
    "min_score": 5,  # below this the bid is listed as skipped (a person can still open it)
    "max_emd_inr": None,  # the EMD we can pay; None = unknown (rule shows "unknown")
    "pull_hours_ist": [8, 18],
}


def platform_label(platform: str) -> str:
    return PLATFORM_LABELS.get(platform or "", (platform or "Unknown").upper())


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def iso(dt: datetime | None) -> str | None:
    d = as_utc(dt)
    return d.isoformat() if d else None


def to_ist(dt: datetime) -> datetime:
    return as_utc(dt).astimezone(IST)  # type: ignore[union-attr]


def parse_ist(value: Any) -> datetime | None:
    """Bid dates are printed in IST without a zone. Returns an aware datetime or None."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=IST)
    text = str(value).strip().replace(" IST", "").replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=IST)


def normalize_bid_number(value: Any) -> str:
    """GeM numbers are compared upper-case without spaces; CPPP tender ids keep their case."""
    text = re.sub(r"\s+", "", str(value or ""))
    if text.upper().startswith("GEM/"):
        return text.upper()
    return text


def clean_copy(text: str) -> str:
    """Generated copy rules: no em/en dashes, no double hyphens."""
    out = (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")
    out = re.sub(r" ,", ",", out)
    return out.strip()


def inr(value: float | None) -> str:
    """Plain rupee text (no special symbols that trip validators)."""
    if value is None:
        return "unknown"
    v = float(value)
    if v >= 1e7:
        return f"Rs {v / 1e7:g} crore"
    if v >= 1e5:
        return f"Rs {v / 1e5:g} lakh"
    return f"Rs {v:,.0f}"


def tenders_active(db: Session, client_id: str) -> bool:
    from core.workflow.pillars import is_pillar_active_for_client

    try:
        return is_pillar_active_for_client(db, client_id, PILLAR)
    except Exception:  # noqa: BLE001
        return False


def require_active(db: Session, client_id: str) -> str:
    cid = require_client_id(client_id)
    if not tenders_active(db, cid):
        raise PermissionError("Govt Tenders is not turned on for this client (Settings, active pillars).")
    return cid


def _settings_row(db: Session, cid: str) -> SourceRecord | None:
    return db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)).first()


def get_settings(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = _settings_row(db, cid)
    merged = {**DEFAULT_SETTINGS, **((row.config_json or {}) if row else {})}
    merged["sources"] = {**DEFAULT_SETTINGS["sources"], **(merged.get("sources") or {})}
    return merged


def _list(raw: Any, *, lower: bool = True, limit: int = 30) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else list(raw or [])
    out = [str(i).strip().lower() if lower else str(i).strip() for i in items if str(i).strip()]
    return out[:limit]


def save_settings(db: Session, client_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = _settings_row(db, cid)
    if row is None:
        row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_SETTINGS, query="settings", schedule="daily 08:00 & 18:00 IST", config_json={})
        db.add(row)
    cur = get_settings(db, cid)
    if patch.get("keywords") is not None:
        cur["keywords"] = _list(patch["keywords"])
    if patch.get("categories") is not None:
        cur["categories"] = _list(patch["categories"])
    if patch.get("states") is not None:
        cur["states"] = _list(patch["states"], lower=False)
    for key in ("min_value_inr", "max_value_inr"):
        if patch.get(key) is not None:
            val = float(patch[key])
            if val < 0:
                raise ValueError("Values cannot be negative.")
            cur[key] = val
    if cur.get("max_value_inr") and cur["max_value_inr"] < (cur.get("min_value_inr") or 0):
        raise ValueError("The maximum value must be above the minimum value.")
    if patch.get("min_score") is not None:
        val = int(patch["min_score"])
        if not 1 <= val <= 10:
            raise ValueError("Minimum score must be between 1 and 10.")
        cur["min_score"] = val
    if "max_emd_inr" in patch:
        cur["max_emd_inr"] = None if patch["max_emd_inr"] in (None, "") else max(0.0, float(patch["max_emd_inr"]))
    if isinstance(patch.get("sources"), dict):
        cur["sources"] = {**cur["sources"], **{k: bool(v) for k, v in patch["sources"].items() if k in ("gem", "cppp")}}
    row.config_json = cur
    db.flush()
    return cur
