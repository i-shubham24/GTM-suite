"""Offline & Partners routes (Sprint 10). Prefix /api/offline.

Every route is client-scoped and needs auth, EXCEPT the public QR scan redirect ``GET /api/offline/r/{code}``
(it logs the scan, then answers 302 to the campaign landing page with UTM; rate limited per IP).

Nothing here messages a shop or an agency. WhatsApp follow-ups are wa.me links a person opens and sends.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import EntityRecord
from dashboard.api.auth import require_auth
from pillars.offline import partners as agp
from pillars.offline import qr
from pillars.offline import referrals as ref
from pillars.offline import shops as sh
from pillars.offline import visits as vs
from pillars.offline.common import get_settings, offline_active, save_settings

router = APIRouter(prefix="/api/offline", tags=["offline"])

T = TypeVar("T")


def client_scope(
    client_id: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> str:
    cid = (client_id or entity_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="Pick a client first (client_id is required).")
    if db.get(EntityRecord, cid) is None:
        raise HTTPException(status_code=404, detail=f"Client '{cid}' not found.")
    return cid


def _run(db: Session, fn: Callable[[], T], *, commit: bool = True) -> T:
    try:
        out = fn()
        if commit:
            db.commit()
        return out
    except KeyError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------- public QR redirect (no auth)


@router.get("/r/{code}", include_in_schema=False)
def qr_redirect(code: str, request: Request, db: Session = Depends(get_db)) -> Response:
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")) or "unknown"
    verdict = qr.rate_check(f"{ip}:{code}")
    if verdict == "blocked":
        raise HTTPException(status_code=429, detail="Too many scans from this device. Try again in a few minutes.")
    target = qr.log_scan(db, code, ip=ip, user_agent=request.headers.get("user-agent", ""), counted=verdict == "ok")
    if target is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="This QR code is not active.")
    db.commit()
    return RedirectResponse(target, status_code=302)


# ---------------------------------------------------------------- overview + settings


@router.get("/overview")
def overview(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    active = offline_active(db, cid)
    places_mode, _key, places_detail = sh.resolve_places(db, cid)
    campaigns = qr.list_campaigns(db, cid)
    shops = sh.list_shops(db, cid)
    refs = ref.referrals_overview(db, cid)
    agencies = agp.list_agencies(db, cid)
    return {
        "client_id": cid, "active": active,
        "inactive_reason": "" if active else "Offline & Partners is not turned on for this client (Settings, active pillars).",
        "sources": {"places": {"mode": places_mode, "detail": places_detail}},
        "numbers": {
            "campaigns": len(campaigns), "scans": sum(c["scans"] for c in campaigns), "bookings": sum(c["bookings"] for c in campaigns),
            "shops": len(shops), "good_fit_shops": sum(1 for s in shops if s["status"] == "qualified"),
            "visits": vs.visit_counts(db, cid), "referral_codes": len(refs["codes"]), "referred_leads": len(refs["leads"]),
            "rewards": refs["ledger_totals"], "agencies": len(agencies),
            "agency_leads": sum(1 for a in agencies if a["outbound_lead_id"]),
        },
        "controls": {"whatsapp": "link_only", "shop_messages": "never_automatic", "rewards": "approved_by_a_person"},
        "settings": get_settings(db, cid), "runs": sh.latest_runs(db, cid),
    }


class SettingsIn(BaseModel):
    landing_url: str | None = None
    home_lat: float | None = None
    home_lng: float | None = None
    min_shop_score: int | None = None
    reward_inr: float | None = None
    whatsapp_template: str | None = None


@router.get("/settings")
def get_settings_route(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return get_settings(db, cid)


@router.put("/settings")
def put_settings(payload: SettingsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    patch = payload.model_dump(exclude_unset=True)
    return _run(db, lambda: save_settings(db, cid, patch))


# ---------------------------------------------------------------- QR campaigns


class CampaignIn(BaseModel):
    name: str
    owner: str = ""
    landing_url: str = ""
    kind: str = "visiting_card"
    utm_source: str = ""
    utm_medium: str = ""
    utm_campaign: str = ""
    utm_content: str = ""


class ActiveIn(BaseModel):
    active: bool


@router.get("/qr")
def campaigns(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"campaigns": qr.list_campaigns(db, cid)}


@router.post("/qr")
def create_campaign(payload: CampaignIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    data = {k: v for k, v in payload.model_dump().items() if v not in ("", None)}
    row = _run(db, lambda: qr.create_campaign(db, cid, data, created_by=user))
    return qr.campaign_dict(db, row)


@router.get("/qr/{campaign_id}/png")
def campaign_png(campaign_id: int, scale: int = Query(default=10, ge=2, le=30), cid: str = Depends(client_scope),
                 db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> Response:
    png = _run(db, lambda: qr.qr_png(db, cid, campaign_id, scale=scale), commit=False)
    return Response(content=png, media_type="image/png", headers={"Content-Disposition": f'inline; filename="qr-{campaign_id}.png"'})


@router.post("/qr/{campaign_id}/active")
def campaign_active(campaign_id: int, payload: ActiveIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    row = _run(db, lambda: qr.set_active(db, cid, campaign_id, payload.active))
    return qr.campaign_dict(db, row)


@router.get("/qr/{campaign_id}/attribution")
def campaign_attribution(campaign_id: int, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    def go() -> dict[str, Any]:
        row = qr.get_campaign(db, cid, campaign_id)
        return qr.attribution(db, cid, (row.config_json or {}).get("utm_campaign", ""))

    return _run(db, go, commit=False)


@router.get("/attribution")
def utm_attribution(utm_campaign: str = Query(...), cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return qr.attribution(db, cid, utm_campaign)


# ---------------------------------------------------------------- local shops + route


class FindShopsIn(BaseModel):
    area: str
    category: str
    limit: int = Field(default=20, ge=1, le=20)


class IdsIn(BaseModel):
    find_ids: list[int] = Field(default_factory=list)


class RouteIn(BaseModel):
    find_ids: list[int] = Field(default_factory=list)
    start_lat: float | None = None
    start_lng: float | None = None


@router.post("/shops/find")
def find_shops(payload: FindShopsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: sh.find_shops(db, cid, area=payload.area, category=payload.category, limit=payload.limit))


@router.get("/shops")
def shops(min_score: int = Query(default=0, ge=0, le=10), cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    items = sh.list_shops(db, cid, min_score=min_score)
    return {"shops": items, "total": len(items)}


@router.get("/shops/{find_id}/pitch")
def shop_pitch(find_id: int, company: str = Query(default=""), sender: str = Query(default=""), cid: str = Depends(client_scope),
               db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: sh.pitch(db, cid, find_id, company=company, sender=sender), commit=False)


@router.post("/shops/route")
def shop_route(payload: RouteIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: sh.plan_route(db, cid, payload.find_ids or None, start_lat=payload.start_lat, start_lng=payload.start_lng), commit=False)


@router.post("/shops/visits")
def shops_to_visits(payload: IdsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    rows = _run(db, lambda: sh.add_to_visits(db, cid, payload.find_ids, by=user))
    return {"visits": [vs.visit_dict(db, r) for r in rows]}


# ---------------------------------------------------------------- visit log


class VisitIn(BaseModel):
    shop_name: str
    category: str = "Retail Store"
    area: str = ""
    phone: str = ""
    has_website: bool = False
    status: str = "visited"
    follow_up_date: str = ""
    notes: str = ""


class VisitPatch(BaseModel):
    status: str | None = None
    follow_up_date: str | None = None
    phone: str | None = None
    has_website: bool | None = None
    notes: str | None = None


class DealIn(BaseModel):
    deal_value: float = 0.0
    mrr: float = 0.0
    contact_name: str = ""


class WhatsAppIn(BaseModel):
    offer: str = ""
    sender: str = ""
    company: str = ""
    name: str = ""


@router.get("/visits")
def visits(status: str = Query(default="all"), cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"visits": vs.list_visits(db, cid, status=status), "counts": vs.visit_counts(db, cid), "statuses": list(vs.VISIT_STATUSES)}


@router.post("/visits")
def log_visit(payload: VisitIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    row = _run(db, lambda: vs.log_visit(db, cid, payload.model_dump(), by=user))
    return vs.visit_dict(db, row)


@router.patch("/visits/{visit_id}")
def update_visit(visit_id: int, payload: VisitPatch, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    row = _run(db, lambda: vs.update_visit(db, cid, visit_id, payload.model_dump(exclude_unset=True), by=user))
    return vs.visit_dict(db, row)


@router.post("/visits/{visit_id}/deal")
def visit_to_deal(visit_id: int, payload: DealIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or DealIn()
    return _run(db, lambda: vs.convert_to_deal(db, cid, visit_id, deal_value=p.deal_value, mrr=p.mrr, contact_name=p.contact_name, by=user))


@router.post("/visits/{visit_id}/whatsapp")
def visit_whatsapp(visit_id: int, payload: WhatsAppIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    """Builds a wa.me link only. Nothing is sent."""
    p = payload or WhatsAppIn()
    return _run(db, lambda: vs.whatsapp_followup(db, cid, visit_id, offer=p.offer, sender=p.sender, company=p.company, name=p.name, by=user))


# ---------------------------------------------------------------- referrals


class CodeIn(BaseModel):
    referrer_name: str
    referrer_kind: str = "client"
    referrer_contact: str = ""
    reward_inr: float | None = None
    landing_url: str = ""
    code_hint: str = ""


class ReferredIn(BaseModel):
    code: str
    name: str = ""
    company: str = ""
    phone: str = ""
    email: str = ""


class WonIn(BaseModel):
    deal_value: float = 0.0


class RewardIn(BaseModel):
    status: str
    note: str = ""
    paid_reference: str = ""


@router.get("/referrals")
def referrals(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return ref.referrals_overview(db, cid)


@router.post("/referrals/codes")
def create_code(payload: CodeIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    row = _run(db, lambda: ref.create_code(db, cid, payload.model_dump(), by=user))
    return {"id": row.id, "code": row.query, **(row.config_json or {})}


@router.post("/referrals/leads")
def referred_lead(payload: ReferredIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    row = _run(db, lambda: ref.add_referred_lead(db, cid, payload.code, payload.model_dump(), by=user))
    return ref.lead_dict(db, row)


@router.post("/referrals/sync")
def referrals_sync(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"linked": _run(db, lambda: ref.sync_inbound(db, cid))}


@router.post("/referrals/leads/{lead_id}/won")
def referral_won(lead_id: int, payload: WonIn | None = None, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    p = payload or WonIn()
    return _run(db, lambda: ref.mark_lead_won(db, cid, lead_id, deal_value=p.deal_value, by=user))


@router.post("/referrals/rewards/{reward_id}/status")
def reward_status(reward_id: int, payload: RewardIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: ref.set_reward_status(db, cid, reward_id, payload.status, by=user, note=payload.note, paid_reference=payload.paid_reference))


# ---------------------------------------------------------------- agency partners


class FindAgenciesIn(BaseModel):
    area: str
    limit: int = Field(default=20, ge=1, le=20)


@router.post("/agencies/find")
def find_agencies(payload: FindAgenciesIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: agp.find_agencies(db, cid, area=payload.area, limit=payload.limit))


@router.get("/agencies")
def agencies(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    items = agp.list_agencies(db, cid)
    return {"agencies": items, "total": len(items)}


@router.post("/agencies/outbound")
def agencies_to_outbound(payload: IdsIn, cid: str = Depends(client_scope), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    return _run(db, lambda: agp.create_outbound_leads(db, cid, payload.find_ids, by=user))


@router.get("/runs")
def runs(cid: str = Depends(client_scope), db: Session = Depends(get_db), _user: str = Depends(require_auth)) -> dict[str, Any]:
    return {"runs": sh.latest_runs(db, cid)}
