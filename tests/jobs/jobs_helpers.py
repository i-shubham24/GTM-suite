"""Helpers shared by Jobs tests (unique module name)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

CID = "humble_solutions"
OTHER = "assignxperts"
ALERTS = Path(__file__).resolve().parents[2] / "pillars" / "jobs" / "jobs_flow" / "fixtures" / "practice_alert_emails.json"


def alert_messages(platforms: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    """Practice alert emails; ``platforms`` keeps only those whose id is ``practice-<platform>-N``."""
    msgs = json.loads(ALERTS.read_text(encoding="utf-8"))["messages"]
    if platforms is None:
        return msgs
    return [m for m in msgs if m["id"].split("-")[1] in platforms]


UPWORK_FIVERR = ("upwork", "fiverr")


def scanned(db: Session, cid: str = CID) -> dict[str, Any]:
    from pillars.jobs.jobs_flow.sources import run_job_scan

    out = run_job_scan(db, cid, prefer_real_ai=False)
    db.commit()
    return out


def proposal_item(db: Session, external_id: str = "fl-90001", cid: str = CID) -> Any:
    from core.db.models import FindRecord, InboxItemRecord, OpportunityRecord

    find = db.query(FindRecord).filter_by(client_id=cid, external_id=external_id).one()
    opp = db.query(OpportunityRecord).filter_by(find_id=find.id).one()
    return db.query(InboxItemRecord).filter_by(opportunity_id=opp.id).one()
