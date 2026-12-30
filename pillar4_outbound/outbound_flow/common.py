"""Shared constants and helpers for the Outbound package."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from core.db.models import FindRecord, SourceRecord
from core.models.scope import require_client_id, scoped_select
from pillar1_listings.jobs_flow.common import as_utc, clean_copy, iso, parse_iso, utcnow

PILLAR = "outbound"
# Existing workflow keys (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py WORKFLOW_TASK).
WORKFLOW_FIND = "outbound_lead_find"  # task: cold_sequences (first email L2)
WORKFLOW_REPLY = "outbound_reply_sorter"  # task: reply_sorting
TASK_LEADS = "lead_list_building"
TASK_SEQUENCE = "cold_sequences"
TASK_REPLIES = "reply_sorting"
TASK_CALL_PREP = "pre_call_research"
OWNER = "sales"  # Section B role 2

PIPELINE_RUN = "outbound_pipeline"
CALL_RUN = "outbound_call_log"
REPLY_RUN = "outbound_reply_run"

SRC_ICP = "ob_icp"
SRC_CAMPAIGN = "ob_campaign"
SRC_SETTINGS = "ob_settings"
SAMPLE_SIZE = 20  # first 20 first-emails of every campaign are approved one by one

DEFAULT_SETTINGS: dict[str, Any] = {
    "min_score": 7,
    "daily_send_cap": 50,
    "max_leads_per_pull": 25,
    "warmed_domains": [],
    "default_sending_domain": "",
}

__all__ = [
    "PILLAR",
    "WORKFLOW_FIND",
    "WORKFLOW_REPLY",
    "TASK_LEADS",
    "TASK_SEQUENCE",
    "TASK_REPLIES",
    "TASK_CALL_PREP",
    "OWNER",
    "PIPELINE_RUN",
    "CALL_RUN",
    "REPLY_RUN",
    "SRC_ICP",
    "SRC_CAMPAIGN",
    "SRC_SETTINGS",
    "SAMPLE_SIZE",
    "DEFAULT_SETTINGS",
    "as_utc",
    "clean_copy",
    "iso",
    "parse_iso",
    "utcnow",
    "lead_by_email",
    "raw_update",
    "get_settings",
    "save_settings",
]


def lead_by_email(db: Session, client_id: str, email: str) -> FindRecord | None:
    """Most recent outbound lead Find for this contact email (client-scoped)."""
    clean = (email or "").strip().lower()
    if not clean:
        return None
    rows = db.scalars(
        scoped_select(FindRecord, client_id, FindRecord.pillar == PILLAR, FindRecord.platform == "email").order_by(
            FindRecord.id.desc()
        )
    ).all()
    return next((f for f in rows if str((f.raw_json or {}).get("contact_email", "")).lower() == clean), None)


def raw_update(find: FindRecord, **fields: Any) -> None:
    raw = dict(find.raw_json or {})
    raw.update(fields)
    find.raw_json = raw


def get_settings(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = db.scalars(
        scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)
    ).first()
    return {**DEFAULT_SETTINGS, **((row.config_json or {}) if row else {})}


def save_settings(db: Session, client_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = db.scalars(
        scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)
    ).first()
    if row is None:
        row = SourceRecord(
            client_id=cid,
            pillar=PILLAR,
            source_type=SRC_SETTINGS,
            query="outbound_settings",
            schedule="manual",
            config_json={},
        )
        db.add(row)
    cur = {**DEFAULT_SETTINGS, **(row.config_json or {})}
    if "min_score" in patch and patch["min_score"] is not None:
        val = int(patch["min_score"])
        if not 1 <= val <= 10:
            raise ValueError("Minimum score must be between 1 and 10.")
        cur["min_score"] = val
    if "daily_send_cap" in patch and patch["daily_send_cap"] is not None:
        cur["daily_send_cap"] = max(1, min(500, int(patch["daily_send_cap"])))
    if "max_leads_per_pull" in patch and patch["max_leads_per_pull"] is not None:
        cur["max_leads_per_pull"] = max(1, min(100, int(patch["max_leads_per_pull"])))
    if "warmed_domains" in patch and patch["warmed_domains"] is not None:
        raw = patch["warmed_domains"]
        items = raw.split(",") if isinstance(raw, str) else list(raw)
        cur["warmed_domains"] = [str(d).strip().lower() for d in items if str(d).strip()][:20]
    if "default_sending_domain" in patch and patch["default_sending_domain"] is not None:
        cur["default_sending_domain"] = str(patch["default_sending_domain"]).strip().lower()[:120]
    row.config_json = cur
    db.flush()
    return cur
