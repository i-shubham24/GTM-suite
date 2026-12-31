"""Shared constants and small helpers for the Freelance platforms (jobs) package."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import SourceRecord
from core.models.scope import require_client_id, scoped_select

PILLAR = "jobs"
# Existing workflow key (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py WORKFLOW_TASK).
WORKFLOW = "jobs_find_check"
TASK_SCAN = "job_scanning"
TASK_PROPOSAL = "proposal_writing"
OWNER = "freelance"  # Section B role 3: Freelance platforms teammate

# Run-log names (RunRecord.workflow) owned by this package.
SCAN_RUN = "jobs_scan"
ALERT_RUN = "jobs_alert_ingest"

# SourceRecord.source_type values owned by this package (pillar = "jobs").
SRC_SETTINGS = "jobs_settings"
SRC_PROFILE = "jobs_profile"

PLATFORM_LABELS: dict[str, str] = {
    "upwork": "Upwork",
    "fiverr": "Fiverr",
    "freelancer": "Freelancer.com",
    "job_board": "Job board",
    "remotive": "Job board (Remotive)",
    "hn": "Job board (HN Who's hiring)",
    "wellfound": "Job board (Wellfound)",
    "manual": "Added by hand",
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "min_score": 7,
    "freelancer_queries": [],  # empty = built from Business Profile service keywords
    "freelancer_limit": 20,
    "max_drafts_per_run": 10,
    "target_regions": ["US", "UK", "CA", "AU", "EU", "IE", "NZ", "DE", "NL"],
}


def platform_label(platform: str) -> str:
    return PLATFORM_LABELS.get((platform or "").lower(), (platform or "Unknown").title())


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def iso(dt: datetime | None) -> str | None:
    d = as_utc(dt)
    return d.isoformat() if d else None


def parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return as_utc(value)
    try:
        return as_utc(datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")))
    except ValueError:
        return None


def clean_copy(text: str) -> str:
    """Generated copy rules: no em/en dashes, no double hyphens, trimmed."""
    out = (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")
    out = re.sub(r" ,", ",", out)
    out = re.sub(r",\s*,", ",", out)
    return out.strip()


def get_settings(db: Session, client_id: str) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)).first()
    return {**DEFAULT_SETTINGS, **((row.config_json or {}) if row else {})}


def save_settings(db: Session, client_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    cid = require_client_id(client_id)
    row = db.scalars(scoped_select(SourceRecord, cid, SourceRecord.pillar == PILLAR, SourceRecord.source_type == SRC_SETTINGS)).first()
    if row is None:
        row = SourceRecord(client_id=cid, pillar=PILLAR, source_type=SRC_SETTINGS, query="settings", schedule="manual", config_json={})
        db.add(row)
    cur = {**DEFAULT_SETTINGS, **(row.config_json or {})}
    if "min_score" in patch and patch["min_score"] is not None:
        val = int(patch["min_score"])
        if not 1 <= val <= 10:
            raise ValueError("Minimum score must be between 1 and 10.")
        cur["min_score"] = val
    if "freelancer_queries" in patch and patch["freelancer_queries"] is not None:
        raw = patch["freelancer_queries"]
        items = raw.split(",") if isinstance(raw, str) else list(raw)
        cur["freelancer_queries"] = [str(q).strip() for q in items if str(q).strip()][:12]
    if "max_drafts_per_run" in patch and patch["max_drafts_per_run"] is not None:
        cur["max_drafts_per_run"] = max(1, min(50, int(patch["max_drafts_per_run"])))
    if "target_regions" in patch and patch["target_regions"] is not None:
        raw = patch["target_regions"]
        items = raw.split(",") if isinstance(raw, str) else list(raw)
        cur["target_regions"] = [str(r).strip().upper() for r in items if str(r).strip()]
    row.config_json = cur
    db.flush()
    return cur
