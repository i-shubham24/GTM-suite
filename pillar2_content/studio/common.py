"""Shared constants and small helpers for the Content studio package."""

from __future__ import annotations

import re
import statistics
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import RunRecord

PILLAR = "content"
# Existing workflow keys (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py).
WORKFLOW = "content_competitor_watch"
POST_WORKFLOW = "content_post"  # campaign part of the send idempotency key + Inbox workflow label
COMMENT_WORKFLOW = "content_comment_reply"
TASK_KEY = "content_scripts"
WATCH_RUN = "content_competitor_watch"
RESULTS_RUN = "content_results_reader"
TOPICS_RUN = "content_topic_finder"

OUTLIER_MULTIPLIER = 2.5
VIRAL_MULTIPLIER = 3.0
MEDIAN_WINDOW = 20

CHANNELS = ("youtube", "tiktok", "instagram", "linkedin", "x", "facebook")
VIDEO_CHANNELS = ("youtube", "tiktok", "instagram", "facebook", "linkedin", "x")

# Post length limits in characters. Mirrors dashboard/web/src/components/ui/platforms.tsx.
PLATFORM_LIMITS: dict[str, int] = {
    "x": 280,
    "linkedin": 3000,
    "instagram": 2200,
    "facebook": 63206,
    "youtube": 5000,
    "tiktok": 2200,
}
CAROUSEL_SLIDE_LIMIT = 220
CAROUSEL_MAX_SLIDES = 10

PLATFORM_LABELS: dict[str, str] = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "instagram": "Instagram",
    "linkedin": "LinkedIn",
    "x": "X",
    "facebook": "Facebook",
}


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
        return as_utc(datetime.fromisoformat(str(value).strip()))
    except ValueError:
        return None


def clean_copy(text: str) -> str:
    """Generated copy rules: no em/en dashes, no double hyphens, trimmed."""
    out = (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")
    out = re.sub(r" ,", ",", out)
    out = re.sub(r",\s*,", ",", out)
    return out.strip()


def count_chars(text: str) -> int:
    """Count characters the way people see them (matches the UI kit countChars)."""
    return len(list(text or ""))


def channel_median(views: list[int], window: int = MEDIAN_WINDOW) -> float:
    """Median of the last ``window`` videos (views list is newest first). 0 when empty."""
    sample = [int(v) for v in views[:window] if v is not None and int(v) >= 0]
    if not sample:
        return 0.0
    return float(statistics.median(sample))


def platform_label(platform: str) -> str:
    return PLATFORM_LABELS.get((platform or "").lower(), (platform or "").title())


def start_run(db: Session, client_id: str, workflow: str, trigger: str = "button") -> RunRecord:
    row = RunRecord(client_id=client_id, workflow=workflow, trigger=trigger, status="running", counts_json={}, warnings_json=[])
    db.add(row)
    db.flush()
    return row


def finish_run(run: RunRecord, *, counts: dict[str, Any], warnings: list[str], summary: str, status: str = "completed") -> RunRecord:
    run.counts_json = counts
    run.warnings_json = warnings[:20]
    run.summary = summary[:2000]
    run.status = status
    run.finished_at = utcnow()
    started = as_utc(run.started_at) or run.finished_at
    run.duration_ms = int((run.finished_at - started).total_seconds() * 1000)
    return run
