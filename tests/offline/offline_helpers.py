"""Helpers shared by Offline tests (unique module name)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

CID = "humble_solutions"  # offline is active for Humble Solutions by default (active_pillars)
OTHER = "assignxperts"
NOW = datetime(2026, 12, 31, 6, 0, tzinfo=UTC)
LANDING = "https://cal.com/humble/intro"


def setup_landing(db: Session, cid: str = CID) -> None:
    from pillar6_offline.common import save_settings

    save_settings(db, cid, {"landing_url": LANDING})
    db.commit()


def grocery(db: Session, cid: str = CID) -> dict:
    from pillar6_offline.shops import find_shops

    out = find_shops(db, cid, area="Chandigarh", category="grocery", prefer_real_ai=False)
    db.commit()
    return out


def shop_id(db: Session, place_id: str, cid: str = CID) -> int:
    from core.db.models import FindRecord

    f = db.query(FindRecord).filter_by(client_id=cid, external_id=place_id).one()
    return f.id


def enable_offline(db: Session, cid: str = OTHER) -> None:
    """Turn Offline on for a second client so isolation checks reach the record lookup (not the pillar gate)."""
    from core.db.models import EntityRecord
    from core.workflow.pillars import get_client_active_pillars

    ent = db.get(EntityRecord, cid)
    ent.active_pillars_json = [*get_client_active_pillars(db, cid), "offline"]
    db.commit()
