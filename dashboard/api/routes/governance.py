"""Phase 2-4 Governance APIs: Suppression List, GeM Document Vault, Shop Visits, Money, Case Studies, Autonomy & Learning."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc
from sqlalchemy.orm import Session

from core.autonomy.service import (
    compute_money_overview,
    decide_learning_suggestion,
    generate_won_case_study,
    measure_approval_rates,
    run_weekly_learning,
    toggle_auto_approve_rule,
)
from core.db.connection import get_db
from core.db.models import (
    ClientDocumentVault,
    LearningSuggestion,
    ShopVisitLog,
    SuppressionEntry,
)
from core.models.scope import require_client_id, scoped_select, verify_client_record
from core.workflow.inbox_service import to_ui_item_dict
from dashboard.api.auth import require_auth

router = APIRouter(prefix="/api", tags=["governance_v2_v4"])


class SuppressionAddIn(BaseModel):
    entity_id: str = "assignxperts"
    email: str
    reason: str = "manual"
    source_detail: str = ""


class DocumentAddIn(BaseModel):
    entity_id: str = "humble_solutions"
    doc_type: str
    label: str
    value_or_url: str = ""
    turnover_inr: float = 0.0
    years_experience: int = 3


class ShopVisitAddIn(BaseModel):
    entity_id: str = "humble_solutions"
    shop_name: str
    category: str = "Retail Store"
    area: str = ""
    phone_or_whatsapp: str = ""
    has_website: bool = False
    visit_status: str = "visited"
    follow_up_date: str = ""
    notes: str = ""


class AutoApproveToggleIn(BaseModel):
    entity_id: str = "humble_solutions"
    workflow: str
    enabled: bool


@router.get("/suppression", dependencies=[Depends(require_auth)])
def list_suppression(entity_id: str = Query(default="assignxperts"), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    cid = require_client_id(entity_id)
    rows = db.scalars(scoped_select(SuppressionEntry, cid).order_by(desc(SuppressionEntry.id))).all()
    return [
        {"id": r.id, "client_id": r.client_id, "email": r.email, "reason": r.reason, "source_detail": r.source_detail}
        for r in rows
    ]


@router.post("/suppression", dependencies=[Depends(require_auth)])
def add_suppression(payload: SuppressionAddIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(payload.entity_id)
    email = payload.email.strip().lower()
    existing = db.scalars(scoped_select(SuppressionEntry, cid, SuppressionEntry.email == email)).first()
    if existing is not None:
        return {"id": existing.id, "email": existing.email, "reason": existing.reason}
    row = SuppressionEntry(client_id=cid, email=email, reason=payload.reason, source_detail=payload.source_detail)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "email": row.email, "reason": row.reason}


@router.get("/documents", dependencies=[Depends(require_auth)])
def list_documents(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    cid = require_client_id(entity_id)
    rows = db.scalars(scoped_select(ClientDocumentVault, cid).order_by(ClientDocumentVault.id)).all()
    return [
        {
            "id": r.id,
            "doc_type": r.doc_type,
            "label": r.label,
            "value_or_url": r.value_or_url,
            "turnover_inr": r.turnover_inr,
            "years_experience": r.years_experience,
            "verified": r.verified,
        }
        for r in rows
    ]


@router.post("/documents", dependencies=[Depends(require_auth)])
def add_document(payload: DocumentAddIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(payload.entity_id)
    row = ClientDocumentVault(
        client_id=cid,
        doc_type=payload.doc_type,
        label=payload.label,
        value_or_url=payload.value_or_url,
        turnover_inr=payload.turnover_inr,
        years_experience=payload.years_experience,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "doc_type": row.doc_type, "label": row.label}


@router.get("/offline/visits", dependencies=[Depends(require_auth)])
def list_shop_visits(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    cid = require_client_id(entity_id)
    rows = db.scalars(scoped_select(ShopVisitLog, cid).order_by(desc(ShopVisitLog.id))).all()
    return [
        {
            "id": r.id,
            "shop_name": r.shop_name,
            "category": r.category,
            "area": r.area,
            "phone_or_whatsapp": r.phone_or_whatsapp,
            "has_website": r.has_website,
            "visit_status": r.visit_status,
            "follow_up_date": r.follow_up_date,
            "notes": r.notes,
        }
        for r in rows
    ]


@router.post("/offline/visits", dependencies=[Depends(require_auth)])
def create_shop_visit(payload: ShopVisitAddIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    cid = require_client_id(payload.entity_id)
    row = ShopVisitLog(
        client_id=cid,
        shop_name=payload.shop_name,
        category=payload.category,
        area=payload.area,
        phone_or_whatsapp=payload.phone_or_whatsapp,
        has_website=payload.has_website,
        visit_status=payload.visit_status,
        follow_up_date=payload.follow_up_date,
        notes=payload.notes,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "shop_name": row.shop_name, "visit_status": row.visit_status}


@router.get("/money/overview", dependencies=[Depends(require_auth)])
def get_money_overview(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    return compute_money_overview(db, entity_id)


@router.post("/case-studies/from-deal/{deal_id}", dependencies=[Depends(require_auth)])
def create_case_study_from_deal(
    deal_id: int,
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        item = generate_won_case_study(db, client_id=entity_id, deal_id=deal_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"approval_id": item.id, "title": item.title, "status": to_ui_item_dict(item)["status"]}


@router.get("/autonomy/rules", dependencies=[Depends(require_auth)])
def get_autonomy_rules(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    rules = measure_approval_rates(db, entity_id)
    suggestions = db.scalars(
        scoped_select(LearningSuggestion, require_client_id(entity_id)).order_by(desc(LearningSuggestion.id)).limit(20)
    ).all()
    return {
        "rules": rules,
        "learning_suggestions": [
            {
                "id": s.id,
                "helper_name": s.helper_name,
                "source_kind": s.source_kind,
                "rationale": s.rationale,
                "status": s.status,
            }
            for s in suggestions
        ],
    }


@router.post("/autonomy/toggle", dependencies=[Depends(require_auth)])
def post_autonomy_toggle(payload: AutoApproveToggleIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return toggle_auto_approve_rule(
            db,
            client_id=payload.entity_id,
            workflow=payload.workflow,
            enabled=payload.enabled,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/learning/run", dependencies=[Depends(require_auth)])
def post_run_learning(entity_id: str = Query(default="humble_solutions"), db: Session = Depends(get_db)) -> dict[str, Any]:
    items = run_weekly_learning(db, entity_id)
    return {"created_count": len(items), "items": items}


@router.post("/learning/{suggestion_id}/decision", dependencies=[Depends(require_auth)])
def post_decide_learning(
    suggestion_id: int,
    entity_id: str = Query(default="humble_solutions"),
    approve: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return decide_learning_suggestion(db, client_id=entity_id, suggestion_id=suggestion_id, approve=approve)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
