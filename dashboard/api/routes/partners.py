"""Admin partner management and scoped Agency Partner Portal (20% referral model) routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import BASE_DIR
from core.db.connection import get_db
from core.db.models import CRMDeal, PartnerAccount, PartnerCommission
from core.partners.service import (
    build_partner_tracking_link,
    create_partner_account,
    get_scoped_partner_dashboard,
    record_partner_commission,
    submit_partner_lead,
    update_commission_status,
    verify_partner_password,
)
from dashboard.api.auth import (
    clear_partner_session,
    get_optional_partner,
    issue_partner_session,
    require_auth,
    require_partner,
)
from dashboard.api.schemas import (
    CommissionCreateRequest,
    CommissionPatchRequest,
    PartnerCreateRequest,
    PartnerLeadCreateRequest,
    PartnerLoginRequest,
)

COSELL_KIT_DIR = BASE_DIR / "resources" / "cosell_kit"

admin_partners_router = APIRouter(prefix="/api/partners", tags=["partners-admin"])
portal_router = APIRouter(prefix="/api/partner-portal", tags=["partner-portal"])


def _list_cosell_files() -> list[dict[str, str]]:
    if not COSELL_KIT_DIR.exists():
        return []
    return [
        {
            "filename": p.name,
            "title": p.stem.replace("_", " ").title(),
            "download_url": f"/api/partner-portal/cosell-kit/{p.name}",
        }
        for p in sorted(COSELL_KIT_DIR.iterdir())
        if p.is_file()
    ]


# --- Admin Endpoints ---

@admin_partners_router.get("")
def list_partners(
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    partners = list(db.scalars(select(PartnerAccount).order_by(PartnerAccount.created_at.desc())).all())
    out: list[dict] = []
    for p in partners:
        deal_count = db.scalar(select(func.count(CRMDeal.id)).where(CRMDeal.partner_id == p.id)) or 0
        total_comm = (
            db.scalar(
                select(func.coalesce(func.sum(PartnerCommission.commission_amount), 0.0)).where(
                    PartnerCommission.partner_id == p.id
                )
            )
            or 0.0
        )
        out.append(
            {
                "id": p.id,
                "partner_code": p.partner_code,
                "agency_name": p.agency_name,
                "contact_name": p.contact_name,
                "contact_email": p.contact_email,
                "commission_rate": p.commission_rate,
                "active": p.active,
                "tracking_link": build_partner_tracking_link(p.partner_code),
                "deal_count": int(deal_count),
                "total_commission_usd": round(float(total_comm), 2),
                "created_at": p.created_at,
            }
        )
    return out


@admin_partners_router.post("", status_code=201)
def create_partner(
    payload: PartnerCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        partner = create_partner_account(db, **payload.model_dump())
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Partner code or email already exists.") from exc
    return {
        "id": partner.id,
        "partner_code": partner.partner_code,
        "agency_name": partner.agency_name,
        "contact_email": partner.contact_email,
        "commission_rate": partner.commission_rate,
        "tracking_link": build_partner_tracking_link(partner.partner_code),
    }


@admin_partners_router.post("/{partner_id}/commissions", status_code=201)
def create_commission(
    partner_id: int,
    payload: CommissionCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        entry = record_partner_commission(db, partner_id=partner_id, **payload.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "id": entry.id,
        "partner_id": entry.partner_id,
        "invoice_type": entry.invoice_type,
        "invoice_amount": entry.invoice_amount,
        "commission_amount": entry.commission_amount,
        "status": entry.status,
    }


@admin_partners_router.patch("/commissions/{commission_id}")
def patch_commission_status(
    commission_id: int,
    payload: CommissionPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        entry = update_commission_status(db, commission_id, payload.status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"id": entry.id, "status": entry.status, "commission_amount": entry.commission_amount}


# --- Scoped Agency Partner Portal Endpoints ---

@portal_router.get("/me")
def partner_me(partner: PartnerAccount | None = Depends(get_optional_partner)) -> dict:
    if partner is None:
        return {"authenticated": False, "partner": None}
    return {
        "authenticated": True,
        "partner": {
            "id": partner.id,
            "partner_code": partner.partner_code,
            "agency_name": partner.agency_name,
            "contact_email": partner.contact_email,
        },
    }


@portal_router.post("/login")
def partner_login(
    payload: PartnerLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    ident = payload.identifier.strip()
    partner = db.scalar(
        select(PartnerAccount).where(
            or_(
                PartnerAccount.contact_email == ident.lower(),
                PartnerAccount.partner_code == ident.upper(),
            )
        )
    )
    if partner is None or not partner.active or not verify_partner_password(payload.password, partner.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid partner credentials.")
    issue_partner_session(response, partner)
    return {
        "authenticated": True,
        "partner_code": partner.partner_code,
        "agency_name": partner.agency_name,
    }


@portal_router.post("/logout")
def partner_logout(response: Response) -> dict:
    clear_partner_session(response)
    return {"authenticated": False}


@portal_router.get("/dashboard")
def partner_dashboard(
    partner: PartnerAccount = Depends(require_partner),
    db: Session = Depends(get_db),
) -> dict:
    data = get_scoped_partner_dashboard(db, partner)
    data["cosell_kit"] = _list_cosell_files()
    return data


@portal_router.post("/leads", status_code=201)
def partner_submit_lead(
    payload: PartnerLeadCreateRequest,
    partner: PartnerAccount = Depends(require_partner),
    db: Session = Depends(get_db),
) -> dict:
    deal = submit_partner_lead(db, partner=partner, **payload.model_dump())
    return {
        "submitted": True,
        "deal_id": deal.id,
        "client_name": deal.company_name,
        "milestone": "Intro Scheduled",
    }


@portal_router.get("/cosell-kit/{filename}")
def download_cosell_asset(
    filename: str,
    _partner: PartnerAccount = Depends(require_partner),
) -> FileResponse:
    safe_name = Path(filename).name
    target = (COSELL_KIT_DIR / safe_name).resolve()
    if not target.exists() or not target.is_file() or target.parent != COSELL_KIT_DIR.resolve():
        raise HTTPException(status_code=404, detail="Co-sell asset not found.")
    return FileResponse(str(target), filename=safe_name)
