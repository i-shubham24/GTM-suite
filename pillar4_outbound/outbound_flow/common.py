"""Shared constants and helpers for the Outbound package."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.db.models import FindRecord
from core.models.scope import scoped_select
from pillar1_listings.jobs_flow.common import as_utc, clean_copy, iso, parse_iso, utcnow

PILLAR = "outbound"
# Existing workflow keys (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py WORKFLOW_TASK).
WORKFLOW_FIND = "outbound_lead_find"  # task: cold_sequences (first email L2)
WORKFLOW_REPLY = "outbound_reply_sorter"  # task: reply_sorting
TASK_LEADS = "lead_list_building"
TASK_SEQUENCE = "cold_sequences"
TASK_REPLIES = "reply_sorting"
OWNER = "sales"  # Section B role 2

PIPELINE_RUN = "outbound_pipeline"
SRC_ICP = "ob_icp"
SRC_CAMPAIGN = "ob_campaign"
SAMPLE_SIZE = 20  # first 20 first-emails of every campaign are approved one by one

__all__ = [
    "PILLAR", "WORKFLOW_FIND", "WORKFLOW_REPLY", "TASK_LEADS", "TASK_SEQUENCE", "TASK_REPLIES", "OWNER", "PIPELINE_RUN",
    "SRC_ICP", "SRC_CAMPAIGN", "SAMPLE_SIZE", "as_utc", "clean_copy", "iso", "parse_iso", "utcnow", "lead_by_email",
]


def lead_by_email(db: Session, client_id: str, email: str) -> FindRecord | None:
    """Most recent outbound lead Find for this contact email (client-scoped)."""
    clean = (email or "").strip().lower()
    if not clean:
        return None
    rows = db.scalars(scoped_select(FindRecord, client_id, FindRecord.pillar == PILLAR, FindRecord.platform == "email").order_by(FindRecord.id.desc())).all()
    return next((f for f in rows if str((f.raw_json or {}).get("contact_email", "")).lower() == clean), None)


def raw_update(find: FindRecord, **fields: Any) -> None:
    raw = dict(find.raw_json or {})
    raw.update(fields)
    find.raw_json = raw
