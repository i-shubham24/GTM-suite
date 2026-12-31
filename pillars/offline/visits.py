"""Mobile visit log (shop_visits): log a visit, set the outcome and follow-up date, build a WhatsApp link, convert to a Deal.

The WhatsApp follow-up is ONLY a wa.me click-to-chat link with prefilled text. The tool never sends a message to a
shop; the person taps the link on their phone and presses send themselves.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import CRMDeal, FindRecord, ShopVisitLog
from core.models.scope import require_client_id, scoped_select, verify_client_record
from pillars.offline.common import (
    PILLAR,
    RAW_MARK,
    as_utc,
    clean_copy,
    get_settings,
    iso,
    require_active,
    utcnow,
    wa_link,
)

VISIT_STATUSES = ("planned", "visited", "interested", "follow_up", "not_interested", "won")
STATUS_LABELS = {
    "planned": "Planned", "visited": "Visited", "interested": "Interested", "follow_up": "Follow up",
    "not_interested": "Not interested", "won": "Won",
}


def _visit(db: Session, cid: str, visit_id: int) -> ShopVisitLog:
    row = verify_client_record(db, ShopVisitLog, visit_id, cid)
    if row is None:
        raise KeyError(f"Visit {visit_id} not found for this client")
    return row


def _find_for_visit(db: Session, cid: str, visit_id: int) -> FindRecord | None:
    for f in db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)).all():
        raw = f.raw_json or {}
        if raw.get(RAW_MARK) and raw.get("visit_id") == visit_id:
            return f
    return None


def _valid_date(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", value):
        raise ValueError("Follow-up date must look like 2027-01-15.")
    date.fromisoformat(value)
    return value


def _append_note(row: ShopVisitLog, text: str, by: str, now: datetime) -> None:
    text = clean_copy(text)
    if not text:
        return
    stamp = now.strftime("%d %b %Y %H:%M")
    row.notes = ((row.notes or "") + f"\n[{stamp} {by}] {text}").strip()[-8000:]


def visit_dict(db: Session, row: ShopVisitLog, *, today: str | None = None) -> dict[str, Any]:
    deal = db.get(CRMDeal, row.deal_id) if row.deal_id else None
    find = _find_for_visit(db, row.client_id, row.id)
    today = today or utcnow().date().isoformat()
    due = bool(row.follow_up_date) and row.follow_up_date <= today and row.visit_status in ("interested", "follow_up", "visited")
    return {
        "id": row.id, "shop_name": row.shop_name, "category": row.category, "area": row.area, "phone": row.phone_or_whatsapp,
        "has_website": row.has_website, "status": row.visit_status, "status_label": STATUS_LABELS.get(row.visit_status, row.visit_status),
        "follow_up_date": row.follow_up_date, "follow_up_due": due, "notes": row.notes,
        "deal_id": row.deal_id, "deal_stage": deal.stage if deal else None, "find_id": find.id if find else None,
        "origin": find.origin if find else "manual", "send_mode": "not_sent", "created_at": iso(row.created_at),
    }


def list_visits(db: Session, client_id: str, *, status: str = "all", now: datetime | None = None) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    today = (as_utc(now) or utcnow()).date().isoformat()
    rows = db.scalars(scoped_select(ShopVisitLog, cid).order_by(ShopVisitLog.id.desc())).all()
    out = [visit_dict(db, r, today=today) for r in rows]
    if status == "due":
        return [v for v in out if v["follow_up_due"]]
    if status and status != "all":
        return [v for v in out if v["status"] == status]
    return out


def visit_counts(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, int]:
    visits = list_visits(db, client_id, now=now)
    counts = {s: 0 for s in VISIT_STATUSES}
    for v in visits:
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    counts["total"] = len(visits)
    counts["follow_up_due"] = sum(1 for v in visits if v["follow_up_due"])
    counts["deals"] = sum(1 for v in visits if v["deal_id"])
    return counts


def log_visit(db: Session, client_id: str, data: dict[str, Any], *, by: str = "operator", now: datetime | None = None) -> ShopVisitLog:
    """A walk-in visit typed on the phone (shop not from Shop Finder)."""
    cid = require_active(db, client_id)
    name = str(data.get("shop_name") or "").strip()
    if not name:
        raise ValueError("Enter the shop name.")
    status = str(data.get("status") or "visited")
    if status not in VISIT_STATUSES or status == "won":
        raise ValueError("Pick a visit result: visited, interested, follow up or not interested.")
    cur = as_utc(now) or utcnow()
    row = ShopVisitLog(
        client_id=cid, shop_name=name[:200], category=str(data.get("category") or "Retail Store")[:80], area=str(data.get("area") or "")[:160],
        phone_or_whatsapp=str(data.get("phone") or "")[:64], has_website=bool(data.get("has_website", False)), visit_status=status,
        follow_up_date=_valid_date(str(data.get("follow_up_date") or "")), notes="",
    )
    db.add(row)
    _append_note(row, str(data.get("notes") or f"Visit logged ({STATUS_LABELS[status]})."), by, cur)
    db.flush()
    return row


def update_visit(db: Session, client_id: str, visit_id: int, data: dict[str, Any], *, by: str = "operator", now: datetime | None = None) -> ShopVisitLog:
    cid = require_active(db, client_id)
    row = _visit(db, cid, visit_id)
    cur = as_utc(now) or utcnow()
    if data.get("status") is not None:
        status = str(data["status"])
        if status not in VISIT_STATUSES:
            raise ValueError(f"Unknown visit status '{status}'.")
        if status == "won" and not row.deal_id:
            raise ValueError("Convert the visit to a deal first; the deal is marked won in Deals.")
        if status != row.visit_status:
            _append_note(row, f"Status: {STATUS_LABELS.get(row.visit_status, row.visit_status)} to {STATUS_LABELS[status]}.", by, cur)
            row.visit_status = status
    if "follow_up_date" in data and data["follow_up_date"] is not None:
        row.follow_up_date = _valid_date(str(data["follow_up_date"]))
    if data.get("phone") is not None:
        row.phone_or_whatsapp = str(data["phone"]).strip()[:64]
    if data.get("has_website") is not None:
        row.has_website = bool(data["has_website"])
    if data.get("notes"):
        _append_note(row, str(data["notes"]), by, cur)
    db.flush()
    return row


def convert_to_deal(
    db: Session, client_id: str, visit_id: int, *, deal_value: float = 0.0, mrr: float = 0.0, contact_name: str = "",
    by: str = "operator", now: datetime | None = None,
) -> dict[str, Any]:
    """Interested shop -> CRM deal (source Offline, stage Lead). Idempotent: a visit has at most one deal."""
    from core.crm.service import ENTITY_NAME_MAP, normalize_region

    cid = require_active(db, client_id)
    row = _visit(db, cid, visit_id)
    if row.deal_id:
        deal = db.get(CRMDeal, row.deal_id)
        if deal is not None:
            return {"visit_id": row.id, "deal_id": deal.id, "stage": deal.stage, "duplicate": True}
    if row.visit_status in ("planned", "not_interested"):
        raise ValueError("Log the visit as interested or follow up before turning it into a deal.")
    if deal_value < 0 or mrr < 0:
        raise ValueError("Values cannot be negative.")
    cur = as_utc(now) or utcnow()
    deal = CRMDeal(
        entity_id=cid, company_entity=ENTITY_NAME_MAP.get(cid, cid), source_pillar="Offline",
        source_detail=f"Shop visit #{row.id}"[:160], region=normalize_region("India"), revenue_model="MRR / AMC",
        deal_value=float(deal_value), mrr=float(mrr), stage="Lead", account_owner=by[:64], company_name=row.shop_name,
        contact_name=contact_name[:128], notes=clean_copy(f"From shop visit in {row.area}. Phone: {row.phone_or_whatsapp or 'not given'}.\n{row.notes}")[:4000],
        origin="manual", stage_changed_at=cur,
    )
    db.add(deal)
    db.flush()
    row.deal_id = deal.id
    if row.visit_status == "visited":
        row.visit_status = "interested"
    _append_note(row, f"Converted to deal #{deal.id}.", by, cur)
    db.flush()
    return {"visit_id": row.id, "deal_id": deal.id, "stage": deal.stage, "duplicate": False}


def whatsapp_followup(
    db: Session, client_id: str, visit_id: int, *, offer: str = "", sender: str = "", company: str = "", name: str = "",
    by: str = "operator", now: datetime | None = None,
) -> dict[str, Any]:
    """Build a wa.me link with the follow-up text. NEVER sends: the person opens it and presses send."""
    cid = require_client_id(client_id)
    row = _visit(db, cid, visit_id)
    settings = get_settings(db, cid)
    template = str(settings.get("whatsapp_template") or "")
    values = {
        "name": name or "there", "sender": sender or "the team", "company": company or cid.replace("_", " ").title(),
        "shop": row.shop_name, "offer": offer or "a simple website and a WhatsApp order button",
    }
    try:
        text = template.format(**values)
    except (KeyError, IndexError):
        text = f"Hi {values['name']}, thanks for your time at {row.shop_name} today. Shall I share a quick example of {values['offer']}?"
    text = clean_copy(text)
    link = wa_link(row.phone_or_whatsapp, text)
    _append_note(row, "WhatsApp follow-up link built (not sent by the tool).", by, as_utc(now) or utcnow())
    db.flush()
    return {"visit_id": row.id, "wa_link": link, "text": text, "send_mode": "not_sent", "sent": False,
            "note": "Open the link on your phone and press send yourself. The tool never sends WhatsApp messages."}
