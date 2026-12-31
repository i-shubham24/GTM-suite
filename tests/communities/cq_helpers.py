"""Helpers shared by Communities tests (unique module name; imported as `from cq_helpers import ...`)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

CID = "humble_solutions"
OTHER = "assignxperts"


def make_watchlist(db: Session, cid: str = CID, keywords: list[str] | None = None, **extra: Any) -> Any:
    from pillars.communities.communities.watchlists import create_watchlist

    return create_watchlist(db, cid, {"name": "Shopify fixes", "service": "tech_amc", "keywords": keywords or ["shopify checkout"], **extra})


def drafted_reply(db: Session, cid: str = CID) -> Any:
    """Run the practice finder for the Shopify checkout thread and return its Inbox item."""
    from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord
    from pillars.communities.communities.finder import run_finder
    from pillars.communities.communities.watchlists import create_target

    make_watchlist(db, cid, keywords=["shopify checkout"], phrase_variants=False)
    create_target(db, cid, {"platform": "reddit", "name": "shopify"})
    run_finder(db, cid, prefer_real_ai=False)
    db.commit()
    find = db.query(FindRecord).filter_by(client_id=cid, external_id="reddit:1h8x2k").one()
    opp = db.query(OpportunityRecord).filter_by(find_id=find.id).one()
    return db.query(InboxItemRecord).filter_by(opportunity_id=opp.id).one()
