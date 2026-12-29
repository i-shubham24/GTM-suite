"""Approval Desk API endpoints shared across all GTM pillars."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.approvals.service import approve_item, list_approvals, reject_item, reopen_item, update_draft
from core.db.connection import get_db
from core.db.models import ApprovalItem
from dashboard.api.auth import require_auth
from dashboard.api.schemas import (
    ApprovalCreateRequest,
    ApprovalItemOut,
    ApproveRequest,
    DraftPatchRequest,
    RejectRequest,
)
from pillar3_qa.pipeline import Pillar3Pipeline

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def get_approvals(
    status: str | None = Query(default=None),
    pillar: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    min_score: int | None = Query(default=None, ge=1, le=10),
    limit: int = Query(default=100, ge=1, le=250),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    items = list_approvals(
        db,
        status=status,
        pillar=pillar,
        entity_id=entity_id,
        platform=platform,
        min_score=min_score,
        limit=limit,
    )
    counts_stmt = select(ApprovalItem.status, func.count(ApprovalItem.id)).group_by(ApprovalItem.status)
    if entity_id:
        counts_stmt = counts_stmt.where(ApprovalItem.entity_id == entity_id)
    rows = db.execute(counts_stmt).all()
    counts = {str(s): int(c) for s, c in rows}
    return {
        "items": [ApprovalItemOut.model_validate(i).model_dump() for i in items],
        "counts": counts,
    }


@router.post("", response_model=ApprovalItemOut, status_code=201)
def create_approval_draft(
    payload: ApprovalCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> ApprovalItem:
    item = ApprovalItem(
        pillar=payload.pillar,
        entity_id=payload.entity_id,
        source_ref=f"composer:{payload.platform}",
        platform=payload.platform.lower(),
        channel_label=payload.channel_label,
        title=payload.title[:510],
        context_preview=payload.context_preview or "Composed in Multi-Channel Approval Studio",
        draft_text=payload.draft_text,
        intent_score=payload.intent_score,
        safety_flags_json=payload.safety_flags or ["manual_compose"],
        status="pending",
        origin="manual",
        ai_mode="none",
        send_mode="not_sent",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/{approval_id}", response_model=ApprovalItemOut)
def patch_approval_draft(
    approval_id: int,
    payload: DraftPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> ApprovalItem:
    try:
        return update_draft(
            db,
            approval_id=approval_id,
            edited_text=payload.edited_text,
            reviewer_notes=payload.reviewer_notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{approval_id}/approve", response_model=ApprovalItemOut)
def post_approve_item(
    approval_id: int,
    payload: ApproveRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> ApprovalItem:
    existing = db.get(ApprovalItem, approval_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Approval item {approval_id} not found")

    if existing.pillar == "pillar3_qa":
        return Pillar3Pipeline().approve_and_dispatch(
            db,
            approval_id=approval_id,
            edited_text=payload.edited_text,
            reviewer_notes=payload.reviewer_notes,
            publish_now=payload.publish_now,
            mark_posted=payload.mark_posted,
            reviewed_by=user,
        )
    return approve_item(
        db,
        approval_id=approval_id,
        edited_text=payload.edited_text,
        reviewer_notes=payload.reviewer_notes,
        publish_now=payload.publish_now,
        mark_posted=payload.mark_posted,
        reviewed_by=user,
    )


@router.post("/{approval_id}/reject", response_model=ApprovalItemOut)
def post_reject_item(
    approval_id: int,
    payload: RejectRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> ApprovalItem:
    try:
        return reject_item(db, approval_id=approval_id, reason=payload.reason, reviewed_by=user)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{approval_id}/reopen", response_model=ApprovalItemOut)
def post_reopen_item(
    approval_id: int,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> ApprovalItem:
    try:
        return reopen_item(db, approval_id=approval_id, reviewed_by=user)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
