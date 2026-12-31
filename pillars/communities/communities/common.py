"""Shared constants and small helpers for the Communities package."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

PILLAR = "communities"
# Existing workflow key (core/jobs/runner.py WORKFLOW_PILLARS, core/workflow/tasks.py WORKFLOW_TASK).
WORKFLOW = "communities_find_check"
TASK_KEY = "community_scanning"
# Run-log names used by this package (RunRecord.workflow); kept separate so budgets are exact.
FINDER_RUN = "communities_finder"
TRACKER_RUN = "communities_tracker"
TRACKER_INBOX_WORKFLOW = "communities_reply_tracker"

# SourceRecord.source_type values owned by this package (pillar = "communities").
SRC_WATCHLIST = "cq_watchlist"
SRC_TARGET = "cq_target"
SRC_SETTINGS = "cq_settings"

DEFAULT_SETTINGS: dict[str, Any] = {
    "daily_query_budget": 40,
    "freshness_days": 7,
    "max_results_per_query": 10,
    "max_drafts_per_run": 12,
    "capture_token_version": 1,
}


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def day_start(now: datetime | None = None) -> datetime:
    cur = as_utc(now) or utcnow()
    return cur.replace(hour=0, minute=0, second=0, microsecond=0)


def iso(dt: datetime | None) -> str | None:
    d = as_utc(dt)
    return d.isoformat() if d else None


def parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return as_utc(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return as_utc(datetime.fromisoformat(text.replace("Z", "+00:00")))
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %Z", "%B %d, %Y", "%b %d, %Y"):
        try:
            return as_utc(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return None


_REL_AGE_RE = re.compile(r"(\d+)\s*(minute|min|hour|hr|day|week|month|year)s?\s+ago", re.IGNORECASE)


def parse_age(value: Any, now: datetime | None = None) -> datetime | None:
    """Parse an ISO date or a relative age like '3 days ago' (Brave 'age' field)."""
    dt = parse_iso(value)
    if dt is not None:
        return dt
    m = _REL_AGE_RE.search(str(value or ""))
    if not m:
        return None
    n = int(m.group(1))
    unit = m.group(2).lower()
    hours = {"minute": n / 60, "min": n / 60, "hour": n, "hr": n, "day": n * 24, "week": n * 24 * 7, "month": n * 24 * 30, "year": n * 24 * 365}[unit]
    return (as_utc(now) or utcnow()) - timedelta(hours=hours)


def clean_copy(text: str) -> str:
    """Generated copy rules: no em/en dashes, no double hyphens, trimmed."""
    out = (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")
    out = re.sub(r" ,", ",", out)
    out = re.sub(r",\s*,", ",", out)
    return out.strip()
