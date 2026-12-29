"""Pillar 1 (Platform Listings: Upwork, Fiverr, Freelancer, Toptal) API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.crm.service import create_deal
from core.db.connection import get_db
from core.db.models import ApprovalItem
from dashboard.api.auth import require_auth
from pillar1_listings.feed_watcher import PlatformFeedWatcher
from pillar1_listings.interfaces import JobListing
from pillar1_listings.scorer import ListingScorer

router = APIRouter(prefix="/api/pillar1", tags=["pillar1"])


class AutoWatchRequest(BaseModel):
    entity_id: str = "humble_solutions"
    query: str = "nextjs shopify seo"
    feed_url: str = ""
    limit: int = Field(default=4, ge=1, le=8)


class ProposalOutcomePatchRequest(BaseModel):
    outcome: str = Field(..., pattern="^(sent|replied|interview|won|lost)$")
    deal_value: float = Field(default=2500.0, ge=0.0)
    mrr: float = Field(default=0.0, ge=0.0)
    notes: str = ""


@router.get("/proposals")
def list_pillar1_proposals(
    entity_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> list[dict]:
    stmt = (
        select(ApprovalItem)
        .where(ApprovalItem.pillar == "pillar1_listings")
        .order_by(ApprovalItem.created_at.desc())
        .limit(40)
    )
    if entity_id:
        stmt = stmt.where(ApprovalItem.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [
        {
            "id": r.id,
            "platform": r.platform,
            "channel_label": r.channel_label,
            "title": r.title,
            "context_preview": r.context_preview,
            "draft_text": r.edited_text or r.draft_text,
            "intent_score": r.intent_score,
            "status": r.status,
            "outcome": (r.publish_result_json or {}).get("proposal_outcome", ""),
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/auto-watch")
def auto_watch_platform_feeds(
    payload: AutoWatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Pull live freelance/contract listings, score fit, and queue >=7 proposals."""
    return PlatformFeedWatcher().watch_and_score(
        db,
        entity_id=payload.entity_id,
        query=payload.query,
        feed_url=payload.feed_url,
        limit=payload.limit,
    )


@router.patch("/proposals/{approval_id}/outcome")
def update_proposal_outcome(
    approval_id: int,
    payload: ProposalOutcomePatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    """Log bid outcome (sent/replied/interview/won/lost) and optionally promote won bids to CRM."""
    item = db.get(ApprovalItem, approval_id)
    if item is None or item.pillar != "pillar1_listings":
        raise HTTPException(status_code=404, detail="Platform proposal not found.")
    result = dict(item.publish_result_json or {})
    result["proposal_outcome"] = payload.outcome
    result["outcome_notes"] = payload.notes
    item.publish_result_json = result
    if payload.outcome in ("sent", "replied", "interview", "won") and item.status == "pending":
        item.status = "published"
    crm_deal_id = None
    if payload.outcome == "won":
        deal = create_deal(
            db,
            entity_id=item.entity_id,
            source_pillar="Pillar 1",
            source_detail=f"{item.platform}: {item.title[:80]}",
            region="US",
            revenue_model="MRR / AMC" if payload.mrr > 0 else "One-Time",
            deal_value=payload.deal_value,
            mrr=payload.mrr,
            company_name=item.title[:120],
            stage="Won",
            notes=payload.notes or "Promoted from Pillar 1 won freelance bid",
        )
        crm_deal_id = deal.id
    db.commit()
    return {"id": item.id, "outcome": payload.outcome, "status": item.status, "crm_deal_id": crm_deal_id}


@router.post("/score-and-draft")
def score_and_draft_listing(
    listing: JobListing,
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    draft = ListingScorer(db).score_and_draft(listing, entity_id=entity_id, queue_for_approval=True)
    return draft.model_dump()
