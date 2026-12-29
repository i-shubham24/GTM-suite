"""Pillar 1 (Get Listed & Win Jobs: Upwork, Fiverr, Freelancer, Toptal) API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.crm.service import create_deal
from core.db.connection import get_db
from core.db.models import InboxItemRecord, OpportunityRecord
from core.workflow.inbox_service import list_inbox_items, to_ui_item_dict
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
    rows = list_inbox_items(db, pillar="jobs", entity_id=entity_id, limit=40)
    out: list[dict] = []
    for r in rows:
        d = to_ui_item_dict(r)
        d["outcome"] = (r.publish_result_json or {}).get("proposal_outcome", "")
        out.append(d)
    return out


@router.post("/auto-watch")
def auto_watch_platform_feeds(
    payload: AutoWatchRequest,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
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
    """Log bid outcome (sent/replied/interview/won/lost) on unified Inbox and promote won bids to CRM."""
    item = db.get(InboxItemRecord, approval_id)
    if item is None or item.pillar != "jobs":
        raise HTTPException(status_code=404, detail="Platform proposal not found.")
    result = dict(item.publish_result_json or {})
    result["proposal_outcome"] = payload.outcome
    result["outcome_notes"] = payload.notes
    item.publish_result_json = result
    if payload.outcome in ("replied", "won", "lost") and item.opportunity_id:
        opp = db.get(OpportunityRecord, item.opportunity_id)
        if opp is not None:
            opp.status = payload.outcome
    if payload.outcome == "sent" and item.decision == "pending":
        item.decision = "sent"
        item.send_mode = "manual"
    crm_deal_id = None
    if payload.outcome == "won":
        deal = create_deal(
            db,
            entity_id=item.client_id,
            source_pillar="Pillar 1",
            source_detail=f"{item.platform}: {item.title[:80]}",
            region="US",
            revenue_model="MRR / AMC" if payload.mrr > 0 else "One-Time",
            deal_value=payload.deal_value,
            mrr=payload.mrr,
            company_name=item.title[:120],
            stage="Won",
            notes=payload.notes or "Promoted from Get Listed & Win Jobs won bid",
        )
        crm_deal_id = deal.id
    db.commit()
    return {"id": item.id, "outcome": payload.outcome, "status": to_ui_item_dict(item)["status"], "crm_deal_id": crm_deal_id}


@router.post("/score-and-draft")
def score_and_draft_listing(
    listing: JobListing,
    entity_id: str = Query(default="humble_solutions"),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
) -> dict:
    draft = ListingScorer(db).score_and_draft(listing, entity_id=entity_id, queue_for_approval=True)
    return draft.model_dump()
