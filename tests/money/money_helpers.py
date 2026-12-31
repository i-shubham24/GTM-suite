"""Helpers shared by Money tests (unique module name)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import CRMDeal

CID = "humble_solutions"
OTHER = "assignxperts"


def add_deal(db: Session, *, cid: str = CID, at: datetime | None = None, **fields: Any) -> CRMDeal:
    """Insert a deal with fixed timestamps (``at`` = created/updated/stage time)."""
    when = at or datetime.now().astimezone()
    data: dict[str, Any] = {
        "entity_id": cid,
        "company_name": "Northwind Traders",
        "contact_name": "Dana Smith",
        "contact_email": "dana@northwindtraders.io",
        "source_pillar": "Pillar 4",
        "stage": "Lead",
        "deal_value": 0.0,
        "mrr": 0.0,
        "origin": "live",
        "created_at": when,
        "updated_at": when,
        "stage_changed_at": when,
    }
    data.update(fields)
    deal = CRMDeal(**data)
    db.add(deal)
    db.commit()
    db.refresh(deal)
    return deal


def days_ago(n: float, now: datetime | None = None) -> datetime:
    from core.money.common import utcnow

    return (now or utcnow()) - timedelta(days=n)


def team(db: Session) -> None:
    from core.team.service import seed_practice_team

    seed_practice_team(db)
    db.commit()


def partner(db: Session, code: str = "AGENCY1", email: str = "ops@agency-one.io", rate: float = 0.20) -> Any:
    from core.partners.service import create_partner_account

    return create_partner_account(
        db, agency_name=f"Agency {code}", contact_name="Pat", contact_email=email, password="practice-pass-123",
        partner_code=code, commission_rate=rate,
    )
