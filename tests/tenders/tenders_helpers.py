"""Helpers shared by Tenders tests (unique module name)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

CID = "assignxperts"  # tenders is active for AssignXperts by default (active_pillars)
OTHER = "humble_solutions"
NOW = datetime(2026, 12, 31, 4, 0, tzinfo=UTC)  # 09:30 IST


def seed_vault(db: Session, cid: str = CID, *, turnover: float = 4_000_000, years: int = 4, msme: bool = True) -> None:
    from core.db.models import ClientDocumentVault

    rows = [
        ClientDocumentVault(client_id=cid, doc_type="turnover", label="CA certificate turnover FY24", turnover_inr=turnover, years_experience=0),
        ClientDocumentVault(client_id=cid, doc_type="experience", label="Experience work orders and completion certificates", years_experience=years, turnover_inr=900_000),
        ClientDocumentVault(client_id=cid, doc_type="gst", label="GST certificate", years_experience=0),
        ClientDocumentVault(client_id=cid, doc_type="pan", label="PAN card", years_experience=0),
    ]
    if msme:
        rows.append(ClientDocumentVault(client_id=cid, doc_type="msme", label="Udyam MSME certificate", years_experience=0))
    db.add_all(rows)
    db.flush()


def pulled(db: Session, cid: str = CID, now: datetime = NOW) -> dict[str, Any]:
    from pillar4_outbound.tenders_flow.sources import run_tender_pull

    out = run_tender_pull(db, cid, now=now, prefer_real_ai=False)
    db.commit()
    return out


def find_id(db: Session, bid: str, cid: str = CID) -> int:
    from pillar4_outbound.tenders_flow.sources import find_by_bid

    f = find_by_bid(db, cid, bid)
    assert f is not None, bid
    return f.id
