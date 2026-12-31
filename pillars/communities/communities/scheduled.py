"""Scheduler hooks: finder every 30 minutes, tracker checks whenever a 24 h / 72 h checkpoint is due.

Call ``run_scheduled_tick(db, client_id)`` from workers/scheduler.py once per tick per client
(only when the client's active pillars include communities). Commits on success.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import RunRecord
from core.models.scope import require_client_id, scoped_select
from pillars.communities.communities.common import FINDER_RUN, as_utc, utcnow
from pillars.communities.communities.finder import run_finder
from pillars.communities.communities.tracker import run_tracker

FINDER_CADENCE_MINUTES = 30


def finder_due(db: Session, client_id: str, now: datetime | None = None, cadence_minutes: int = FINDER_CADENCE_MINUTES) -> bool:
    cur = as_utc(now) or utcnow()
    last = db.scalars(scoped_select(RunRecord, client_id, RunRecord.workflow == FINDER_RUN).order_by(RunRecord.started_at.desc())).first()
    if last is None:
        return True
    return (cur - (as_utc(last.started_at) or cur)) >= timedelta(minutes=cadence_minutes)


def run_scheduled_tick(db: Session, client_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    out: dict[str, Any] = {"finder": None, "tracker": None}
    try:
        if finder_due(db, cid, cur):
            out["finder"] = run_finder(db, cid, trigger="schedule", now=cur)
        out["tracker"] = run_tracker(db, cid, now=cur, trigger="schedule")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return out
