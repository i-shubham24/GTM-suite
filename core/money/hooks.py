"""What happens when a deal is marked Won (called from ``core.crm.service.update_deal_stage``)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import CRMDeal, InboxItemRecord
from core.models.scope import scoped_select
from core.money.commissions import ensure_commissions_for_deal
from core.money.common import aware, client_deals, utcnow, won_time


def on_deal_won(db: Session, deal: CRMDeal, *, draft_case_study: bool = True) -> dict[str, Any]:
    """Partner commission rows (one-time + first month) and a case-study draft. Both idempotent."""
    cid = deal.entity_id
    if deal.won_at is None:
        deal.won_at = utcnow()
    created = ensure_commissions_for_deal(db, cid, deal)
    item_id = None
    if draft_case_study:
        from core.money.case_studies import draft_case_study as _draft

        try:
            with db.begin_nested():
                item_id = _draft(db, cid, deal.id).id
        except Exception:  # noqa: BLE001 - a case-study problem must never undo the win or the commissions
            item_id = None
    db.commit()
    return {"deal_id": deal.id, "commissions_created": [c.id for c in created], "case_study_item_id": item_id}


def sweep_recent_wins(db: Session, client_id: str, *, now: datetime | None = None, days: int = 30) -> dict[str, Any]:
    """Catch wins made outside the Deals screen (imports, direct edits): same idempotent steps, last 30 days only."""
    from core.money.case_studies import draft_case_study as _draft

    cur = aware(now) or utcnow()
    commissions = 0
    drafts = 0
    for deal in client_deals(db, client_id, include_sample=False):
        wt = won_time(deal)
        if wt is None or cur - wt > timedelta(days=days):
            continue
        commissions += len(ensure_commissions_for_deal(db, client_id, deal))
        ref = f"case_study:{deal.id}"
        if db.scalars(scoped_select(InboxItemRecord, client_id, InboxItemRecord.source_ref == ref)).first() is not None:
            continue
        try:
            with db.begin_nested():
                _draft(db, client_id, deal.id)
                drafts += 1
        except Exception:  # noqa: BLE001
            continue
    db.flush()
    return {"commissions_created": commissions, "case_study_drafts": drafts}
