"""Sprint 3 Inbound Desk API (logged-in team) plus the public website lead form (no login)."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from threading import Lock
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import InboundLead
from core.inbound import desk
from core.models.scope import require_client_id, scoped_select
from core.workflow.gates import PERSONAL_MAIL_DOMAINS
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api/inbound", tags=["inbound"], dependencies=[Depends(require_auth)])
public_router = APIRouter(prefix="/api/public", tags=["public"])


# ---------------------------------------------------------------- team endpoints


class WhatsAppLeadIn(BaseModel):
    entity_id: str = "humble_solutions"
    name: str = Field(min_length=1, max_length=160)
    phone: str = Field(min_length=6, max_length=48)
    email: str = ""
    company: str = ""
    service: str = ""
    inquiry_type: str = "other"
    message: str = Field(min_length=1, max_length=4000)


class InboundSettingsIn(BaseModel):
    entity_id: str = "humble_solutions"
    site_origins: list[str] | None = None
    reply_window_business_min: int | None = None
    reply_window_offhours_min: int | None = None
    business_hours_start: int | None = None
    business_hours_end: int | None = None
    business_days: list[int] | None = None
    timezone: str | None = None
    approved_services: list[str] | None = None
    owner_user_id: int | None = None
    backup_user_id: int | None = None
    inbound_addresses: list[str] | None = None


class CallSummaryIn(BaseModel):
    entity_id: str = "humble_solutions"
    deal_id: int
    transcript: str = Field(min_length=20, max_length=60000)
    source: str = "transcript"  # transcript | meet_doc


class BriefIn(BaseModel):
    entity_id: str = "humble_solutions"
    deal_id: int


class LeadReplyIn(BaseModel):
    entity_id: str = "humble_solutions"
    reply_text: str = Field(default="", max_length=4000)
    publish_now: bool = True
    confirm_override: bool = False


def _lead(db: Session, cid: str, lead_id: int) -> InboundLead:
    row = db.scalars(scoped_select(InboundLead, cid, InboundLead.id == lead_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Lead {lead_id} not found")
    return row


@router.get("/leads")
def get_leads(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    return desk.lead_board(db, entity_id)


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    return desk.lead_dict(db, _lead(db, cid, lead_id), detail=True)


@router.post("/leads/{lead_id}/human-reply")
def post_human_reply(lead_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    _lead(db, cid, lead_id)
    lead = desk.mark_human_reply(db, cid, lead_id, by=user)
    db.commit()
    return desk.lead_dict(db, lead, detail=True)


@router.post("/leads/{lead_id}/reply")
def post_lead_reply(lead_id: int, payload: LeadReplyIn, db: Session = Depends(get_db), user: str = Depends(require_auth)) -> dict[str, Any]:
    cid = require_client_id(payload.entity_id)
    _lead(db, cid, lead_id)
    try:
        lead = desk.reply_to_lead(
            db,
            cid,
            lead_id,
            reply_text=payload.reply_text,
            by=user,
            publish_now=payload.publish_now,
            confirm_override=payload.confirm_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return desk.lead_dict(db, lead, detail=True)


@router.post("/leads/{lead_id}/booked")
def post_booked(lead_id: int, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    _lead(db, cid, lead_id)
    lead = desk.mark_booked(db, cid, lead_id)
    db.commit()
    return desk.lead_dict(db, lead, detail=True)


@router.post("/whatsapp", status_code=201)
def post_whatsapp_lead(payload: WhatsAppLeadIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Log a WhatsApp click-to-chat lead by hand; it goes through the same gates and Inbox."""
    cid = require_client_id(payload.entity_id)
    email = payload.email.strip().lower()
    if email and "@" not in email:
        raise HTTPException(status_code=400, detail="Email does not look right.")
    lead = desk.capture_lead(
        db, cid, source="whatsapp", name=payload.name, phone=payload.phone, email=email, company=payload.company,
        service=payload.service, inquiry_type=payload.inquiry_type, message=payload.message, origin="manual",
    )
    return desk.lead_dict(db, lead, detail=True)


