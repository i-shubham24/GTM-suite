"""Central CRM Deal routes shared across Humble Solutions, AssignXperts, and Partners."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from core.crm.service import (
    convert_opportunity_to_deal,
    create_deal,
    list_deals,
    update_deal_stage,
)
from core.crm.sync import sync_deal_to_external_crm
from core.db.connection import get_db
from dashboard.api.auth import require_auth
from dashboard.api.schemas import CRMDealCreateRequest, CRMDealOut, CRMDealPatchRequest

router = APIRouter(prefix="/api/crm", tags=["crm"])


@router.get("/deals", response_model=list[CRMDealOut])
def get_crm_deals(
    entity_id: str | None = Query(default=None),
    source_pillar: str | None = Query(default=None),
    stage: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list:
    return list_deals(db, entity_id=entity_id, source_pillar=source_pillar, stage=stage)


@router.post("/deals", response_model=CRMDealOut, status_code=201)
def post_crm_deal(
    payload: CRMDealCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> object:
    deal = create_deal(db, **payload.model_dump())
    sync_deal_to_external_crm(deal)
    return deal


@router.patch("/deals/{deal_id}", response_model=CRMDealOut)
def patch_crm_deal(
    deal_id: int,
    payload: CRMDealPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> object:
    try:
        deal = update_deal_stage(
            db,
            deal_id,
            stage=payload.stage,
            deal_value=payload.deal_value,
            mrr=payload.mrr,
            notes=payload.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    sync_deal_to_external_crm(deal)
    return deal


@router.post("/deals/from-opportunity/{opportunity_id}", response_model=CRMDealOut, status_code=201)
def post_deal_from_opportunity(
    opportunity_id: int,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> object:
    try:
        deal = convert_opportunity_to_deal(db, opportunity_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    sync_deal_to_external_crm(deal)
    return deal
