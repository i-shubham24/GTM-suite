"""Agency Partner Finder: marketing agencies near you (Google Places when connected, else practice) -> score ->
a person picks the good ones -> outbound leads on track "agency_partner" (outreach runs in Outbound, Pillar 4).

Nothing here contacts an agency. Creating an outbound lead only puts it on the Outbound list for review.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import FindRecord, OpportunityRecord, OutboundLead
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.engine import WorkflowEngine
from pillar6_offline.common import (
    AGENCY_RUN,
    OWNER_ROLE,
    PILLAR,
    PLATFORM_AGENCY,
    RAW_MARK,
    clean_copy,
    iso,
    require_active,
)
from pillar6_offline.shops import _finish, fetch_places

TRACK = "agency_partner"
# Services a marketing agency sells that leave their clients needing a website / app / AMC partner.
COMPLEMENT = ("seo", "social media", "ads", "branding", "content", "performance marketing", "ppc", "influencer")


def score_agency(a: dict[str, Any]) -> tuple[int, list[str]]:
    score = 4
    reasons: list[str] = []
    services = [str(s).lower() for s in a.get("services") or []]
    overlap = [s for s in services if any(c in s for c in COMPLEMENT)]
    builds_sites = any("web" in s or "development" in s for s in services)
    if overlap:
        score += 2
        reasons.append(f"Sells {', '.join(overlap[:3])}: their clients often need a website or app partner.")
    if builds_sites:
        score -= 2
        reasons.append("Already builds websites in-house: weaker partner fit.")
    reviews = int(a.get("reviews") or 0)
    rating = a.get("rating")
    if reviews >= 50:
        score += 2
        reasons.append(f"{reviews} Google reviews: an established agency.")
    elif reviews >= 15:
        score += 1
        reasons.append(f"{reviews} Google reviews.")
    else:
        reasons.append(f"Only {reviews} reviews: may be very small.")
    if rating and float(rating) >= 4.5:
        score += 1
        reasons.append(f"Rating {float(rating):.1f}.")
    if not str(a.get("website") or "").strip():
        score -= 1
        reasons.append("No website listed.")
    return max(1, min(10, score)), reasons


def find_agencies(db: Session, client_id: str, *, area: str, limit: int = 20) -> dict[str, Any]:
    cid = require_active(db, client_id)
    area = (area or "").strip()
    if not area:
        raise ValueError("Enter an area, for example 'Chandigarh'.")
    started = time.perf_counter()
    rows, mode, warnings = fetch_places(db, cid, f"digital marketing agency in {area}", kind="agencies", area=area.split(",")[0], limit=limit)
    engine = WorkflowEngine(db, cid)
    counts: dict[str, Any] = {"mode": mode, "received": len(rows), "new_agencies": 0, "duplicates": 0, "good_fits": 0}
    for r in rows:
        pid = str(r.get("place_id") or "").strip()
        if not pid:
            continue
        score, reasons = score_agency(r)
        raw = {RAW_MARK: True, "kind": "agency", "area": r.get("area") or area, "address": r.get("address", ""), "phone": r.get("phone", ""),
               "website": r.get("website", ""), "rating": r.get("rating"), "reviews": r.get("reviews", 0), "services": r.get("services") or [],
               "category": r.get("category", "marketing agency")}
        if r.get("origin") == "sample":
            raw["sample_data"] = True
        find, created = engine.ingest_find(pillar=PILLAR, platform=PLATFORM_AGENCY, external_id=pid, url=str(r.get("website") or ""),
                                           title=str(r.get("name") or pid)[:500], body=clean_copy(" ".join(reasons)),
                                           origin=str(r.get("origin") or "live"), raw_json=raw)
        if not created:
            counts["duplicates"] += 1
            continue
        counts["new_agencies"] += 1
        opp = engine.score_find(find, score=score, reasons=reasons, matched_service="agency_partner", region=str(raw["area"])[:60],
                                min_score=6, assigned_owner=OWNER_ROLE)
        if opp.status == "qualified":
            counts["good_fits"] += 1
    summary = f"{counts['new_agencies']} new agencies ({counts['good_fits']} good fits), {counts['duplicates']} already known."
    return _finish(db, cid, AGENCY_RUN, counts, warnings, summary, started)


def _lead_for(db: Session, cid: str, name: str) -> OutboundLead | None:
    return db.scalars(scoped_select(OutboundLead, cid, OutboundLead.track == TRACK, OutboundLead.company_name == name)).first()


def agency_dict(db: Session, f: FindRecord) -> dict[str, Any]:
    raw = f.raw_json or {}
    opp = db.scalars(scoped_select(OpportunityRecord, f.client_id, OpportunityRecord.find_id == f.id)).first()
    lead = _lead_for(db, f.client_id, f.title[:256])
    return {"find_id": f.id, "name": f.title, "area": raw.get("area", ""), "address": raw.get("address", ""), "phone": raw.get("phone", ""),
            "website": raw.get("website", ""), "rating": raw.get("rating"), "reviews": raw.get("reviews", 0), "services": raw.get("services", []),
            "score": opp.score if opp else None, "status": opp.status if opp else "found", "reasons": list(opp.reasons_json or []) if opp else [],
            "outbound_lead_id": lead.id if lead else None, "outbound_status": lead.status if lead else None, "origin": f.origin,
            "send_mode": "not_sent", "found_at": iso(f.created_at)}


def list_agencies(db: Session, client_id: str) -> list[dict[str, Any]]:
    cid = require_client_id(client_id)
    rows = db.scalars(scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR, FindRecord.platform == PLATFORM_AGENCY).order_by(FindRecord.id)).all()
    out = [agency_dict(db, f) for f in rows if (f.raw_json or {}).get(RAW_MARK)]
    out.sort(key=lambda a: (-(a["score"] or 0), a["name"]))
    return out


def create_outbound_leads(db: Session, client_id: str, find_ids: list[int], *, by: str = "operator") -> dict[str, Any]:
    """Selected agencies -> OutboundLead(track="agency_partner"). Idempotent per agency name. Nothing is sent."""
    cid = require_active(db, client_id)
    if not find_ids:
        raise ValueError("Pick at least one agency.")
    created: list[int] = []
    existing: list[int] = []
    for fid in dict.fromkeys(int(i) for i in find_ids):
        f = verify_client_record(db, FindRecord, fid, cid)
        if f is None or f.platform != PLATFORM_AGENCY:
            raise KeyError(f"Agency {fid} not found for this client")
        name = f.title[:256]
        lead = _lead_for(db, cid, name)
        if lead is not None:
            existing.append(lead.id)
            continue
        raw = f.raw_json or {}
        opp = db.scalars(scoped_select(OpportunityRecord, cid, OpportunityRecord.find_id == f.id)).first()
        audit = clean_copy(
            f"Agency partner prospect (20% revenue share). Services: {', '.join(raw.get('services') or []) or 'not listed'}. "
            f"Website: {raw.get('website') or 'none'}. Phone: {raw.get('phone') or 'none'}. Why: {' '.join(opp.reasons_json or []) if opp else ''} "
            f"Added by {by} from Partner Finder (find #{f.id})."
        )
        lead = OutboundLead(entity_id=cid, track=TRACK, company_name=name, region=str(raw.get("area") or "")[:64],
                            icp_score=int(opp.score if opp else 0), audit_summary=audit,
                            origin="sample" if f.origin == "sample" else "manual", status="new")
        db.add(lead)
        db.flush()
        created.append(lead.id)
    return {"created": created, "already_listed": existing, "track": TRACK,
            "note": "Leads added to Outbound for review. No message was sent."}
