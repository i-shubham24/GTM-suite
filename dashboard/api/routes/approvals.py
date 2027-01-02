"""Unified Approval Desk API endpoints backed strictly by inbox_items + Connector.send()."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import InboxItemRecord
from core.workflow.inbox_service import (
    approve_inbox_item,
    create_manual_inbox_item,
    get_inbox_counts,
    list_inbox_items,
    reject_inbox_item,
    reopen_inbox_item,
    to_ui_item_dict,
    update_inbox_draft,
)
from dashboard.api.auth import require_auth
from dashboard.api.schemas import (
    ApprovalCreateRequest,
    ApproveRequest,
    DraftPatchRequest,
    RejectRequest,
)

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def get_approvals(
    status: str | None = Query(default=None),
    pillar: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    min_score: int | None = Query(default=None, ge=1, le=10),
    limit: int = Query(default=100, ge=1, le=250),
    spot_check: bool = Query(default=False, description="Only items waiting in the weekly spot-check list"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    # Brand isolation: the Inbox is always one company's. There is no "all companies" view.
    if not entity_id or entity_id == "all":
        raise HTTPException(status_code=400, detail="Pick a company first (entity_id is required).")
    items = list_inbox_items(
        db,
        spot_check=spot_check,
        status=status,
        pillar=pillar,
        entity_id=entity_id,
        platform=platform,
        min_score=min_score,
        limit=limit,
    )
    counts = get_inbox_counts(db, entity_id=entity_id)
    return {
        "items": [to_ui_item_dict(i) for i in items],
        "counts": counts,
    }


@router.post("", status_code=201)
def create_approval_draft(
    payload: ApprovalCreateRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    item = create_manual_inbox_item(
        db,
        client_id=payload.entity_id,
        pillar=payload.pillar,
        platform=payload.platform,
        channel_label=payload.channel_label,
        title=payload.title,
        context_preview=payload.context_preview,
        draft_text=payload.draft_text,
        intent_score=payload.intent_score,
        safety_flags=payload.safety_flags,
    )
    return to_ui_item_dict(item)


@router.patch("/{approval_id}")
def patch_approval_draft(
    approval_id: int,
    payload: DraftPatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    try:
        item = update_inbox_draft(
            db,
            inbox_id=approval_id,
            edited_text=payload.edited_text,
            reviewer_notes=payload.reviewer_notes,
        )
        return to_ui_item_dict(item)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{approval_id}/approve")
def post_approve_item(
    approval_id: int,
    payload: ApproveRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict:
    if db.get(InboxItemRecord, approval_id) is None:
        raise HTTPException(status_code=404, detail=f"Inbox item {approval_id} not found")
    try:
        item = approve_inbox_item(
            db,
            inbox_id=approval_id,
            edited_text=payload.edited_text,
            reviewer_notes=payload.reviewer_notes,
            publish_now=payload.publish_now,
            mark_posted=payload.mark_posted,
            reviewed_by=user,
            confirm_override=payload.confirm_override,
        )
        return to_ui_item_dict(item)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{approval_id}/reject")
def post_reject_item(
    approval_id: int,
    payload: RejectRequest,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict:
    try:
        item = reject_inbox_item(db, inbox_id=approval_id, reason=payload.reason, reviewed_by=user)
        return to_ui_item_dict(item)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{approval_id}/reopen")
def post_reopen_item(
    approval_id: int,
    db: Session = Depends(get_db),
    user: str = Depends(require_auth),
) -> dict:
    try:
        item = reopen_inbox_item(db, inbox_id=approval_id, reviewed_by=user)
        return to_ui_item_dict(item)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