@router.get("/settings")
def get_settings_view(request: Request, entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.team.service import list_teammates, teammate_dict

    cid = require_client_id(entity_id)
    desk.ensure_form_key(db, cid)
    db.commit()
    cfg = desk.get_inbound_settings(db, cid)
    base = str(request.base_url).rstrip("/")
    members = [teammate_dict(u) for u in list_teammates(db, cid)]
    return {
        "entity_id": cid,
        "settings": cfg,
        "form_url": f"{base}/api/public/lead/{cfg['form_key']}",
        "services": desk.all_services(cid),
        "form_options": desk.form_options(db, cid),
        "team_members": [{"id": m["id"], "name": m["name"], "email": m["email"], "team_role": m["team_role"]} for m in members],
    }


@router.put("/settings")
@router.patch("/settings")
def put_settings(payload: InboundSettingsIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(payload.entity_id)
    try:
        cfg = desk.update_inbound_settings(db, cid, payload.model_dump(exclude={"entity_id"}, exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return {"entity_id": cid, "settings": cfg}


@router.post("/settings/rotate-key")
def post_rotate_key(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    key = desk.rotate_form_key(db, entity_id)
    db.commit()
    return {"entity_id": entity_id, "form_key": key}


@router.get("/snippet")
def get_snippet(request: Request, entity_id: str = Query(default="humble_solutions"), api_base: str = Query(default=""), db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(entity_id)
    base = api_base.strip() or str(request.base_url).rstrip("/")
    snippet = desk.embed_snippet(db, cid, base)
    db.commit()
    return {"entity_id": cid, "snippet": snippet}


@router.get("/metrics")
def get_metrics(entity_id: str = Query(default="humble_solutions"), days: int = Query(default=30, ge=1, le=365), db: Session = Depends(get_db)) -> dict[str, Any]:
    return desk.inbound_metrics(db, entity_id, days=days)


@router.post("/reply-windows/check")
def post_check_windows(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    res = desk.check_reply_windows(db, entity_id)
    db.commit()
    return res


@router.get("/calls")
def get_calls_and_briefs(entity_id: str = Query(default="humble_solutions"), limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.inbound.calls import list_calls_and_briefs

    return list_calls_and_briefs(db, entity_id, limit=limit)


@router.post("/call-summary")
def post_call_summary(payload: CallSummaryIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.inbound.calls import summarize_call

    try:
        res = summarize_call(db, payload.entity_id, payload.deal_id, payload.transcript, source=payload.source)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return res


@router.post("/pre-call-brief")
def post_brief(payload: BriefIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    from core.inbound.calls import make_pre_call_brief

    try:
        res = make_pre_call_brief(db, payload.entity_id, payload.deal_id, ref=f"manual:{payload.deal_id}:{int(time.time() // 3600)}")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return res


# ---------------------------------------------------------------- public lead form (no login)

RATE_LIMIT = 5
RATE_WINDOW_S = 600.0
_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = Lock()
FIELD_LIMITS = {"name": 160, "email": 256, "company": 256, "service": 128, "inquiry_type": 32, "message": 4000, "phone": 48}
GENERIC_OK = {"ok": True, "message": "Thanks, we got your message. A person from our team will get back to you soon."}


def _rate_limited(key: str, now: float | None = None) -> bool:
    cur = time.monotonic() if now is None else now
    with _hits_lock:
        q = _hits[key]
        while q and cur - q[0] > RATE_WINDOW_S:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return True
        q.append(cur)
        return False


def reset_rate_limits() -> None:
    with _hits_lock:
        _hits.clear()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd and request.client and request.client.host in ("127.0.0.1", "::1"):
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _cors_headers(origin: str, allowed: list[str]) -> dict[str, str]:
    if origin and origin.lower().rstrip("/") in allowed:
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
    return {}


async def _read_body(request: Request) -> dict[str, Any]:
    raw = (await request.body())[:20000]
    text = raw.decode("utf-8", errors="replace").strip()
    ctype = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in ctype:
        return {k: v[0] for k, v in parse_qs(text).items()}
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Send the form as JSON.") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Send the form as JSON.")
    return data


@public_router.get("/lead/{form_key}/options")
def get_public_form_options(form_key: str, request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    cid = desk.client_for_form_key(db, form_key)
    if cid is None:
        raise HTTPException(status_code=404, detail="Form not found.")
    cfg = desk.get_inbound_settings(db, cid)
    origins = [o.lower() for o in cfg.get("site_origins") or []]
    origin = request.headers.get("origin", "")
    return JSONResponse(desk.form_options(db, cid), headers=_cors_headers(origin, origins))


@public_router.post("/lead/{form_key}")
async def post_public_lead(form_key: str, request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    """Website lead form. Per-site form key, honeypot, rate limit per IP, origins limited to the client's sites."""
    cid = desk.client_for_form_key(db, form_key)
    if cid is None:
        raise HTTPException(status_code=404, detail="Form not found.")
    cfg = desk.get_inbound_settings(db, cid)
    origins = [o.lower() for o in cfg.get("site_origins") or []]
    origin = request.headers.get("origin", "")
    if origin and origin.lower().rstrip("/") not in origins:
        raise HTTPException(status_code=403, detail="This website is not allowed to use this form.")
    headers = _cors_headers(origin, origins)
    if _rate_limited(f"{form_key}:{_client_ip(request)}"):
        return JSONResponse({"detail": "Too many messages from this address. Please try again later."}, status_code=429, headers=headers)

    data = await _read_body(request)
    if str(data.get("website_url") or data.get("hp") or "").strip():
        return JSONResponse(GENERIC_OK, headers=headers)  # honeypot filled: a bot. Pretend success, store nothing.

    clean = {k: str(data.get(k) or "").strip()[:lim] for k, lim in FIELD_LIMITS.items()}
    missing = [k for k in ("name", "email", "company", "service", "inquiry_type", "message") if not clean[k]]
    if missing:
        return JSONResponse({"detail": f"Please fill in: {', '.join(missing)}."}, status_code=422, headers=headers)
    email = clean["email"].lower()
    if not desk._EMAIL_RE.match(email):
        return JSONResponse({"detail": "Please enter a valid work email."}, status_code=422, headers=headers)
    if email.rsplit("@", 1)[1] in PERSONAL_MAIL_DOMAINS:
        return JSONResponse({"detail": "Please use your work email (not a personal mailbox)."}, status_code=422, headers=headers)
    allowed_services = {s["value"] for s in desk.form_options(db, cid)["services"]}
    if clean["service"] not in allowed_services:
        return JSONResponse({"detail": "Please choose a service from the list."}, status_code=422, headers=headers)
    if clean["inquiry_type"] not in desk.INQUIRY_TYPES:
        return JSONResponse({"detail": "Please choose what your message is about."}, status_code=422, headers=headers)

    desk.capture_lead(
        db, cid, source="form", name=clean["name"], email=email, company=clean["company"], service=clean["service"],
        inquiry_type=clean["inquiry_type"], message=clean["message"], phone=clean["phone"], origin="live",
        metadata={"origin_site": origin, "reply_subject": "Thanks for reaching out"},
    )
    return JSONResponse(GENERIC_OK, headers=headers)
