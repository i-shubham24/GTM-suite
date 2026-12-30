"""Scheduler hook: competitor watch once a day, results checks whenever a 48 h / 7 day checkpoint is due,
weekly topic ranking on Mondays (or when this week has no topics yet).

Call ``run_content_tick(db, client_id)`` from workers/scheduler.py once per tick per client (only when
the client's active pillars include content). Commits on success, rolls back on error.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from core.db.models import RunRecord
from core.models.scope import require_client_id, scoped_select
from pillar2_content.studio.common import TOPICS_RUN, WATCH_RUN, as_utc, utcnow
from pillar2_content.studio.competitors import run_competitor_watch
from pillar2_content.studio.results import run_results_reader
from pillar2_content.studio.topics import list_topics, rank_topics, week_label

WATCH_CADENCE = timedelta(hours=24)


def _last_run(db: Session, cid: str, workflow: str) -> RunRecord | None:
    return db.scalars(scoped_select(RunRecord, cid, RunRecord.workflow == workflow).order_by(RunRecord.started_at.desc())).first()


def watch_due(db: Session, cid: str, now=None) -> bool:
    cur = as_utc(now) or utcnow()
    last = _last_run(db, cid, WATCH_RUN)
    return last is None or cur - (as_utc(last.started_at) or cur) >= WATCH_CADENCE


def topics_due(db: Session, cid: str, now=None) -> bool:
    cur = as_utc(now) or utcnow()
    return not list_topics(db, cid, week=week_label(cur))


def run_content_tick(db: Session, client_id: str, *, now=None, prefer_real: bool = True) -> dict[str, Any]:
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    out: dict[str, Any] = {"competitor_watch": None, "results": None, "topics": None}
    try:
        if watch_due(db, cid, cur):
            out["competitor_watch"] = run_competitor_watch(db, cid, prefer_real=prefer_real, trigger="schedule")
        out["results"] = run_results_reader(db, cid, now=cur, trigger="schedule")
        if topics_due(db, cid, cur):
            out["topics"] = rank_topics(db, cid, prefer_real=prefer_real, now=cur, trigger="schedule")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return out


__all__ = ["TOPICS_RUN", "run_content_tick", "topics_due", "watch_due"]
