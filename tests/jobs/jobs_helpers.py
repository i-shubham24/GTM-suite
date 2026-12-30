"""Helpers shared by Jobs tests (unique module name)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

CID = "humble_solutions"
OTHER = "assignxperts"
ALERTS = Path(__file__).resolve().parents[2] / "pillar1_listings" / "jobs_flow" / "fixtures" / "practice_alert_emails.json"


def alert_messages() -> list[dict[str, Any]]:
    return json.loads(ALERTS.read_text(encoding="utf-8"))["messages"]


def scanned(db: Session, cid: str = CID) -> dict[str, Any]:
    from pillar1_listings.jobs_flow.sources import run_job_scan

    out = run_job_scan(db, cid, prefer_real_ai=False)
    db.commit()
    return out


def proposal_item(db: Session, external_id: str = "fl-90001", cid: str = CID) -> Any:
    from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord

    find = db.query(FindRecord).filter_by(client_id=cid, external_id=external_id).one()
    opp = db.query(OpportunityRecord).filter_by(find_id=find.id).one()
    return db.query(InboxItemRecord).filter_by(opportunity_id=opp.id).one()
